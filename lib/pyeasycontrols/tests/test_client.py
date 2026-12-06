"""Tests for the high-level client against the simulated fan."""

from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from pyeasycontrols import EasyControlsClient, OperatingMode
from pyeasycontrols.client import READ_MAX_ATTEMPTS
from pyeasycontrols.exceptions import (
    EasyControlsConnectionError,
    EasyControlsProtocolError,
    EasyControlsTimeoutError,
    ReadOnlyVariableError,
    UnsupportedVariableError,
    ValueOutOfRangeError,
)
from pyeasycontrols.testing import FakeEasyControls

# Values recorded from the reference device shape, made-up identifiers only.
DEVICE_VALUES = {
    "v00000": "KWL EC 300W R",
    "v00001": "04232003.hGP",
    "v00002": "00:00:5E:00:53:01",
    "v00303": "SER000001",
    "v01101": "2.26",
    "v00101": "0",
    "v00102": "3",
    "v00103": "60",
    "v00104": "0.2",
    "v00105": "18.4",
    "v00108": "-",
    "v00020": "0",
    "v00094": "0",
    "v00099": "0",
    "v00043": "17.0",
}


@pytest.fixture
async def fan():
    async with FakeEasyControls(DEVICE_VALUES, unsupported={"v00146"}) as f:
        yield f


@pytest.fixture
async def client(fan):
    async with EasyControlsClient(fan.host, fan.port) as c:
        yield c


async def test_read_value(client):
    assert await client.read("v00104") == "0.2"


async def test_read_missing_sensor_is_none(client):
    assert await client.read("v00108") is None


async def test_read_unsupported_variable(client):
    with pytest.raises(UnsupportedVariableError):
        await client.read("v00146")


async def test_read_unknown_name(client):
    with pytest.raises(UnsupportedVariableError):
        await client.read("v99999")


async def test_read_variable_without_count(client):
    # Fan voltages are catalogued without a count: never read.
    with pytest.raises(UnsupportedVariableError):
        await client.read("v00012")


async def test_read_retries_on_race(fan, client):
    # The shared request register was changed by another client: the first
    # answer carries a different variable's name, the retry succeeds.
    fan.race_next = True
    assert await client.read("v00104") == "0.2"
    assert fan.read_commands == ["v00104", "v00104"]


async def test_read_retries_exhausted(client, fan):
    fan.race_always = True
    with pytest.raises(EasyControlsProtocolError, match="did not confirm"):
        await client.read("v00104")
    assert len(fan.read_commands) == READ_MAX_ATTEMPTS


async def test_read_many_mixes_results(client, fan):
    fan.values["v00111"] = "45"
    result = await client.read_many(["v00104", "v00108", "v00146", "v00111", "v99999"])
    assert result == {
        "v00104": "0.2",
        "v00108": None,
        "v00146": None,
        "v00111": "45",
        "v99999": None,
    }


async def test_read_many_propagates_connection_errors(fan):
    await fan.stop()
    async with EasyControlsClient(fan.host, fan.port, timeout=1.0) as client:
        with pytest.raises(EasyControlsConnectionError):
            await client.read_many(["v00104"])


async def test_client_timeout_propagates(fan):
    fan.delay_next_response = 1.0
    async with EasyControlsClient(fan.host, fan.port, timeout=0.2) as client:
        with pytest.raises(EasyControlsTimeoutError):
            await client.read("v00104")


async def test_write_with_verify(client, fan):
    await client.write("v00102", 4)
    assert fan.values["v00102"] == "4"
    # The write is followed by a read-back of the same variable.
    assert fan.read_commands[-1] == "v00102"


async def test_write_bool_formats_as_digit(client, fan):
    await client.write("v00094", True)
    assert fan.values["v00094"] == "1"


async def test_write_whole_float_keeps_one_decimal(client, fan):
    await client.write("v00043", 17.0)
    assert fan.values["v00043"] == "17.0"


async def test_write_without_verify_skips_readback(client, fan):
    await client.write("v00102", 4, verify=False)
    assert fan.read_commands == []


async def test_write_verify_mismatch_raises(client, fan):
    fan.accept_writes = False  # the fan ignores the write
    with pytest.raises(EasyControlsProtocolError, match="did not confirm the write"):
        await client.write("v00102", 4)
    assert fan.values["v00102"] == "3"


async def test_write_read_only_variable(client, fan):
    with pytest.raises(ReadOnlyVariableError):
        await client.write("v00303", "whatever")
    assert fan.commands == []


async def test_write_out_of_range(client, fan):
    with pytest.raises(ValueOutOfRangeError):
        await client.write("v00102", 7)
    assert fan.commands == []


async def test_get_device_info(client):
    info = await client.get_device_info()
    assert info.model == "KWL EC 300W R"
    assert info.order_number == "04232003.hGP"
    assert info.mac_address == "00:00:5E:00:53:01"
    assert info.serial_number == "SER000001"
    assert info.software_version == "2.26"


async def test_get_device_info_without_model():
    async with FakeEasyControls({}) as srv, EasyControlsClient(srv.host, srv.port) as c:
        with pytest.raises(EasyControlsProtocolError, match="did not report its model"):
            await c.get_device_info()


async def test_set_operating_mode(client, fan):
    await client.set_operating_mode(OperatingMode.MANUAL)
    assert fan.write_commands == ["v00101=1"]


async def test_set_fan_stage_switches_to_manual(client, fan):
    await client.set_fan_stage(2)
    assert fan.write_commands == ["v00101=1", "v00102=2"]


async def test_set_fan_stage_keeps_manual_mode(client, fan):
    fan.values["v00101"] = "1"
    await client.set_fan_stage(2)
    assert fan.write_commands == ["v00102=2"]


async def test_set_fan_stage_rejects_unknown_mode(client, fan):
    fan.values["v00101"] = "x"
    with pytest.raises(EasyControlsProtocolError, match="unknown operating mode"):
        await client.set_fan_stage(2)


async def test_set_fan_stage_missing_mode_switches_to_manual(client, fan):
    fan.values["v00101"] = "-"
    await client.set_fan_stage(2)
    assert fan.write_commands == ["v00101=1", "v00102=2"]


async def test_set_fan_stage_out_of_range(client, fan):
    with pytest.raises(ValueOutOfRangeError):
        await client.set_fan_stage(9)
    assert fan.commands == []


async def test_start_party_with_settings(client, fan):
    await client.start_party(minutes=90, stage=4)
    assert fan.write_commands == ["v00091=90", "v00092=4", "v00094=1"]


async def test_start_party_bare(client, fan):
    await client.start_party()
    assert fan.write_commands == ["v00094=1"]


async def test_stop_party(client, fan):
    await client.stop_party()
    assert fan.write_commands == ["v00094=0"]


async def test_start_stop_quiet(client, fan):
    await client.start_quiet(minutes=60, stage=3)
    await client.stop_quiet()
    assert fan.write_commands == ["v00096=60", "v00097=3", "v00099=1", "v00099=0"]


async def test_set_holiday_writes_parameters_first(client, fan):
    await client.set_holiday(
        mode=1,
        start=date(2026, 6, 1),
        end=date(2026, 6, 13),
        stage=2,
        interval_hours=3,
        on_minutes=45,
    )
    assert fan.write_commands == [
        "v00603=01.06.26",
        "v00604=13.06.26",
        "v00602=2",
        "v00605=3",
        "v00606=45",
        "v00601=1",
    ]


async def test_clear_error(client, fan):
    await client.clear_error()
    assert fan.write_commands == ["v02015=1"]


async def test_sync_clock(client, fan):
    now = datetime(2026, 12, 5, 15, 49, 58, tzinfo=UTC)
    await client.sync_clock(now)
    # v00052 is read first to verify the date read-back semantically;
    # v00004 is written as dd.mm.yy (the only accepted write format),
    # v00005 as hh:mm:ss. v00006 (the automatic summer/winter time
    # changeover switch) is never written by a clock sync.
    assert fan.read_commands[0] == "v00052"
    assert fan.write_commands == ["v00004=05.12.26", "v00005=15:49:58"]


async def test_sync_clock_accepts_a_naive_datetime(client, fan):
    # The sync writes wall-clock date and time, so a naive datetime is fine.
    await client.sync_clock(datetime(2026, 12, 5, 15, 49, 58))  # noqa: DTZ001
    assert fan.write_commands == ["v00004=05.12.26", "v00005=15:49:58"]


@pytest.mark.parametrize(
    "moment",
    [
        datetime(2026, 12, 5, 15, 49, 58, tzinfo=ZoneInfo("Europe/Budapest")),  # winter
        datetime(2026, 7, 1, 12, 0, 0, tzinfo=ZoneInfo("Europe/Budapest")),  # summer
    ],
)
async def test_sync_clock_keeps_the_changeover_switch(client, fan, moment):
    # v00006 is the automatic summer/winter time changeover switch, not
    # the current season: a fan with it on keeps it after a sync in both
    # winter and summer.
    fan.values["v00006"] = "1"
    await client.sync_clock(moment)
    assert not any(command.startswith("v00006") for command in fan.write_commands)
    assert fan.values["v00006"] == "1"


async def test_sync_clock_with_device_date_format(client, fan):
    # The real device answers dates in the v00052 format (2: yyyy.mm.dd)
    # whatever was written; the literal comparison would never confirm.
    fan.values["v00052"] = "2"
    now = datetime(2026, 12, 5, 15, 49, 58, tzinfo=UTC)
    await client.sync_clock(now)
    assert fan.write_commands[0] == "v00004=05.12.26"
    # The read-back came back as 2026.12.05 and still confirmed the write.
    assert fan.values["v00004"] == "05.12.26"


async def test_sync_clock_tolerates_a_drifting_second(client, fan):
    fan.clock_step = timedelta(seconds=2)
    now = datetime(2026, 12, 5, 15, 49, 58, tzinfo=UTC)
    await client.sync_clock(now)
    assert "v00005=15:49:58" in fan.write_commands


async def test_sync_clock_rejects_drift_beyond_tolerance(client, fan):
    fan.clock_step = timedelta(seconds=3)
    now = datetime(2026, 12, 5, 15, 49, 58, tzinfo=UTC)
    with pytest.raises(EasyControlsProtocolError, match="did not confirm the write of v00005"):
        await client.sync_clock(now)


async def test_set_holiday_uses_the_device_date_format(client, fan):
    # v00603/v00604 are "date per v00052" for read and write: with format 2
    # the dates go on the wire as yyyy.mm.dd.
    fan.values["v00052"] = "2"
    await client.set_holiday(
        mode=1,
        start=date(2026, 6, 1),
        end=date(2026, 6, 13),
        stage=2,
        interval_hours=3,
        on_minutes=45,
    )
    assert fan.write_commands[:2] == ["v00603=2026.06.01", "v00604=2026.06.13"]
    assert fan.write_commands[2:] == ["v00602=2", "v00605=3", "v00606=45", "v00601=1"]


async def test_sync_clock_falls_back_when_date_format_unreadable(client, fan):
    # Unsupported (all-NUL answer), garbage and unknown v00052 values all
    # fall back to the default format instead of failing the clock sync.
    now = datetime(2026, 12, 5, 15, 49, 58, tzinfo=UTC)
    for raw_format in (None, "x", "9"):
        fan.values["v00052"] = raw_format
        await client.sync_clock(now)
    assert fan.write_commands == ["v00004=05.12.26", "v00005=15:49:58"] * 3


async def test_client_host_port(client, fan):
    assert client.host == fan.host
    assert client.port == fan.port
