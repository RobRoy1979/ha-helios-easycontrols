"""Select platform for the Helios easyControls integration.

Step 3a shipped the operating mode select (``v00101``: automatic or
manual); step 3c adds the three demand-control selects (humidity
``v00033``, CO2 ``v00037``, VOC ``v00040``: off, stepped or stepless).
Each demand-control select only gets an entity while at least one
external sensor of its kind is fitted - like the set points, the
controller ignores the value without a sensor. The description dataclass
(``value_fn``, ``refresh_variables``, ``write_fn`` and an ``exists_fn``
gate) keeps every select in the same tuple and the same entity class.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import TYPE_CHECKING

from homeassistant.components.select import SelectEntity, SelectEntityDescription
from homeassistant.const import EntityCategory

from ._lib import pyeasycontrols
from .const import (
    EXTERNAL_CO2_SENSORS,
    EXTERNAL_HUMIDITY_SENSORS,
    EXTERNAL_VOC_SENSORS,
    OPERATING_MODE_VARIABLES,
)
from .entity import HeliosEntity, raw_int, sensor_kind_exists

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

    from homeassistant.core import HomeAssistant
    from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

    Snapshot = pyeasycontrols.Snapshot

    from . import HeliosConfigEntry
    from .coordinator import HeliosCoordinator

_LOGGER = logging.getLogger(__name__)

#: Every select write serialises on the fan's shared Modbus request register.
PARALLEL_UPDATES = 1

#: Option -> operating mode value written to ``v00101``.
_OPERATING_MODE_VALUES: dict[str, pyeasycontrols.OperatingMode] = {
    "auto": pyeasycontrols.OperatingMode.AUTO,
    "manual": pyeasycontrols.OperatingMode.MANUAL,
}

#: The demand-control options, in the controller's own order: the web
#: interface codes them 0 = off, 1 = stepped, 2 = stepless, which is
#: exactly the library's ``ControlMode`` enum.
_CONTROL_MODE_OPTIONS = [mode.name.lower() for mode in pyeasycontrols.ControlMode]


@dataclass(kw_only=True, frozen=True)
class HeliosSelectEntityDescription(SelectEntityDescription):
    """Description of a Helios select.

    Beyond the state reader it carries which variables a write refreshes
    and how an option is written to the fan; ``exists_fn`` gates the
    entity on the first-refresh sensor probe (always true by default).
    """

    value_fn: Callable[[Snapshot], str | None]
    refresh_variables: tuple[str, ...]
    write_fn: Callable[[HeliosCoordinator, str], Awaitable[None]]
    exists_fn: Callable[[HeliosCoordinator], bool] = lambda _coordinator: True


def _operating_mode_state(snapshot: Snapshot) -> str | None:
    """Return the operating mode as its option string, or None."""
    mode = snapshot.operating_mode
    if mode is None:
        return None
    return mode.name.lower()


def _control_mode_state(variable: str) -> Callable[[Snapshot], str | None]:
    """Build the value_fn of a demand-control select.

    A raw value outside the enum (the fan could answer ``3``) makes the
    state unknown instead of raising: the entity must survive a value
    the controller should never send.
    """

    def value_fn(snapshot: Snapshot) -> str | None:
        """Return the control mode as its option string, or None."""
        value = raw_int(snapshot, variable)
        if value is None:
            return None
        try:
            return pyeasycontrols.ControlMode(value).name.lower()
        except ValueError:
            _LOGGER.warning("Variable %s has an unknown control mode: %r", variable, value)
            return None

    return value_fn


async def _write_operating_mode(coordinator: HeliosCoordinator, option: str) -> None:
    """Write the operating mode variable through the library."""
    await coordinator.client.set_operating_mode(_OPERATING_MODE_VALUES[option])


def _write_control_mode(variable: str) -> Callable[[HeliosCoordinator, str], Awaitable[None]]:
    """Build the write_fn of a demand-control select.

    The option goes out as the enum's integer (0/1/2), written directly
    with ``client.write`` and verified by reading the variable back.
    """

    async def write(coordinator: HeliosCoordinator, option: str) -> None:
        """Write the demand-control mode variable."""
        mode = pyeasycontrols.ControlMode[option.upper()]
        await coordinator.client.write(variable, int(mode))

    return write


def _control_mode_description(
    key: str, variable: str, slots: tuple[str, ...]
) -> HeliosSelectEntityDescription:
    """Build one demand-control select description."""
    return HeliosSelectEntityDescription(
        key=key,
        translation_key=key,
        entity_category=EntityCategory.CONFIG,
        options=list(_CONTROL_MODE_OPTIONS),
        value_fn=_control_mode_state(variable),
        refresh_variables=(variable,),
        write_fn=_write_control_mode(variable),
        exists_fn=sensor_kind_exists(slots),
    )


SELECT_DESCRIPTIONS: tuple[HeliosSelectEntityDescription, ...] = (
    HeliosSelectEntityDescription(
        key="operating_mode",
        translation_key="operating_mode",
        options=list(_OPERATING_MODE_VALUES),
        value_fn=_operating_mode_state,
        refresh_variables=OPERATING_MODE_VARIABLES,
        write_fn=_write_operating_mode,
    ),
    # The demand-control selects only matter while a sensor of their kind
    # is fitted; without one the controller ignores the value.
    _control_mode_description("humidity_control", "v00033", EXTERNAL_HUMIDITY_SENSORS),
    _control_mode_description("co2_control", "v00037", EXTERNAL_CO2_SENSORS),
    _control_mode_description("voc_control", "v00040", EXTERNAL_VOC_SENSORS),
)


class HeliosSelect(HeliosEntity, SelectEntity):
    """A single select of the Helios fan; writes through the client."""

    entity_description: HeliosSelectEntityDescription

    def __init__(
        self, coordinator: HeliosCoordinator, description: HeliosSelectEntityDescription
    ) -> None:
        """Initialise the select from its description and the coordinator."""
        super().__init__(coordinator, description.key)
        self.entity_description = description
        # The base dataclass types options as optional; the Helios
        # descriptions always set it.
        self._attr_options = description.options or []

    @property
    def current_option(self) -> str | None:
        """Return the selected option from the latest snapshot."""
        snapshot: Snapshot | None = self.coordinator.data
        if snapshot is None:
            return None
        return self.entity_description.value_fn(snapshot)

    async def async_select_option(self, option: str) -> None:
        """Write the option to the fan and re-read its variables."""
        write_fn = self.entity_description.write_fn
        await self._async_execute(
            lambda: write_fn(self.coordinator, option), self.entity_description.refresh_variables
        )


async def async_setup_entry(
    _hass: HomeAssistant,
    entry: HeliosConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the selects of one Helios fan."""
    coordinator = entry.runtime_data
    async_add_entities(
        HeliosSelect(coordinator, description)
        for description in SELECT_DESCRIPTIONS
        if description.exists_fn(coordinator)
    )
