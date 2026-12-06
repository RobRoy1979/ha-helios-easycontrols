"""Tests for the sensor platform, against the simulated fan.

The main snapshot test replaces ``snapshot_platform``: that helper asserts
every registry entry is enabled, but the two heater operating-time sensors
are integration-disabled by default, so this test snapshots the enabled
entities' states and the disabled entities' registry entries itself.
"""

from __future__ import annotations

from custom_components.helios_easycontrols.const import CONF_SLOW_REFRESH_EVERY
from custom_components.helios_easycontrols.coordinator import HeliosCoordinator
from custom_components.helios_easycontrols.sensor import (
    _heat_recovery_efficiency,
    _minutes_to_days,
    _minutes_to_hours,
    _raw_float,
    _raw_int,
)
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from syrupy.assertion import SnapshotAssertion

from pyeasycontrols import Snapshot
from pyeasycontrols.testing import FakeEasyControls

from .test_init import _entry

#: The made-up MAC of the simulated fan (fixture ``v00002``).
MAC = "00:00:5E:00:53:01"

#: The sensor translation keys the fixture fan gets entities for (the three
#: heater duct sensors answer ``-`` in the fixture, so they are not fitted).
EXPECTED_KEYS = frozenset(
    {
        "outdoor_temperature",
        "supply_air_temperature",
        "exhaust_air_temperature",
        "extract_air_temperature",
        "fan_speed",
        "supply_fan_speed",
        "extract_fan_speed",
        "heat_recovery_efficiency",
        "party_remaining",
        "quiet_remaining",
        "filter_remaining",
        "supply_fan_operating_time",
        "extract_fan_operating_time",
        "preheater_operating_time",
        "afterheater_operating_time",
    }
)


def _find(hass: HomeAssistant, entry_id: str, key: str) -> er.RegistryEntry | None:
    """Return the registry entry of one sensor, or None when absent.

    The match is on the unique-id suffix: a fan without a MAC address (the
    hand-made test fan) gets its entities under a different identity prefix.
    """
    registry = er.async_get(hass)
    for entity in er.async_entries_for_config_entry(registry, entry_id):
        if entity.unique_id is not None and entity.unique_id.endswith(f"_{key}"):
            return entity
    return None


def _state(hass: HomeAssistant, entry_id: str, key: str) -> str | None:
    """Return the state string of one sensor, or None when absent."""
    entity = _find(hass, entry_id, key)
    if entity is None:
        return None
    state = hass.states.get(entity.entity_id)
    return None if state is None else state.state


async def test_all_sensors_from_fixture(
    hass: HomeAssistant,
    fake_fan: FakeEasyControls,
    entity_registry: er.EntityRegistry,
    snapshot: SnapshotAssertion,
) -> None:
    """Every fitted sensor gets an entity with the fixture's value."""
    entry = _entry(hass, fake_fan)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED

    entities = er.async_entries_for_config_entry(entity_registry, entry.entry_id)
    assert {entity.unique_id for entity in entities} == {f"{MAC}_{key}" for key in EXPECTED_KEYS}
    enabled = 0
    for entity in entities:
        if entity.disabled_by is None:
            enabled += 1
            state = hass.states.get(entity.entity_id)
            assert state is not None, f"no state for {entity.entity_id}"
            assert state == snapshot(name=f"{entity.entity_id}-state")
        else:
            # The heater counters exist but are off until the user enables
            # them; snapshot their registry entry instead of a state.
            assert entity.disabled_by is er.RegistryEntryDisabler.INTEGRATION
            assert entity == snapshot(name=f"{entity.entity_id}-entry")
    assert enabled == 13

    # The fixture's values, with the unit conversions of the description.
    assert _state(hass, entry.entry_id, "outdoor_temperature") == "0.2"
    assert _state(hass, entry.entry_id, "supply_air_temperature") == "18.4"
    assert _state(hass, entry.entry_id, "exhaust_air_temperature") == "3.5"
    assert _state(hass, entry.entry_id, "extract_air_temperature") == "22.9"
    assert _state(hass, entry.entry_id, "fan_speed") == "60"
    assert _state(hass, entry.entry_id, "supply_fan_speed") == "1491"
    assert _state(hass, entry.entry_id, "extract_fan_speed") == "1525"
    assert _state(hass, entry.entry_id, "heat_recovery_efficiency") == "80.2"
    assert _state(hass, entry.entry_id, "party_remaining") == "0"
    assert _state(hass, entry.entry_id, "quiet_remaining") == "0"
    # v01033 = 0 minutes -> 0.0 days.
    assert _state(hass, entry.entry_id, "filter_remaining") == "0.0"
    # v01103 = 2507087 minutes -> 41784.8 hours.
    assert _state(hass, entry.entry_id, "supply_fan_operating_time") == "41784.8"
    # The unfitted heater sensors got no entity at all.
    for key in (
        "preheater_temperature",
        "afterheater_temperature",
        "afterheater_return_temperature",
    ):
        assert _find(hass, entry.entry_id, key) is None


async def test_device_info(hass: HomeAssistant, fake_fan: FakeEasyControls) -> None:
    """The fan device carries the identity variables and its web address."""
    entry = _entry(hass, fake_fan)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    device_registry = dr.async_get(hass)
    devices = dr.async_entries_for_config_entry(device_registry, entry.entry_id)
    assert len(devices) == 1
    device = devices[0]
    assert device.manufacturer == "Helios"
    assert device.model == "KWL EC 300W R"
    assert device.serial_number == "00001"
    assert device.sw_version == "2.26"
    # The device registry stores MAC connections in lower case.
    assert (dr.CONNECTION_NETWORK_MAC, MAC.lower()) in device.connections
    assert device.configuration_url == f"http://{fake_fan.host}/"


async def test_entity_identity_falls_back_without_mac(
    hass: HomeAssistant, fake_fan: FakeEasyControls
) -> None:
    """A fan answering no MAC gets its entities under the serial identity."""
    fake_fan.values["v00002"] = "-"
    entry = _entry(hass, fake_fan)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    assert _state(hass, entry.entry_id, "outdoor_temperature") == "0.2"
    entity = _find(hass, entry.entry_id, "outdoor_temperature")
    assert entity is not None
    # The fixture serial is v00303 = "00001"; with no MAC it is the identity.
    assert entity.unique_id == "00001_outdoor_temperature"
    device_registry = dr.async_get(hass)
    device = dr.async_entries_for_config_entry(device_registry, entry.entry_id)[0]
    assert device.connections == set()


async def test_heater_sensor_created_when_fitted(hass: HomeAssistant) -> None:
    """A fan that answers T5 gets the pre-heater sensor; T6/T7 stay absent."""
    fan = FakeEasyControls({"v00000": "KWL EC 300W R", "v00108": "12.3"})
    async with fan:
        entry = _entry(hass, fan)
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        assert entry.state is ConfigEntryState.LOADED
        assert _state(hass, entry.entry_id, "preheater_temperature") == "12.3"
        assert _find(hass, entry.entry_id, "afterheater_temperature") is None
        assert _find(hass, entry.entry_id, "afterheater_return_temperature") is None


async def test_heat_recovery_efficiency_rule(
    hass: HomeAssistant, fake_fan: FakeEasyControls
) -> None:
    """Efficiency: below 3 K undefined, clamped to 0-100, unknown on missing input."""
    entry = _entry(hass, fake_fan)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    coordinator: HeliosCoordinator = entry.runtime_data
    assert _state(hass, entry.entry_id, "heat_recovery_efficiency") == "80.2"

    # (extract - outdoor) = 2.9 K < 3 K: not meaningful, unknown.
    fake_fan.values["v00104"] = "20.0"
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    assert _state(hass, entry.entry_id, "heat_recovery_efficiency") == "unknown"

    # (15 - 0) / (10 - 0) * 100 = 150 %: clamped to 100.0.
    fake_fan.values.update({"v00104": "0", "v00105": "15", "v00107": "10"})
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    assert _state(hass, entry.entry_id, "heat_recovery_efficiency") == "100.0"

    # (-5 - 0) / (10 - 0) * 100 = -50 %: clamped to 0.0.
    fake_fan.values["v00105"] = "-5"
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    assert _state(hass, entry.entry_id, "heat_recovery_efficiency") == "0.0"

    # A missing outdoor temperature: unknown.
    fake_fan.values["v00104"] = "-"
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    assert _state(hass, entry.entry_id, "heat_recovery_efficiency") == "unknown"


def test_efficiency_rounds_to_one_decimal() -> None:
    """The pure rule rounds to one decimal place."""
    snapshot = Snapshot.from_values({"v00104": "0.0", "v00105": "10.0", "v00107": "30.0"})
    # (10 - 0) / (30 - 0) * 100 = 33.333... -> 33.3.
    assert _heat_recovery_efficiency(snapshot) == 33.3


def test_minutes_to_days() -> None:
    """The filter sensor exposes the device's minutes as days."""
    assert _minutes_to_days(None) is None
    assert _minutes_to_days(0) == 0.0
    assert _minutes_to_days(1440) == 1.0
    assert _minutes_to_days(2880) == 2.0
    assert _minutes_to_days(100) == 0.1


def test_raw_value_parsing_does_not_raise() -> None:
    """An unparseable raw value makes the sensor unknown, not an exception."""
    snapshot = Snapshot.from_values({"v00108": "garbage", "v01033": "12x"})
    assert _raw_float(snapshot, "v00108") is None
    assert _raw_int(snapshot, "v01033") is None
    # A variable the fan did not answer at all behaves the same way.
    assert _raw_float(snapshot, "v00104") is None
    assert _raw_int(snapshot, "v00104") is None


def test_minutes_to_hours() -> None:
    """The operating-time sensors expose the device's minutes as hours."""
    assert _minutes_to_hours(None) is None
    assert _minutes_to_hours(0) == 0.0
    assert _minutes_to_hours(90) == 1.5
    assert _minutes_to_hours(2507087) == 41784.8


async def test_filter_remaining_follows_slow_variable(
    hass: HomeAssistant, fake_fan: FakeEasyControls
) -> None:
    """The filter sensor reads v01033 (a slow variable) and converts to days."""
    fake_fan.values["v01033"] = "2880"
    entry = _entry(hass, fake_fan, **{CONF_SLOW_REFRESH_EVERY: 1})
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert _state(hass, entry.entry_id, "filter_remaining") == "2.0"


async def test_entities_unavailable_and_recover(
    hass: HomeAssistant, fake_fan: FakeEasyControls
) -> None:
    """A fan that stops answering makes the sensors unavailable, then they recover."""
    entry = _entry(hass, fake_fan)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    coordinator: HeliosCoordinator = entry.runtime_data
    assert _state(hass, entry.entry_id, "outdoor_temperature") == "0.2"

    # The fan rejects the next request: the refresh fails and the entities
    # go unavailable. The refresh is driven directly instead of through
    # async_fire_time_changed: the 2026.10 coordinator schedules its
    # interval with loop.call_at, which time-changed events do not drive.
    fake_fan.exception_code_once = 5
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    assert _state(hass, entry.entry_id, "outdoor_temperature") == "unavailable"
    assert _state(hass, entry.entry_id, "fan_speed") == "unavailable"

    # The next refresh succeeds again and the sensors are back.
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    assert _state(hass, entry.entry_id, "outdoor_temperature") == "0.2"
    assert _state(hass, entry.entry_id, "fan_speed") == "60"
