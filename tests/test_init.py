"""Tests for the entry setup and teardown, against the simulated fan."""

from __future__ import annotations

from datetime import timedelta

import pytest
from custom_components.helios_easycontrols.const import (
    CONF_HOST,
    CONF_PORT,
    CONF_SCAN_INTERVAL,
    CONF_SLOW_REFRESH_EVERY,
)
from custom_components.helios_easycontrols.coordinator import HeliosCoordinator
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry

from pyeasycontrols import EasyControlsClient, Snapshot
from pyeasycontrols.exceptions import EasyControlsError
from pyeasycontrols.testing import FakeEasyControls


def _entry(hass: HomeAssistant, fan: FakeEasyControls, **options: object) -> MockConfigEntry:
    """Build a config entry pointing at the simulated fan."""
    entry = MockConfigEntry(
        domain="helios_easycontrols",
        data={CONF_HOST: fan.host, CONF_PORT: fan.port},
        options=options,
    )
    entry.add_to_hass(hass)
    return entry


async def test_setup_and_unload(hass: HomeAssistant, fake_fan: FakeEasyControls) -> None:
    """The entry loads the coordinator and closes the client on unload."""
    entry = _entry(hass, fake_fan)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED

    coordinator = entry.runtime_data
    assert isinstance(coordinator, HeliosCoordinator)
    assert coordinator.device_info.model == "KWL EC 300W R"
    assert coordinator.data is not None
    assert coordinator.data.raw.get("v00101") is not None

    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.NOT_LOADED
    # The Modbus connection is gone with the entry.
    assert coordinator.client._transport._writer is None


async def test_setup_not_ready_when_fan_unreachable(
    hass: HomeAssistant, fake_fan: FakeEasyControls
) -> None:
    """A stopped fan puts the entry into the retry state, not an error."""
    await fake_fan.stop()
    entry = _entry(hass, fake_fan)
    assert not await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.SETUP_RETRY


async def test_options_set_interval_and_slow_cadence(
    hass: HomeAssistant, fake_fan: FakeEasyControls
) -> None:
    """The scan interval and slow-cadence options reach the coordinator."""
    entry = _entry(hass, fake_fan, **{CONF_SCAN_INTERVAL: 15, CONF_SLOW_REFRESH_EVERY: 2})
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    coordinator = entry.runtime_data
    assert coordinator.update_interval == timedelta(seconds=15)
    assert coordinator._slow_every == 2


async def test_first_refresh_reads_fast_and_slow(
    hass: HomeAssistant, fake_fan: FakeEasyControls
) -> None:
    """The first cycle reads both variable groups (identity apart)."""
    entry = _entry(hass, fake_fan)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    commands = set(fake_fan.read_commands)
    assert "v00101" in commands  # fast
    assert "v00043" in commands  # slow
    assert "v00111" in commands  # external sensor probe


async def test_setup_not_ready_on_any_easycontrols_error(
    hass: HomeAssistant, fake_fan: FakeEasyControls
) -> None:
    """A protocol error during identity (shared-register race) retries too."""
    fake_fan.exception_code_once = 5
    entry = _entry(hass, fake_fan)
    assert not await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.SETUP_RETRY


async def test_setup_closes_client_when_first_refresh_fails(
    hass: HomeAssistant, fake_fan: FakeEasyControls, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A failing first refresh must not leak the open Modbus connection."""
    clients: list[EasyControlsClient] = []
    real_client = EasyControlsClient

    def factory(host: str, port: int) -> EasyControlsClient:
        client = real_client(host, port)
        clients.append(client)
        return client

    # The integration reaches the client through the library module
    # (``pyeasycontrols.EasyControlsClient``), so the patch goes there.
    monkeypatch.setattr("pyeasycontrols.EasyControlsClient", factory)

    async def fail(_self: HeliosCoordinator) -> Snapshot:
        message = "injected refresh failure"
        raise EasyControlsError(message)

    monkeypatch.setattr(HeliosCoordinator, "_async_update_data", fail)

    entry = _entry(hass, fake_fan)
    assert not await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.SETUP_RETRY
    assert len(clients) == 1
    # The connection is closed even though the entry never loaded.
    assert clients[0]._transport._writer is None
