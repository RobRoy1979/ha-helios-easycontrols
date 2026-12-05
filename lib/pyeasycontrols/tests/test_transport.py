"""Tests for the Modbus-TCP transport against the simulated fan."""

import asyncio

import pytest

from pyeasycontrols import ModbusTransport
from pyeasycontrols.exceptions import (
    EasyControlsConnectionError,
    EasyControlsProtocolError,
    EasyControlsTimeoutError,
)
from pyeasycontrols.protocol import encode_name_request
from pyeasycontrols.testing import FakeEasyControls

VALUES = {"v00104": "0.2", "v00105": "18.4"}


@pytest.fixture
async def fan():
    async with FakeEasyControls(VALUES) as f:
        yield f


@pytest.fixture
async def transport(fan):
    t = ModbusTransport(fan.host, fan.port, timeout=2.0)
    yield t
    await t.aclose()


async def _select_and_read(t: ModbusTransport, name: str, count: int) -> bytes:
    await t.write_registers(1, encode_name_request(name))
    return await t.read_registers(1, count)


async def test_read_registers_returns_payload(transport, fan):
    # v00104 occupies 8 registers; reading fewer would truncate the answer.
    data = await _select_and_read(transport, "v00104", 8)
    assert data.startswith(b"v00104=0.2")
    assert fan.read_commands == ["v00104"]


async def test_write_registers_records_command(transport, fan):
    await transport.write_registers(1, b"v00102\x00\x00\x00\x00")
    assert fan.commands == ["v00102"]


async def test_write_registers_with_value(transport, fan):
    payload = b"v00104=5.0\x00"
    payload += b"\x00" * (-len(payload) % 2)
    await transport.write_registers(1, payload)
    assert fan.commands == ["v00104=5.0"]
    assert fan.values["v00104"] == "5.0"


async def test_odd_payload_is_rejected(transport):
    with pytest.raises(EasyControlsProtocolError):
        await transport.write_registers(1, b"abc")


async def test_exception_response_maps_to_protocol_error(transport, fan):
    fan.exception_code_once = 2
    with pytest.raises(EasyControlsProtocolError) as excinfo:
        await _select_and_read(transport, "v00104", 4)
    assert excinfo.value.code == 2


async def test_transaction_mismatch_is_rejected(transport, fan):
    fan.bad_transaction_once = True
    with pytest.raises(EasyControlsProtocolError, match="transaction"):
        await _select_and_read(transport, "v00104", 4)


async def test_wrong_protocol_id_is_rejected(transport, fan):
    fan.bad_protocol_once = True
    with pytest.raises(EasyControlsProtocolError, match="protocol id"):
        await _select_and_read(transport, "v00104", 4)


async def test_wrong_function_code_is_rejected(transport, fan):
    fan.wrong_function_once = True
    with pytest.raises(EasyControlsProtocolError, match="function code"):
        await _select_and_read(transport, "v00104", 4)


async def test_short_answer_is_rejected(transport, fan):
    fan.short_answer_once = True
    with pytest.raises(EasyControlsProtocolError, match="announced"):
        await _select_and_read(transport, "v00104", 4)


async def test_empty_frame_is_rejected(transport, fan):
    fan.empty_answer_once = True
    with pytest.raises(EasyControlsProtocolError, match="empty"):
        await _select_and_read(transport, "v00104", 4)


async def test_timeout_then_reconnect(fan):
    t = ModbusTransport(fan.host, fan.port, timeout=0.2)
    fan.delay_next_response = 1.0
    with pytest.raises(EasyControlsTimeoutError):
        await _select_and_read(t, "v00104", 8)
    # The dropped connection must not poison the next request.
    data = await _select_and_read(t, "v00105", 8)
    assert data.startswith(b"v00105=18.4")
    await t.aclose()


async def test_connection_refused(fan):
    port = fan.port
    await fan.stop()
    t = ModbusTransport(fan.host, port, timeout=1.0)
    with pytest.raises(EasyControlsConnectionError):
        await t.read_registers(1, 4)
    await t.aclose()


async def test_dropped_connection_then_reconnect(transport, fan):
    await _select_and_read(transport, "v00104", 8)
    fan.drop_connection = True
    await _select_and_read(transport, "v00104", 8)  # answered, then the fan hangs up
    with pytest.raises(EasyControlsConnectionError):
        await _select_and_read(transport, "v00104", 8)
    # Reconnect happens automatically on the following request.
    data = await _select_and_read(transport, "v00105", 8)
    assert data.startswith(b"v00105=18.4")
    assert fan.connection_count == 2


async def test_requests_are_serialised_on_one_connection(transport, fan):
    results = await asyncio.gather(transport.read_registers(1, 4), transport.read_registers(1, 4))
    assert all(data == results[0] for data in results)
    assert fan.connection_count == 1


async def test_context_manager_closes(transport):
    async with transport as t:
        await _select_and_read(t, "v00104", 4)
    assert transport._writer is None


async def test_host_port_properties(transport, fan):
    assert transport.host == fan.host
    assert transport.port == fan.port
