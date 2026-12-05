"""Encoding and decoding of easyControls variable payloads.

Every function here is pure (no I/O): the client and the tests build on them.
The wire format, verified on a KWL EC 300 W R with easyControls 2.26:

* a read request is the variable name plus a NUL byte, padded with NUL to an
  even number of bytes, written to the shared request register (address 1);
* a write request is ``vNNNNN=value`` plus a NUL, padded with NUL to exactly
  the variable's register count;
* an answer is ``vNNNNN=value`` followed by NUL padding; all-NUL answers mean
  the firmware does not support the variable, ``-`` means the value is not
  available, and text values are URL-encoded.
"""

from __future__ import annotations

from datetime import date, datetime, time
from typing import TYPE_CHECKING
from urllib.parse import unquote

from .exceptions import (
    EasyControlsProtocolError,
    ReadOnlyVariableError,
    UnsupportedVariableError,
    ValueOutOfRangeError,
)
from .variables import ValueType

if TYPE_CHECKING:
    from collections.abc import Callable

    from .variables import Variable

#: Number of hexadecimal digits of a MAC address.
_MAC_HEX_LENGTH = 12

#: PDU address of the shared request register (register 1, 0-based address 1).
REQUEST_REGISTER = 1

_NUL = b"\x00"


def encode_name_request(name: str) -> bytes:
    """Encode the FC16 payload that tells the fan which variable to answer.

    The name is NUL-terminated and padded to an even number of bytes (whole
    registers). Reading more registers than the name needs is harmless: the
    payload is NUL-terminated.
    """
    payload = name.encode("ascii") + _NUL
    if len(payload) % 2 != 0:
        payload += _NUL
    return payload


def encode_value_request(name: str, value: str, count: int) -> bytes:
    """Encode the FC16 payload that writes ``value`` to ``name``.

    The payload is ``name=value`` NUL-terminated and padded with NUL to
    exactly ``count`` registers, as the manufacturer requires.
    """
    if "=" in value:
        msg = f"The value for {name} must not contain '=' (it would confuse the fan)"
        raise ValueError(msg)
    if not value.isascii():
        msg = f"The value for {name} must be ASCII text"
        raise ValueError(msg)
    payload = f"{name}={value}".encode("ascii") + _NUL
    capacity = count * 2
    if len(payload) > capacity:
        msg = (
            f"The value for {name} does not fit in its {count} register(s); "
            f"the payload would be {len(payload)} bytes"
        )
        raise ValueError(msg)
    return payload.ljust(capacity, _NUL)


def strip_nulls(payload: bytes) -> str:
    """Decode an answer payload to text, dropping the NUL padding."""
    return payload.decode("ascii", errors="replace").replace("\x00", "")


def answer_matches(payload: bytes, name: str) -> bool:
    """Say whether the answer starts with the requested variable's name.

    ``False`` means another client changed the shared request register in
    between and the read must be repeated.
    """
    text = strip_nulls(payload)
    return text == name or text.startswith(f"{name}=")


def extract_value(name: str, payload: bytes) -> str | None:
    """Return the decoded value of ``name`` from an answer payload.

    Raises :class:`~pyeasycontrols.exceptions.UnsupportedVariableError` for
    an all-NUL answer (variable not supported by the firmware),
    :class:`~pyeasycontrols.exceptions.EasyControlsProtocolError` when the
    answer does not start with ``name``, and returns ``None`` when the value
    is not available (``-``) or empty. URL-encoded text is decoded.
    """
    text = strip_nulls(payload)
    if not text:
        raise UnsupportedVariableError(name)
    if not answer_matches(payload, name):
        msg = (
            f"The fan answered {text!r} but the variable {name} was requested; "
            "another client may have changed the request register"
        )
        raise EasyControlsProtocolError(msg)
    value = "" if text == name else text[len(name) + 1 :]
    if value in ("", "-"):
        return None
    return unquote(value)


def format_write_value(value: str | float | bool) -> str:
    """Format a Python value the way the fan expects it on the wire.

    Bools become ``0``/``1``; whole floats keep one decimal place because the
    fan reports temperatures that way (``17.0``), other floats use their
    plain decimal representation.
    """
    if isinstance(value, bool):
        return "1" if value else "0"
    if isinstance(value, float):
        if value.is_integer():
            return f"{value:.1f}"
        return str(value)
    return str(value)


def convert_value(variable: Variable, value: str) -> int | float | bool | str:
    """Convert a decoded wire value to the catalog's type.

    ``DATE`` and ``TIME`` values stay strings because their format depends on
    the controller's date-format setting (``v00052``); ``BITSTRING`` values
    stay as the raw 0/1 string. Parsing failures raise
    :class:`~pyeasycontrols.exceptions.EasyControlsProtocolError`.
    """
    converters: dict[ValueType, Callable[[str], int | float | bool | str]] = {
        ValueType.INT: int,
        ValueType.FLOAT: float,
        ValueType.BOOL: lambda text: int(text) != 0,
        ValueType.STR: str,
        ValueType.DATE: str,
        ValueType.TIME: str,
        ValueType.BITSTRING: str,
    }
    try:
        return converters[variable.value_type](value)
    except ValueError as exc:
        msg = f"The value {value!r} of {variable.name} is not a valid {variable.value_type.value}"
        raise EasyControlsProtocolError(msg) from exc


def check_writable(variable: Variable) -> None:
    """Raise when the variable must not be written."""
    if not variable.writable:
        raise ReadOnlyVariableError(variable.name)


def check_value_range(variable: Variable, value: str | float | bool) -> None:
    """Raise ``ValueOutOfRangeError`` when the documented range is violated.

    Variables without documented bounds are accepted; non-numeric values
    cannot be range-checked and are left to the fan to reject.
    """
    if variable.minimum is None and variable.maximum is None:
        return
    try:
        numeric = float(value)
    except TypeError, ValueError:
        return
    if variable.minimum is not None and numeric < variable.minimum:
        raise ValueOutOfRangeError(variable.name, value, variable.minimum, variable.maximum)
    if variable.maximum is not None and numeric > variable.maximum:
        raise ValueOutOfRangeError(variable.name, value, variable.minimum, variable.maximum)


def normalize_mac_address(text: str) -> str | None:
    """Normalise a MAC address to ``AA:BB:CC:DD:EE:FF`` upper case.

    Separators (``:``, ``-``, spaces) and case are ignored; returns ``None``
    when the text is not twelve hexadecimal digits.
    """
    digits = text.strip().replace(":", "").replace("-", "").replace(" ", "").upper()
    if len(digits) != _MAC_HEX_LENGTH or any(char not in "0123456789ABCDEF" for char in digits):
        return None
    return ":".join(digits[i : i + 2] for i in range(0, _MAC_HEX_LENGTH, 2))


#: ``strftime`` pattern of every date format the controller knows (``v00052``:
#: 0 ``dd.mm.yy``, 1 ``mm.dd.yyyy``, 2 ``yyyy.mm.dd``). The controller answers
#: date variables (``v00004``, ``v00603``, ``v00604``) in its configured
#: format, whichever format was written.
DATE_FORMAT_STRFTIME: dict[int, str] = {0: "%d.%m.%y", 1: "%m.%d.%Y", 2: "%Y.%m.%d"}

#: The date format used when ``v00052`` cannot be read (missing or unknown).
DEFAULT_DATE_FORMAT = 0

#: A written time and the controller's answer may differ by this many seconds:
#: a second can pass between the write and the read-back.
TIME_TOLERANCE_SECONDS = 2


def format_date(value: date, date_format: int = DEFAULT_DATE_FORMAT) -> str:
    """Format a date in the controller's date format (``v00052``).

    ``v00004`` is only ever written as ``dd.mm.yy`` (format 0), as the
    reference documents; the holiday dates ``v00603``/``v00604`` are written
    and read in the configured format.
    """
    pattern = DATE_FORMAT_STRFTIME.get(date_format, DATE_FORMAT_STRFTIME[DEFAULT_DATE_FORMAT])
    return value.strftime(pattern)


def parse_date(text: str, date_format: int = DEFAULT_DATE_FORMAT) -> date | None:
    """Parse a date in the controller's date format; ``None`` when it does not fit.

    Used to verify date writes semantically: the controller answers in its
    own format even when a different one was written.
    """
    pattern = DATE_FORMAT_STRFTIME.get(date_format, DATE_FORMAT_STRFTIME[DEFAULT_DATE_FORMAT])
    try:
        # The controller's dates carry no timezone: naive is the point.
        return datetime.strptime(text, pattern).date()  # noqa: DTZ007
    except ValueError:
        return None


def format_time(value: time) -> str:
    """Format a time the way ``v00005`` expects: ``hh:mm:ss``."""
    return value.strftime("%H:%M:%S")


def times_match(written: time, text: str, tolerance: int = TIME_TOLERANCE_SECONDS) -> bool:
    """Say whether a read-back ``hh:mm:ss`` is within ``tolerance`` seconds.

    The difference is measured on the 24-hour clock, so ``23:59:59`` and
    ``00:00:01`` are one second apart. Text that is not ``hh:mm:ss`` never
    matches.
    """
    try:
        # The wire time is naive local time on the controller clock.
        answer = datetime.strptime(text, "%H:%M:%S").time()  # noqa: DTZ007
    except ValueError:
        return False
    written_seconds = written.hour * 3600 + written.minute * 60 + written.second
    answer_seconds = answer.hour * 3600 + answer.minute * 60 + answer.second
    difference = abs(answer_seconds - written_seconds)
    return min(difference, 86400 - difference) <= tolerance
