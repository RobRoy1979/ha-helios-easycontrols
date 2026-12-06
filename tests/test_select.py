"""Tests for the select platform, against the simulated fan.

Step 3a ships the operating mode select (``v00101``); step 3c adds the
three demand-control selects (``v00033``, ``v00037``, ``v00040``),
which only exist when at least one external sensor of their kind is
fitted. The tests cover the write and the immediate refresh, the
unknown raw value and the presence gating per sensor kind.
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


def _control_entity_id(hass: HomeAssistant, entry: MockConfigEntry, key: str) -> str:
    """Return the entity id of one demand-control select of the entry."""
    registry_entity = _find(hass, entry.entry_id, key)
    assert registry_entity is not None
    return registry_entity.entity_id


async def test_demand_control_selects_absent_for_fixture(
    hass: HomeAssistant, fake_fan: FakeEasyControls
) -> None:
    """The fixture has no external sensor, so no control select exists."""
    entry = _entry(hass, fake_fan)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    for key in ("humidity_control", "co2_control", "voc_control"):
        assert _find(hass, entry.entry_id, key) is None


async def test_co2_only_fan_creates_co2_control(
    hass: HomeAssistant, snapshot: SnapshotAssertion
) -> None:
    """A fitted CO2 sensor creates only the CO2 control select."""
    fan = FakeEasyControls({"v00000": "KWL EC 300W R", "v00128": "800"})
    async with fan:
        entry = _entry(hass, fan)
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

        entity_id = _control_entity_id(hass, entry, "co2_control")
        state = hass.states.get(entity_id)
        assert state is not None
        # The fixture-less fan has no CO2 control value yet.
        assert state.state == "unknown"
        assert state.attributes["options"] == ["off", "stepped", "stepless"]
        assert state == snapshot(name=f"{entity_id}-state")
        assert _find(hass, entry.entry_id, "humidity_control") is None
        assert _find(hass, entry.entry_id, "voc_control") is None


async def test_humidity_only_fan_creates_humidity_control(hass: HomeAssistant) -> None:
    """A fitted humidity sensor creates only the humidity control select."""
    fan = FakeEasyControls({"v00000": "KWL EC 300W R", "v00111": "45"})
    async with fan:
        entry = _entry(hass, fan)
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

        assert _find(hass, entry.entry_id, "humidity_control") is not None
        assert _find(hass, entry.entry_id, "co2_control") is None
        assert _find(hass, entry.entry_id, "voc_control") is None


@pytest.mark.parametrize(
    ("select_key", "variable"),
    [("humidity_control", "v00033"), ("co2_control", "v00037"), ("voc_control", "v00040")],
)
async def test_control_mode_write_and_immediate_update(
    hass: HomeAssistant, select_key: str, variable: str
) -> None:
    """Choosing an option writes the select's own control variable.

    The fan has all three sensor kinds fitted, so all three selects
    exist; each one must write (and re-read) its own variable - a VOC
    select writing v00037 would corrupt the CO2 control.
    """
    fan = FakeEasyControls(
        {"v00000": "KWL EC 300W R", "v00111": "45", "v00128": "800", "v00136": "100"}
    )
    async with fan:
        entry = _entry(hass, fan)
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        entity_id = _control_entity_id(hass, entry, select_key)

        fan.commands.clear()
        await _call(hass, entity_id, "stepped")
        assert fan.write_commands == [f"{variable}=1"]
        # The targeted refresh re-reads the control variable only.
        assert set(fan.read_commands) <= {variable}
        state = hass.states.get(entity_id)
        assert state is not None
        assert state.state == "stepped"

        fan.commands.clear()
        await _call(hass, entity_id, "stepless")
        assert fan.write_commands == [f"{variable}=2"]
        state = hass.states.get(entity_id)
        assert state is not None
        assert state.state == "stepless"

        fan.commands.clear()
        await _call(hass, entity_id, "off")
        assert fan.write_commands == [f"{variable}=0"]
        state = hass.states.get(entity_id)
        assert state is not None
        assert state.state == "off"


async def test_unknown_control_mode_value_is_unknown(hass: HomeAssistant) -> None:
    """A raw value outside the enum makes the state unknown, not an error."""
    fan = FakeEasyControls({"v00000": "KWL EC 300W R", "v00111": "45", "v00033": "3"})
    async with fan:
        entry = _entry(hass, fan)
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

        entity_id = _control_entity_id(hass, entry, "humidity_control")
        state = hass.states.get(entity_id)
        assert state is not None
        assert state.state == "unknown"
