"""Config flows for the Helios easyControls integration.

Manual setup (user step), DHCP discovery with a confirmation card,
reconfiguration and the options flow (scan interval, slow-refresh cadence).
Every step validates the address by connecting to the fan and reading its
identity variables, so a flow never saves an address that cannot talk to an
easyControls controller.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

import probatio
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
    OptionsFlowWithReload,
)
from homeassistant.core import callback
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.selector import NumberSelector, NumberSelectorConfig, NumberSelectorMode

from pyeasycontrols import DeviceInfo, EasyControlsClient
from pyeasycontrols.exceptions import (
    EasyControlsConnectionError,
    EasyControlsError,
    EasyControlsProtocolError,
    EasyControlsTimeoutError,
)
from pyeasycontrols.protocol import normalize_mac_address

from .const import (
    CONF_HOST,
    CONF_PORT,
    CONF_SCAN_INTERVAL,
    CONF_SLOW_REFRESH_EVERY,
    DEFAULT_PORT,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    MAX_SCAN_INTERVAL,
    MIN_SCAN_INTERVAL,
    SLOW_REFRESH_CYCLES,
)

if TYPE_CHECKING:
    from collections.abc import Mapping

    from homeassistant.helpers.service_info.dhcp import DhcpServiceInfo

_LOGGER = logging.getLogger(__name__)

#: Shortest allowed slow-refresh cadence: the slow variables every cycle.
MIN_SLOW_REFRESH_EVERY = 1

#: Longest allowed slow-refresh cadence in coordinator cycles.
MAX_SLOW_REFRESH_EVERY = 60


def _flow_error(err: EasyControlsError) -> str:
    """Map a library error onto a config-flow error/abort key."""
    if isinstance(err, EasyControlsTimeoutError):
        return "timeout"
    if isinstance(err, EasyControlsConnectionError):
        return "cannot_connect"
    if isinstance(err, EasyControlsProtocolError):
        return "not_easycontrols"
    return "unknown"


def _address_schema(host: str = "", port: int = DEFAULT_PORT) -> probatio.Schema:
    """Build the host/port form schema, pre-filled with ``host`` and ``port``."""
    return probatio.Schema(
        {
            probatio.Required(CONF_HOST, default=host): cv.string,
            probatio.Required(CONF_PORT, default=port): probatio.All(
                NumberSelector(
                    NumberSelectorConfig(min=1, max=65535, step=1, mode=NumberSelectorMode.BOX)
                ),
                probatio.Coerce(int),
            ),
        }
    )


class HeliosConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle the manual, DHCP and reconfiguration flows."""

    VERSION = 1

    def __init__(self) -> None:
        """Start with no pending discovery."""
        self._discovery: tuple[DeviceInfo, str] | None = None

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Ask for the fan's address and validate it against the controller."""
        errors: dict[str, str] = {}
        if user_input is not None:
            host = str(user_input[CONF_HOST]).strip()
            port = int(user_input[CONF_PORT])
            try:
                async with EasyControlsClient(host, port) as client:
                    device_info = await client.get_device_info()
            except EasyControlsError as err:
                errors["base"] = _flow_error(err)
            except Exception:
                _LOGGER.exception("Unexpected error while connecting to %s:%s", host, port)
                errors["base"] = "unknown"
            else:
                # Outside the try block: an AbortFlow raised below must not
                # be swallowed by the error handling above.
                return await self._finish_address(host, port, device_info)

        return self.async_show_form(step_id="user", data_schema=_address_schema(), errors=errors)

    async def async_step_dhcp(self, discovery_info: DhcpServiceInfo) -> ConfigFlowResult:
        """Confirm a fan the DHCP integration discovered."""
        mac = normalize_mac_address(discovery_info.macaddress)
        if mac is None:
            return self.async_abort(reason="not_easycontrols")
        await self.async_set_unique_id(mac)
        # An entry with this MAC already exists: update its host to the new
        # DHCP address instead of starting a second setup.
        self._abort_if_unique_id_configured(updates={CONF_HOST: discovery_info.ip})

        try:
            async with EasyControlsClient(discovery_info.ip, DEFAULT_PORT) as client:
                device_info = await client.get_device_info()
        except EasyControlsError as err:
            return self.async_abort(reason=_flow_error(err))

        if device_info.mac_address is None or device_info.mac_address != mac:
            # The address answered, but not with the discovered fan.
            return self.async_abort(reason="not_easycontrols")

        self._discovery = (device_info, discovery_info.ip)
        self.context["title_placeholders"] = {"model": device_info.model}
        return await self.async_step_discovery_confirm()

    async def async_step_discovery_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Let the user confirm the discovered fan before saving it."""
        if self._discovery is None:
            # Only reachable if the flow was resumed without a discovery.
            return self.async_abort(reason="unknown")
        device_info, host = self._discovery
        if user_input is not None:
            return self.async_create_entry(
                title=device_info.model, data={CONF_HOST: host, CONF_PORT: DEFAULT_PORT}
            )
        self._set_confirm_only()
        return self.async_show_form(
            step_id="discovery_confirm",
            description_placeholders={"model": device_info.model, "ip": host},
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Point an existing entry at a new address; the fan must not change."""
        entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            host = str(user_input[CONF_HOST]).strip()
            port = int(user_input[CONF_PORT])
            try:
                async with EasyControlsClient(host, port) as client:
                    device_info = await client.get_device_info()
            except EasyControlsError as err:
                errors["base"] = _flow_error(err)
            except Exception:
                _LOGGER.exception("Unexpected error while connecting to %s:%s", host, port)
                errors["base"] = "unknown"
            else:
                if device_info.mac_address is None:
                    errors["base"] = "not_easycontrols"
                else:
                    await self.async_set_unique_id(device_info.mac_address)
                    self._abort_if_unique_id_mismatch(reason="wrong_device")
                    return self.async_update_reload_and_abort(
                        entry, data_updates={CONF_HOST: host, CONF_PORT: port}
                    )

        return self.async_show_form(
            step_id="reconfigure",
            data_schema=_address_schema(
                str(entry.data.get(CONF_HOST, "")), int(entry.data.get(CONF_PORT, DEFAULT_PORT))
            ),
            errors=errors,
        )

    async def _finish_address(
        self, host: str, port: int, device_info: DeviceInfo
    ) -> ConfigFlowResult:
        """Create the entry for a validated address, unless it is configured."""
        if device_info.mac_address is None:
            # A controller that does not report its MAC cannot be identified.
            return self.async_show_form(
                step_id="user",
                data_schema=_address_schema(host, port),
                errors={"base": "not_easycontrols"},
            )
        await self.async_set_unique_id(device_info.mac_address)
        self._abort_if_unique_id_configured()
        return self.async_create_entry(
            title=device_info.model, data={CONF_HOST: host, CONF_PORT: port}
        )

    @staticmethod
    @callback
    def async_get_options_flow(_config_entry: ConfigEntry) -> OptionsFlow:
        """Return the options flow for this handler."""
        return HeliosOptionsFlow()


class HeliosOptionsFlow(OptionsFlowWithReload):
    """Let the user tune the coordinator's polling cadence."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Show the interval options and save them on submit."""
        if user_input is not None:
            return self.async_create_entry(title="", data=user_input)

        entry_options: Mapping[str, Any] = self.config_entry.options
        return self.async_show_form(
            data_schema=probatio.Schema(
                {
                    probatio.Required(
                        CONF_SCAN_INTERVAL,
                        default=entry_options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL),
                    ): probatio.All(
                        NumberSelector(
                            NumberSelectorConfig(
                                min=MIN_SCAN_INTERVAL,
                                max=MAX_SCAN_INTERVAL,
                                step=1,
                                unit_of_measurement="seconds",
                                mode=NumberSelectorMode.SLIDER,
                            )
                        ),
                        probatio.Coerce(int),
                    ),
                    probatio.Required(
                        CONF_SLOW_REFRESH_EVERY,
                        default=entry_options.get(CONF_SLOW_REFRESH_EVERY, SLOW_REFRESH_CYCLES),
                    ): probatio.All(
                        NumberSelector(
                            NumberSelectorConfig(
                                min=MIN_SLOW_REFRESH_EVERY,
                                max=MAX_SLOW_REFRESH_EVERY,
                                step=1,
                                mode=NumberSelectorMode.BOX,
                            )
                        ),
                        probatio.Coerce(int),
                    ),
                }
            )
        )
