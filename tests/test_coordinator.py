"""Coordinator tests: cadence, optional-sensor probe, failures, targeted reads."""

from __future__ import annotations

import logging

import pytest
from custom_components.helios_easycontrols.const import (
    CONF_SLOW_REFRESH_EVERY,
    EXTERNAL_SENSOR_NAME_VARIABLES,
    OPTIONAL_SENSOR_VARIABLES,
)
from custom_components.helios_easycontrols.coordinator import HeliosCoordinator
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import UpdateFailed

from pyeasycontrols import EasyControlsClient
from pyeasycontrols.testing import FakeEasyControls

from .test_init import _entry
from .test_sensor import _find, _state


async def test_slow_group_only_every_nth_cycle(
    hass: HomeAssistant, fake_fan: FakeEasyControls
) -> None:
    """Cycle 1 reads both groups; later cycles read only the fast ones."""
    entry = _entry(hass, fake_fan)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    coordinator = entry.runtime_data
    slow_value = coordinator.data.raw.get("v00043")
    assert slow_value is not None

    fake_fan.commands.clear()
    await coordinator.async_refresh()
    assert coordinator.data.raw.get("v00043") == slow_value  # kept from cycle 1
    assert "v00101" in fake_fan.read_commands  # fast read
    assert "v00043" not in fake_fan.read_commands  # slow read skipped


async def test_slow_every_option_changes_cadence(
    hass: HomeAssistant, fake_fan: FakeEasyControls
) -> None:
    """With slow_refresh_every=2 the slow group returns on cycle 3."""
    entry = _entry(hass, fake_fan, **{CONF_SLOW_REFRESH_EVERY: 2})
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    coordinator = entry.runtime_data

    await coordinator.async_refresh()  # cycle 2: fast only
    fake_fan.commands.clear()
    await coordinator.async_refresh()  # cycle 3: (3 - 1) % 2 == 0, slow again
    assert "v00043" in fake_fan.read_commands


async def test_slow_every_one_reads_the_slow_group_every_cycle(
    hass: HomeAssistant, fake_fan: FakeEasyControls
) -> None:
    """With slow_refresh_every=1 (cycles 1, 2, 3, ...) the slow group is read every cycle."""
    entry = _entry(hass, fake_fan, **{CONF_SLOW_REFRESH_EVERY: 1})
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    coordinator = entry.runtime_data

    fake_fan.commands.clear()
    await coordinator.async_refresh()  # cycle 2
    await coordinator.async_refresh()  # cycle 3
    # One slow read per cycle, on top of the two fast reads.
    assert fake_fan.read_commands.count("v00043") == 2
    assert fake_fan.read_commands.count("v00101") == 2


async def test_slow_every_three_cadence(hass: HomeAssistant, fake_fan: FakeEasyControls) -> None:
    """With slow_refresh_every=3 the slow group is read on cycles 1, 4, 7, ..."""
    entry = _entry(hass, fake_fan, **{CONF_SLOW_REFRESH_EVERY: 3})
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    coordinator = entry.runtime_data

    fake_fan.commands.clear()
    await coordinator.async_refresh()  # cycle 2
    await coordinator.async_refresh()  # cycle 3
    assert "v00043" not in fake_fan.read_commands
    await coordinator.async_refresh()  # cycle 4: (4 - 1) % 3 == 0
    assert "v00043" in fake_fan.read_commands


async def test_absent_optional_sensors_are_not_polled(
    hass: HomeAssistant, fake_fan: FakeEasyControls
) -> None:
    """The recorded fixture has no fitted sensors: later cycles skip them all."""
    entry = _entry(hass, fake_fan)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    coordinator = entry.runtime_data
    assert coordinator.optional_variables == frozenset()

    fake_fan.commands.clear()
    await coordinator.async_refresh()
    read = set(fake_fan.read_commands)
    assert not read & set(OPTIONAL_SENSOR_VARIABLES)
    assert not read & set(EXTERNAL_SENSOR_NAME_VARIABLES)


async def test_only_present_optional_sensors_are_polled(hass: HomeAssistant) -> None:
    """A fan with T5 and humidity sensor 1 reads only those, plus the FTF name 1."""
    fan = FakeEasyControls({"v00000": "KWL EC 300W R", "v00108": "12.3", "v00111": "45.0"})
    await fan.start()
    try:
        entry = _entry(hass, fan, **{CONF_SLOW_REFRESH_EVERY: 1})
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        coordinator = entry.runtime_data
        assert coordinator.optional_variables == frozenset({"v00108", "v00111"})

        fan.commands.clear()
        await coordinator.async_refresh()
        read = set(fan.read_commands)
        # The fitted sensors and the name of the fitted FTF slot are read.
        assert {"v00108", "v00111", "v01071"} <= read
        # Absent heater sensors, absent sensor values and their names are not.
        assert not read & {"v00110", "v00146", "v00112", "v00119", "v01072", "v01081"}
    finally:
        await fan.stop()


async def test_optional_sensor_detection(hass: HomeAssistant) -> None:
    """Only sensors that answered a value on the first cycle get entities."""
    fan = FakeEasyControls({"v00000": "KWL EC 300W R", "v00108": "12.3", "v00111": "45.0"})
    await fan.start()
    try:
        entry = _entry(hass, fan)
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        coordinator = entry.runtime_data
        assert coordinator.optional_variables == frozenset({"v00108", "v00111"})

        await hass.config_entries.async_unload(entry.entry_id)
        await hass.async_block_till_done()
    finally:
        await fan.stop()


async def test_optional_sensor_detection_absent(
    hass: HomeAssistant, fake_fan: FakeEasyControls
) -> None:
    """The recorded fixture has no fitted optional sensors."""
    entry = _entry(hass, fake_fan)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.runtime_data.optional_variables == frozenset()


async def test_first_cycle_reads_only_the_fitted_sensor_names(hass: HomeAssistant) -> None:
    """The first cycle probes from the fast values before its slow read.

    A name answers even without a sensor (~250 ms each), so the first
    cycle's slow read asks only for the name of a fitted sensor; the
    fitted entity still carries the controller's stored name.
    """
    fan = FakeEasyControls({"v00000": "KWL EC 300W R", "v00111": "45.0", "v01071": "Living room"})
    async with fan:
        entry = _entry(hass, fan)
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        read = set(fan.read_commands)
        # The probe reads every external value slot on the first fast
        # read, but only the fitted slot's name is read in the slow read.
        assert {"v00111", "v00143", "v01071"} <= read
        assert not read & (set(EXTERNAL_SENSOR_NAME_VARIABLES) - {"v01071"})
        # The fitted sensor's entity carries the controller's name.
        humidity = _find(hass, entry.entry_id, "external_humidity_1")
        assert humidity is not None
        state = hass.states.get(humidity.entity_id)
        assert state is not None
        assert state.attributes["friendly_name"].endswith("Living room humidity")


async def test_probe_runs_on_the_next_cycle_after_a_failed_first_cycle(hass: HomeAssistant) -> None:
    """A cycle that fails before the probe must not lock the probe out.

    The probe is keyed on its own flag, not on the cycle number (the
    cycle counter increments before the read, so a failed first cycle
    would otherwise never be probed).
    """
    fan = FakeEasyControls({"v00000": "KWL EC 300W R", "v00111": "45.0", "v01071": "Living room"})
    async with fan:
        entry = _entry(hass, fan, **{CONF_SLOW_REFRESH_EVERY: 2})
        client = EasyControlsClient(fan.host, fan.port)
        device_info = await client.get_device_info()
        coordinator = HeliosCoordinator(hass, entry, client, device_info)
        try:
            fan.exception_code_once = 5
            with pytest.raises(UpdateFailed):
                await coordinator._async_update_data()  # cycle 1 fails
            assert coordinator.optional_variables == frozenset()

            fan.commands.clear()
            await coordinator._async_update_data()  # cycle 2: probes
            assert coordinator.optional_variables == frozenset({"v00111"})

            fan.commands.clear()
            await coordinator._async_update_data()  # cycle 3: slow read
            read = set(fan.read_commands)
            assert "v01071" in read
            assert not read & (set(EXTERNAL_SENSOR_NAME_VARIABLES) - {"v01071"})
        finally:
            await client.aclose()


async def test_update_failed_and_recovery(
    hass: HomeAssistant, fake_fan: FakeEasyControls, caplog: pytest.LogCaptureFixture
) -> None:
    """A fan error becomes UpdateFailed; the next success logs the recovery."""
    entry = _entry(hass, fake_fan)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    coordinator = entry.runtime_data

    fake_fan.exception_code_once = 5
    caplog.set_level(logging.INFO, logger="custom_components.helios_easycontrols.coordinator")
    with pytest.raises(UpdateFailed):
        await coordinator._async_update_data()

    await coordinator.async_refresh()
    assert coordinator.data is not None
    assert any("is back" in record.getMessage() for record in caplog.records)


async def test_targeted_refresh_rereads_only_requested(
    hass: HomeAssistant, fake_fan: FakeEasyControls
) -> None:
    """async_refresh_variables reads exactly the given names and pushes them."""
    entry = _entry(hass, fake_fan)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    coordinator = entry.runtime_data

    fake_fan.values["v00102"] = "2"
    fake_fan.commands.clear()
    await coordinator.async_refresh_variables(["v00102"])
    assert fake_fan.read_commands == ["v00102"]
    assert coordinator.data.fan_stage == 2


async def test_connection_recovery_logged_once(
    hass: HomeAssistant, fake_fan: FakeEasyControls, caplog: pytest.LogCaptureFixture
) -> None:
    """The recovery line is logged once, not on every later cycle."""
    entry = _entry(hass, fake_fan)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    coordinator = entry.runtime_data

    fake_fan.exception_code_once = 5
    caplog.set_level(logging.INFO, logger="custom_components.helios_easycontrols.coordinator")
    with pytest.raises(UpdateFailed):
        await coordinator._async_update_data()

    await coordinator.async_refresh()
    await coordinator.async_refresh()
    recoveries = [r for r in caplog.records if "is back" in r.getMessage()]
    assert len(recoveries) == 1


async def test_targeted_refresh_stores_a_missing_value(
    hass: HomeAssistant, fake_fan: FakeEasyControls
) -> None:
    """A re-read answering ``-`` (None) replaces the previous raw value.

    A targeted refresh stores what the fan answers, ``None`` included,
    exactly like a full cycle: a variable that has gone missing must not
    keep a stale value.
    """
    entry = _entry(hass, fake_fan)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    coordinator = entry.runtime_data

    previous = coordinator.data.raw["v00104"]
    assert previous is not None
    fake_fan.values["v00104"] = "-"
    await coordinator.async_refresh_variables(["v00104"])
    assert coordinator.data.raw["v00104"] is None
    await hass.async_block_till_done()
    # The outdoor temperature entity shows unknown, not the old value.
    assert _state(hass, entry.entry_id, "outdoor_temperature") == "unknown"
