"""Sensor platform for the Helios easyControls integration.

All sensors read from the coordinator's :class:`~pyeasycontrols.Snapshot`;
they never talk to the fan themselves. Sensors whose variable the first
refresh probe found unfitted (heater duct sensors T5/T6/T7 and the
external sensor slots) get no entity at all (``exists_fn``); everything
else is created for every fan. An external sensor slot with a
controller-stored name gets its ``{name}`` translation key when the
entity is created (the first refresh has already read the names), and
the fault count sensors expose the indices of the set bits as an extra
state attribute (``attributes_fn``).
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import (
    CONCENTRATION_PARTS_PER_MILLION,
    PERCENTAGE,
    REVOLUTIONS_PER_MINUTE,
    EntityCategory,
    UnitOfTemperature,
    UnitOfTime,
)

from .const import (
    EXTERNAL_CO2_SENSORS,
    EXTERNAL_FTF_SENSOR_NAMES,
    EXTERNAL_HUMIDITY_SENSORS,
    EXTERNAL_SENSOR_NAME_BY_VALUE,
    EXTERNAL_TEMPERATURE_SENSORS,
    EXTERNAL_VOC_SENSORS,
)
from .entity import HeliosEntity

if TYPE_CHECKING:
    from collections.abc import Callable

    from homeassistant.core import HomeAssistant
    from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
    from homeassistant.helpers.typing import StateType

    from pyeasycontrols import Snapshot

    from . import HeliosConfigEntry
    from .coordinator import HeliosCoordinator

_LOGGER = logging.getLogger(__name__)

#: The fan is read by the coordinator on a serial Modbus link; every sensor
#: reads from the shared snapshot, none of them issues its own request.
PARALLEL_UPDATES = 0

#: Minutes in a day and in an hour, for the minute -> day/hour exposure.
_MINUTES_PER_DAY = 1440
_MINUTES_PER_HOUR = 60

#: Below this temperature rise (extract - outdoor, in kelvin) the heat
#: recovery efficiency is not meaningful; the sensor reports unknown then.
_MIN_EFFICIENCY_DELTA_K = 3.0

#: The value the device reports for a sensor that is fitted but not reading
#: (a missing sensor answers ``-``, which the protocol layer maps to None).
_MISSING = "-"


@dataclass(kw_only=True, frozen=True)
class HeliosSensorEntityDescription(SensorEntityDescription):
    """Description of a Helios sensor.

    Beyond the value reader it carries whether the sensor exists on this
    fan, the controller variable that stores the sensor's name (external
    slots only) and which extra state attributes it exposes.
    """

    value_fn: Callable[[Snapshot], StateType]
    exists_fn: Callable[[HeliosCoordinator], bool] = lambda _coordinator: True
    name_variable: str | None = None
    attributes_fn: Callable[[Snapshot], dict[str, Any]] | None = None


def _raw_float(snapshot: Snapshot, name: str) -> float | None:
    """Return a raw variable value as float, or None.

    None covers a missing variable, the ``-`` answer of an unfitted sensor
    and an unparseable value: a garbage answer makes the sensor unknown
    instead of breaking the state write with an exception.
    """
    raw = snapshot.raw.get(name)
    if raw is None or raw == _MISSING:
        return None
    try:
        return float(raw)
    except ValueError:
        _LOGGER.warning("Variable %s has an unparseable value: %r", name, raw)
        return None


def _raw_int(snapshot: Snapshot, name: str) -> int | None:
    """Return a raw variable value as int, or None (see :func:`_raw_float`)."""
    raw = snapshot.raw.get(name)
    if raw is None or raw == _MISSING:
        return None
    try:
        return int(float(raw))
    except ValueError:
        _LOGGER.warning("Variable %s has an unparseable value: %r", name, raw)
        return None


def _minutes_to_days(minutes: int | None) -> float | None:
    """Convert the device's filter remaining minutes to days, one decimal."""
    if minutes is None:
        return None
    return round(minutes / _MINUTES_PER_DAY, 1)


def _minutes_to_hours(minutes: int | None) -> float | None:
    """Convert the device's operating minutes to hours, one decimal."""
    if minutes is None:
        return None
    return round(minutes / _MINUTES_PER_HOUR, 1)


def _heat_recovery_efficiency(snapshot: Snapshot) -> float | None:
    """Return the heat recovery efficiency in percent, or None.

    The efficiency is ``(supply - outdoor) / (extract - outdoor) * 100``.
    It is undefined when any of the three temperatures is missing or when
    the extract-outdoor difference is below 3 K (measurement noise then
    dominates the quotient); the result is clamped to 0-100 % and rounded
    to one decimal.
    """
    outdoor = snapshot.outdoor_temperature
    supply = snapshot.supply_temperature
    extract = snapshot.extract_temperature
    if outdoor is None or supply is None or extract is None:
        return None
    delta = extract - outdoor
    if delta < _MIN_EFFICIENCY_DELTA_K:
        return None
    efficiency = (supply - outdoor) / delta * 100
    return round(min(max(efficiency, 0.0), 100.0), 1)


def _optional_variable_exists(name: str) -> Callable[[HeliosCoordinator], bool]:
    """Build the exists_fn of an optional sensor (heater duct or external)."""

    def exists(coordinator: HeliosCoordinator) -> bool:
        """Return whether the first-refresh probe found this sensor fitted."""
        return name in coordinator.optional_variables

    return exists


def _active_bits(snapshot: Snapshot, count_var: str, bits_var: str) -> list[int] | None:
    """Return the sorted indices of the set bits of a fault bit-string, or None.

    The bit-string is a ``0``/``1`` string indexed from the right: bit 0 is
    the rightmost character (the recorded device values pair the integer bit
    field ``v01125 = 1`` with the bit string ``v01305 = 00000001``, so the
    integer's bit 0 is the string's last character). A zero count means no
    set bits, and the coordinator skips the bit-string read then, so the
    answer is an empty list; a count that was read but whose bit-string is
    missing or not a 0/1 string makes the attribute unknown (None) instead
    of wrong.
    """
    count = _raw_int(snapshot, count_var)
    if count is not None and count <= 0:
        return []
    raw = snapshot.raw.get(bits_var)
    if raw is None or set(raw) - {"0", "1"}:
        _LOGGER.warning("Fault bit-string %s is missing or not a 0/1 string: %r", bits_var, raw)
        return None
    return sorted(len(raw) - 1 - index for index, char in enumerate(raw) if char == "1")


def _holiday_state(snapshot: Snapshot) -> str | None:
    """Return the holiday program as its enum state string (off/interval/constant)."""
    mode = snapshot.holiday_mode
    return None if mode is None else mode.name.lower()


#: Value slot -> the name variable that names it. The reference pairs the
#: name slots with the value slots positionally (see const.py); an FTF
#: sensor reports humidity and temperature, so the FTF name of a slot also
#: names the temperature value slot of the same index.
_EXTERNAL_NAME_VARIABLE: dict[str, str] = {
    **EXTERNAL_SENSOR_NAME_BY_VALUE,
    **dict(zip(EXTERNAL_TEMPERATURE_SENSORS, EXTERNAL_FTF_SENSOR_NAMES, strict=True)),
}


def _stored_sensor_name(snapshot: Snapshot | None, name_variable: str) -> str | None:
    """Return the controller-stored name of a sensor slot, or None.

    An empty, ``-`` or missing name means no sensor is configured in the
    controller; the translated slot-number name is used then.
    """
    if snapshot is None:
        return None
    raw = snapshot.raw.get(name_variable)
    if raw is None or not raw.strip() or raw == _MISSING:
        return None
    return raw


def _external_value_fn(variable: str) -> Callable[[Snapshot], float | None]:
    """Build the value_fn of one external sensor slot."""

    def value_fn(snapshot: Snapshot) -> float | None:
        """Return the slot's measurement, or None."""
        return _raw_float(snapshot, variable)

    return value_fn


def _external_sensor_descriptions() -> tuple[HeliosSensorEntityDescription, ...]:
    """Build the descriptions of the eight external sensor slots per kind.

    VOC has no fitting Home Assistant device class (the volatile organic
    compounds class expects µg/m³ or mg/m³, the controller reports ppm),
    so the VOC sensors carry the ppm unit without a device class.
    """
    kinds = (
        ("humidity", EXTERNAL_HUMIDITY_SENSORS, SensorDeviceClass.HUMIDITY, PERCENTAGE),
        (
            "temperature",
            EXTERNAL_TEMPERATURE_SENSORS,
            SensorDeviceClass.TEMPERATURE,
            UnitOfTemperature.CELSIUS,
        ),
        ("co2", EXTERNAL_CO2_SENSORS, SensorDeviceClass.CO2, CONCENTRATION_PARTS_PER_MILLION),
        ("voc", EXTERNAL_VOC_SENSORS, None, CONCENTRATION_PARTS_PER_MILLION),
    )
    descriptions = []
    for kind, slots, device_class, unit in kinds:
        for index, variable in enumerate(slots, start=1):
            descriptions.append(
                HeliosSensorEntityDescription(
                    key=f"external_{kind}_{index}",
                    # One translation key per kind; the {slot} placeholder
                    # tells the eight slots apart in the name. A stored
                    # controller name replaces this key with the {name}
                    # variant when the entity is created.
                    translation_key=f"external_{kind}",
                    translation_placeholders={"slot": str(index)},
                    device_class=device_class,
                    native_unit_of_measurement=unit,
                    state_class=SensorStateClass.MEASUREMENT,
                    value_fn=_external_value_fn(variable),
                    exists_fn=_optional_variable_exists(variable),
                    name_variable=_EXTERNAL_NAME_VARIABLE[variable],
                )
            )
    return tuple(descriptions)


SENSOR_DESCRIPTIONS: tuple[HeliosSensorEntityDescription, ...] = (
    HeliosSensorEntityDescription(
        key="outdoor_temperature",
        translation_key="outdoor_temperature",
        device_class=SensorDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda snapshot: snapshot.outdoor_temperature,
    ),
    HeliosSensorEntityDescription(
        key="supply_air_temperature",
        translation_key="supply_air_temperature",
        device_class=SensorDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda snapshot: snapshot.supply_temperature,
    ),
    HeliosSensorEntityDescription(
        key="exhaust_air_temperature",
        translation_key="exhaust_air_temperature",
        device_class=SensorDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda snapshot: snapshot.exhaust_temperature,
    ),
    HeliosSensorEntityDescription(
        key="extract_air_temperature",
        translation_key="extract_air_temperature",
        device_class=SensorDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda snapshot: snapshot.extract_temperature,
    ),
    HeliosSensorEntityDescription(
        key="preheater_temperature",
        translation_key="preheater_temperature",
        device_class=SensorDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda snapshot: _raw_float(snapshot, "v00108"),
        exists_fn=_optional_variable_exists("v00108"),
    ),
    HeliosSensorEntityDescription(
        key="afterheater_temperature",
        translation_key="afterheater_temperature",
        device_class=SensorDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda snapshot: _raw_float(snapshot, "v00146"),
        exists_fn=_optional_variable_exists("v00146"),
    ),
    HeliosSensorEntityDescription(
        key="afterheater_return_temperature",
        translation_key="afterheater_return_temperature",
        device_class=SensorDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda snapshot: _raw_float(snapshot, "v00110"),
        exists_fn=_optional_variable_exists("v00110"),
    ),
    HeliosSensorEntityDescription(
        key="fan_speed",
        translation_key="fan_speed",
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda snapshot: snapshot.fan_percent,
    ),
    HeliosSensorEntityDescription(
        key="supply_fan_speed",
        translation_key="supply_fan_speed",
        native_unit_of_measurement=REVOLUTIONS_PER_MINUTE,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda snapshot: snapshot.supply_fan_rpm,
    ),
    HeliosSensorEntityDescription(
        key="extract_fan_speed",
        translation_key="extract_fan_speed",
        native_unit_of_measurement=REVOLUTIONS_PER_MINUTE,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda snapshot: snapshot.extract_fan_rpm,
    ),
    HeliosSensorEntityDescription(
        key="heat_recovery_efficiency",
        translation_key="heat_recovery_efficiency",
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=_heat_recovery_efficiency,
    ),
    HeliosSensorEntityDescription(
        key="party_remaining",
        translation_key="party_remaining",
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.MINUTES,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda snapshot: snapshot.party_minutes_remaining,
    ),
    HeliosSensorEntityDescription(
        key="quiet_remaining",
        translation_key="quiet_remaining",
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.MINUTES,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda snapshot: snapshot.quiet_minutes_remaining,
    ),
    HeliosSensorEntityDescription(
        key="filter_remaining",
        translation_key="filter_remaining",
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.DAYS,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda snapshot: _minutes_to_days(_raw_int(snapshot, "v01033")),
    ),
    HeliosSensorEntityDescription(
        key="supply_fan_operating_time",
        translation_key="supply_fan_operating_time",
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.HOURS,
        state_class=SensorStateClass.TOTAL_INCREASING,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda snapshot: _minutes_to_hours(snapshot.supply_fan_operating_minutes),
    ),
    HeliosSensorEntityDescription(
        key="extract_fan_operating_time",
        translation_key="extract_fan_operating_time",
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.HOURS,
        state_class=SensorStateClass.TOTAL_INCREASING,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda snapshot: _minutes_to_hours(snapshot.extract_fan_operating_minutes),
    ),
    HeliosSensorEntityDescription(
        key="preheater_operating_time",
        translation_key="preheater_operating_time",
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.HOURS,
        state_class=SensorStateClass.TOTAL_INCREASING,
        entity_category=EntityCategory.DIAGNOSTIC,
        # Long-running statistics change slowly and are not dashboard
        # material; the user enables them when wanted.
        entity_registry_enabled_default=False,
        value_fn=lambda snapshot: _minutes_to_hours(snapshot.preheater_operating_minutes),
    ),
    HeliosSensorEntityDescription(
        key="afterheater_operating_time",
        translation_key="afterheater_operating_time",
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.HOURS,
        state_class=SensorStateClass.TOTAL_INCREASING,
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        value_fn=lambda snapshot: _minutes_to_hours(snapshot.afterheater_operating_minutes),
    ),
    HeliosSensorEntityDescription(
        key="error_count",
        translation_key="error_count",
        state_class=SensorStateClass.MEASUREMENT,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda snapshot: snapshot.error_count,
        attributes_fn=lambda snapshot: {"active_bits": _active_bits(snapshot, "v01300", "v01303")},
    ),
    HeliosSensorEntityDescription(
        key="warning_count",
        translation_key="warning_count",
        state_class=SensorStateClass.MEASUREMENT,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda snapshot: snapshot.warning_count,
        attributes_fn=lambda snapshot: {"active_bits": _active_bits(snapshot, "v01301", "v01304")},
    ),
    HeliosSensorEntityDescription(
        key="info_count",
        translation_key="info_count",
        state_class=SensorStateClass.MEASUREMENT,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda snapshot: snapshot.info_count,
        attributes_fn=lambda snapshot: {"active_bits": _active_bits(snapshot, "v01302", "v01305")},
    ),
    HeliosSensorEntityDescription(
        key="holiday_program",
        translation_key="holiday_program",
        device_class=SensorDeviceClass.ENUM,
        options=["off", "interval", "constant"],
        value_fn=_holiday_state,
    ),
    *_external_sensor_descriptions(),
)


class HeliosSensor(HeliosEntity, SensorEntity):
    """A single sensor of the Helios fan; reads from the coordinator's snapshot."""

    entity_description: HeliosSensorEntityDescription

    def __init__(
        self, coordinator: HeliosCoordinator, description: HeliosSensorEntityDescription
    ) -> None:
        """Initialise the sensor from its description and the coordinator."""
        super().__init__(coordinator, description.key)
        self.entity_description = description
        # The base class derives the translation key from the entity key;
        # the external sensors share one key per kind and tell their slots
        # apart with the ``{slot}`` placeholder instead. The first refresh
        # has already read the controller-stored sensor names, so an
        # external slot with one takes the ``{name}`` translation key
        # right here: an FTF sensor reports humidity and temperature, and
        # both would otherwise share one name and collide on entity id.
        self._attr_translation_key = description.translation_key
        self._attr_translation_placeholders = description.translation_placeholders or {}
        if description.name_variable is not None:
            stored_name = _stored_sensor_name(self.coordinator.data, description.name_variable)
            if stored_name is not None:
                self._attr_translation_key = f"{description.translation_key}_named"
                self._attr_translation_placeholders = {"name": stored_name}

    @property
    def native_value(self) -> StateType:
        """Return the sensor value from the latest snapshot."""
        # HA types ``coordinator.data`` as non-optional, but it is None
        # before the first refresh; the guard stays for that window.
        snapshot: Snapshot | None = self.coordinator.data
        if snapshot is None:
            return None
        return self.entity_description.value_fn(snapshot)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Return the description's extra state attributes, if any."""
        attributes_fn = self.entity_description.attributes_fn
        snapshot: Snapshot | None = self.coordinator.data
        if attributes_fn is None or snapshot is None:
            return None
        return attributes_fn(snapshot)


async def async_setup_entry(
    _hass: HomeAssistant,
    entry: HeliosConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the sensors of one Helios fan."""
    coordinator = entry.runtime_data
    async_add_entities(
        HeliosSensor(coordinator, description)
        for description in SENSOR_DESCRIPTIONS
        if description.exists_fn(coordinator)
    )
