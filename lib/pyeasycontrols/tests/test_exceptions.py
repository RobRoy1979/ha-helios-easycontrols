"""Tests for the exception hierarchy and its user-facing messages."""

import pytest

from pyeasycontrols import (
    EasyControlsConnectionError,
    EasyControlsError,
    EasyControlsProtocolError,
    EasyControlsTimeoutError,
    ReadOnlyVariableError,
    UnsupportedVariableError,
    ValueOutOfRangeError,
)


@pytest.mark.parametrize(
    "error",
    [
        EasyControlsConnectionError("192.0.2.10", 502),
        EasyControlsTimeoutError("192.0.2.10"),
        EasyControlsProtocolError("bad frame"),
        UnsupportedVariableError("v01120"),
        ValueOutOfRangeError("v00102", 7, 0, 4),
        ReadOnlyVariableError("v00303"),
    ],
)
def test_all_errors_share_the_base_class(error):
    """Every library error derives from EasyControlsError."""
    assert isinstance(error, EasyControlsError)
    assert isinstance(error, Exception)
    assert str(error)


def test_connection_error_message():
    """The connection error names the address and gives a hint."""
    error = EasyControlsConnectionError("192.0.2.10", 502, "connection refused")
    assert error.host == "192.0.2.10"
    assert error.port == 502
    assert error.reason == "connection refused"
    message = str(error)
    assert "192.0.2.10:502" in message
    assert "connection refused" in message
    assert "Modbus-TCP" in message


def test_timeout_error_message():
    """The timeout error names the variable when known."""
    error = EasyControlsTimeoutError("192.0.2.10", "v00104")
    assert error.variable == "v00104"
    assert "v00104" in str(error)
    assert "192.0.2.10" in str(EasyControlsTimeoutError("192.0.2.10"))


def test_protocol_error_carries_modbus_code():
    """The protocol error keeps the Modbus exception code."""
    error = EasyControlsProtocolError("exception response", code=2)
    assert error.code == 2
    assert EasyControlsProtocolError("bad frame").code is None


def test_unsupported_variable_message():
    """The unsupported-variable error names the variable."""
    error = UnsupportedVariableError("v01120")
    assert error.name == "v01120"
    assert "v01120" in str(error)


@pytest.mark.parametrize(
    ("minimum", "maximum", "expected"),
    [
        (0, 4, "between 0 and 4"),
        (5, None, "at least 5"),
        (None, 10, "at most 10"),
        (None, None, "out of range"),
    ],
)
def test_value_out_of_range_message(minimum, maximum, expected):
    """The range message adapts to which bound is known."""
    error = ValueOutOfRangeError("v00102", 7, minimum, maximum)
    assert error.name == "v00102"
    assert error.value == 7
    assert expected in str(error)


def test_read_only_variable_message():
    """The read-only error names the variable and says why."""
    error = ReadOnlyVariableError("v00303")
    assert error.name == "v00303"
    message = str(error)
    assert "v00303" in message
    assert "never-write" in message
