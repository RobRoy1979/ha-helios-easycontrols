"""Tests for the fan platform, against the simulated fan.

The fixture fan runs in automatic mode at stage 3 (75 %), with the
minimum fan stage at 0 (turn-off allowed) and no timed program running.
The write assertions use the simulator's write log: a stage write from
automatic mode switches ``v00101`` to 1 first (the library does this),
then writes ``v00102``.
"""

from __future__ import annotations

import pytest
from custom_components.helios_easycontrols.const import DOMAIN, FAN_VARIABLES
from custom_components.helios_easycontrols.coordinator import HeliosCoordinator
from custom_components.helios_easycontrols.fan import HeliosFan
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import ATTR_ENTITY_ID
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers.translation import async_get_translations
from pytest_homeassistant_custom_component.common import MockConfigEntry
from syrupy.assertion import SnapshotAssertion

from pyeasycontrols.exceptions import EasyControlsError, ValueOutOfRangeError
from pyeasycontrols.testing import FakeEasyControls

from .test_init import _entry
from .test_sensor import _find

#: Every ``exceptions`` key the integration raises: the four mapped in
#: ``entity._async_execute``, the fan's stage-0 refusal and the two
#: holiday service field checks.
RAISED_EXCEPTION_KEYS = (
    "value_out_of_range",
    "read_only",
    "command_failed",
    "refresh_failed",
    "turn_off_not_allowed",
    "holiday_field_required",
    "holiday_end_before_start",
)


async def _setup(
    hass: HomeAssistant, fan: FakeEasyControls, **options: object
) -> tuple[MockConfigEntry, HeliosCoordinator, str]:
    """Set up the entry and return it with the coordinator and fan entity id."""
    entry = _entry(hass, fan, **options)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    entity = _find(hass, entry.entry_id, "ventilation")
    assert entity is not None
    assert entry.runtime_data is not None
    return entry, entry.runtime_data, entity.entity_id


async def _call(hass: HomeAssistant, service: str, entity_id: str, **data: object) -> None:
    """Call one fan service on the entity, blocking."""
    await hass.services.async_call(
        "fan", service, {ATTR_ENTITY_ID: entity_id, **data}, blocking=True
    )


async def test_fan_entity_from_fixture(
    hass: HomeAssistant, fake_fan: FakeEasyControls, snapshot: SnapshotAssertion
) -> None:
    """The fan entity gets the fixture's state: on, 75 %, automatic."""
    entry, _coordinator, entity_id = await _setup(hass, fake_fan)

    registry_entity = _find(hass, entry.entry_id, "ventilation")
    assert registry_entity is not None
    state = hass.states.get(entity_id)
    assert state is not None
    assert state == snapshot(name=f"{entity_id}-state")
    assert registry_entity == snapshot(name=f"{entity_id}-entry")

    # The fixture: auto mode, stage 3, minimum stage 0, no timed program.
    assert state.state == "on"
    assert state.attributes["preset_mode"] == "auto"
    assert state.attributes["percentage"] == 75
    assert sorted(state.attributes["preset_modes"]) == ["auto", "manual", "party", "quiet"]


@pytest.mark.parametrize(
    ("percentage", "stage"), [(0, 0), (25, 1), (50, 2), (75, 3), (100, 4), (30, 2)]
)
async def test_set_percentage_writes_the_stage(
    hass: HomeAssistant, fake_fan: FakeEasyControls, percentage: int, stage: int
) -> None:
    """Each percentage writes the mapped stage and switches auto to manual.

    30 % falls between stage 1 and 2 and rounds up to stage 2. Only the
    fan variables are re-read after the write: no full coordinator cycle.
    """
    _entry_data, _coordinator, entity_id = await _setup(hass, fake_fan)
    fake_fan.commands.clear()

    await _call(hass, "set_percentage", entity_id, percentage=percentage)

    assert fake_fan.write_commands == ["v00101=1", f"v00102={stage}"]
    # The targeted refresh re-reads fan variables only, never others.
    assert set(fake_fan.read_commands) <= set(FAN_VARIABLES)

    state = hass.states.get(entity_id)
    assert state is not None
    expected_percentage = 0 if stage == 0 else stage * 25
    assert state.attributes["percentage"] == expected_percentage
    assert (state.state == "on") is (stage > 0)
    assert state.attributes["preset_mode"] == "manual"


async def test_set_preset_party_and_quiet(hass: HomeAssistant, fake_fan: FakeEasyControls) -> None:
    """The party and quiet presets start the timed programs."""
    _entry_data, _coordinator, entity_id = await _setup(hass, fake_fan)
    fake_fan.commands.clear()

    await _call(hass, "set_preset_mode", entity_id, preset_mode="party")
    assert fake_fan.write_commands == ["v00094=1"]
    state = hass.states.get(entity_id)
    assert state is not None
    assert state.attributes["preset_mode"] == "party"

    # Stop party before starting quiet: the preset shows party while it runs.
    fake_fan.commands.clear()
    await _call(hass, "set_preset_mode", entity_id, preset_mode="auto")
    await _call(hass, "set_preset_mode", entity_id, preset_mode="quiet")
    assert "v00094=0" in fake_fan.write_commands
    assert "v00099=1" in fake_fan.write_commands
    state = hass.states.get(entity_id)
    assert state is not None
    assert state.attributes["preset_mode"] == "quiet"


async def test_set_preset_auto_stops_party(hass: HomeAssistant, fake_fan: FakeEasyControls) -> None:
    """The auto preset stops a running party program and sets mode auto."""
    _entry_data, _coordinator, entity_id = await _setup(hass, fake_fan)

    await _call(hass, "set_preset_mode", entity_id, preset_mode="party")
    fake_fan.commands.clear()

    await _call(hass, "set_preset_mode", entity_id, preset_mode="auto")
    assert "v00094=0" in fake_fan.write_commands
    assert "v00101=0" in fake_fan.write_commands
    state = hass.states.get(entity_id)
    assert state is not None
    assert state.attributes["preset_mode"] == "auto"


async def test_set_preset_manual_stops_quiet(
    hass: HomeAssistant, fake_fan: FakeEasyControls
) -> None:
    """The manual preset stops a running quiet program and sets mode manual."""
    _entry_data, _coordinator, entity_id = await _setup(hass, fake_fan)

    await _call(hass, "set_preset_mode", entity_id, preset_mode="quiet")
    fake_fan.commands.clear()

    await _call(hass, "set_preset_mode", entity_id, preset_mode="manual")
    assert "v00099=0" in fake_fan.write_commands
    assert "v00101=1" in fake_fan.write_commands
    state = hass.states.get(entity_id)
    assert state is not None
    assert state.attributes["preset_mode"] == "manual"


async def test_turn_on_without_arguments(hass: HomeAssistant, fake_fan: FakeEasyControls) -> None:
    """Bare turn-on resumes at stage 1 when off and does nothing when on."""
    _entry_ref, coordinator, entity_id = await _setup(hass, fake_fan)

    # The fan runs (stage 3): turn-on changes nothing.
    fake_fan.commands.clear()
    await _call(hass, "turn_on", entity_id)
    assert fake_fan.write_commands == []

    # Stage 0 (off): turn-on writes stage 1.
    fake_fan.values["v00102"] = "0"
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    fake_fan.commands.clear()
    await _call(hass, "turn_on", entity_id)
    assert "v00102=1" in fake_fan.write_commands
    state = hass.states.get(entity_id)
    assert state is not None
    assert state.state == "on"
    assert state.attributes["percentage"] == 25


async def test_turn_on_with_percentage_and_preset(
    hass: HomeAssistant, fake_fan: FakeEasyControls
) -> None:
    """Turn-on applies the preset first, then the percentage."""
    _entry_data, _coordinator, entity_id = await _setup(hass, fake_fan)
    fake_fan.commands.clear()

    await _call(hass, "turn_on", entity_id, percentage=50, preset_mode="party")
    assert "v00094=1" in fake_fan.write_commands
    assert "v00102=2" in fake_fan.write_commands
    assert fake_fan.write_commands.index("v00094=1") < fake_fan.write_commands.index("v00102=2")


async def test_turn_off_needs_minimum_stage_zero(
    hass: HomeAssistant, fake_fan: FakeEasyControls
) -> None:
    """Turn-off is offered at minimum stage 0 and refused above it."""
    _entry_ref, coordinator, entity_id = await _setup(hass, fake_fan)

    # v00020 = 0 in the fixture: turn-off writes stage 0.
    await _call(hass, "turn_off", entity_id)
    assert "v00102=0" in fake_fan.write_commands
    state = hass.states.get(entity_id)
    assert state is not None
    assert state.state == "off"

    # A minimum stage above 0 refuses the stage-0 write: the service is gone.
    fake_fan.values["v00020"] = "1"
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    with pytest.raises(ServiceValidationError):
        await _call(hass, "turn_off", entity_id)


async def test_connection_failure_raises_homeassistant_error(
    hass: HomeAssistant, fake_fan: FakeEasyControls
) -> None:
    """A fan that drops the connection maps to a translated HomeAssistantError."""
    _entry_data, _coordinator, entity_id = await _setup(hass, fake_fan)
    fake_fan.drop_connection = True

    with pytest.raises(HomeAssistantError) as excinfo:
        await _call(hass, "set_percentage", entity_id, percentage=50)
    assert excinfo.value.translation_key == "command_failed"


async def test_out_of_range_raises_service_validation_error(
    hass: HomeAssistant, fake_fan: FakeEasyControls, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A refused value maps to ServiceValidationError with its translation key."""

    async def refuse(_stage: int) -> None:
        name = "v00102"
        raise ValueOutOfRangeError(name, _stage, 0, 4)

    _entry_data, coordinator, entity_id = await _setup(hass, fake_fan)
    monkeypatch.setattr(coordinator.client, "set_fan_stage", refuse)

    with pytest.raises(ServiceValidationError) as excinfo:
        await _call(hass, "set_percentage", entity_id, percentage=50)
    assert excinfo.value.translation_key == "value_out_of_range"


async def test_refresh_failure_raises_homeassistant_error(
    hass: HomeAssistant, fake_fan: FakeEasyControls, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A write that goes out but cannot be read back raises with its key."""

    async def fail_refresh(_names: object) -> None:
        msg = "the fan stopped answering"
        raise EasyControlsError(msg)

    _entry_data, coordinator, entity_id = await _setup(hass, fake_fan)
    monkeypatch.setattr(coordinator, "async_refresh_variables", fail_refresh)

    with pytest.raises(HomeAssistantError) as excinfo:
        await _call(hass, "set_percentage", entity_id, percentage=50)
    assert excinfo.value.translation_key == "refresh_failed"
    # The write itself went out before the failed read-back.
    assert "v00102=2" in fake_fan.write_commands


@pytest.mark.parametrize("language", ["en", "hu"])
async def test_exception_translations_have_message_shape(
    hass: HomeAssistant, language: str
) -> None:
    """Every raised exception key has a translated message in each language.

    Home Assistant expects every ``exceptions`` entry as an object with a
    ``message`` field; a flat string is never loaded, so users would see no
    translated message at all.
    """
    translations = await async_get_translations(hass, language, "exceptions", integrations={DOMAIN})
    for key in RAISED_EXCEPTION_KEYS:
        assert f"component.{DOMAIN}.exceptions.{key}.message" in translations


async def test_stage_zero_refused_above_minimum_writes_nothing(
    hass: HomeAssistant, fake_fan: FakeEasyControls
) -> None:
    """Percentage 0 and turn_off refuse with the translated key above the
    minimum fan stage, without any write, and write stage 0 at minimum 0."""
    entry = _entry(hass, fake_fan)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.runtime_data is not None
    coordinator = entry.runtime_data
    # A second fan instance on the same coordinator: the direct method call
    # must hit the entity's own guard, not the service-layer feature check.
    fan_entity = HeliosFan(coordinator)

    # Minimum stage 1: the controller would refuse stage 0, so the entity
    # refuses it first and nothing reaches the Modbus register.
    fake_fan.values["v00020"] = "1"
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    fake_fan.commands.clear()

    entity_id = _find(hass, entry.entry_id, "ventilation")
    assert entity_id is not None
    with pytest.raises(ServiceValidationError) as excinfo:
        await _call(hass, "set_percentage", entity_id.entity_id, percentage=0)
    assert excinfo.value.translation_key == "turn_off_not_allowed"
    assert excinfo.value.translation_placeholders == {"minimum": "1"}
    with pytest.raises(ServiceValidationError) as excinfo:
        await fan_entity.async_turn_off()
    assert excinfo.value.translation_key == "turn_off_not_allowed"
    assert fake_fan.write_commands == []

    # Minimum stage 0: both paths write stage 0 (the mode switches first).
    fake_fan.values["v00020"] = "0"
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    fake_fan.commands.clear()

    await _call(hass, "set_percentage", entity_id.entity_id, percentage=0)
    assert fake_fan.write_commands == ["v00101=1", "v00102=0"]
    fake_fan.commands.clear()
    await fan_entity.async_turn_off()
    assert "v00102=0" in fake_fan.write_commands
