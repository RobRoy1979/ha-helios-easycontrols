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

from pyeasycontrols import EasyControlsClient
from pyeasycontrols.exceptions import EasyControlsError

from .const import CONF_HOST, CONF_PORT, DEFAULT_PORT
from .coordinator import HeliosCoordinator

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

_LOGGER = logging.getLogger(__name__)

type HeliosConfigEntry = ConfigEntry[HeliosCoordinator]

# The button platform is added in the last step of phase 3.
PLATFORMS: list[Platform] = [
    Platform.BINARY_SENSOR,
    Platform.FAN,
    Platform.NUMBER,
    Platform.SELECT,
    Platform.SENSOR,
    Platform.SWITCH,
]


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
