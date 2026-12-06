"""The Helios easyControls integration for Home Assistant.

Talks to the easyControls 2.x controller of Helios KWL EC fans over
Modbus-TCP via the :mod:`pyeasycontrols` library.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.exceptions import ConfigEntryNotReady
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import issue_registry as ir

from pyeasycontrols import EasyControlsClient
from pyeasycontrols.exceptions import EasyControlsError

from .const import (
    CONF_HOST,
    CONF_PORT,
    DEFAULT_PORT,
    DOMAIN,
    clock_drift_issue_id,
    unreachable_issue_id,
)
from .coordinator import HeliosCoordinator
from .services import async_setup_services

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant
    from homeassistant.helpers.typing import ConfigType

_LOGGER = logging.getLogger(__name__)

type HeliosConfigEntry = ConfigEntry[HeliosCoordinator]

#: The integration is configured only through config entries; the top-level
#: setup exists solely to register the integration's services once.
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

PLATFORMS: list[Platform] = [
    Platform.BINARY_SENSOR,
    Platform.BUTTON,
    Platform.FAN,
    Platform.NUMBER,
    Platform.SELECT,
    Platform.SENSOR,
    Platform.SWITCH,
]


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:  # noqa: ARG001 - HA setup API
    """Set up the integration: register its services once for all entries."""
    await async_setup_services(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: HeliosConfigEntry) -> bool:
    """Set up Helios easyControls from a config entry."""
    host = entry.data[CONF_HOST]
    port = entry.data.get(CONF_PORT, DEFAULT_PORT)
    client = EasyControlsClient(host, port)
    try:
        device_info = await client.get_device_info()
    except EasyControlsError as err:
        await client.aclose()
        message = (
            f"The fan at {host}:{port} did not answer or did not answer "
            "correctly; check that the fan is running and that Modbus-TCP "
            "is enabled in the easyControls web interface"
        )
        raise ConfigEntryNotReady(message) from err
    coordinator = HeliosCoordinator(hass, entry, client, device_info)
    try:
        await coordinator.async_config_entry_first_refresh()
    except Exception:
        # Never leave the Modbus connection open when the entry fails to
        # load; HA may retry the setup and would otherwise pile up sockets.
        await client.aclose()
        raise
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: HeliosConfigEntry) -> bool:
    """Unload a config entry and close the fan connection."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok and entry.runtime_data is not None:
        await entry.runtime_data.client.aclose()
    return unload_ok


async def async_remove_entry(hass: HomeAssistant, entry: HeliosConfigEntry) -> None:
    """Delete the integration's repair issues when the entry is removed.

    Both issues describe one fan; without the entry they are stale and
    could never be fixed or resolved through the UI.
    """
    ir.async_delete_issue(hass, DOMAIN, clock_drift_issue_id(entry.entry_id))
    ir.async_delete_issue(hass, DOMAIN, unreachable_issue_id(entry.entry_id))
