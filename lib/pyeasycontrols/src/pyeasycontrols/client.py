"""High-level async client for the easyControls controller of Helios KWL fans.

Reads and writes single variables and offers the operations the
integration needs (fan stage, party/quiet mode, holiday program, clock
sync, ...). Every compound operation holds one lock, so requests to the
fan's shared request register never interleave.
"""

from __future__ import annotations

import asyncio
import logging
from typing import TYPE_CHECKING, Self

from .exceptions import EasyControlsProtocolError, UnsupportedVariableError
from .models import DeviceInfo, OperatingMode
from .protocol import (
    REQUEST_REGISTER,
    answer_matches,
    check_value_range,
    check_writable,
    encode_name_request,
    encode_value_request,
    extract_value,
    format_date,
    format_time,
    format_write_value,
    normalize_mac_address,
    strip_nulls,
)
from .transport import DEFAULT_TIMEOUT, ModbusTransport
from .variables import get_variable

if TYPE_CHECKING:
    from collections.abc import Iterable
    from datetime import date, datetime
    from types import TracebackType

_LOGGER = logging.getLogger(__name__)

#: A read is attempted once, then repeated up to three times when the answer
#: does not carry the requested variable's name (another client changed the
#: shared request register in between).
READ_MAX_ATTEMPTS = 4

#: Short pause between read attempts that hit a name mismatch.
READ_RETRY_DELAY = 0.05

#: Variables read by :meth:`EasyControlsClient.get_device_info`.
_IDENTITY_VARIABLES = ("v00000", "v00001", "v00002", "v00303", "v01101")


class EasyControlsClient:
    """Client for one fan's easyControls Modbus-TCP interface.

    Use as an async context manager::

        async with EasyControlsClient("192.0.2.10") as client:
            info = await client.get_device_info()
    """

    def __init__(self, host: str, port: int = 502, *, timeout: float = DEFAULT_TIMEOUT) -> None:
        """Configure the endpoint; the connection is opened on first use."""
        self._transport = ModbusTransport(host, port, timeout=timeout)
        self._lock = asyncio.Lock()

    @property
    def host(self) -> str:
        """The fan's host name or address."""
        return self._transport.host

    @property
    def port(self) -> int:
        """The fan's Modbus-TCP port."""
        return self._transport.port

    async def aclose(self) -> None:
        """Close the underlying connection."""
        await self._transport.aclose()

    async def __aenter__(self) -> Self:
        """Return the client itself."""
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        """Close the client on the way out."""
        await self.aclose()

    # --- Reading -------------------------------------------------------------

    async def read(self, name: str) -> str | None:
        """Read one variable and return its decoded value.

        Returns ``None`` when the value is not available (sensor not fitted,
        ``-`` on the wire). Raises
        :class:`~pyeasycontrols.exceptions.UnsupportedVariableError` for
        variables the catalog or the firmware does not support.
        """
        async with self._lock:
            return await self._read_unlocked(name)

    async def read_many(self, names: Iterable[str]) -> dict[str, str | None]:
        """Read several variables in one locked sequence.

        Variables that are not supported by the catalog or the firmware, and
        values that are not available, come back as ``None`` instead of
        raising: one missing sensor must not fail the whole cycle.
        """
        async with self._lock:
            result: dict[str, str | None] = {}
            for name in names:
                try:
                    result[name] = await self._read_unlocked(name)
                except UnsupportedVariableError:
                    result[name] = None
            return result

    async def _read_unlocked(self, name: str) -> str | None:
        """Read one variable; the caller must hold the lock."""
        variable = get_variable(name)
        if variable.count is None:
            # Documented as unsupported, or no count on record: not readable.
            raise UnsupportedVariableError(name)
        for attempt in range(1, READ_MAX_ATTEMPTS + 1):
            await self._transport.write_registers(REQUEST_REGISTER, encode_name_request(name))
            payload = await self._transport.read_registers(REQUEST_REGISTER, variable.count)
            if not strip_nulls(payload):
                # An all-NUL answer means the firmware does not support the
                # variable; retrying would never help.
                raise UnsupportedVariableError(name)
            if not answer_matches(payload, name):
                _LOGGER.debug(
                    "Read of %s attempt %d got a different variable's answer; retrying",
                    name,
                    attempt,
                )
                await asyncio.sleep(READ_RETRY_DELAY)
                continue
            return extract_value(name, payload)
        msg = (
            f"The fan did not confirm the read of {name} after {READ_MAX_ATTEMPTS} "
            "attempts; another client may be polling the same controller"
        )
        raise EasyControlsProtocolError(msg)

    # --- Writing -------------------------------------------------------------

    async def write(self, name: str, value: str | float | bool, *, verify: bool = True) -> None:
        """Write one variable.

        Read-only variables raise
        :class:`~pyeasycontrols.exceptions.ReadOnlyVariableError` and values
        outside the documented range raise
        :class:`~pyeasycontrols.exceptions.ValueOutOfRangeError` before
        anything touches the wire. With ``verify`` (the default) the value is
        read back and compared, and a mismatch raises
        :class:`~pyeasycontrols.exceptions.EasyControlsProtocolError`.
        """
        async with self._lock:
            await self._write_unlocked(name, value, verify=verify)

    async def _write_unlocked(
        self, name: str, value: str | float | bool, *, verify: bool = True
    ) -> None:
        """Write one variable; the caller must hold the lock."""
        variable = get_variable(name)
        check_writable(variable)
        check_value_range(variable, value)
        text = format_write_value(value)
        if variable.count is None:  # pragma: no cover - guarded by check_writable
            msg = f"The variable {name} has no documented register count"
            raise EasyControlsProtocolError(msg)
        payload = encode_value_request(name, text, variable.count)
        await self._transport.write_registers(REQUEST_REGISTER, payload)
        _LOGGER.debug("Wrote %s=%s to the fan", name, text)
        if verify:
            readback = await self._read_unlocked(name)
            if readback != text:
                msg = (
                    f"The fan did not confirm the write of {name}: it read back "
                    f"{readback!r} but {text!r} was written"
                )
                raise EasyControlsProtocolError(msg)

    # --- Device identity -------------------------------------------------------

    async def get_device_info(self) -> DeviceInfo:
        """Read the identity variables and return them as :class:`DeviceInfo`."""
        raw = await self.read_many(_IDENTITY_VARIABLES)
        model = raw.get("v00000")
        if not model:
            msg = (
                "The fan did not report its model (v00000); check that the "
                "address points at an easyControls controller"
            )
            raise EasyControlsProtocolError(msg)
        mac_raw = raw.get("v00002")
        mac = normalize_mac_address(mac_raw) if mac_raw is not None else None
        return DeviceInfo(
            model=model,
            order_number=raw.get("v00001"),
            mac_address=mac,
            serial_number=raw.get("v00303"),
            software_version=raw.get("v01101"),
        )

    # --- High-level operations --------------------------------------------------

    async def set_operating_mode(self, mode: OperatingMode | int) -> None:
        """Set the operating mode (``v00101``: automatic or manual)."""
        await self.write("v00101", int(mode))

    async def set_fan_stage(self, stage: int) -> None:
        """Set the fan stage (``v00102``), switching to manual mode if needed.

        The fan only honours a manual stage while ``v00101`` is 1, so the
        operating mode is read first and switched when necessary. The stage
        is range-checked up front, so an invalid stage never leaves the fan
        switched to manual mode.
        """
        check_value_range(get_variable("v00102"), stage)
        async with self._lock:
            mode_raw = await self._read_unlocked("v00101")
            if mode_raw is None:
                current_mode: OperatingMode | None = None
            else:
                try:
                    current_mode = OperatingMode(int(mode_raw))
                except ValueError as exc:
                    msg = f"The fan reported an unknown operating mode {mode_raw!r} for v00101"
                    raise EasyControlsProtocolError(msg) from exc
            if current_mode is not OperatingMode.MANUAL:
                await self._write_unlocked("v00101", 1)
            await self._write_unlocked("v00102", stage)

    async def start_party(self, minutes: int | None = None, stage: int | None = None) -> None:
        """Start party mode, optionally with a new duration (``v00091``) and stage."""
        async with self._lock:
            if minutes is not None:
                await self._write_unlocked("v00091", minutes)
            if stage is not None:
                await self._write_unlocked("v00092", stage)
            await self._write_unlocked("v00094", 1)

    async def stop_party(self) -> None:
        """Switch party mode off (``v00094`` = 0)."""
        await self.write("v00094", 0)

    async def start_quiet(self, minutes: int | None = None, stage: int | None = None) -> None:
        """Start quiet mode, optionally with a new duration (``v00096``) and stage."""
        async with self._lock:
            if minutes is not None:
                await self._write_unlocked("v00096", minutes)
            if stage is not None:
                await self._write_unlocked("v00097", stage)
            await self._write_unlocked("v00099", 1)

    async def stop_quiet(self) -> None:
        """Switch quiet mode off (``v00099`` = 0)."""
        await self.write("v00099", 0)

    # The six parameters mirror the controller's holiday-program variables
    # one-to-one; grouping them would only move the indirection.
    async def set_holiday(  # noqa: PLR0913, PLR0917
        self, mode: int, start: date, end: date, stage: int, interval_hours: int, on_minutes: int
    ) -> None:
        """Program the holiday schedule and activate it.

        The parameters (``v00602``-``v00606``, dates as ``dd.mm.yy``) are
        written first and the mode (``v00601``) last, so a failed write can
        never leave the fan running a half-programmed schedule.
        """
        async with self._lock:
            await self._write_unlocked("v00603", format_date(start))
            await self._write_unlocked("v00604", format_date(end))
            await self._write_unlocked("v00602", stage)
            await self._write_unlocked("v00605", interval_hours)
            await self._write_unlocked("v00606", on_minutes)
            await self._write_unlocked("v00601", mode)

    async def clear_error(self) -> None:
        """Clear the last error by writing 1 to ``v02015``."""
        await self.write("v02015", 1)

    async def sync_clock(self, now: datetime) -> None:
        """Set the controller's clock (``v00004``/``v00005``) to ``now``.

        The date is written as ``dd.mm.yy`` because that is the only format
        ``v00004`` accepts on write, independent of the read format.
        """
        async with self._lock:
            await self._write_unlocked("v00004", format_date(now.date()))
            await self._write_unlocked("v00005", format_time(now.time()))
