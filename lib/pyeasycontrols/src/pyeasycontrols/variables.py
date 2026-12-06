"""Catalog of every easyControls 2.x Modbus-TCP variable.

The data comes from ``docs/reference/easycontrols-variables.md`` (summary of
the manufacturer's "Modbus Gateway TCP/IP - easyControls" function
description, document 82269, verified on a KWL EC 300 W R with easyControls
2.26). ``count`` is the number of holding registers the variable occupies;
writes must use exactly this many registers.

Variables that only appear on the manufacturer's "never write" list have no
documented count or type; they are listed with ``count=None`` so the catalog
stays complete, and they must never be written.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import TYPE_CHECKING, Final

from .exceptions import UnsupportedVariableError

if TYPE_CHECKING:
    from collections.abc import Mapping


class ValueType(Enum):
    """Type of the ASCII value a variable carries on the wire."""

    INT = "int"
    FLOAT = "float"
    STR = "str"
    BOOL = "bool"
    DATE = "date"
    TIME = "time"
    BITSTRING = "bitstring"


@dataclass(frozen=True, slots=True)
class Variable:
    """One variable of the easyControls Modbus-TCP interface.

    ``minimum``/``maximum`` are the documented value range, ``unit`` the unit
    of the value (empty when the device sends a plain number or text).
    ``readable``/``writable`` say what the integration may do with the
    variable: everything on the manufacturer's "never write" list is
    ``writable=False`` even where the function description shows RW.
    """

    name: str
    count: int | None
    value_type: ValueType
    unit: str | None = None
    minimum: int | float | None = None
    maximum: int | float | None = None
    readable: bool = True
    writable: bool = False
    description: str = ""

    def __post_init__(self) -> None:
        """Check the entry for internal consistency."""
        if self.count is not None and self.count <= 0:
            msg = f"{self.name}: count must be positive, got {self.count}"
            raise ValueError(msg)
        if self.minimum is not None and self.maximum is not None and self.minimum > self.maximum:
            msg = f"{self.name}: minimum {self.minimum} > maximum {self.maximum}"
            raise ValueError(msg)
        if self.writable and self.count is None:
            msg = f"{self.name}: writable variables need a documented count"
            raise ValueError(msg)
        if not self.readable and not self.writable:
            msg = f"{self.name}: a variable must be readable or writable"
            raise ValueError(msg)


# --- Identity and system -----------------------------------------------------
# v00000, v00001, v00003, v00303 and v00304 are on the "never write" list,
# so they stay read-only here even though the table shows RW access.
_IDENTITY: Final[tuple[Variable, ...]] = (
    Variable("v00000", 20, ValueType.STR, description="Article description (model name)"),
    Variable("v00001", 12, ValueType.STR, description="Order number / product file"),
    Variable(
        "v00002", 13, ValueType.STR, description="MAC address of the web server (AA:BB:CC:DD:EE:FF)"
    ),
    Variable(
        "v00003", 5, ValueType.STR, description="Web-interface language (de, en, fr, sl, hu, ...)"
    ),
    Variable(
        "v00004",
        9,
        ValueType.DATE,
        writable=True,
        description="Date; read per the v00052 format, write only as dd.mm.yy",
    ),
    Variable(
        "v00005", 9, ValueType.TIME, writable=True, description="Time of the controller (hh:mm:ss)"
    ),
    Variable(
        "v00006",
        5,
        ValueType.BOOL,
        minimum=0,
        maximum=1,
        writable=True,
        description="Automatic summer/winter time changeover (0 off, 1 on)",
    ),
    Variable(
        "v00051",
        6,
        ValueType.INT,
        minimum=-12,
        maximum=14,
        writable=True,
        description="Time zone offset from GMT (hours)",
    ),
    Variable(
        "v00052",
        5,
        ValueType.INT,
        minimum=0,
        maximum=2,
        writable=True,
        description="Date format (0 dd.mm.yy, 1 mm.dd.yyyy, 2 yyyy.mm.dd)",
    ),
    Variable("v00303", 12, ValueType.STR, description="Serial number (never write)"),
    Variable("v00304", 11, ValueType.STR, description="Production code (never write)"),
    Variable("v01101", 7, ValueType.STR, description="Software version (xx.xx)"),
)

# --- Operation ---------------------------------------------------------------

_OPERATION: Final[tuple[Variable, ...]] = (
    Variable(
        "v00101",
        5,
        ValueType.INT,
        minimum=0,
        maximum=1,
        writable=True,
        description="Operating mode (0 automatic, 1 manual)",
    ),
    Variable(
        "v00102",
        5,
        ValueType.INT,
        minimum=0,
        maximum=4,
        writable=True,
        description="Fan stage (stage 0 only when v00020 allows it)",
    ),
    Variable(
        "v00103",
        6,
        ValueType.INT,
        unit="%",
        minimum=0,
        maximum=100,
        description="Fan control in percent",
    ),
    Variable(
        "v00020",
        5,
        ValueType.INT,
        minimum=0,
        maximum=1,
        writable=True,
        description="Minimum fan stage (0 allows switching the fan off)",
    ),
    Variable(
        "v00091",
        6,
        ValueType.INT,
        unit="min",
        minimum=5,
        maximum=180,
        writable=True,
        description="Party mode duration (minutes)",
    ),
    Variable(
        "v00092",
        5,
        ValueType.INT,
        minimum=0,
        maximum=4,
        writable=True,
        description="Party mode fan stage",
    ),
    Variable(
        "v00093",
        6,
        ValueType.INT,
        unit="min",
        minimum=0,
        maximum=180,
        description="Party mode remaining time (minutes)",
    ),
    Variable(
        "v00094",
        5,
        ValueType.BOOL,
        minimum=0,
        maximum=1,
        writable=True,
        description="Party mode on/off",
    ),
    Variable(
        "v00096",
        6,
        ValueType.INT,
        unit="min",
        minimum=5,
        maximum=180,
        writable=True,
        description="Quiet mode duration (minutes)",
    ),
    Variable(
        "v00097",
        5,
        ValueType.INT,
        minimum=0,
        maximum=4,
        writable=True,
        description="Quiet mode fan stage",
    ),
    Variable(
        "v00098",
        6,
        ValueType.INT,
        unit="min",
        minimum=0,
        maximum=180,
        description="Quiet mode remaining time (minutes)",
    ),
    Variable(
        "v00099",
        5,
        ValueType.BOOL,
        minimum=0,
        maximum=1,
        writable=True,
        description="Quiet mode on/off",
    ),
    Variable(
        "v00601",
        5,
        ValueType.INT,
        minimum=0,
        maximum=2,
        writable=True,
        description="Holiday program (0 off, 1 interval, 2 constant)",
    ),
    Variable(
        "v00602",
        5,
        ValueType.INT,
        minimum=1,
        maximum=4,
        writable=True,
        description="Holiday fan stage",
    ),
    Variable(
        "v00603",
        9,
        ValueType.DATE,
        writable=True,
        description="Holiday start date (format per v00052)",
    ),
    Variable(
        "v00604",
        9,
        ValueType.DATE,
        writable=True,
        description="Holiday end date (format per v00052)",
    ),
    Variable(
        "v00605",
        5,
        ValueType.INT,
        unit="h",
        minimum=1,
        maximum=24,
        writable=True,
        description="Holiday interval (hours)",
    ),
    Variable(
        "v00606",
        6,
        ValueType.INT,
        unit="min",
        minimum=5,
        maximum=300,
        writable=True,
        description="Holiday on-time per interval (minutes)",
    ),
)

# --- Temperatures and fans (read only) ---------------------------------------
# Sensors that are not fitted read "-" on the device; the decoder maps that
# to None. Heat recovery efficiency is not a device variable: it is computed
# from the temperatures below.

_TEMPERATURES_AND_FANS: Final[tuple[Variable, ...]] = (
    Variable("v00104", 8, ValueType.FLOAT, unit="°C", description="Outdoor air temperature"),
    Variable("v00105", 8, ValueType.FLOAT, unit="°C", description="Supply air temperature"),
    Variable(
        "v00106",
        8,
        ValueType.FLOAT,
        unit="°C",
        description="Exhaust air temperature (leaving the building)",
    ),
    Variable(
        "v00107",
        8,
        ValueType.FLOAT,
        unit="°C",
        description="Extract air temperature (coming from the rooms)",
    ),
    Variable("v00108", 8, ValueType.FLOAT, unit="°C", description="Pre-heater duct sensor T5"),
    Variable(
        "v00110",
        8,
        ValueType.FLOAT,
        unit="°C",
        description="After-heater return sensor T7 (hot water coil)",
    ),
    Variable("v00146", 8, ValueType.FLOAT, unit="°C", description="After-heater duct sensor T6"),
    Variable("v00348", 6, ValueType.INT, unit="rpm", description="Supply fan speed"),
    Variable("v00349", 6, ValueType.INT, unit="rpm", description="Extract fan speed"),
)

# --- External sensors (read only, 8 slots each) ------------------------------
# On the reference device no external sensor is installed: every value reads
# "-". The names are stored URL-encoded in the controller.

_EXTERNAL_SENSORS: Final[tuple[Variable, ...]] = (
    *(
        Variable(
            f"v{n:05d}", 6, ValueType.FLOAT, unit="%", description=f"KWL-FTF humidity sensor {slot}"
        )
        for slot, n in enumerate(range(111, 119), start=1)
    ),
    *(
        Variable(
            f"v{n:05d}",
            8,
            ValueType.FLOAT,
            unit="°C",
            description=f"KWL-FTF temperature sensor {slot}",
        )
        for slot, n in enumerate(range(119, 127), start=1)
    ),
    *(
        Variable(f"v{n:05d}", 6, ValueType.INT, unit="ppm", description=f"KWL-CO2 sensor {slot}")
        for slot, n in enumerate(range(128, 136), start=1)
    ),
    *(
        Variable(f"v{n:05d}", 6, ValueType.INT, unit="ppm", description=f"KWL-VOC sensor {slot}")
        for slot, n in enumerate(range(136, 144), start=1)
    ),
    *(
        Variable(
            f"v{n:05d}", 12, ValueType.STR, description=f"Name of FTF sensor {slot} (URL-encoded)"
        )
        for slot, n in enumerate(range(1071, 1079), start=1)
    ),
    *(
        Variable(
            f"v{n:05d}", 12, ValueType.STR, description=f"Name of CO2 sensor {slot} (URL-encoded)"
        )
        for slot, n in enumerate(range(1081, 1089), start=1)
    ),
    *(
        Variable(
            f"v{n:05d}", 12, ValueType.STR, description=f"Name of VOC sensor {slot} (URL-encoded)"
        )
        for slot, n in enumerate(range(1091, 1099), start=1)
    ),
    *(
        Variable(
            f"v{n:05d}",
            5,
            ValueType.BOOL,
            minimum=0,
            maximum=1,
            description=f"FTF sensor {slot} installed (0 no, 1 yes)",
        )
        for slot, n in enumerate(range(2020, 2028), start=1)
    ),
)

# --- Demand control settings -------------------------------------------------
# The function description's text for v00037/v00040 says "0 = off,
# 2 = stepped, 3 = stepless" but gives the range 0..2; the range and the
# measured device are treated as authoritative (see ControlMode).

_DEMAND_CONTROL: Final[tuple[Variable, ...]] = (
    Variable(
        "v00033",
        5,
        ValueType.INT,
        minimum=0,
        maximum=2,
        writable=True,
        description="Humidity control (0 off, 1 stepped, 2 stepless)",
    ),
    Variable(
        "v00034",
        5,
        ValueType.INT,
        unit="%",
        minimum=20,
        maximum=80,
        writable=True,
        description="Humidity set point",
    ),
    Variable(
        "v00035",
        5,
        ValueType.INT,
        unit="%",
        minimum=5,
        maximum=20,
        writable=True,
        description="Humidity steps",
    ),
    Variable(
        "v00036",
        5,
        ValueType.INT,
        unit="h",
        minimum=0,
        maximum=24,
        writable=True,
        description="Humidity stop time (hours)",
    ),
    Variable(
        "v00037",
        5,
        ValueType.INT,
        minimum=0,
        maximum=2,
        writable=True,
        description="CO2 control (0 off, 1 stepped, 2 stepless)",
    ),
    Variable(
        "v00038",
        6,
        ValueType.INT,
        unit="ppm",
        minimum=300,
        maximum=2000,
        writable=True,
        description="CO2 set point",
    ),
    Variable(
        "v00039",
        6,
        ValueType.INT,
        unit="ppm",
        minimum=50,
        maximum=400,
        writable=True,
        description="CO2 steps",
    ),
    Variable(
        "v00040",
        5,
        ValueType.INT,
        minimum=0,
        maximum=2,
        writable=True,
        description="VOC control (0 off, 1 stepped, 2 stepless)",
    ),
    Variable(
        "v00041",
        6,
        ValueType.INT,
        unit="ppm",
        minimum=300,
        maximum=2000,
        writable=True,
        description="VOC set point",
    ),
    Variable(
        "v00042",
        6,
        ValueType.INT,
        unit="ppm",
        minimum=50,
        maximum=400,
        writable=True,
        description="VOC steps",
    ),
)

# --- Heating, bypass, filter -------------------------------------------------

_HEATING_BYPASS_FILTER: Final[tuple[Variable, ...]] = (
    Variable(
        "v00024",
        5,
        ValueType.BOOL,
        minimum=0,
        maximum=1,
        writable=True,
        description="Pre-heater enabled",
    ),
    Variable(
        "v00043",
        6,
        ValueType.FLOAT,
        unit="°C",
        minimum=10,
        maximum=25,
        writable=True,
        description="Comfort temperature",
    ),
    Variable(
        "v00201",
        5,
        ValueType.INT,
        minimum=0,
        maximum=6,
        writable=True,
        description="After-heater weekly profile (6 = off)",
    ),
    Variable(
        "v01010",
        5,
        ValueType.INT,
        minimum=1,
        maximum=4,
        writable=True,
        description="Pre-heater type",
    ),
    Variable(
        "v01035",
        5,
        ValueType.FLOAT,
        unit="°C",
        minimum=10,
        maximum=40,
        writable=True,
        description="Bypass: room temperature",
    ),
    Variable(
        "v01036",
        5,
        ValueType.FLOAT,
        unit="°C",
        minimum=5,
        maximum=20,
        writable=True,
        description="Bypass: minimum outdoor temperature",
    ),
    Variable(
        "v01037",
        5,
        ValueType.FLOAT,
        unit="°C",
        minimum=3,
        maximum=10,
        writable=True,
        description="Bypass: hysteresis (label undocumented in the manual)",
    ),
    Variable(
        "v01031",
        5,
        ValueType.BOOL,
        minimum=0,
        maximum=1,
        writable=True,
        description="Filter change flag (semantics not verified on the device)",
    ),
    Variable(
        "v01032",
        5,
        ValueType.INT,
        unit="months",
        minimum=0,
        maximum=12,
        writable=True,
        description="Filter change interval",
    ),
    Variable("v01033", 9, ValueType.INT, unit="min", description="Filter remaining time (minutes)"),
)

# --- Statistics (read only) --------------------------------------------------

_STATISTICS: Final[tuple[Variable, ...]] = (
    Variable("v01103", 9, ValueType.INT, unit="min", description="Supply fan operating time"),
    Variable("v01104", 9, ValueType.INT, unit="min", description="Extract fan operating time"),
    Variable("v01105", 9, ValueType.INT, unit="min", description="Pre-heater operating time"),
    Variable("v01106", 9, ValueType.INT, unit="min", description="After-heater operating time"),
    Variable(
        "v01108",
        9,
        ValueType.FLOAT,
        description="Pre-heater output (manual: value/100 in %, meaning unclear)",
    ),
    Variable(
        "v01109",
        9,
        ValueType.FLOAT,
        description="After-heater output (manual: value/100 in %, meaning unclear)",
    ),
)

# --- Faults and status (read only) -------------------------------------------
# The manufacturer refers to a "coding" table for the individual bits but does
# not publish it: only the counts, the raw strings and the indices of the set
# bits are exposed, never invented bit meanings.

_FAULTS_AND_STATUS: Final[tuple[Variable, ...]] = (
    Variable("v01123", 9, ValueType.INT, description="Errors as integer bit field"),
    Variable("v01124", 6, ValueType.INT, description="Warnings as integer bit field"),
    Variable("v01125", 6, ValueType.INT, description="Infos as integer bit field"),
    Variable("v01300", 5, ValueType.INT, description="Number of active errors"),
    Variable("v01301", 5, ValueType.INT, description="Number of active warnings"),
    Variable("v01302", 5, ValueType.INT, description="Number of active infos"),
    Variable("v01303", 20, ValueType.BITSTRING, description="Errors as 32-character 0/1 string"),
    Variable("v01304", 8, ValueType.BITSTRING, description="Warnings as 8-character 0/1 string"),
    Variable("v01305", 8, ValueType.BITSTRING, description="Infos as 8-character 0/1 string"),
    Variable(
        "v01306", 20, ValueType.BITSTRING, description="Status flags as 32-character 0/1 string"
    ),
    Variable(
        "v02015",
        5,
        ValueType.INT,
        minimum=0,
        maximum=1,
        writable=True,
        readable=False,
        description="Write 1 to clear the last error",
    ),
)

# --- Documented as not supported ---------------------------------------------
# These answer with an empty register block on the reference firmware; the
# decoder maps that to UnsupportedVariableError / None.

_UNSUPPORTED: Final[tuple[Variable, ...]] = (
    Variable(
        "v01120",
        None,
        ValueType.STR,
        description="Not supported on the reference firmware (empty answer)",
    ),
    Variable(
        "v02013",
        None,
        ValueType.STR,
        description="Not supported on the reference firmware (empty answer); never write",
    ),
    Variable(
        "v02014",
        None,
        ValueType.STR,
        description="Not supported on the reference firmware (empty answer)",
    ),
)

# --- Never write, no table entry ---------------------------------------------
# Variables that only appear on the manufacturer's "never write" list. The
# reference gives no count or type for them; the values below were recorded
# from the test device. They must never be written.

_NEVER_WRITE_ONLY: Final[tuple[Variable, ...]] = (
    *(
        Variable(
            f"v{n:05d}", None, ValueType.FLOAT, unit="V", description="Fan voltage (never write)"
        )
        for n in range(12, 20)
    ),
    *(
        Variable(
            f"v{n:05d}",
            None,
            ValueType.INT,
            description="Undocumented controller setting (never write)",
        )
        for n in (21, 22, 23, 25, 26, 27, 28, 29, 30, 31, 32, 53)
    ),
    *(
        Variable(f"v{n:05d}", None, ValueType.INT, description="Time program setting (never write)")
        for n in range(1017, 1022)
    ),
    Variable("v01041", None, ValueType.INT, description="Reset time programs (never write)"),
    Variable("v01042", None, ValueType.INT, description="Factory reset (never write)"),
    *(
        Variable(
            f"v{n:05d}",
            None,
            ValueType.INT,
            description="Undocumented controller setting (never write)",
        )
        for n in (1050, 1051)
    ),
    *(
        Variable(
            f"v{n:05d}",
            None,
            ValueType.INT,
            description="Undocumented controller setting (never write)",
        )
        for n in range(1061, 1069)
    ),
)

_CATALOG: Final[tuple[Variable, ...]] = (
    *_IDENTITY,
    *_OPERATION,
    *_TEMPERATURES_AND_FANS,
    *_EXTERNAL_SENSORS,
    *_DEMAND_CONTROL,
    *_HEATING_BYPASS_FILTER,
    *_STATISTICS,
    *_FAULTS_AND_STATUS,
    *_UNSUPPORTED,
    *_NEVER_WRITE_ONLY,
)

#: Every variable named in the reference document, keyed by its name.
VARIABLES: Final[Mapping[str, Variable]] = {variable.name: variable for variable in _CATALOG}


def get_variable(name: str) -> Variable:
    """Return the catalog entry for ``name``.

    Raises :class:`~pyeasycontrols.exceptions.UnsupportedVariableError` when
    the name is not a known easyControls variable.
    """
    variable = VARIABLES.get(name)
    if variable is None:
        raise UnsupportedVariableError(name)
    return variable
