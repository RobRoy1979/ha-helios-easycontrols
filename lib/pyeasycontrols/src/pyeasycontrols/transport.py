"""Asyncio Modbus-TCP transport for the easyControls controller.

The fan exposes a single shared request register (holding registers starting
at PDU address 1) that every Modbus client uses; requests must therefore be
strictly sequential: one TCP connection, one outstanding request at a time,
serialised with an :class:`asyncio.Lock`. Every request has a time limit, the
Modbus transaction identifier of the answer is verified, and after a network
problem the next request reconnects automatically.

Only the two function codes the easyControls gateway implements are used:
FC03 (read holding registers) and FC16 (write multiple registers).
"""

from __future__ import annotations

import asyncio
import itertools
import logging
import struct
from typing import TYPE_CHECKING, Self

from .exceptions import (
    EasyControlsConnectionError,
    EasyControlsProtocolError,
    EasyControlsTimeoutError,
)

if TYPE_CHECKING:
    from types import TracebackType

_LOGGER = logging.getLogger(__name__)

#: Default per-request time limit in seconds. The device needs ~250 ms per
#: variable and occasionally 500-720 ms; 3 s leaves room for slow answers.
DEFAULT_TIMEOUT = 3.0

#: easyControls unit identifier on the Modbus-TCP gateway.
DEFAULT_UNIT_ID = 180

_FC_READ_HOLDING = 3
_FC_WRITE_MULTIPLE = 16

# MBAP header: transaction id, protocol id (always 0), length, unit id.
_MBAP_HEADER = struct.Struct(">HHHB")
_MBAP_HEADER_LEN = _MBAP_HEADER.size


class ModbusTransport:
    """Serialised Modbus-TCP connection to one fan.

    All requests go through a single connection guarded by a lock. The
    connection is opened lazily on the first request and re-opened after a
    network failure, so callers do not have to manage connection state.
    """

    def __init__(
        self,
        host: str,
        port: int,
        *,
        timeout: float = DEFAULT_TIMEOUT,
        unit_id: int = DEFAULT_UNIT_ID,
    ) -> None:
        """Configure the endpoint; no connection is made yet."""
        self._host = host
        self._port = port
        self._timeout = timeout
        self._unit_id = unit_id
        self._lock = asyncio.Lock()
        self._reader: asyncio.StreamReader | None = None
        self._writer: asyncio.StreamWriter | None = None
        self._transactions = itertools.count(1)

    @property
    def host(self) -> str:
        """The fan's host name or address."""
        return self._host

    @property
    def port(self) -> int:
        """The fan's Modbus-TCP port."""
        return self._port

    async def read_registers(self, address: int, count: int) -> bytes:
        """Read ``count`` holding registers with FC03 and return the data."""
        pdu = struct.pack(">BHH", _FC_READ_HOLDING, address, count)
        return await self._request(pdu, expected_function=_FC_READ_HOLDING)

    async def write_registers(self, address: int, data: bytes) -> None:
        """Write ``data`` (big-endian register bytes) with FC16."""
        if len(data) % 2 != 0:
            msg = f"Modbus-TCP payloads must be a whole number of bytes, got {len(data)}"
            raise EasyControlsProtocolError(msg)
        count = len(data) // 2
        pdu = struct.pack(">BHHB", _FC_WRITE_MULTIPLE, address, count, len(data)) + data
        await self._request(pdu, expected_function=_FC_WRITE_MULTIPLE)

    async def aclose(self) -> None:
        """Close the connection; the next request would open a new one."""
        async with self._lock:
            self._disconnect()

    async def __aenter__(self) -> Self:
        """Return the transport itself."""
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        """Close the connection on the way out."""
        await self.aclose()

    async def _request(self, pdu: bytes, *, expected_function: int) -> bytes:
        """Send one request and return the answer payload."""
        async with self._lock:
            return await self._request_unlocked(pdu, expected_function=expected_function)

    async def _request_unlocked(self, pdu: bytes, *, expected_function: int) -> bytes:
        transaction = next(self._transactions) & 0xFFFF
        frame = _MBAP_HEADER.pack(transaction, 0, len(pdu) + 1, self._unit_id) + pdu
        try:
            async with asyncio.timeout(self._timeout):
                reader, writer = await self._connect()
                writer.write(frame)
                await writer.drain()
                header = await reader.readexactly(_MBAP_HEADER_LEN)
                answer_tid, protocol_id, length, _unit_id = _MBAP_HEADER.unpack(header)
                if protocol_id != 0:
                    msg = f"The fan answered with Modbus protocol id {protocol_id}, expected 0"
                    raise EasyControlsProtocolError(msg)
                if answer_tid != transaction:
                    msg = (
                        "The fan answered transaction "
                        f"{answer_tid} but we sent {transaction}; the connection "
                        "state is unclear and has been dropped"
                    )
                    raise EasyControlsProtocolError(msg)
                body = await reader.readexactly(length - 1)
        except TimeoutError as exc:
            # asyncio.timeout cancels with the builtin TimeoutError, which is
            # an OSError subclass; handle it before the OSError branch. The
            # pending answer would desynchronise the stream, so drop it.
            self._disconnect()
            raise EasyControlsTimeoutError(self._host) from exc
        except (OSError, EOFError) as exc:
            self._disconnect()
            reason = str(exc) or type(exc).__name__
            raise EasyControlsConnectionError(self._host, self._port, reason) from exc
        return self._parse_body(body, expected_function=expected_function)

    @staticmethod
    def _parse_body(body: bytes, *, expected_function: int) -> bytes:
        """Validate an answer PDU and return its data portion."""
        if not body:
            msg = "The fan answered with an empty Modbus frame"
            raise EasyControlsProtocolError(msg)
        function = body[0]
        if function & 0x80:
            code = body[1] if len(body) > 1 else None
            msg = f"The fan rejected the request with Modbus exception code {code}"
            raise EasyControlsProtocolError(msg, code=code)
        if function != expected_function:
            msg = (
                f"The fan answered function code {function} but function code "
                f"{expected_function} was requested"
            )
            raise EasyControlsProtocolError(msg)
        if function == _FC_READ_HOLDING:
            byte_count = body[1] if len(body) > 1 else 0
            data = body[2 : 2 + byte_count]
            if len(data) != byte_count:
                msg = f"The fan announced {byte_count} data bytes but sent {len(data)}"
                raise EasyControlsProtocolError(msg)
            return data
        return b""

    async def _connect(self) -> tuple[asyncio.StreamReader, asyncio.StreamWriter]:
        """Return the open connection, opening (or re-opening) it if needed."""
        if self._reader is not None and self._writer is not None and not self._writer.is_closing():
            return self._reader, self._writer
        try:
            self._reader, self._writer = await asyncio.open_connection(self._host, self._port)
        except OSError as exc:
            self._disconnect()
            reason = str(exc) or type(exc).__name__
            raise EasyControlsConnectionError(self._host, self._port, reason) from exc
        _LOGGER.debug("Connected to the fan at %s:%s", self._host, self._port)
        return self._reader, self._writer

    def _disconnect(self) -> None:
        """Drop the current connection without raising."""
        if self._writer is not None:
            self._writer.close()
        self._reader = None
        self._writer = None
