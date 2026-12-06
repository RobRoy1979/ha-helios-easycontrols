"""Tests for the button platform, against the simulated fan.

Step 3c ships the two buttons. The tests assert the writes the
simulator logged (``v02015 = 1`` for the clear-error press, the frozen
HA date and time for the clock sync), that the clear-error press
re-reads the fault variables and updates the error sensors right away,
that the clock sync refreshes nothing, and that a failed write becomes
a translated Home Assistant error.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime

import pytest
from custom_components.helios_easycontrols.const import ERROR_CLEAR_VARIABLES
from custom_components.helios_easycontrols.coordinator import HeliosCoordinator
from freezegun.api import FrozenDateTimeFactory
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import ATTR_ENTITY_ID
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry
from syrupy.assertion import SnapshotAssertion

from pyeasycontrols.exceptions import EasyControlsError
from pyeasycontrols.testing import FakeEasyControls

from .test_init import _entry
from .test_sensor import _find


async def _setup(
    hass: HomeAssistant, fan: FakeEasyControls, **options: object
) -> tuple[MockConfigEntry, HeliosCoordinator]:
    """Set up the entry and return it with the coordinator."""
    entry = _entry(hass, fan, **options)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    assert entry.runtime_data is not None
    return entry, entry.runtime_data


def _entity_id(hass: HomeAssistant, entry: MockConfigEntry, key: str) -> str:
    """Return the entity id of one button of the entry."""
    registry_entity = _find(hass, entry.entry_id, key)
    assert registry_entity is not None
    return registry_entity.entity_id


async def _press(hass: HomeAssistant, entity_id: str) -> None:
    """Call button.press on the entity, blocking."""
    await hass.services.async_call("button", "press", {ATTR_ENTITY_ID: entity_id}, blocking=True)


async def test_buttons_from_fixture(
    hass: HomeAssistant, fake_fan: FakeEasyControls, snapshot: SnapshotAssertion
) -> None:
    """Both buttons get entities with descriptions and states."""
    entry, _coordinator = await _setup(hass, fake_fan)

    for key in ("clear_error", "sync_clock"):
        entity_id = _entity_id(hass, entry, key)
        state = hass.states.get(entity_id)
        assert state is not None
        # A button has no state until it is pressed.
        assert state.state == "unknown"
        assert state == snapshot(name=f"{entity_id}-state")
        registry_entity = _find(hass, entry.entry_id, key)
        assert registry_entity is not None
        assert registry_entity == snapshot(name=f"{entity_id}-entry")


async def test_buttons_are_config_category(hass: HomeAssistant, fake_fan: FakeEasyControls) -> None:
    """Both buttons are configuration entities."""
    entry, _coordinator = await _setup(hass, fake_fan)

    for key in ("clear_error", "sync_clock"):
        registry_entity = _find(hass, entry.entry_id, key)
        assert registry_entity is not None
        assert registry_entity.entity_category == "config"


async def test_clear_error_writes_and_updates_sensors(
    hass: HomeAssistant, fake_fan: FakeEasyControls
) -> None:
    """The press writes v02015 = 1 and re-reads the fault variables.

    The simulator does not clear the faults itself (the real fan does),
    so the test emulates the device clearing them when the write lands.
    """
    fake_fan.values["v01300"] = "1"
    fake_fan.values["v01303"] = "00000000000000000000000000000001"
    entry, _coordinator = await _setup(hass, fake_fan)

    error = _find(hass, entry.entry_id, "error")
    assert error is not None
    error_state = hass.states.get(error.entity_id)
    assert error_state is not None
    assert error_state.state == "on"
    error_count = _find(hass, entry.entry_id, "error_count")
    assert error_count is not None
    error_count_state = hass.states.get(error_count.entity_id)
    assert error_count_state is not None
    assert error_count_state.state == "1"
    assert error_count_state.attributes["active_bits"] == [0]

    # The real fan clears the fault when v02015 is written; emulate it.
    fake_fan.values["v01300"] = "0"
    fake_fan.values["v01303"] = "0" * 32
    fake_fan.commands.clear()
    await _press(hass, _entity_id(hass, entry, "clear_error"))

    assert "v02015=1" in fake_fan.write_commands
    # The targeted refresh re-read the counts and the bit strings only.
    assert set(ERROR_CLEAR_VARIABLES) <= set(fake_fan.read_commands)
    error_state = hass.states.get(error.entity_id)
    assert error_state is not None
    assert error_state.state == "off"
    error_count_state = hass.states.get(error_count.entity_id)
    assert error_count_state is not None
    assert error_count_state.state == "0"
    assert error_count_state.attributes["active_bits"] == []


async def test_clear_error_bit_string_that_reads_back_missing(
    hass: HomeAssistant, fake_fan: FakeEasyControls
) -> None:
    """A bit string that answers ``-`` after the press becomes ``None``.

    The targeted refresh stores what the fan answers, so a fault bit
    string that has gone missing does not keep the bits of the fault the
    press just cleared (a full cycle would not keep them either).
    """
    fake_fan.values["v01300"] = "1"
    fake_fan.values["v01303"] = "00000000000000000000000000000001"
    entry, coordinator = await _setup(hass, fake_fan)
    assert coordinator.data.raw.get("v01303") is not None

    # The real fan stops answering the bit string once the fault is gone.
    fake_fan.values["v01300"] = "0"
    fake_fan.values["v01303"] = "-"
    await _press(hass, _entity_id(hass, entry, "clear_error"))

    assert coordinator.data.raw["v01303"] is None


async def test_sync_clock_writes_frozen_time(
    hass: HomeAssistant, fake_fan: FakeEasyControls, freezer: FrozenDateTimeFactory
) -> None:
    """The press writes the frozen HA date (dd.mm.yy) and time."""
    freezer.move_to("2026-03-01 12:34:56+01:00")
    entry, _coordinator = await _setup(hass, fake_fan)
    fake_fan.commands.clear()

    await _press(hass, _entity_id(hass, entry, "sync_clock"))

    now: datetime = dt_util.now()
    assert "v00004=" + now.strftime("%d.%m.%y") in fake_fan.write_commands
    assert "v00005=" + now.strftime("%H:%M:%S") in fake_fan.write_commands


async def test_refreshes_only_where_needed(
    hass: HomeAssistant, fake_fan: FakeEasyControls, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Clear error re-reads the fault variables; the clock sync refreshes nothing."""
    entry, coordinator = await _setup(hass, fake_fan)
    refreshed: list[list[str]] = []

    async def spy(names: Iterable[str]) -> None:
        """Record the variables a targeted refresh would read."""
        refreshed.append(list(names))

    monkeypatch.setattr(coordinator, "async_refresh_variables", spy)

    await _press(hass, _entity_id(hass, entry, "sync_clock"))
    assert refreshed == []

    await _press(hass, _entity_id(hass, entry, "clear_error"))
    assert refreshed == [list(ERROR_CLEAR_VARIABLES)]


async def test_press_failure_maps_to_translated_error(
    hass: HomeAssistant, fake_fan: FakeEasyControls, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A write failure the fan reports becomes a translated Home Assistant error."""
    entry, coordinator = await _setup(hass, fake_fan)

    async def refuse(_name: str, _value: object, *_args: object) -> None:
        """Pretend the fan refused the write."""
        msg = "injected failure"
        raise EasyControlsError(msg)

    monkeypatch.setattr(coordinator.client, "write", refuse)
    with pytest.raises(HomeAssistantError) as excinfo:
        await _press(hass, _entity_id(hass, entry, "clear_error"))
    assert excinfo.value.translation_key == "command_failed"
