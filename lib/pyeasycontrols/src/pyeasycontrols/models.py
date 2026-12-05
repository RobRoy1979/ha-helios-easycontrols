"""Typed data models shared by the library and the Home Assistant integration.

The mode enums mirror the integer values the controller uses on the wire;
:data:`pyeasycontrols.variables.VARIABLES` keeps those variables typed as
plain integers because the Modbus payload is ASCII text.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from enum import IntEnum
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

_LOGGER = logging.getLogger(__name__)


class OperatingMode(IntEnum):
    """Operating mode of the ventilation unit (``v00101``)."""

    AUTO = 0
    MANUAL = 1


class HolidayMode(IntEnum):
    """Holiday program running on the controller (``v00601``)."""

    OFF = 0
    INTERVAL = 1
    CONSTANT = 2


class ControlMode(IntEnum):
    """Demand-control mode of humidity, CO2 or VOC (``v00033``/``v00037``/``v00040``).

    The function description's text for CO2/VOC mentions "2 = stepped,
    3 = stepless" but gives the range 0..2; the measured device and the
    range are treated as authoritative.
    """

    OFF = 0
    STEPPED = 1
    STEPLESS = 2


def _parse_int(value: str) -> int:
    """Parse an integer variable value; raises ``ValueError`` on garbage."""
    return int(value)


def _parse_float(value: str) -> float:
    """Parse a float variable value; raises ``ValueError`` on garbage."""
    return float(value)


def _parse_bool(value: str) -> bool:
    """Parse a 0/1 flag; anything else raises ``ValueError``."""
    if value == "0":
        return False
    if value == "1":
        return True
    msg = f"expected a 0/1 flag, got {value!r}"
    raise ValueError(msg)


def _enum_parser[E: IntEnum](enum_cls: type[E]) -> Callable[[str], E]:
    """Build a parser for an integer-coded enum variable."""

    def parse(value: str) -> E:
        return enum_cls(int(value))

    return parse


#: ``(Snapshot field, variable name, parser)`` for every typed field built by
#: :meth:`Snapshot.from_values`. Variables are the ones the reference
#: documents for each field; a variable that is missing, ``-`` (read as
#: ``None``) or unparseable leaves the field ``None``.
_SNAPSHOT_PARSERS: tuple[tuple[str, str, Callable[[str], object]], ...] = (
    # Operation (fast cycle).
    ("operating_mode", "v00101", _enum_parser(OperatingMode)),
    ("fan_stage", "v00102", _parse_int),
    ("fan_percent", "v00103", _parse_int),
    ("minimum_fan_stage", "v00020", _parse_int),
    ("party_mode_active", "v00094", _parse_bool),
    ("party_minutes_remaining", "v00093", _parse_int),
    ("quiet_mode_active", "v00099", _parse_bool),
    ("quiet_minutes_remaining", "v00098", _parse_int),
    ("holiday_mode", "v00601", _enum_parser(HolidayMode)),
    ("error_count", "v01300", _parse_int),
    ("warning_count", "v01301", _parse_int),
    ("info_count", "v01302", _parse_int),
    # Temperatures and fan speeds (fast cycle).
    ("outdoor_temperature", "v00104", _parse_float),
    ("supply_temperature", "v00105", _parse_float),
    ("exhaust_temperature", "v00106", _parse_float),
    ("extract_temperature", "v00107", _parse_float),
    ("supply_fan_rpm", "v00348", _parse_int),
    ("extract_fan_rpm", "v00349", _parse_int),
    # Settings (slow cycle).
    ("preheater_enabled", "v00024", _parse_bool),
    ("comfort_temperature", "v00043", _parse_float),
    ("bypass_room_temperature", "v01035", _parse_float),
    ("bypass_outdoor_temperature", "v01036", _parse_float),
    ("humidity_control", "v00033", _enum_parser(ControlMode)),
    ("humidity_set_point", "v00034", _parse_int),
    ("co2_control", "v00037", _enum_parser(ControlMode)),
    ("co2_set_point", "v00038", _parse_int),
    ("voc_control", "v00040", _enum_parser(ControlMode)),
    ("voc_set_point", "v00041", _parse_int),
    ("party_duration_minutes", "v00091", _parse_int),
    ("party_fan_stage", "v00092", _parse_int),
    ("quiet_duration_minutes", "v00096", _parse_int),
    ("quiet_fan_stage", "v00097", _parse_int),
    ("filter_interval_months", "v01032", _parse_int),
    # Operating-time statistics (slow cycle).
    ("supply_fan_operating_minutes", "v01103", _parse_int),
    ("extract_fan_operating_minutes", "v01104", _parse_int),
    ("preheater_operating_minutes", "v01105", _parse_int),
    ("afterheater_operating_minutes", "v01106", _parse_int),
)


@dataclass(frozen=True, slots=True)
class DeviceInfo:
    """Identity of a fan, read once during setup and reconfiguration."""

    model: str
    order_number: str | None = None
    mac_address: str | None = None
    serial_number: str | None = None
    software_version: str | None = None


@dataclass(frozen=True, slots=True)
class Snapshot:
    """One update cycle of the fan.

    Every typed field is optional: sensors that are not fitted read ``-`` on
    the device and variables the firmware does not support answer with an
    empty block, and both map to ``None`` instead of an error. ``raw`` keeps
    the decoded ASCII value of every variable that was read, so nothing is
    lost that the entities or diagnostics might need later.
    """

    # Operation (fast cycle).
    operating_mode: OperatingMode | None = None
    fan_stage: int | None = None
    fan_percent: int | None = None
    minimum_fan_stage: int | None = None
    party_mode_active: bool | None = None
    party_minutes_remaining: int | None = None
    quiet_mode_active: bool | None = None
    quiet_minutes_remaining: int | None = None
    holiday_mode: HolidayMode | None = None
    error_count: int | None = None
    warning_count: int | None = None
    info_count: int | None = None

    # Temperatures and fan speeds (fast cycle).
    outdoor_temperature: float | None = None
    supply_temperature: float | None = None
    exhaust_temperature: float | None = None
    extract_temperature: float | None = None
    supply_fan_rpm: int | None = None
    extract_fan_rpm: int | None = None

    # Settings (slow cycle).
    preheater_enabled: bool | None = None
    comfort_temperature: float | None = None
    bypass_room_temperature: float | None = None
    bypass_outdoor_temperature: float | None = None
    humidity_control: ControlMode | None = None
    humidity_set_point: int | None = None
    co2_control: ControlMode | None = None
    co2_set_point: int | None = None
    voc_control: ControlMode | None = None
    voc_set_point: int | None = None
    party_duration_minutes: int | None = None
    party_fan_stage: int | None = None
    quiet_duration_minutes: int | None = None
    quiet_fan_stage: int | None = None
    filter_interval_months: int | None = None

    # Operating-time statistics (slow cycle).
    supply_fan_operating_minutes: int | None = None
    extract_fan_operating_minutes: int | None = None
    preheater_operating_minutes: int | None = None
    afterheater_operating_minutes: int | None = None

    # Raw ASCII values, keyed by variable name (``v00104`` etc.).
    raw: Mapping[str, str | None] = field(default_factory=dict)

    @classmethod
    def from_values(cls, values: Mapping[str, str | None]) -> Snapshot:
        """Build a snapshot from raw ASCII variable values.

        Every typed field listed in :data:`_SNAPSHOT_PARSERS` is parsed from
        its variable's value. A variable that is missing, ``None`` (sensor
        not fitted or not supported) or carries an unparseable value leaves
        the field ``None`` and is logged at debug level; parsing never
        raises. The whole mapping is kept in :attr:`raw` unchanged.
        """
        parsed: dict[str, object] = {"raw": dict(values)}
        for field_name, variable_name, parse in _SNAPSHOT_PARSERS:
            value = values.get(variable_name)
            if value is None:
                continue
            try:
                parsed[field_name] = parse(value)
            except ValueError:
                _LOGGER.debug(
                    "Could not parse the value %r of %s; the field stays None", value, variable_name
                )
        # mypy cannot check that the dynamically built keyword arguments
        # match the dataclass fields; _SNAPSHOT_PARSERS is covered by tests
        # that parse every field of a fixture-sized value mapping.
        return cls(**parsed)  # type: ignore[arg-type]
