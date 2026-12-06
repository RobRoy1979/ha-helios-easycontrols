"""Tests for the select platform, against the simulated fan.

Step 3a ships the operating mode select (``v00101``); the description
dataclass lets step 3c add the demand-control selects the same way.
"""

from __future__ import annotations

import pytest
from custom_components.helios_easycontrols.const import OPERATING_MODE_VARIABLES
from custom_components.helios_easycontrols.coordinator import HeliosCoordinator
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import ATTR_ENTITY_ID
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from pytest_homeassistant_custom_component.common import MockConfigEntry
from syrupy.assertion import SnapshotAssertion

from pyeasycontrols.testing import FakeEasyControls

from .test_init import _entry
from .test_sensor import _find


async def _setup(
    hass: HomeAssistant, fan: FakeEasyControls, **options: object
) -> tuple[MockConfigEntry, HeliosCoordinator, str]:
    """Set up the entry and return it with the coordinator and entity id."""
    entry = _entry(hass, fan, **options)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    entity = _find(hass, entry.entry_id, "operating_mode")
    assert entity is not None
    assert entry.runtime_data is not None
    return entry, entry.runtime_data, entity.entity_id


async def _call(hass: HomeAssistant, entity_id: str, option: str) -> None:
    """Call select.select_option on the entity, blocking."""
    await hass.services.async_call(
        "select", "select_option", {ATTR_ENTITY_ID: entity_id, "option": option}, blocking=True
    )


async def test_select_entity_from_fixture(
    hass: HomeAssistant, fake_fan: FakeEasyControls, snapshot: SnapshotAssertion
) -> None:
    """The select entity gets the fixture's option and its description."""
    entry, _coordinator, entity_id = await _setup(hass, fake_fan)

    registry_entity = _find(hass, entry.entry_id, "operating_mode")
    assert registry_entity is not None
    state = hass.states.get(entity_id)
    assert state is not None
    assert state == snapshot(name=f"{entity_id}-state")
    assert registry_entity == snapshot(name=f"{entity_id}-entry")

    # The fixture runs in automatic mode.
    assert state.state == "auto"
    assert state.attributes["options"] == ["auto", "manual"]


async def test_select_manual_and_back(hass: HomeAssistant, fake_fan: FakeEasyControls) -> None:
    """Choosing an option writes v00101 and the state follows immediately."""
    _entry_ref, _coordinator, entity_id = await _setup(hass, fake_fan)
    fake_fan.commands.clear()

    await _call(hass, entity_id, "manual")
    assert "v00101=1" in fake_fan.write_commands
    # The targeted refresh re-reads the mode and the stage only.
    assert set(fake_fan.read_commands) <= set(OPERATING_MODE_VARIABLES)
    state = hass.states.get(entity_id)
    assert state is not None
    assert state.state == "manual"

    fake_fan.commands.clear()
    await _call(hass, entity_id, "auto")
    assert "v00101=0" in fake_fan.write_commands
    state = hass.states.get(entity_id)
    assert state is not None
    assert state.state == "auto"


async def test_select_invalid_option(hass: HomeAssistant, fake_fan: FakeEasyControls) -> None:
    """An option outside the entity's options is refused."""
    _entry_data, _coordinator, entity_id = await _setup(hass, fake_fan)
    fake_fan.commands.clear()

    with pytest.raises(ServiceValidationError):
        await _call(hass, entity_id, "turbo")
    assert fake_fan.write_commands == []
