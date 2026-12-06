"""Config entry diagnostics for the Helios easyControls integration.

The diagnostics file is what a user attaches to a bug report, so it carries
everything that is useful for support (entry data and options, the fan
identity, the sensors the first refresh found, the coordinator state and the
raw variable values of the last snapshot) and nothing that identifies the
fan or its network. The redaction covers the host and port of the entry, the
unique id (the MAC address), the MAC and serial number of the device info
and the raw variables that carry them.

The reference description (``docs/reference/easycontrols-variables.md``)
documents no IP address, gateway, netmask or host-name variable, so the
identity variables above are the complete set; if a future firmware exposes
one, it belongs in :data:`REDACT_KEYS`.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from homeassistant.helpers.redact import async_redact_data

from .const import CONF_HOST

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

    from . import HeliosConfigEntry

#: Keys whose values identify the fan or its network. :func:`async_redact_data`
#: matches key names at any depth, so every identifier is nested under one of
#: these keys and the raw variables are keyed by their variable name.
REDACT_KEYS: frozenset[str] = frozenset(
    {
        CONF_HOST,  # the address of the fan
        "mac_address",  # v00002 and the config entry's unique id
        "serial_number",  # v00303
        "unique_id",  # the normalised MAC address
        "v00002",  # MAC address of the web server
        "v00303",  # serial number
    }
)


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant,  # noqa: ARG001 - HA calls this with (hass, entry)
    entry: HeliosConfigEntry,
) -> dict[str, Any]:
    """Return the redacted diagnostics of one loaded config entry.

    Home Assistant only offers the diagnostics of a loaded entry, so the
    runtime data (and with it the coordinator and its snapshot) always
    exists here.
    """
    coordinator = entry.runtime_data
    device = coordinator.device_info
    return async_redact_data(
        {
            "entry": {
                "data": dict(entry.data),
                "options": dict(entry.options),
                "unique_id": entry.unique_id,
            },
            "device": {
                "model": device.model,
                "order_number": device.order_number,
                "software_version": device.software_version,
                "mac_address": device.mac_address,
                "serial_number": device.serial_number,
            },
            "detected_optional_variables": sorted(coordinator.optional_variables),
            "coordinator": {
                "last_update_success": coordinator.last_update_success,
                "cycles": coordinator.cycle_count,
                "slow_refresh_every": coordinator.slow_refresh_every,
            },
            "variables": dict(coordinator.data.raw),
        },
        REDACT_KEYS,
    )
