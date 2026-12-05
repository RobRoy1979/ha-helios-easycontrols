"""Configuration flow for the Helios easyControls integration.

Placeholder only: Home Assistant imports the ``config_flow`` platform and
requires a registered flow handler before any config entry can load, so the
handler stub must exist before the flows themselves land (next step of phase
2: user, DHCP, reconfigure and options flows).
"""

from __future__ import annotations

from homeassistant.config_entries import ConfigFlow

from .const import DOMAIN


class HeliosConfigFlow(ConfigFlow, domain=DOMAIN):
    """Minimal flow handler; replaced by the real flows in phase 2 step 2b."""

    VERSION = 1
