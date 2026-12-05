"""Tests for the high-level client against the minimal test server."""

from datetime import date, datetime

import pytest

from modbus_sim import ModbusTestServer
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
async def server():
    srv = ModbusTestServer(DEVICE_VALUES, unsupported={"v00146"})
    await srv.start()
    yield srv
    await srv.stop()


@pytest.fixture
async def client(server):
    async with EasyControlsClient(server.host, server.port) as c:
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


async def test_read_retries_on_wrong_name(client, server):
    server.wrong_name_once = True
    assert await client.read("v00104") == "0.2"
    assert server.read_commands == ["v00104", "v00104"]


async def test_read_retries_exhausted(client, server):
    server.wrong_name_always = True
    with pytest.raises(EasyControlsProtocolError, match="did not confirm"):
        await client.read("v00104")
    assert len(server.read_commands) == READ_MAX_ATTEMPTS


async def test_read_many_mixes_results(client, server):
    server.values["v00111"] = "45"
    result = await client.read_many(["v00104", "v00108", "v00146", "v00111", "v99999"])
    assert result == {
        "v00104": "0.2",
        "v00108": None,
        "v00146": None,
        "v00111": "45",
        "v99999": None,
    }


async def test_read_many_propagates_connection_errors(server):
    await server.stop()
    async with EasyControlsClient(server.host, server.port, timeout=1.0) as client:
        with pytest.raises(EasyControlsConnectionError):
            await client.read_many(["v00104"])


async def test_client_timeout_propagates(server):
    server.delay_next_response = 1.0
    async with EasyControlsClient(server.host, server.port, timeout=0.2) as client:
        with pytest.raises(EasyControlsTimeoutError):
            await client.read("v00104")


async def test_write_with_verify(client, server):
    await client.write("v00102", 4)
    assert server.values["v00102"] == "4"
    # The write is followed by a read-back of the same variable.
    assert server.read_commands[-1] == "v00102"


async def test_write_bool_formats_as_digit(client, server):
    await client.write("v00094", True)
    assert server.values["v00094"] == "1"


async def test_write_whole_float_keeps_one_decimal(client, server):
    await client.write("v00043", 17.0)
    assert server.values["v00043"] == "17.0"


async def test_write_without_verify_skips_readback(client, server):
    await client.write("v00102", 4, verify=False)
    assert server.read_commands == []


async def test_write_verify_mismatch_raises(client, server):
    server.echo_writes = False  # the fan ignores the write
    with pytest.raises(EasyControlsProtocolError, match="did not confirm the write"):
        await client.write("v00102", 4)
    assert server.values["v00102"] == "3"


async def test_write_read_only_variable(client, server):
    with pytest.raises(ReadOnlyVariableError):
        await client.write("v00303", "whatever")
    assert server.commands == []


async def test_write_out_of_range(client, server):
    with pytest.raises(ValueOutOfRangeError):
        await client.write("v00102", 7)
    assert server.commands == []


async def test_get_device_info(client):
    info = await client.get_device_info()
    assert info.model == "KWL EC 300W R"
    assert info.order_number == "04232003.hGP"
    assert info.mac_address == "00:00:5E:00:53:01"
    assert info.serial_number == "SER000001"
    assert info.software_version == "2.26"


async def test_get_device_info_without_model():
    srv = ModbusTestServer({})
    await srv.start()
    try:
        async with EasyControlsClient(srv.host, srv.port) as c:
            with pytest.raises(EasyControlsProtocolError, match="did not report its model"):
                await c.get_device_info()
    finally:
        await srv.stop()


async def test_set_operating_mode(client, server):
    await client.set_operating_mode(OperatingMode.MANUAL)
    assert server.write_commands == ["v00101=1"]


async def test_set_fan_stage_switches_to_manual(client, server):
    await client.set_fan_stage(2)
    assert server.write_commands == ["v00101=1", "v00102=2"]


async def test_set_fan_stage_keeps_manual_mode(client, server):
    server.values["v00101"] = "1"
    await client.set_fan_stage(2)
    assert server.write_commands == ["v00102=2"]


async def test_set_fan_stage_rejects_unknown_mode(client, server):
    server.values["v00101"] = "x"
    with pytest.raises(EasyControlsProtocolError, match="unknown operating mode"):
        await client.set_fan_stage(2)


async def test_set_fan_stage_missing_mode_switches_to_manual(client, server):
    server.values["v00101"] = "-"
    await client.set_fan_stage(2)
    assert server.write_commands == ["v00101=1", "v00102=2"]


async def test_set_fan_stage_out_of_range(client, server):
    with pytest.raises(ValueOutOfRangeError):
        await client.set_fan_stage(9)
    assert server.commands == []


async def test_start_party_with_settings(client, server):
    await client.start_party(minutes=90, stage=4)
    assert server.write_commands == ["v00091=90", "v00092=4", "v00094=1"]


async def test_start_party_bare(client, server):
    await client.start_party()
    assert server.write_commands == ["v00094=1"]


async def test_stop_party(client, server):
    await client.stop_party()
    assert server.write_commands == ["v00094=0"]


async def test_start_stop_quiet(client, server):
    await client.start_quiet(minutes=60, stage=3)
    await client.stop_quiet()
    assert server.write_commands == ["v00096=60", "v00097=3", "v00099=1", "v00099=0"]


async def test_set_holiday_writes_parameters_first(client, server):
    await client.set_holiday(
        mode=1,
        start=date(2026, 6, 1),
        end=date(2026, 6, 13),
        stage=2,
        interval_hours=3,
        on_minutes=45,
    )
    assert server.write_commands == [
        "v00603=01.06.26",
        "v00604=13.06.26",
        "v00602=2",
        "v00605=3",
        "v00606=45",
        "v00601=1",
    ]


async def test_clear_error(client, server):
    await client.clear_error()
    assert server.write_commands == ["v02015=1"]


async def test_sync_clock(client, server):
    # The controller clock is naive local time, so the tzinfo is irrelevant.
    await client.sync_clock(datetime(2026, 12, 5, 15, 49, 58))  # noqa: DTZ001
    assert server.write_commands == ["v00004=05.12.26", "v00005=15:49:58"]


async def test_client_host_port(client, server):
    assert client.host == server.host
    assert client.port == server.port
