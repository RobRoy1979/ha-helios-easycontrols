"""pyeasycontrols - async client library for Helios KWL fans.

Talks to the easyControls 2.x controller of Helios KWL EC ventilation units
over Modbus-TCP. The library is independent of Home Assistant; the
``helios_easycontrols`` custom component builds on it.

The public entry point is :class:`EasyControlsClient`; the transport and
the protocol helpers are exported for advanced use and testing.
"""

from .client import EasyControlsClient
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
from .transport import ModbusTransport
from .variables import VARIABLES, ValueType, Variable, get_variable

__version__ = "0.1.0"

__all__ = [
    "VARIABLES",
    "ControlMode",
    "DeviceInfo",
    "EasyControlsClient",
    "EasyControlsConnectionError",
    "EasyControlsError",
    "EasyControlsProtocolError",
    "EasyControlsTimeoutError",
    "HolidayMode",
    "ModbusTransport",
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
