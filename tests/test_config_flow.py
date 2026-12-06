"""Config flow tests: user, DHCP, reconfigure and options flows."""

from __future__ import annotations

from datetime import timedelta
from unittest.mock import patch

import pytest
from custom_components.helios_easycontrols import config_flow as cf
from custom_components.helios_easycontrols.config_flow import HeliosConfigFlow
from custom_components.helios_easycontrols.const import (
    CONF_HOST,
    CONF_PORT,
    CONF_SCAN_INTERVAL,
    CONF_SLOW_REFRESH_EVERY,
    DEFAULT_PORT,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    SLOW_REFRESH_CYCLES,
)
from homeassistant.config_entries import (
    SOURCE_DHCP,
    SOURCE_RECONFIGURE,
    SOURCE_USER,
    ConfigEntryState,
)
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers.service_info.dhcp import DhcpServiceInfo
from pytest_homeassistant_custom_component.common import MockConfigEntry

from pyeasycontrols import DeviceInfo, EasyControlsClient
from pyeasycontrols.exceptions import (
    EasyControlsConnectionError,
    EasyControlsError,
    EasyControlsProtocolError,
    EasyControlsTimeoutError,
)
from pyeasycontrols.testing import FakeEasyControls

from .test_init import _entry

FAN_MAC = "00:00:5E:00:53:01"
#: The DHCP service formats MACs as lowercase strings without colons.
FAN_MAC_DHCP = "00005e005301"
FAN_MODEL = "KWL EC 300W R"


def _user_data(fan: FakeEasyControls) -> dict[str, object]:
    """Address data pointing at the simulated fan."""
    return {CONF_HOST: fan.host, CONF_PORT: fan.port}


async def test_user_flow_shows_form(hass: HomeAssistant) -> None:
    """Opening the flow without data shows the address form."""
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"
    assert result["errors"] == {}


async def test_user_flow_creates_entry(hass: HomeAssistant, fake_fan: FakeEasyControls) -> None:
    """A reachable fan creates an entry titled with its model."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}, data=_user_data(fake_fan)
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == FAN_MODEL
    assert result["data"] == {CONF_HOST: fake_fan.host, CONF_PORT: fake_fan.port}
    [entry] = hass.config_entries.async_entries(DOMAIN)
    assert entry.unique_id == FAN_MAC


async def test_user_flow_already_configured(
    hass: HomeAssistant, fake_fan: FakeEasyControls
) -> None:
    """The same fan (by MAC) cannot be set up twice."""
    MockConfigEntry(
        domain=DOMAIN, unique_id=FAN_MAC, data={CONF_HOST: "192.0.2.99", CONF_PORT: DEFAULT_PORT}
    ).add_to_hass(hass)
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}, data=_user_data(fake_fan)
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


@pytest.mark.parametrize(
    ("error", "key"),
    [
        (EasyControlsConnectionError("192.0.2.10", 502), "cannot_connect"),
        (EasyControlsTimeoutError("192.0.2.10"), "timeout"),
        (EasyControlsProtocolError("not a controller"), "not_easycontrols"),
        (RuntimeError("boom"), "unknown"),
    ],
)
async def test_user_flow_errors_and_recovery(
    hass: HomeAssistant, fake_fan: FakeEasyControls, error: Exception, key: str
) -> None:
    """Each connection failure shows its error, and the next attempt works."""
    with patch.object(EasyControlsClient, "get_device_info", side_effect=error):
        result = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": SOURCE_USER}, data=_user_data(fake_fan)
        )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"
    assert result["errors"] == {"base": key}

    # The flow survives the error: submitting the same data again succeeds.
    result2 = await hass.config_entries.flow.async_configure(
        result["flow_id"], user_input=_user_data(fake_fan)
    )
    assert result2["type"] is FlowResultType.CREATE_ENTRY
    [entry] = hass.config_entries.async_entries(DOMAIN)
    assert entry.unique_id == FAN_MAC


async def test_user_flow_without_mac_is_not_easycontrols(
    hass: HomeAssistant, fake_fan: FakeEasyControls
) -> None:
    """A device that answers without a MAC cannot be identified."""
    info = DeviceInfo(model=FAN_MODEL, mac_address=None)
    with patch.object(EasyControlsClient, "get_device_info", return_value=info):
        result = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": SOURCE_USER}, data=_user_data(fake_fan)
        )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "not_easycontrols"}


async def test_dhcp_flow_new_device(hass: HomeAssistant, fake_fan: FakeEasyControls) -> None:
    """Discovery shows a confirmation card with the model and the IP."""
    # The simulator cannot bind the standard port, so the flow's discovery
    # port points at the simulator for the duration of the test.
    with patch.object(cf, "DEFAULT_PORT", fake_fan.port):
        result = await hass.config_entries.flow.async_init(
            DOMAIN,
            context={"source": SOURCE_DHCP},
            data=DhcpServiceInfo(ip=fake_fan.host, hostname="", macaddress=FAN_MAC_DHCP),
        )
        assert result["type"] is FlowResultType.FORM
        assert result["step_id"] == "discovery_confirm"
        assert result["description_placeholders"] == {"model": FAN_MODEL, "ip": fake_fan.host}

        confirmed = await hass.config_entries.flow.async_configure(result["flow_id"], user_input={})
        assert confirmed["type"] is FlowResultType.CREATE_ENTRY
        assert confirmed["title"] == FAN_MODEL
        assert confirmed["data"] == {CONF_HOST: fake_fan.host, CONF_PORT: fake_fan.port}
        [entry] = hass.config_entries.async_entries(DOMAIN)
        assert entry.unique_id == FAN_MAC


async def test_dhcp_flow_known_device_updates_host(
    hass: HomeAssistant, fake_fan: FakeEasyControls
) -> None:
    """A renewed DHCP lease updates the existing entry's host instead."""
    entry = MockConfigEntry(
        domain=DOMAIN, unique_id=FAN_MAC, data={CONF_HOST: "192.0.2.99", CONF_PORT: DEFAULT_PORT}
    )
    entry.add_to_hass(hass)
    with patch.object(cf, "DEFAULT_PORT", fake_fan.port):
        result = await hass.config_entries.flow.async_init(
            DOMAIN,
            context={"source": SOURCE_DHCP},
            data=DhcpServiceInfo(ip=fake_fan.host, hostname="", macaddress=FAN_MAC_DHCP),
        )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"
    assert entry.data[CONF_HOST] == fake_fan.host


async def test_dhcp_flow_mac_mismatch(hass: HomeAssistant, fake_fan: FakeEasyControls) -> None:
    """A device whose MAC differs from the discovered one is refused."""
    with patch.object(cf, "DEFAULT_PORT", fake_fan.port):
        result = await hass.config_entries.flow.async_init(
            DOMAIN,
            context={"source": SOURCE_DHCP},
            data=DhcpServiceInfo(ip=fake_fan.host, hostname="", macaddress="00005e005302"),
        )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "not_easycontrols"


async def test_dhcp_flow_invalid_mac(hass: HomeAssistant) -> None:
    """A malformed DHCP MAC aborts without connecting."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": SOURCE_DHCP},
        data=DhcpServiceInfo(ip="192.0.2.10", hostname="", macaddress="not-a-mac"),
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "not_easycontrols"


@pytest.mark.parametrize(
    ("error", "reason"),
    [
        (EasyControlsConnectionError("192.0.2.10", 502), "cannot_connect"),
        (EasyControlsTimeoutError("192.0.2.10"), "timeout"),
    ],
)
async def test_dhcp_flow_connection_failure(
    hass: HomeAssistant, fake_fan: FakeEasyControls, error: Exception, reason: str
) -> None:
    """Discovery aborts when the discovered address cannot be reached."""
    with patch.object(EasyControlsClient, "get_device_info", side_effect=error):
        result = await hass.config_entries.flow.async_init(
            DOMAIN,
            context={"source": SOURCE_DHCP},
            data=DhcpServiceInfo(ip=fake_fan.host, hostname="", macaddress=FAN_MAC_DHCP),
        )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == reason


async def test_dhcp_confirm_guard() -> None:
    """The confirmation step refuses to run without a pending discovery."""
    flow = HeliosConfigFlow()
    result = await flow.async_step_discovery_confirm()
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "unknown"


async def test_reconfigure_flow_updates_address(
    hass: HomeAssistant, fake_fan: FakeEasyControls
) -> None:
    """Reconfiguring the same fan rewrites the entry's host and port."""
    entry = MockConfigEntry(
        domain=DOMAIN, unique_id=FAN_MAC, data={CONF_HOST: "192.0.2.99", CONF_PORT: 502}
    )
    entry.add_to_hass(hass)
    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": SOURCE_RECONFIGURE, "entry_id": entry.entry_id},
        data=_user_data(fake_fan),
    )
    # The flow aborts with the built-in reconfigure reason and the entry
    # reloads with the new address.
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    assert entry.data[CONF_HOST] == fake_fan.host
    assert entry.data[CONF_PORT] == fake_fan.port
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED


async def test_reconfigure_flow_form_prefilled(hass: HomeAssistant) -> None:
    """The reconfigure form opens with the entry's current address."""
    entry = MockConfigEntry(
        domain=DOMAIN, unique_id=FAN_MAC, data={CONF_HOST: "192.0.2.99", CONF_PORT: 1502}
    )
    entry.add_to_hass(hass)
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_RECONFIGURE, "entry_id": entry.entry_id}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "reconfigure"
    values = result["data_schema"]({})
    assert values[CONF_HOST] == "192.0.2.99"
    assert values[CONF_PORT] == 1502


async def test_reconfigure_flow_wrong_device(
    hass: HomeAssistant, fake_fan: FakeEasyControls
) -> None:
    """A different fan at the new address is refused."""
    entry = MockConfigEntry(
        domain=DOMAIN, unique_id=FAN_MAC, data={CONF_HOST: "192.0.2.99", CONF_PORT: DEFAULT_PORT}
    )
    entry.add_to_hass(hass)
    other = DeviceInfo(model=FAN_MODEL, mac_address="00:00:5E:00:53:02")
    with patch.object(EasyControlsClient, "get_device_info", return_value=other):
        result = await hass.config_entries.flow.async_init(
            DOMAIN,
            context={"source": SOURCE_RECONFIGURE, "entry_id": entry.entry_id},
            data=_user_data(fake_fan),
        )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "wrong_device"


@pytest.mark.parametrize(
    ("error", "key"),
    [
        (EasyControlsConnectionError("192.0.2.10", 502), "cannot_connect"),
        (EasyControlsProtocolError("not a controller"), "not_easycontrols"),
        (RuntimeError("boom"), "unknown"),
    ],
)
async def test_reconfigure_flow_errors(
    hass: HomeAssistant, fake_fan: FakeEasyControls, error: Exception, key: str
) -> None:
    """Reconfiguration keeps the form open and shows the failure."""
    entry = MockConfigEntry(
        domain=DOMAIN, unique_id=FAN_MAC, data={CONF_HOST: "192.0.2.99", CONF_PORT: DEFAULT_PORT}
    )
    entry.add_to_hass(hass)
    with patch.object(EasyControlsClient, "get_device_info", side_effect=error):
        result = await hass.config_entries.flow.async_init(
            DOMAIN,
            context={"source": SOURCE_RECONFIGURE, "entry_id": entry.entry_id},
            data=_user_data(fake_fan),
        )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "reconfigure"
    assert result["errors"] == {"base": key}


async def test_reconfigure_flow_without_mac_is_not_easycontrols(
    hass: HomeAssistant, fake_fan: FakeEasyControls
) -> None:
    """A device that answers without a MAC cannot replace the entry's fan."""
    entry = MockConfigEntry(
        domain=DOMAIN, unique_id=FAN_MAC, data={CONF_HOST: "192.0.2.99", CONF_PORT: DEFAULT_PORT}
    )
    entry.add_to_hass(hass)
    info = DeviceInfo(model=FAN_MODEL, mac_address=None)
    with patch.object(EasyControlsClient, "get_device_info", return_value=info):
        result = await hass.config_entries.flow.async_init(
            DOMAIN,
            context={"source": SOURCE_RECONFIGURE, "entry_id": entry.entry_id},
            data=_user_data(fake_fan),
        )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "not_easycontrols"}


async def test_options_flow_saves_and_reloads(
    hass: HomeAssistant, fake_fan: FakeEasyControls
) -> None:
    """The options flow stores the cadence and the coordinator follows it."""
    entry = _entry(hass, fake_fan)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] is FlowResultType.FORM
    defaults = result["data_schema"]({})
    assert defaults[CONF_SCAN_INTERVAL] == DEFAULT_SCAN_INTERVAL
    assert defaults[CONF_SLOW_REFRESH_EVERY] == SLOW_REFRESH_CYCLES

    result = await hass.config_entries.options.async_configure(
        result["flow_id"], user_input={CONF_SCAN_INTERVAL: 45, CONF_SLOW_REFRESH_EVERY: 5}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"] == {CONF_SCAN_INTERVAL: 45, CONF_SLOW_REFRESH_EVERY: 5}
    await hass.async_block_till_done()

    assert entry.state is ConfigEntryState.LOADED
    coordinator = entry.runtime_data
    assert coordinator.update_interval == timedelta(seconds=45)
    assert coordinator._slow_every == 5


def test_flow_error_mapping() -> None:
    """The library exceptions map onto the flow's error keys."""
    assert cf._flow_error(EasyControlsTimeoutError("h")) == "timeout"
    assert cf._flow_error(EasyControlsConnectionError("h", 1)) == "cannot_connect"
    assert cf._flow_error(EasyControlsProtocolError("m")) == "not_easycontrols"
    assert cf._flow_error(EasyControlsError("x")) == "unknown"
