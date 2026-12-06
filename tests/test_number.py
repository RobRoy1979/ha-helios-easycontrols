"""Tests for the number platform, against the simulated fan.

Step 3b ships the party/quiet parameters, the temperatures, the
demand-control set points and the filter change interval. The tests
assert the writes the simulator logged (integer variables never go out
as ``17.0``), the error mapping of the library range check and which
entities the first-refresh probe created.
"""

from __future__ import annotations

import pytest
from custom_components.helios_easycontrols.coordinator import HeliosCoordinator
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import ATTR_ENTITY_ID
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry
from syrupy.assertion import SnapshotAssertion

from pyeasycontrols.exceptions import ValueOutOfRangeError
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
    """Return the entity id of one number of the entry."""
    registry_entity = _find(hass, entry.entry_id, key)
    assert registry_entity is not None
    return registry_entity.entity_id


async def _set_value(hass: HomeAssistant, entity_id: str, value: float) -> None:
    """Call number.set_value on the entity, blocking."""
    await hass.services.async_call(
        "number", "set_value", {ATTR_ENTITY_ID: entity_id, "value": value}, blocking=True
    )


async def test_numbers_from_fixture(
    hass: HomeAssistant, fake_fan: FakeEasyControls, snapshot: SnapshotAssertion
) -> None:
    """The enabled numbers show the fixture's values and catalog ranges."""
    entry, _coordinator = await _setup(hass, fake_fan)

    expected = {
        "party_duration": "180",
        "party_stage": "4",
        "quiet_duration": "120",
        "quiet_stage": "0",
        "comfort_temperature": "17.0",
    }
    for key, value in expected.items():
        entity_id = _entity_id(hass, entry, key)
        state = hass.states.get(entity_id)
        assert state is not None
        assert state.state == value
        assert state == snapshot(name=f"{entity_id}-state")

    # The ranges come from the library catalog, not from this integration.
    registry_entity = _find(hass, entry.entry_id, "party_duration")
    assert registry_entity is not None
    assert registry_entity == snapshot(name=f"{registry_entity.entity_id}-entry")


async def test_int_numbers_write_integers(hass: HomeAssistant, fake_fan: FakeEasyControls) -> None:
    """An integer variable is written as an integer, never as ``90.0``."""
    entry, _coordinator = await _setup(hass, fake_fan)
    entity_id = _entity_id(hass, entry, "party_duration")

    fake_fan.commands.clear()
    await _set_value(hass, entity_id, 90)
    assert "v00091=90" in fake_fan.write_commands
    assert "v00091=90.0" not in fake_fan.write_commands
    state = hass.states.get(entity_id)
    assert state is not None
    assert state.state == "90"


async def test_comfort_temperature_writes_float(
    hass: HomeAssistant, fake_fan: FakeEasyControls
) -> None:
    """The comfort temperature is written as a float with one decimal."""
    entry, _coordinator = await _setup(hass, fake_fan)
    entity_id = _entity_id(hass, entry, "comfort_temperature")

    fake_fan.commands.clear()
    await _set_value(hass, entity_id, 18.5)
    assert "v00043=18.5" in fake_fan.write_commands
    state = hass.states.get(entity_id)
    assert state is not None
    assert state.state == "18.5"


async def test_value_outside_range_rejected(
    hass: HomeAssistant, fake_fan: FakeEasyControls
) -> None:
    """Home Assistant refuses a value outside the catalog range itself."""
    entry, _coordinator = await _setup(hass, fake_fan)
    entity_id = _entity_id(hass, entry, "party_duration")
    fake_fan.commands.clear()

    with pytest.raises(ServiceValidationError):
        await _set_value(hass, entity_id, 500)
    assert fake_fan.write_commands == []


async def test_library_range_error_maps(
    hass: HomeAssistant, fake_fan: FakeEasyControls, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A range error the fan reports becomes a translated validation error.

    Home Assistant checks the range before the service reaches the entity,
    so the library path is exercised by making the client raise the error
    itself (the fan can refuse a value its own documentation allows).
    """
    entry, coordinator = await _setup(hass, fake_fan)
    entity_id = _entity_id(hass, entry, "party_duration")

    async def refuse(name: str, value: object, *_args: object) -> None:
        """Pretend the fan rejected the value."""
        raise ValueOutOfRangeError(name, value, 5, 180)

    monkeypatch.setattr(coordinator.client, "write", refuse)
    with pytest.raises(ServiceValidationError):
        await _set_value(hass, entity_id, 60)


async def test_set_points_absent_without_sensors(
    hass: HomeAssistant, fake_fan: FakeEasyControls
) -> None:
    """The fixture has no external sensor, so no set point exists."""
    entry, _coordinator = await _setup(hass, fake_fan)

    for key in ("humidity_set_point", "co2_set_point", "voc_set_point"):
        assert _find(hass, entry.entry_id, key) is None


async def test_set_points_present_with_sensors(hass: HomeAssistant) -> None:
    """A fitted humidity and CO2 sensor create their set point entities."""
    fan = FakeEasyControls({"v00000": "KWL EC 300W R", "v00111": "45", "v00128": "800"})
    async with fan:
        entry, _coordinator = await _setup(hass, fan)

        humidity = _find(hass, entry.entry_id, "humidity_set_point")
        assert humidity is not None
        co2 = _find(hass, entry.entry_id, "co2_set_point")
        assert co2 is not None
        # No VOC sensor is fitted, so its set point stays away.
        assert _find(hass, entry.entry_id, "voc_set_point") is None


async def test_co2_set_point_only_with_co2_sensor(hass: HomeAssistant) -> None:
    """A fan with only a CO2 sensor gets only the CO2 set point."""
    fan = FakeEasyControls({"v00000": "KWL EC 300W R", "v00128": "800"})
    async with fan:
        entry, _coordinator = await _setup(hass, fan)

        assert _find(hass, entry.entry_id, "co2_set_point") is not None
        assert _find(hass, entry.entry_id, "humidity_set_point") is None
        assert _find(hass, entry.entry_id, "voc_set_point") is None


async def test_humidity_set_point_only_with_humidity_sensor(hass: HomeAssistant) -> None:
    """A fan with only a humidity sensor gets only the humidity set point."""
    fan = FakeEasyControls({"v00000": "KWL EC 300W R", "v00111": "45"})
    async with fan:
        entry, _coordinator = await _setup(hass, fan)

        assert _find(hass, entry.entry_id, "humidity_set_point") is not None
        assert _find(hass, entry.entry_id, "co2_set_point") is None
        assert _find(hass, entry.entry_id, "voc_set_point") is None


@pytest.mark.parametrize(
    "key", ["bypass_room_temperature", "bypass_outdoor_temperature", "filter_interval"]
)
async def test_disabled_by_default(
    hass: HomeAssistant, fake_fan: FakeEasyControls, key: str
) -> None:
    """The installation numbers exist but stay disabled until enabled."""
    entry, _coordinator = await _setup(hass, fake_fan)

    registry_entity = _find(hass, entry.entry_id, key)
    assert registry_entity is not None
    assert registry_entity.disabled_by is er.RegistryEntryDisabler.INTEGRATION
    assert hass.states.get(registry_entity.entity_id) is None


async def test_numbers_are_config_category(hass: HomeAssistant, fake_fan: FakeEasyControls) -> None:
    """Every number of the platform is a configuration entity."""
    entry, _coordinator = await _setup(hass, fake_fan)

    for registry_entity in er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id):
        if registry_entity.unique_id is not None and registry_entity.domain == "number":
            assert registry_entity.entity_category == "config"
