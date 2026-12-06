"""Tests for the config entry diagnostics: content and redaction.

The redaction is asserted explicitly (the made-up MAC, IP address and serial
number of the test setup must not appear anywhere in the output) on top of
the snapshot, because a snapshot alone would happily freeze a leaked
identifier.
"""

from __future__ import annotations

import json
from typing import Any

from custom_components.helios_easycontrols.const import CONF_HOST, CONF_PORT
from custom_components.helios_easycontrols.diagnostics import (
    REDACT_KEYS,
    async_get_config_entry_diagnostics,
)
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry
from syrupy.assertion import SnapshotAssertion

from pyeasycontrols import Snapshot
from pyeasycontrols.testing import FakeEasyControls

#: The made-up MAC of the fixture fan (``v00002``) and the loopback address
#: of the simulated fan; both must be redacted from the diagnostics.
MAC = "00:00:5E:00:53:01"

#: A distinctive made-up serial number for the fan of the redaction tests.
#: The fixture's own serial (``00001``) is a substring of the recorded fault
#: bit string, so it cannot be searched for in the output.
SERIAL = "MADEUP-SERIAL-42"

#: What :func:`homeassistant.helpers.redact.async_redact_data` substitutes.
REDACTED = "**REDACTED**"


def _entry(hass: HomeAssistant, fan: FakeEasyControls, **options: object) -> MockConfigEntry:
    """Build a config entry with the fan's MAC as its unique id."""
    entry = MockConfigEntry(
        domain="helios_easycontrols",
        data={CONF_HOST: fan.host, CONF_PORT: fan.port},
        options=options,
        title="KWL EC 300W R",
        unique_id=MAC,
    )
    entry.add_to_hass(hass)
    return entry


def _identifiers(fan: FakeEasyControls) -> tuple[str, ...]:
    """Every string that identifies the fan or its network."""
    return (
        MAC,
        MAC.lower(),
        MAC.replace(":", "").lower(),
        fan.host,
        "127.0.0.1",  # the loopback address of the simulated fan
    )


def _mask_port(data: dict[str, Any]) -> dict[str, Any]:
    """Replace the port of the entry with a placeholder.

    The simulated fan listens on an ephemeral port that differs on every
    run, so it cannot go into a snapshot; the port is not part of what the
    diagnostics have to guarantee.
    """
    entry_data = dict(data["entry"]["data"])
    entry_data[CONF_PORT] = "?"
    return {**data, "entry": {**data["entry"], "data": entry_data}}


async def test_diagnostics_of_the_fixture_fan(
    hass: HomeAssistant, fake_fan: FakeEasyControls, snapshot: SnapshotAssertion
) -> None:
    """The diagnostics carry the entry, the device, the probe result and the raw values."""
    entry = _entry(hass, fake_fan)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED

    data = await async_get_config_entry_diagnostics(hass, entry)
    assert _mask_port(data) == snapshot

    assert {"host", "mac_address", "serial_number", "unique_id", "v00002", "v00303"} <= set(
        REDACT_KEYS
    )
    assert data["entry"]["data"][CONF_HOST] == REDACTED
    assert data["entry"]["unique_id"] == REDACTED
    assert data["device"]["mac_address"] == REDACTED
    assert data["device"]["serial_number"] == REDACTED
    assert data["device"]["model"] == "KWL EC 300W R"
    # The fixture fan fits none of the optional sensors.
    assert data["detected_optional_variables"] == []
    assert data["coordinator"]["slow_refresh_every"] == 10
    assert data["coordinator"]["last_update_success"] is True
    assert data["coordinator"]["cycles"] >= 1
    assert data["variables"]["v00104"] == "0.2"

    text = json.dumps(data, sort_keys=True)
    for identifier in _identifiers(fake_fan):
        assert identifier not in text


async def test_diagnostics_redact_the_identity_variables_of_the_snapshot(
    hass: HomeAssistant,
) -> None:
    """The MAC and the serial number are redacted wherever they appear."""
    fan = FakeEasyControls(
        {"v00000": "KWL EC 300W R", "v00002": MAC, "v00303": SERIAL, "v00108": "12.3"}
    )
    await fan.start()
    try:
        entry = _entry(hass, fan)
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        coordinator = entry.runtime_data
        # The coordinator does not read the identity variables into the
        # snapshot today (they are read once during setup); they are
        # injected here to pin that the redaction list covers them should a
        # later variable set read them.
        coordinator.async_set_updated_data(
            Snapshot.from_values({**coordinator.data.raw, "v00002": MAC, "v00303": SERIAL})
        )

        data = await async_get_config_entry_diagnostics(hass, entry)

        assert data["variables"]["v00002"] == REDACTED
        assert data["variables"]["v00303"] == REDACTED
        assert data["detected_optional_variables"] == ["v00108"]
        text = json.dumps(data, sort_keys=True)
        for identifier in (*_identifiers(fan), SERIAL):
            assert identifier not in text
    finally:
        await fan.stop()


async def test_diagnostics_list_the_fitted_optional_sensors(hass: HomeAssistant) -> None:
    """The probe result of the first refresh is part of the diagnostics."""
    fan = FakeEasyControls(
        {"v00000": "KWL EC 300W R", "v00108": "12.3", "v00111": "45.0", "v00146": "-"}
    )
    await fan.start()
    try:
        entry = _entry(hass, fan)
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

        data = await async_get_config_entry_diagnostics(hass, entry)
        assert data["detected_optional_variables"] == ["v00108", "v00111"]
    finally:
        await fan.stop()
