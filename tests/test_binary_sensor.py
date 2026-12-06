"""Tests for the binary sensor platform, against the simulated fan.

The fixture fan has no faults (v01300 = v01301 = 0) and a spent filter
(v01033 = 0), which the filter sensor reports as on.
"""

from __future__ import annotations

from custom_components.helios_easycontrols.const import CONF_SLOW_REFRESH_EVERY
from custom_components.helios_easycontrols.coordinator import HeliosCoordinator
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from syrupy.assertion import SnapshotAssertion

from pyeasycontrols.testing import FakeEasyControls

from .test_init import _entry
from .test_sensor import MAC, _find

#: The binary sensor translation keys every fan gets entities for.
EXPECTED_KEYS = frozenset({"error", "warning", "filter_change_due"})


def _bool_state(hass: HomeAssistant, entry_id: str, key: str) -> bool | None:
    """Return the binary sensor state as on/off, or None when unknown."""
    entity = _find(hass, entry_id, key)
    assert entity is not None
    state = hass.states.get(entity.entity_id)
    assert state is not None
    if state.state == "on":
        return True
    if state.state == "off":
        return False
    return None


async def test_all_binary_sensors_from_fixture(
    hass: HomeAssistant,
    fake_fan: FakeEasyControls,
    entity_registry: er.EntityRegistry,
    snapshot: SnapshotAssertion,
) -> None:
    """Every binary sensor gets an entity with the fixture's state."""
    entry = _entry(hass, fake_fan)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED

    entities = [
        entity
        for entity in er.async_entries_for_config_entry(entity_registry, entry.entry_id)
        if entity.domain == "binary_sensor"
    ]
    assert {entity.unique_id for entity in entities} == {f"{MAC}_{key}" for key in EXPECTED_KEYS}
    for entity in entities:
        assert entity.disabled_by is None
        state = hass.states.get(entity.entity_id)
        assert state is not None
        assert state == snapshot(name=f"{entity.entity_id}-state")
        assert entity == snapshot(name=f"{entity.entity_id}-entry")

    # The fixture has no faults and a spent filter (v01033 = 0).
    assert _bool_state(hass, entry.entry_id, "error") is False
    assert _bool_state(hass, entry.entry_id, "warning") is False
    assert _bool_state(hass, entry.entry_id, "filter_change_due") is True


async def test_error_and_warning_sensors_follow_the_counts(
    hass: HomeAssistant, fake_fan: FakeEasyControls
) -> None:
    """The error and warning sensors are on while their count is positive."""
    entry = _entry(hass, fake_fan)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    coordinator: HeliosCoordinator = entry.runtime_data
    assert _bool_state(hass, entry.entry_id, "error") is False
    assert _bool_state(hass, entry.entry_id, "warning") is False

    fake_fan.values["v01300"] = "1"
    fake_fan.values["v01303"] = "00000000000000000000000000000100"
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    assert _bool_state(hass, entry.entry_id, "error") is True
    assert _bool_state(hass, entry.entry_id, "warning") is False

    fake_fan.values["v01301"] = "2"
    fake_fan.values["v01304"] = "00000011"
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    assert _bool_state(hass, entry.entry_id, "warning") is True
    assert _bool_state(hass, entry.entry_id, "error") is True

    # A missing count makes the sensor unknown, not off.
    fake_fan.values["v01300"] = "-"
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    assert _bool_state(hass, entry.entry_id, "error") is None


async def test_filter_change_due_follows_the_remaining_time(
    hass: HomeAssistant, fake_fan: FakeEasyControls
) -> None:
    """The filter sensor is on only while the v01033 remaining time is zero.

    The controller's web interface shows its filter change notice from
    the remaining time as well, so the sensor follows it alone.
    The slow variables are refreshed on every cycle for this test.
    """
    entry = _entry(hass, fake_fan, **{CONF_SLOW_REFRESH_EVERY: 1})
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    coordinator: HeliosCoordinator = entry.runtime_data
    entity = _find(hass, entry.entry_id, "filter_change_due")
    assert entity is not None

    # The fixture has v01033 = 0: the change is due.
    state = hass.states.get(entity.entity_id)
    assert state is not None
    assert state.state == "on"

    # Remaining time is not zero any more: not due.
    fake_fan.values["v01033"] = "1440"
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    state = hass.states.get(entity.entity_id)
    assert state is not None
    assert state.state == "off"

    # A missing remaining time makes the sensor unknown.
    fake_fan.values["v01033"] = "-"
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    state = hass.states.get(entity.entity_id)
    assert state is not None
    assert state.state == "unknown"
