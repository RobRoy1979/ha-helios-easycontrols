"""Button platform for the Helios easyControls integration.

Step 3c ships the two buttons: clear the fan's last error (``v02015``)
and set the controller's clock to the Home Assistant time. Both are
configuration entities and run through ``HeliosEntity._async_execute``;
the clear-error button re-reads the fault counts and bit strings so the
error/warning binary sensors and the count sensors update at once, the
clock sync refreshes nothing (the controller's clock keeps ticking on
its own and HA reads it again on the next slow cycle).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from homeassistant.components.button import ButtonEntity, ButtonEntityDescription
from homeassistant.const import EntityCategory
from homeassistant.util import dt as dt_util

from .const import ERROR_CLEAR_VARIABLES
from .entity import HeliosEntity

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

    from homeassistant.core import HomeAssistant
    from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

    from . import HeliosConfigEntry
    from .coordinator import HeliosCoordinator

#: Every button write serialises on the fan's shared Modbus request register.
PARALLEL_UPDATES = 1


@dataclass(kw_only=True, frozen=True)
class HeliosButtonEntityDescription(ButtonEntityDescription):
    """Description of a Helios button.

    Beyond nothing (a button has no state) it carries what the press
    does through the client and which variables the press re-reads.
    """

    press_fn: Callable[[HeliosCoordinator], Awaitable[None]]
    refresh_variables: tuple[str, ...]


async def _clear_error(coordinator: HeliosCoordinator) -> None:
    """Clear the fan's last error through the library."""
    await coordinator.client.clear_error()


async def _sync_clock(coordinator: HeliosCoordinator) -> None:
    """Set the controller's clock to the Home Assistant time.

    Only the date and time are written; the controller's automatic
    summer/winter time changeover switch (``v00006``) is left as the
    user set it.
    """
    await coordinator.client.sync_clock(dt_util.now())


BUTTON_DESCRIPTIONS: tuple[HeliosButtonEntityDescription, ...] = (
    HeliosButtonEntityDescription(
        key="clear_error",
        translation_key="clear_error",
        entity_category=EntityCategory.CONFIG,
        press_fn=_clear_error,
        # Re-read the three fault counts and their three bit strings so
        # the error/warning binary sensors and the count sensors update
        # right after the press.
        refresh_variables=ERROR_CLEAR_VARIABLES,
    ),
    HeliosButtonEntityDescription(
        key="sync_clock",
        translation_key="sync_clock",
        entity_category=EntityCategory.CONFIG,
        press_fn=_sync_clock,
        refresh_variables=(),
    ),
)


class HeliosButton(HeliosEntity, ButtonEntity):
    """A single button of the Helios fan; the press writes through the client."""

    entity_description: HeliosButtonEntityDescription

    def __init__(
        self, coordinator: HeliosCoordinator, description: HeliosButtonEntityDescription
    ) -> None:
        """Initialise the button from its description and the coordinator."""
        super().__init__(coordinator, description.key)
        self.entity_description = description

    async def async_press(self) -> None:
        """Run the button's action and re-read its variables."""
        press_fn = self.entity_description.press_fn
        await self._async_execute(
            lambda: press_fn(self.coordinator), self.entity_description.refresh_variables
        )


async def async_setup_entry(
    _hass: HomeAssistant,
    entry: HeliosConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the buttons of one Helios fan."""
    coordinator = entry.runtime_data
    async_add_entities(
        HeliosButton(coordinator, description) for description in BUTTON_DESCRIPTIONS
    )
