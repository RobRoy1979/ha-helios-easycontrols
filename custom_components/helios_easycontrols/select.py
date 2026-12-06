"""Select platform for the Helios easyControls integration.

Step 3a ships the operating mode select (``v00101``: automatic or
manual); the description dataclass (``value_fn`` plus a write function)
is built so the demand-control selects of step 3c join the same tuple.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from homeassistant.components.select import SelectEntity, SelectEntityDescription

from pyeasycontrols import OperatingMode

from .const import OPERATING_MODE_VARIABLES
from .entity import HeliosEntity

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

    from homeassistant.core import HomeAssistant
    from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

    from pyeasycontrols import Snapshot

    from . import HeliosConfigEntry
    from .coordinator import HeliosCoordinator

#: Every select write serialises on the fan's shared Modbus request register.
PARALLEL_UPDATES = 1

#: Option -> operating mode value written to ``v00101``.
_OPERATING_MODE_VALUES: dict[str, OperatingMode] = {
    "auto": OperatingMode.AUTO,
    "manual": OperatingMode.MANUAL,
}


@dataclass(kw_only=True, frozen=True)
class HeliosSelectEntityDescription(SelectEntityDescription):
    """Description of a Helios select.

    Beyond the state reader it carries which variables a write refreshes
    and how an option is written to the fan; step 3c adds the
    demand-control selects (humidity/CO2/VOC control) the same way.
    """

    value_fn: Callable[[Snapshot], str | None]
    refresh_variables: tuple[str, ...]
    write_fn: Callable[[HeliosCoordinator, str], Awaitable[None]]


def _operating_mode_state(snapshot: Snapshot) -> str | None:
    """Return the operating mode as its option string, or None."""
    mode = snapshot.operating_mode
    if mode is None:
        return None
    return mode.name.lower()


async def _write_operating_mode(coordinator: HeliosCoordinator, option: str) -> None:
    """Write the operating mode variable through the library."""
    await coordinator.client.set_operating_mode(_OPERATING_MODE_VALUES[option])


SELECT_DESCRIPTIONS: tuple[HeliosSelectEntityDescription, ...] = (
    HeliosSelectEntityDescription(
        key="operating_mode",
        translation_key="operating_mode",
        options=list(_OPERATING_MODE_VALUES),
        value_fn=_operating_mode_state,
        refresh_variables=OPERATING_MODE_VARIABLES,
        write_fn=_write_operating_mode,
    ),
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
        HeliosSelect(coordinator, description) for description in SELECT_DESCRIPTIONS
    )
