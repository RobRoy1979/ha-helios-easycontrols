"""Number platform for the Helios easyControls integration.

Step 3b ships the party/quiet parameters, the comfort and bypass
temperatures, the demand-control set points and the filter change
interval. Every number is a configuration value (``EntityCategory.CONFIG``)
written with ``client.write`` through ``HeliosEntity._async_execute``. The
allowed ranges come from the library catalog - never from a second,
hand-copied table here - and the set points only get entities while at
least one external sensor of their kind is fitted (the first-refresh probe
in ``coordinator.optional_variables``).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from homeassistant.components.number import (
    NumberDeviceClass,
    NumberEntity,
    NumberEntityDescription,
    NumberMode,
)
from homeassistant.const import (
    PERCENTAGE,
    EntityCategory,
    UnitOfRatio,
    UnitOfTemperature,
    UnitOfTime,
)

from pyeasycontrols import get_variable

from .const import EXTERNAL_CO2_SENSORS, EXTERNAL_HUMIDITY_SENSORS, EXTERNAL_VOC_SENSORS
from .entity import HeliosEntity, raw_float, raw_int

if TYPE_CHECKING:
    from collections.abc import Callable

    from homeassistant.core import HomeAssistant
    from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

    from pyeasycontrols import Snapshot

    from . import HeliosConfigEntry
    from .coordinator import HeliosCoordinator

#: Every number write serialises on the fan's shared Modbus request register.
PARALLEL_UPDATES = 1


@dataclass(kw_only=True, frozen=True)
class HeliosNumberEntityDescription(NumberEntityDescription):
    """Description of a Helios number.

    Beyond the value reader it carries the controller variable the number
    writes and refreshes, whether its value is a float (temperatures) or an
    integer, and whether the variable exists on this fan.
    """

    variable: str
    value_fn: Callable[[Snapshot], float | None]
    as_float: bool = False
    exists_fn: Callable[[HeliosCoordinator], bool] = lambda _coordinator: True


def _int_value_fn(variable: str) -> Callable[[Snapshot], float | None]:
    """Build the value_fn of an integer variable."""

    def value_fn(snapshot: Snapshot) -> float | None:
        """Return the variable's value, or None when unread."""
        return raw_int(snapshot, variable)

    return value_fn


def _float_value_fn(variable: str) -> Callable[[Snapshot], float | None]:
    """Build the value_fn of a float variable."""

    def value_fn(snapshot: Snapshot) -> float | None:
        """Return the variable's value, or None when unread."""
        return raw_float(snapshot, variable)

    return value_fn


def _sensor_kind_exists(slots: tuple[str, ...]) -> Callable[[HeliosCoordinator], bool]:
    """Build the exists_fn of a demand-control set point.

    The set point only matters while the fan has at least one external
    sensor of the kind it controls (the first-refresh probe found one of
    the ``slots`` fitted); without a sensor the controller ignores the
    value, so the entity is not created.
    """

    def exists(coordinator: HeliosCoordinator) -> bool:
        """Return whether at least one sensor of the kind is fitted."""
        return any(name in coordinator.optional_variables for name in slots)

    return exists


def _number_description(  # noqa: PLR0913 - the factory mirrors the description fields
    *,
    key: str,
    variable: str,
    as_float: bool = False,
    unit: str | None = None,
    device_class: NumberDeviceClass | None = None,
    step: float = 1,
    mode: NumberMode = NumberMode.BOX,
    exists_fn: Callable[[HeliosCoordinator], bool] | None = None,
    entity_registry_enabled_default: bool = True,
) -> HeliosNumberEntityDescription:
    """Build one number description with its range from the catalog.

    The minimum and maximum come from the library's variable catalog so
    the integration never carries a second copy of the device's ranges.
    """
    entry = get_variable(variable)
    if entry.minimum is None or entry.maximum is None:
        # The catalog is static; a number variable without a documented
        # range is a catalog bug, caught here at import time.
        msg = f"The variable catalog has no range for {variable}"
        raise ValueError(msg)
    return HeliosNumberEntityDescription(
        key=key,
        translation_key=key,
        variable=variable,
        entity_category=EntityCategory.CONFIG,
        native_unit_of_measurement=unit,
        device_class=device_class,
        native_min_value=float(entry.minimum),
        native_max_value=float(entry.maximum),
        native_step=step,
        mode=mode,
        entity_registry_enabled_default=entity_registry_enabled_default,
        value_fn=_float_value_fn(variable) if as_float else _int_value_fn(variable),
        as_float=as_float,
        exists_fn=exists_fn if exists_fn is not None else lambda _coordinator: True,
    )


NUMBER_DESCRIPTIONS: tuple[HeliosNumberEntityDescription, ...] = (
    # The party/quiet parameters: a duration in minutes (step 5, the
    # controller's own granularity) and a fan stage (5 values, so a slider
    # is the natural mode).
    _number_description(key="party_duration", variable="v00091", unit=UnitOfTime.MINUTES, step=5),
    _number_description(key="party_stage", variable="v00092", mode=NumberMode.SLIDER),
    _number_description(key="quiet_duration", variable="v00096", unit=UnitOfTime.MINUTES, step=5),
    _number_description(key="quiet_stage", variable="v00097", mode=NumberMode.SLIDER),
    # The comfort temperature: the controller reports one decimal (the
    # fixture reads "17.0"); the accepted granularity is not verified on
    # the device, so the step is a conservative 0.5.
    _number_description(
        key="comfort_temperature",
        variable="v00043",
        as_float=True,
        unit=UnitOfTemperature.CELSIUS,
        device_class=NumberDeviceClass.TEMPERATURE,
        step=0.5,
    ),
    # The bypass temperatures are set-and-forget installation parameters;
    # they stay disabled until the user enables them.
    _number_description(
        key="bypass_room_temperature",
        variable="v01035",
        unit=UnitOfTemperature.CELSIUS,
        device_class=NumberDeviceClass.TEMPERATURE,
        entity_registry_enabled_default=False,
    ),
    _number_description(
        key="bypass_outdoor_temperature",
        variable="v01036",
        unit=UnitOfTemperature.CELSIUS,
        device_class=NumberDeviceClass.TEMPERATURE,
        entity_registry_enabled_default=False,
    ),
    # The demand-control set points exist only while the fan has a sensor
    # of the kind they control. VOC has no fitting Home Assistant device
    # class (like the VOC sensors), so it carries the ppm unit alone.
    _number_description(
        key="humidity_set_point",
        variable="v00034",
        unit=PERCENTAGE,
        device_class=NumberDeviceClass.HUMIDITY,
        exists_fn=_sensor_kind_exists(EXTERNAL_HUMIDITY_SENSORS),
    ),
    _number_description(
        key="co2_set_point",
        variable="v00038",
        unit=UnitOfRatio.PARTS_PER_MILLION,
        device_class=NumberDeviceClass.CO2,
        exists_fn=_sensor_kind_exists(EXTERNAL_CO2_SENSORS),
    ),
    _number_description(
        key="voc_set_point",
        variable="v00041",
        unit=UnitOfRatio.PARTS_PER_MILLION,
        exists_fn=_sensor_kind_exists(EXTERNAL_VOC_SENSORS),
    ),
    # The filter change interval is an installation parameter too.
    _number_description(
        key="filter_interval",
        variable="v01032",
        unit=UnitOfTime.MONTHS,
        entity_registry_enabled_default=False,
    ),
)


class HeliosNumber(HeliosEntity, NumberEntity):
    """A single number of the Helios fan; writes through the client."""

    entity_description: HeliosNumberEntityDescription

    def __init__(
        self, coordinator: HeliosCoordinator, description: HeliosNumberEntityDescription
    ) -> None:
        """Initialise the number from its description and the coordinator."""
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @property
    def native_value(self) -> float | None:
        """Return the number's value from the latest snapshot."""
        snapshot: Snapshot | None = self.coordinator.data
        if snapshot is None:
            return None
        return self.entity_description.value_fn(snapshot)

    async def async_set_native_value(self, value: float) -> None:
        """Write the value to the fan and re-read its variable.

        Integer variables are written as ``int`` (the fan expects whole
        numbers and answers them that way, so the write verification
        matches); the comfort temperature is written as ``float``.
        """
        description = self.entity_description
        variable = description.variable
        number: float | int = float(value) if description.as_float else int(value)
        await self._async_execute(
            lambda: self.coordinator.client.write(variable, number), (variable,)
        )


async def async_setup_entry(
    _hass: HomeAssistant,
    entry: HeliosConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the numbers of one Helios fan."""
    coordinator = entry.runtime_data
    async_add_entities(
        HeliosNumber(coordinator, description)
        for description in NUMBER_DESCRIPTIONS
        if description.exists_fn(coordinator)
    )
