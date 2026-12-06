"""Switch platform for the Helios easyControls integration.

Step 3b ships the party mode, the quiet mode and the pre-heater switch.
The description dataclass follows the select platform of step 3a: a state
reader (``value_fn``), the variables a write refreshes and the write
function; every write goes through ``HeliosEntity._async_execute``. The
remaining-time sensors of party and quiet are not duplicated here.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from homeassistant.components.switch import SwitchEntity, SwitchEntityDescription
from homeassistant.const import EntityCategory

from .const import FAN_VARIABLES
from .entity import HeliosEntity, raw_int

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

    from homeassistant.core import HomeAssistant
    from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

    from ._lib import pyeasycontrols

    Snapshot = pyeasycontrols.Snapshot

    from . import HeliosConfigEntry
    from .coordinator import HeliosCoordinator

#: Every switch write serialises on the fan's shared Modbus request register.
PARALLEL_UPDATES = 1


@dataclass(kw_only=True, frozen=True)
class HeliosSwitchEntityDescription(SwitchEntityDescription):
    """Description of a Helios switch.

    Beyond the state reader it carries which variables a write refreshes
    and how the on/off state is written to the fan.
    """

    value_fn: Callable[[Snapshot], bool | None]
    refresh_variables: tuple[str, ...]
    write_fn: Callable[[HeliosCoordinator, bool], Awaitable[None]]


def _preheater_state(snapshot: Snapshot) -> bool | None:
    """Return the pre-heater on/off state, or None when unread."""
    value = raw_int(snapshot, "v00024")
    return None if value is None else value != 0


async def _write_party(coordinator: HeliosCoordinator, on: bool) -> None:
    """Start or stop the party program through the library."""
    if on:
        await coordinator.client.start_party()
    else:
        await coordinator.client.stop_party()


async def _write_quiet(coordinator: HeliosCoordinator, on: bool) -> None:
    """Start or stop the quiet program through the library."""
    if on:
        await coordinator.client.start_quiet()
    else:
        await coordinator.client.stop_quiet()


async def _write_preheater(coordinator: HeliosCoordinator, on: bool) -> None:
    """Write the pre-heater on/off flag (``v00024``)."""
    await coordinator.client.write("v00024", 1 if on else 0)


SWITCH_DESCRIPTIONS: tuple[HeliosSwitchEntityDescription, ...] = (
    HeliosSwitchEntityDescription(
        key="party_mode",
        translation_key="party_mode",
        # The fan entity shows the party preset too, so a party write
        # refreshes the whole fan variable group.
        value_fn=lambda snapshot: snapshot.party_mode_active,
        refresh_variables=FAN_VARIABLES,
        write_fn=_write_party,
    ),
    HeliosSwitchEntityDescription(
        key="quiet_mode",
        translation_key="quiet_mode",
        value_fn=lambda snapshot: snapshot.quiet_mode_active,
        refresh_variables=FAN_VARIABLES,
        write_fn=_write_quiet,
    ),
    HeliosSwitchEntityDescription(
        key="pre_heater",
        translation_key="pre_heater",
        entity_category=EntityCategory.CONFIG,
        value_fn=_preheater_state,
        refresh_variables=("v00024",),
        write_fn=_write_preheater,
    ),
)


class HeliosSwitch(HeliosEntity, SwitchEntity):
    """A single switch of the Helios fan; writes through the client."""

    entity_description: HeliosSwitchEntityDescription

    def __init__(
        self, coordinator: HeliosCoordinator, description: HeliosSwitchEntityDescription
    ) -> None:
        """Initialise the switch from its description and the coordinator."""
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @property
    def is_on(self) -> bool | None:
        """Return the switch state from the latest snapshot."""
        snapshot: Snapshot | None = self.coordinator.data
        if snapshot is None:
            return None
        return self.entity_description.value_fn(snapshot)

    async def _async_set_state(self, on: bool) -> None:
        """Write the on/off state to the fan and re-read its variables."""
        write_fn = self.entity_description.write_fn
        await self._async_execute(
            lambda: write_fn(self.coordinator, on), self.entity_description.refresh_variables
        )

    async def async_turn_on(self, **kwargs: Any) -> None:  # noqa: ARG002 - switch service API
        """Switch the fan feature on."""
        await self._async_set_state(True)

    async def async_turn_off(self, **kwargs: Any) -> None:  # noqa: ARG002 - switch service API
        """Switch the fan feature off."""
        await self._async_set_state(False)


async def async_setup_entry(
    _hass: HomeAssistant,
    entry: HeliosConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the switches of one Helios fan."""
    coordinator = entry.runtime_data
    async_add_entities(
        HeliosSwitch(coordinator, description) for description in SWITCH_DESCRIPTIONS
    )
