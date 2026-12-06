"""Tests for the switch platform, against the simulated fan.

Step 3b ships the party mode, the quiet mode and the pre-heater switch;
every test asserts the writes the simulator logged and the state the
targeted refresh left behind.
"""

from __future__ import annotations

from custom_components.helios_easycontrols.const import FAN_VARIABLES
from custom_components.helios_easycontrols.coordinator import HeliosCoordinator
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import ATTR_ENTITY_ID
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry
from syrupy.assertion import SnapshotAssertion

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
    """Return the entity id of one switch of the entry."""
    registry_entity = _find(hass, entry.entry_id, key)
    assert registry_entity is not None
    return registry_entity.entity_id


async def _switch(hass: HomeAssistant, entity_id: str, service: str) -> None:
    """Call switch.turn_on / switch.turn_off on the entity, blocking."""
    await hass.services.async_call("switch", service, {ATTR_ENTITY_ID: entity_id}, blocking=True)


async def test_switches_from_fixture(
    hass: HomeAssistant, fake_fan: FakeEasyControls, snapshot: SnapshotAssertion
) -> None:
    """The three switches reflect the fixture's values and descriptions."""
    entry, _coordinator = await _setup(hass, fake_fan)

    for key in ("party_mode", "quiet_mode", "pre_heater"):
        entity_id = _entity_id(hass, entry, key)
        state = hass.states.get(entity_id)
        assert state is not None
        assert state == snapshot(name=f"{entity_id}-state")

    # The fixture runs without party or quiet, the pre-heater is on.
    assert hass.states.get(_entity_id(hass, entry, "party_mode")).state == "off"
    assert hass.states.get(_entity_id(hass, entry, "quiet_mode")).state == "off"
    assert hass.states.get(_entity_id(hass, entry, "pre_heater")).state == "on"

    # The pre-heater is a configuration switch.
    registry_entity = _find(hass, entry.entry_id, "pre_heater")
    assert registry_entity is not None
    assert registry_entity == snapshot(name=f"{registry_entity.entity_id}-entry")


async def test_party_switch(hass: HomeAssistant, fake_fan: FakeEasyControls) -> None:
    """Turning the party switch writes v00094 and the fan shows the preset."""
    entry, _coordinator = await _setup(hass, fake_fan)
    party_id = _entity_id(hass, entry, "party_mode")
    fan_entity = _find(hass, entry.entry_id, "ventilation")
    assert fan_entity is not None

    fake_fan.commands.clear()
    await _switch(hass, party_id, "turn_on")
    assert "v00094=1" in fake_fan.write_commands
    # The targeted refresh re-reads the fan variable group only.
    assert set(fake_fan.read_commands) <= set(FAN_VARIABLES)
    state = hass.states.get(party_id)
    assert state is not None
    assert state.state == "on"
    fan_state = hass.states.get(fan_entity.entity_id)
    assert fan_state is not None
    assert fan_state.attributes["preset_mode"] == "party"

    fake_fan.commands.clear()
    await _switch(hass, party_id, "turn_off")
    assert "v00094=0" in fake_fan.write_commands
    state = hass.states.get(party_id)
    assert state is not None
    assert state.state == "off"
    fan_state = hass.states.get(fan_entity.entity_id)
    assert fan_state is not None
    assert fan_state.attributes["preset_mode"] != "party"


async def test_quiet_switch(hass: HomeAssistant, fake_fan: FakeEasyControls) -> None:
    """Turning the quiet switch writes v00099 and the state follows."""
    entry, _coordinator = await _setup(hass, fake_fan)
    quiet_id = _entity_id(hass, entry, "quiet_mode")

    fake_fan.commands.clear()
    await _switch(hass, quiet_id, "turn_on")
    assert "v00099=1" in fake_fan.write_commands
    assert set(fake_fan.read_commands) <= set(FAN_VARIABLES)
    state = hass.states.get(quiet_id)
    assert state is not None
    assert state.state == "on"

    fake_fan.commands.clear()
    await _switch(hass, quiet_id, "turn_off")
    assert "v00099=0" in fake_fan.write_commands
    state = hass.states.get(quiet_id)
    assert state is not None
    assert state.state == "off"


async def test_preheater_switch(hass: HomeAssistant, fake_fan: FakeEasyControls) -> None:
    """The pre-heater switch writes v00024 and refreshes only that variable."""
    entry, _coordinator = await _setup(hass, fake_fan)
    preheater_id = _entity_id(hass, entry, "pre_heater")

    fake_fan.commands.clear()
    await _switch(hass, preheater_id, "turn_off")
    assert "v00024=0" in fake_fan.write_commands
    # Write verification and refresh both read v00024 and nothing else.
    assert set(fake_fan.read_commands) == {"v00024"}
    state = hass.states.get(preheater_id)
    assert state is not None
    assert state.state == "off"

    fake_fan.commands.clear()
    await _switch(hass, preheater_id, "turn_on")
    assert "v00024=1" in fake_fan.write_commands
    state = hass.states.get(preheater_id)
    assert state is not None
    assert state.state == "on"


async def test_preheater_is_config_category(
    hass: HomeAssistant, fake_fan: FakeEasyControls
) -> None:
    """The pre-heater switch is a configuration entity, the others are not."""
    entry, _coordinator = await _setup(hass, fake_fan)

    for key, category in (("party_mode", None), ("quiet_mode", None), ("pre_heater", "config")):
        registry_entity = _find(hass, entry.entry_id, key)
        assert registry_entity is not None
        assert registry_entity.entity_category == category
