"""Simulated easyControls controller for tests and development.

:class:`FakeEasyControls` is an asyncio Modbus-TCP server that behaves like
the easyControls 2.x gateway of a Helios KWL fan:

* a shared request register: an FC16 with a bare variable name selects the
  variable and the next FC03 answers ``vNNNNN=value``; an FC16 with
  ``name=value`` stores the value and the next FC03 echoes the written
  string, exactly like the real device (reading address 1 right after a
  write returns the written string);
* values stored as ``None`` (or listed in ``unsupported``) answer with an
  all-NUL register block ("variable not supported by the firmware");
  unknown names and stored ``-`` values answer ``vNNNNN=-``;
* writes are accepted unconditionally - the simulator does not enforce the
  catalog's writable flags or value ranges, because the real device does
  not either (that is the library's job);
* writing the fan stage (``v00102``) switches the operating mode
  (``v00101``) to manual when it is automatic, like the device does;
* the date variables (``v00004``, ``v00603``, ``v00604``) are answered in
  the format selected by the stored ``v00052`` value, whatever format was
  written, and :attr:`clock_step` can advance the simulated controller
  time (``v00005``) between a write and its read-back;
* fault injection covers the misbehaviours seen on the shared request
  register and on slow networks: delayed answers, dropped connections,
  Modbus exception responses, answers carrying another variable's name
  (the shared-register race), short and empty frames, wrong transaction
  ids and protocol ids.

Every FC16 payload (read commands ``v00104`` and writes ``v00102=3``) is
recorded in :attr:`commands` in arrival order, for assertions on the exact
request sequence.

The server binds to ``127.0.0.1`` on an ephemeral port; use
:attr:`host` and :attr:`port` to point a client at it.
"""

from __future__ import annotations

import asyncio
import json
import struct
from datetime import datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING, Self

from .protocol import DATE_FORMAT_STRFTIME, DEFAULT_DATE_FORMAT, parse_date

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping

_MBAP = struct.Struct(">HHHB")

FC_READ = 3
FC_WRITE = 16

#: A read answer PDU is function code + byte count + at least one data byte.
_MIN_READ_PDU_LEN = 3

#: Variable the simulator switches to manual mode when the fan stage is
#: written while the mode is automatic (the device sets ``v00101`` to 1).
_STAGE_VARIABLE = "v00102"
_MODE_VARIABLE = "v00101"

#: Date variables the simulator answers in the format selected by ``v00052``,
#: whatever format was written (measured on the real device).
_DATE_VARIABLES = ("v00004", "v00603", "v00604")

#: The controller time variable, advanced by :attr:`clock_step` on read.
_TIME_VARIABLE = "v00005"


def _pad(data: bytes, size: int) -> bytes:
    """Pad or truncate ``data`` with NUL bytes to exactly ``size`` bytes."""
    if len(data) >= size:
        return data[:size]
    return data + b"\x00" * (size - len(data))


class FakeEasyControls:
    """A simulated easyControls controller bound to ``127.0.0.1``.

    Start with the values a real fan would report (for example from a
    recorded fixture via :meth:`from_fixture`)::

        async with FakeEasyControls.from_fixture("kwl_ec_300w_r.json") as fan:
            client = EasyControlsClient(fan.host, fan.port)
    """

    def __init__(
        self, values: Mapping[str, str | None] | None = None, *, unsupported: Iterable[str] = ()
    ) -> None:
        """Start with the given variable values.

        ``values`` maps variable names to their ASCII value; a ``None`` value
        marks the variable as not supported by the firmware (all-NUL answer).
        ``unsupported`` lists further names to answer with an empty block.
        Names that are neither stored nor unsupported answer ``-`` (value not
        available), like the device does for sensors that are not fitted.
        """
        self.values: dict[str, str | None] = dict(values or {})
        for name in unsupported:
            self.values[name] = None
        #: Every FC16 payload text, read commands (``v00104``) and writes
        #: (``v00102=3``) in arrival order.
        self.commands: list[str] = []
        # --- fault injection (one-shot unless the name says otherwise) ---
        #: Answer the next read with another variable's name (the race on the
        #: shared request register: another client changed it in between).
        self.race_next = False
        #: Keep answering reads with another variable's name (until reset).
        self.race_always = False
        #: The variable name the race answers with.
        self.race_variable = "v99999"
        #: Sleep this long before the next answer, once.
        self.delay_next_response = 0.0
        #: Hang up the connection after answering the next FC03, once.
        self.drop_connection = False
        #: Answer the next request with a Modbus exception, once.
        self.exception_code_once: int | None = None
        #: Answer the next request with a mismatched transaction id, once.
        self.bad_transaction_once = False
        #: Answer the next request with protocol id 1 instead of 0, once.
        self.bad_protocol_once = False
        #: Answer the next request with the other function code, once.
        self.wrong_function_once = False
        #: Truncate the data of the next read answer by one byte, once.
        self.short_answer_once = False
        #: Answer the next request with an empty Modbus frame, once.
        self.empty_answer_once = False
        #: When False the fan ignores writes: FC03 answers with the stored
        #: value instead of echoing the written string.
        self.accept_writes = True
        #: Test hook: advances the simulated controller time (``v00005``) by
        #: this much on every read answer, reproducing a second passing
        #: between a time write and its read-back. Zero by default.
        self.clock_step = timedelta(0)
        #: How many client connections were accepted so far.
        self.connection_count = 0
        self._server: asyncio.Server | None = None
        self._tasks: set[asyncio.Task[None]] = set()
        self.port = 0

    @classmethod
    def from_fixture(cls, path: str | Path) -> Self:
        """Build a fan from a recorded fixture file.

        The fixture is a JSON object with a ``variables`` mapping of variable
        names to their recorded values; ``null`` values (variables the device
        answered with an empty block) become unsupported.
        """
        fixture = json.loads(Path(path).read_text(encoding="utf-8"))
        variables: dict[str, str | None] = fixture["variables"]
        return cls(variables)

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
        # start_server() always binds a listening socket; the None case is
        # unreachable.
        assert sockets is not None  # noqa: S101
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

    async def __aenter__(self) -> Self:
        """Start the server and return the fan itself."""
        await self.start()
        return self

    async def __aexit__(self, *args: object) -> None:
        """Stop the server on the way out."""
        await self.stop()

    async def _handle(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        # _handle only ever runs as a task of the server; the None case is
        # unreachable.
        task = asyncio.current_task()
        assert task is not None  # noqa: S101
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
        if self.wrong_function_once:
            self.wrong_function_once = False
            other = FC_READ if function == FC_WRITE else FC_WRITE
            pdu = bytes([other]) + pdu[1:]
        if self.short_answer_once and function == FC_READ and len(pdu) >= _MIN_READ_PDU_LEN:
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
            if self.accept_writes:
                self.values[name] = value
                if name == _STAGE_VARIABLE and self.values.get(_MODE_VARIABLE) == "0":
                    # The device switches to manual mode on a stage write
                    # while the mode is automatic.
                    self.values[_MODE_VARIABLE] = "1"
        return bytes([FC_WRITE]) + body[1:5]

    def _handle_read(self, body: bytes) -> bytes:
        quantity = struct.unpack(">H", body[3:5])[0]
        if self.race_next or self.race_always:
            self.race_next = False
            name = self.race_variable
            answer = f"{name}={self.values.get(name) or '-'}"
        elif not self.commands:
            answer = ""
        else:
            last = self.commands[-1]
            if "=" in last:
                name = last.split("=", 1)[0]
                if name in _DATE_VARIABLES or name == _TIME_VARIABLE:
                    # The device answers date variables in its v00052 format
                    # and its clock keeps ticking, whatever was written.
                    answer = self._answer_for(name)
                elif self.accept_writes:
                    answer = last
                else:
                    answer = f"{name}={self.values.get(name) or '-'}"
            else:
                answer = self._answer_for(last)
        data = _pad(answer.encode("ascii") + b"\x00", quantity * 2)
        return bytes([FC_READ, len(data)]) + data

    def _answer_for(self, name: str) -> str:
        """Build the ``name=value`` answer for a stored or requested value."""
        value = self.values.get(name, "-")
        if value is None:
            # Not supported by the firmware: an all-NUL register block.
            return ""
        if name in _DATE_VARIABLES:
            value = self._reformat_date(value)
        if name == _TIME_VARIABLE and self.clock_step:
            value = self._advance_time(value)
        return f"{name}={value}"

    def _reformat_date(self, value: str) -> str:
        """Answer a stored date in the format selected by ``v00052``.

        The real device parses whatever date was written and answers it in
        its configured format; values that fit no known format are answered
        unchanged.
        """
        for date_format in DATE_FORMAT_STRFTIME:
            parsed = parse_date(value, date_format)
            if parsed is not None:
                return parsed.strftime(DATE_FORMAT_STRFTIME[self._date_format()])
        return value

    def _date_format(self) -> int:
        """Return the stored ``v00052`` date format, defaulting when unknown."""
        raw = self.values.get("v00052")
        try:
            date_format = int(raw) if raw not in (None, "-") else DEFAULT_DATE_FORMAT
        except ValueError:
            date_format = DEFAULT_DATE_FORMAT
        if date_format not in DATE_FORMAT_STRFTIME:
            return DEFAULT_DATE_FORMAT
        return date_format

    def _advance_time(self, value: str) -> str:
        """Add :attr:`clock_step` to a stored ``hh:mm:ss`` (test hook)."""
        try:
            # The simulated clock is naive local time, like the device's.
            moment = datetime.strptime(value, "%H:%M:%S")  # noqa: DTZ007
        except ValueError:
            return value
        return (moment + self.clock_step).strftime("%H:%M:%S")
