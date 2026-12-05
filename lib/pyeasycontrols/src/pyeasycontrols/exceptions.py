"""Exception hierarchy of pyeasycontrols.

Every error raised by the library derives from :class:`EasyControlsError`, so
callers can catch a single base class. Messages are written for end users:
they say what happened and what to check next.
"""

from __future__ import annotations


class EasyControlsError(Exception):
    """Base class for all pyeasycontrols errors."""


class EasyControlsConnectionError(EasyControlsError):
    """The fan could not be reached over Modbus-TCP."""

    def __init__(self, host: str, port: int, reason: str | None = None) -> None:
        """Build the message from the address and the underlying reason."""
        message = f"Cannot reach the fan at {host}:{port}"
        if reason is not None:
            message += f" ({reason})"
        message += (
            ". Check the address and that the Modbus-TCP interface is "
            "enabled in the easyControls settings."
        )
        super().__init__(message)
        self.host = host
        self.port = port
        self.reason = reason


class EasyControlsTimeoutError(EasyControlsError):
    """A request did not complete within the allowed time."""

    def __init__(self, host: str, variable: str | None = None) -> None:
        """Build the message from the address and the timed-out variable."""
        message = f"The fan at {host} did not answer in time"
        if variable is not None:
            message += f" while reading {variable}"
        message += (
            ". The controller answers slowly (up to ~1 s per variable); "
            "check the network connection if this repeats."
        )
        super().__init__(message)
        self.host = host
        self.variable = variable


class EasyControlsProtocolError(EasyControlsError):
    """The device answered something unexpected.

    ``code`` carries the Modbus exception code when the device answered with
    an exception response (function code | 0x80), and is ``None`` otherwise.
    """

    def __init__(self, message: str, code: int | None = None) -> None:
        """Keep the message and, when present, the Modbus exception code."""
        super().__init__(message)
        self.code = code


class UnsupportedVariableError(EasyControlsError):
    """The device does not support the requested variable.

    The device answers with an empty register block for variables its
    firmware does not implement (for example ``v01120``).
    """

    def __init__(self, name: str) -> None:
        """Name the variable the device answered with an empty block."""
        super().__init__(
            f"The fan does not support the variable {name} (it answered with an empty value)."
        )
        self.name = name


class ValueOutOfRangeError(EasyControlsError):
    """A value to write is outside the range the variable accepts."""

    def __init__(
        self, name: str, value: str | float, minimum: float | None, maximum: float | None
    ) -> None:
        """Build the message from the offending value and the known bounds."""
        if minimum is None and maximum is None:
            bounds = "within the range the device accepts"
        elif maximum is None:
            bounds = f"at least {minimum}"
        elif minimum is None:
            bounds = f"at most {maximum}"
        else:
            bounds = f"between {minimum} and {maximum}"
        super().__init__(f"The value {value!r} for {name} is out of range; it must be {bounds}.")
        self.name = name
        self.value = value
        self.minimum = minimum
        self.maximum = maximum


class ReadOnlyVariableError(EasyControlsError):
    """The variable cannot be written.

    Variables on the manufacturer's "never write" list (serial number,
    factory reset, ...) are read-only in this library even where the
    function description shows them as writable.
    """

    def __init__(self, name: str) -> None:
        """Name the variable and say that it is on the never-write list."""
        super().__init__(
            f"The variable {name} is read-only and must not be written "
            "(it is on the manufacturer's never-write list)."
        )
        self.name = name
