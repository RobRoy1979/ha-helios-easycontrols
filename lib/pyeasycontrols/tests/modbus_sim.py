"""Minimal Modbus-TCP test server for the pyeasycontrols tests.

It is not the full simulator (``pyeasycontrols.testing.FakeEasyControls``
comes in the next step): it implements just enough of the easyControls
gateway to exercise the transport, the protocol and the client:

* the shared request register: an FC16 with a bare variable name selects the
  variable, the next FC03 answers ``name=value``; an FC16 with ``name=value``
  stores the value (when ``echo_writes`` is on) and the next FC03 echoes it;
* values not in the mapping answer ``-`` (sensor not fitted); names in
  ``unsupported`` answer with an all-NUL block;
* one-shot fault injection: wrong answer name, wrong transaction id, wrong
  protocol id, Modbus exception response, delayed answer, connection drop.

All recorded FC16 payloads (read commands and writes) end up in
:data:`ModbusTestServer.commands` for the assertions.
"""

from __future__ import annotations

import asyncio
import struct

_MBAP = struct.Struct(">HHHB")

FC_READ = 3
FC_WRITE = 16


def _pad(data: bytes, size: int) -> bytes:
    """Pad or truncate ``data`` with NUL bytes to exactly ``size`` bytes."""
    if len(data) >= size:
        return data[:size]
    return data + b"\x00" * (size - len(data))


class ModbusTestServer:
    """A tiny easyControls-like Modbus-TCP server bound to 127.0.0.1."""

    def __init__(
        self,
        values: dict[str, str] | None = None,
        *,
        unsupported: frozenset[str] | set[str] | None = None,
    ) -> None:
        """Start with the given variable values; ``None`` values read as ``-``."""
        self.values: dict[str, str] = dict(values or {})
        self.unsupported: set[str] = set(unsupported or ())
        #: Every FC16 payload text, read commands (``v00104``) and writes
        #: (``v00102=3``) in arrival order.
        self.commands: list[str] = []
        # --- fault injection (one-shot unless the name says otherwise) ---
        self.wrong_name_once = False
        self.wrong_name_always = False
        self.bad_transaction_once = False
        self.bad_protocol_once = False
        self.exception_code_once: int | None = None
        self.delay_next_response = 0.0
        self.drop_connection = False
        self.answer_wrong_function_once = False
        self.short_answer_once = False
        self.empty_answer_once = False
        #: How many client connections were accepted so far.
        self.connection_count = 0
        #: When False the fan ignores writes: FC03 answers with the stored
        #: value instead of echoing the written string.
        self.echo_writes = True
        self._server: asyncio.Server | None = None
        self._tasks: set[asyncio.Task[None]] = set()
        self.port = 0

    @property
    def host(self) -> str:
        """The address the server listens on."""
        return "127.0.0.1"

    @property
    def read_commands(self) -> list[str]:
        """The recorded FC16 payloads without ``=`` (read commands)."""
        return [command for command in self.commands if "=" not in command]

    @property
    def write_commands(self) -> list[str]:
        """The recorded FC16 payloads with ``=`` (writes)."""
        return [command for command in self.commands if "=" in command]

    async def start(self) -> None:
        """Bind an ephemeral port and start accepting connections."""
        self._server = await asyncio.start_server(self._handle, "127.0.0.1", 0)
        sockets = self._server.sockets
        assert sockets is not None
        self.port = sockets[0].getsockname()[1]

    async def stop(self) -> None:
        """Stop the server and cancel the open connection handlers.

        The handlers are cancelled before ``wait_closed``: an open client
        connection would otherwise keep its handler blocked on a read and
        ``wait_closed`` would never return.
        """
        if self._server is not None:
            self._server.close()
        for task in list(self._tasks):
            task.cancel()
        if self._tasks:
            await asyncio.gather(*self._tasks, return_exceptions=True)
        if self._server is not None:
            await self._server.wait_closed()
            self._server = None
        self._tasks.clear()

    async def _handle(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        task = asyncio.current_task()
        assert task is not None
        self._tasks.add(task)
        self.connection_count += 1
        try:
            while True:
                header = await reader.readexactly(_MBAP.size)
                tid, _protocol_id, length, unit = _MBAP.unpack(header)
                body = await reader.readexactly(length - 1)
                answer_tid, answer_protocol, pdu = await self._respond(body, tid)
                frame = _MBAP.pack(answer_tid, answer_protocol, len(pdu) + 1, unit) + pdu
                writer.write(frame)
                await writer.drain()
                # Drop only after a read answer, so a complete FC16+FC03
                # transaction finishes before the fan "hangs up".
                if self.drop_connection and body[0] == FC_READ:
                    self.drop_connection = False
                    break
        except EOFError, ConnectionError, asyncio.IncompleteReadError:
            pass
        finally:
            writer.close()
            self._tasks.discard(task)

    async def _respond(self, body: bytes, tid: int) -> tuple[int, int, bytes]:
        """Build the answer PDU for a request PDU; returns (tid, protocol, pdu)."""
        function = body[0]
        if self.delay_next_response:
            delay = self.delay_next_response
            self.delay_next_response = 0.0
            await asyncio.sleep(delay)
        if self.exception_code_once is not None:
            code = self.exception_code_once
            self.exception_code_once = None
            return tid, 0, bytes([function | 0x80, code])
        if self.empty_answer_once:
            self.empty_answer_once = False
            return tid, 0, b""
        if function == FC_WRITE:
            pdu = self._handle_write(body)
        elif function == FC_READ:
            pdu = self._handle_read(body)
        else:
            pdu = bytes([function | 0x80, 0x04])  # illegal function code
        if self.answer_wrong_function_once:
            self.answer_wrong_function_once = False
            other = FC_READ if function == FC_WRITE else FC_WRITE
            pdu = bytes([other]) + pdu[1:]
        if self.short_answer_once and function == FC_READ and len(pdu) > 2:
            self.short_answer_once = False
            pdu = bytes([pdu[0], pdu[1]]) + pdu[2:-1]
        answer_tid = tid
        if self.bad_transaction_once:
            self.bad_transaction_once = False
            answer_tid = (tid + 1) & 0xFFFF
        protocol_id = 0
        if self.bad_protocol_once:
            self.bad_protocol_once = False
            protocol_id = 1
        return answer_tid, protocol_id, pdu

    def _handle_write(self, body: bytes) -> bytes:
        byte_count = body[5]
        data = body[6 : 6 + byte_count]
        text = data.split(b"\x00")[0].decode("ascii", errors="replace")
        self.commands.append(text)
        if "=" in text:
            name, value = text.split("=", 1)
            if self.echo_writes:
                self.values[name] = value
        return bytes([FC_WRITE]) + body[1:5]

    def _handle_read(self, body: bytes) -> bytes:
        quantity = struct.unpack(">H", body[3:5])[0]
        if self.wrong_name_once or self.wrong_name_always:
            self.wrong_name_once = False
            answer = "v99999=0"
        elif not self.commands:
            answer = ""
        else:
            last = self.commands[-1]
            if "=" in last:
                name = last.split("=", 1)[0]
                answer = last if self.echo_writes else f"{name}={self.values.get(name, '-')}"
            elif last in self.unsupported:
                answer = ""
            else:
                answer = f"{last}={self.values.get(last, '-')}"
        data = _pad(answer.encode("ascii") + b"\x00", quantity * 2)
        return bytes([FC_READ, len(data)]) + data
