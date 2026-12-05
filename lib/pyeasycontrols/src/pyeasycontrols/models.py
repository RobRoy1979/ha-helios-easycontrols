"""Typed data models shared by the library and the Home Assistant integration.

The mode enums mirror the integer values the controller uses on the wire;
:data:`pyeasycontrols.variables.VARIABLES` keeps those variables typed as
plain integers because the Modbus payload is ASCII text.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import IntEnum
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Mapping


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
