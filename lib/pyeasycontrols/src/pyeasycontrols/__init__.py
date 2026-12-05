"""pyeasycontrols - async client library for Helios KWL fans.

Talks to the easyControls 2.x controller of Helios KWL EC ventilation units
over Modbus-TCP. The library is independent of Home Assistant; the
``helios_easycontrols`` custom component builds on it.

This release step provides the exception hierarchy, the variable catalog and
the data models; transport, protocol and client follow in the next steps.
"""

from .exceptions import (
    EasyControlsConnectionError,
    EasyControlsError,
    EasyControlsProtocolError,
    EasyControlsTimeoutError,
    ReadOnlyVariableError,
    UnsupportedVariableError,
    ValueOutOfRangeError,
)
from .models import ControlMode, DeviceInfo, HolidayMode, OperatingMode, Snapshot
from .variables import VARIABLES, ValueType, Variable, get_variable

__version__ = "0.1.0"

__all__ = [
    "VARIABLES",
    "ControlMode",
    "DeviceInfo",
    "EasyControlsConnectionError",
    "EasyControlsError",
    "EasyControlsProtocolError",
    "EasyControlsTimeoutError",
    "HolidayMode",
    "OperatingMode",
    "ReadOnlyVariableError",
    "Snapshot",
    "UnsupportedVariableError",
    "ValueOutOfRangeError",
    "ValueType",
    "Variable",
    "__version__",
    "get_variable",
]
