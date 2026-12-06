"""Sensor platform for the Helios easyControls integration.

All sensors read from the coordinator's :class:`~pyeasycontrols.Snapshot`;
they never talk to the fan themselves. Sensors whose variable the first
refresh probe found unfitted (heater duct sensors T5/T6/T7) get no entity
at all (``exists_fn``); everything else is created for every fan.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import TYPE_CHECKING

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import (
    PERCENTAGE,
    REVOLUTIONS_PER_MINUTE,
    EntityCategory,
    UnitOfTemperature,
    UnitOfTime,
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
    """Description of a Helios sensor: how to read its value and whether it exists."""

    value_fn: Callable[[Snapshot], StateType]
    exists_fn: Callable[[HeliosCoordinator], bool] = lambda _coordinator: True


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


def _heater_sensor_exists(name: str) -> Callable[[HeliosCoordinator], bool]:
    """Build the exists_fn of an optional heater duct sensor."""

    def exists(coordinator: HeliosCoordinator) -> bool:
        """Return whether the first-refresh probe found this sensor fitted."""
        return name in coordinator.optional_variables

    return exists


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
        exists_fn=_heater_sensor_exists("v00108"),
    ),
    HeliosSensorEntityDescription(
        key="afterheater_temperature",
        translation_key="afterheater_temperature",
        device_class=SensorDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda snapshot: _raw_float(snapshot, "v00146"),
        exists_fn=_heater_sensor_exists("v00146"),
    ),
    HeliosSensorEntityDescription(
        key="afterheater_return_temperature",
        translation_key="afterheater_return_temperature",
        device_class=SensorDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda snapshot: _raw_float(snapshot, "v00110"),
        exists_fn=_heater_sensor_exists("v00110"),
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

    @property
    def native_value(self) -> StateType:
        """Return the sensor value from the latest snapshot."""
        # HA types ``coordinator.data`` as non-optional, but it is None
        # before the first refresh; the guard stays for that window.
        snapshot: Snapshot | None = self.coordinator.data
        if snapshot is None:
            return None
        return self.entity_description.value_fn(snapshot)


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
