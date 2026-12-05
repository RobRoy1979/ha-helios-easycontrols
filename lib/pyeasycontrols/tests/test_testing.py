"""Tests for the FakeEasyControls simulator itself.

The fault-injection behaviours are exercised through the transport in
``test_transport.py``; these tests pin the device emulation: the shared
request register, unsupported and missing values, the manual-mode side
effect of a stage write, the race answer and the fixture loading.
"""

import asyncio
import struct
from pathlib import Path

import pytest

from pyeasycontrols import EasyControlsClient, ModbusTransport
from pyeasycontrols.exceptions import (
    EasyControlsConnectionError,
    EasyControlsProtocolError,
    UnsupportedVariableError,
)
from pyeasycontrols.protocol import encode_name_request, encode_value_request
from pyeasycontrols.testing import FakeEasyControls

FIXTURE_PATH = Path(__file__).resolve().parents[3] / "tests" / "fixtures" / "kwl_ec_300w_r.json"


@pytest.fixture
async def fan():
    async with FakeEasyControls(
        {"v00101": "0", "v00102": "3", "v00104": "0.2", "v00108": "-"}, unsupported={"v00146"}
    ) as f:
        yield f


@pytest.fixture
async def client(fan):
    async with EasyControlsClient(fan.host, fan.port) as c:
        yield c


async def test_fixture_loads_recorded_values():
    async with (
        FakeEasyControls.from_fixture(FIXTURE_PATH) as srv,
        EasyControlsClient(srv.host, srv.port) as client,
    ):
        assert await client.read("v00104") == "0.2"
        # Recorded as "-": the sensor is not fitted.
        assert await client.read("v00108") is None
        # Recorded as null: the firmware does not support it.
        with pytest.raises(UnsupportedVariableError):
            await client.read("v01120")


async def test_unknown_variable_answers_dash(client):
    assert await client.read("v00348") is None


async def test_unsupported_variable_answers_empty_block(client):
    with pytest.raises(UnsupportedVariableError):
        await client.read("v00146")


async def test_write_is_stored_and_read_back(fan, client):
    await client.write("v00102", 2, verify=False)
    assert fan.values["v00102"] == "2"
    assert await client.read("v00102") == "2"


async def test_read_right_after_write_echoes_the_written_string(fan):
    # Like the device: reading the request register right after an FC16 write
    # returns the written string, not the stored value.
    async with ModbusTransport(fan.host, fan.port) as transport:
        await transport.write_registers(1, encode_value_request("v00102", "2", 5))
        data = await transport.read_registers(1, 8)
    assert data.startswith(b"v00102=2")


async def test_stage_write_switches_the_fan_to_manual(client):
    # The device sets v00101 to 1 when the fan stage is written.
    await client.write("v00102", 2, verify=False)
    assert await client.read("v00101") == "1"


async def test_ignored_write_does_not_switch_the_mode(fan, client):
    fan.accept_writes = False
    await client.write("v00102", 2, verify=False)
    assert await client.read("v00101") == "0"


async def test_race_answers_with_another_variable(fan, client):
    fan.race_variable = "v00105"
    fan.race_next = True
    # The client retries after the mismatched answer and gets the real value.
    assert await client.read("v00104") == "0.2"
    assert fan.read_commands == ["v00104", "v00104"]


async def test_commands_log(fan, client):
    await client.read("v00104")
    await client.write("v00102", 2, verify=False)
    assert fan.commands == ["v00104", "v00102=2"]
    assert fan.read_commands == ["v00104"]
    assert fan.write_commands == ["v00102=2"]


async def test_select_request_is_nul_terminated(fan):
    # A bare name request pads to whole registers; the fan answers the name.
    async with ModbusTransport(fan.host, fan.port) as transport:
        await transport.write_registers(1, encode_name_request("v00104"))
        data = await transport.read_registers(1, 8)
    assert data.startswith(b"v00104=0.2")


async def test_write_verify_against_ignored_write(fan, client):
    fan.accept_writes = False
    with pytest.raises(EasyControlsProtocolError, match="did not confirm"):
        await client.write("v00102", 2)


async def test_unsupported_function_code_answers_exception(fan):
    # The library only sends FC03/FC16; a raw frame with another function
    # code must get a Modbus exception response, like the gateway does.
    reader, writer = await asyncio.open_connection(fan.host, fan.port)
    pdu = bytes([4, 0x00, 0x01, 0x00, 0x01])  # FC04 read input registers
    frame = struct.pack(">HHHB", 1, 0, len(pdu) + 1, 180) + pdu
    writer.write(frame)
    await writer.drain()
    header = await reader.readexactly(7)
    answer_tid, _protocol, length, _unit = struct.unpack(">HHHB", header)
    body = await reader.readexactly(length - 1)
    writer.close()
    assert answer_tid == 1
    assert body == bytes([4 | 0x80, 4])


async def test_connection_refused_after_stop(fan):
    port = fan.port
    await fan.stop()
    async with EasyControlsClient(fan.host, port, timeout=1.0) as client:
        with pytest.raises(EasyControlsConnectionError):
            await client.read("v00104")


async def test_context_manager_tracks_connections(fan, client):
    await client.read("v00104")
    assert fan.connection_count == 1
