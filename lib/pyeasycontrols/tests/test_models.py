"""Tests for the typed data models."""

import dataclasses
import logging

import pytest

from pyeasycontrols import (
    ControlMode,
    DeviceInfo,
    HolidayMode,
    OperatingMode,
    Snapshot,
    get_variable,
)
from pyeasycontrols.models import _SNAPSHOT_PARSERS

#: A value mapping with every variable that feeds a typed Snapshot field.
_FULL_VALUES = {
    "v00101": "1",
    "v00102": "3",
    "v00103": "60",
    "v00020": "0",
    "v00094": "1",
    "v00093": "180",
    "v00099": "0",
    "v00098": "0",
    "v00601": "2",
    "v01300": "0",
    "v01301": "1",
    "v01302": "1",
    "v00104": "0.2",
    "v00105": "18.4",
    "v00106": "3.5",
    "v00107": "22.9",
    "v00348": "1491",
    "v00349": "1525",
    "v00024": "1",
    "v00043": "17.0",
    "v01035": "22",
    "v01036": "17",
    "v00033": "1",
    "v00034": "45",
    "v00037": "2",
    "v00038": "1000",
    "v00040": "0",
    "v00041": "1200",
    "v00091": "180",
    "v00092": "4",
    "v00096": "120",
    "v00097": "0",
    "v01032": "6",
    "v01103": "2507087",
    "v01104": "2507087",
    "v01105": "1438",
    "v01106": "0",
}


def test_operating_mode_values():
    """OperatingMode mirrors the device integers."""
    assert OperatingMode.AUTO == 0
    assert OperatingMode.MANUAL == 1
    assert OperatingMode(0) is OperatingMode.AUTO
    assert OperatingMode(1) is OperatingMode.MANUAL


def test_holiday_mode_values():
    """HolidayMode mirrors the device integers."""
    assert HolidayMode.OFF == 0
    assert HolidayMode.INTERVAL == 1
    assert HolidayMode.CONSTANT == 2


def test_control_mode_values():
    """ControlMode mirrors the device integers (range 0..2 is authoritative)."""
    assert ControlMode.OFF == 0
    assert ControlMode.STEPPED == 1
    assert ControlMode.STEPLESS == 2
    with pytest.raises(ValueError, match="not a valid ControlMode"):
        ControlMode(3)


def test_device_info_defaults():
    """Only the model is required; identity fields default to None."""
    info = DeviceInfo(model="KWL EC 300W R")
    assert info.model == "KWL EC 300W R"
    assert info.order_number is None
    assert info.mac_address is None
    assert info.serial_number is None
    assert info.software_version is None


def test_device_info_is_frozen():
    """DeviceInfo cannot be modified after construction."""
    info = DeviceInfo(model="KWL EC 300W R")
    with pytest.raises(dataclasses.FrozenInstanceError):
        info.model = "other"  # type: ignore[misc]


def test_snapshot_defaults_are_empty():
    """A default Snapshot has no data at all."""
    snapshot = Snapshot()
    assert snapshot.operating_mode is None
    assert snapshot.fan_stage is None
    assert snapshot.fan_percent is None
    assert snapshot.outdoor_temperature is None
    assert snapshot.supply_fan_rpm is None
    assert snapshot.party_mode_active is None
    assert snapshot.holiday_mode is None
    assert snapshot.error_count is None
    assert snapshot.comfort_temperature is None
    assert snapshot.humidity_control is None
    assert snapshot.filter_interval_months is None
    assert snapshot.supply_fan_operating_minutes is None
    assert dict(snapshot.raw) == {}


def test_snapshot_holds_typed_and_raw_values():
    """Snapshot keeps typed fields and the raw ASCII values side by side."""
    snapshot = Snapshot(
        operating_mode=OperatingMode.MANUAL,
        fan_stage=3,
        fan_percent=60,
        outdoor_temperature=0.2,
        supply_temperature=18.4,
        exhaust_temperature=3.5,
        extract_temperature=22.9,
        supply_fan_rpm=1491,
        extract_fan_rpm=1525,
        party_mode_active=False,
        holiday_mode=HolidayMode.OFF,
        error_count=0,
        raw={"v00101": "1", "v00102": "3", "v00108": None},
    )
    assert snapshot.operating_mode is OperatingMode.MANUAL
    assert snapshot.fan_stage == 3
    assert snapshot.outdoor_temperature == 0.2
    assert snapshot.raw["v00101"] == "1"
    assert snapshot.raw["v00108"] is None


def test_snapshot_is_frozen():
    """Snapshot cannot be modified after construction."""
    snapshot = Snapshot()
    with pytest.raises(dataclasses.FrozenInstanceError):
        snapshot.fan_stage = 1  # type: ignore[misc]


def test_snapshot_raw_defaults_are_independent():
    """Each Snapshot gets its own raw mapping."""
    first = Snapshot()
    second = Snapshot()
    dict(first.raw)["v00101"] = "0"
    assert dict(second.raw) == {}


def test_parser_table_matches_snapshot_fields():
    """Every parser entry names a real Snapshot field and a catalogued variable."""
    field_names = {f.name for f in dataclasses.fields(Snapshot)}
    for field_name, variable_name, _ in _SNAPSHOT_PARSERS:
        assert field_name in field_names
        get_variable(variable_name)  # raises for unknown names


def test_from_values_parses_every_typed_field():
    """A complete value mapping fills every typed field."""
    snapshot = Snapshot.from_values(_FULL_VALUES)
    assert snapshot.operating_mode is OperatingMode.MANUAL
    assert snapshot.fan_stage == 3
    assert snapshot.fan_percent == 60
    assert snapshot.minimum_fan_stage == 0
    assert snapshot.party_mode_active is True
    assert snapshot.party_minutes_remaining == 180
    assert snapshot.quiet_mode_active is False
    assert snapshot.quiet_minutes_remaining == 0
    assert snapshot.holiday_mode is HolidayMode.CONSTANT
    assert snapshot.error_count == 0
    assert snapshot.warning_count == 1
    assert snapshot.info_count == 1
    assert snapshot.outdoor_temperature == 0.2
    assert snapshot.supply_temperature == 18.4
    assert snapshot.exhaust_temperature == 3.5
    assert snapshot.extract_temperature == 22.9
    assert snapshot.supply_fan_rpm == 1491
    assert snapshot.extract_fan_rpm == 1525
    assert snapshot.preheater_enabled is True
    assert snapshot.comfort_temperature == 17.0
    assert snapshot.bypass_room_temperature == 22.0
    assert snapshot.bypass_outdoor_temperature == 17.0
    assert snapshot.humidity_control is ControlMode.STEPPED
    assert snapshot.humidity_set_point == 45
    assert snapshot.co2_control is ControlMode.STEPLESS
    assert snapshot.co2_set_point == 1000
    assert snapshot.voc_control is ControlMode.OFF
    assert snapshot.voc_set_point == 1200
    assert snapshot.party_duration_minutes == 180
    assert snapshot.party_fan_stage == 4
    assert snapshot.quiet_duration_minutes == 120
    assert snapshot.quiet_fan_stage == 0
    assert snapshot.filter_interval_months == 6
    assert snapshot.supply_fan_operating_minutes == 2507087
    assert snapshot.extract_fan_operating_minutes == 2507087
    assert snapshot.preheater_operating_minutes == 1438
    assert snapshot.afterheater_operating_minutes == 0
    assert dict(snapshot.raw) == _FULL_VALUES


def test_from_values_keeps_unknown_and_none_raw_entries():
    """Everything read stays in raw, including None and non-field variables."""
    values = {**_FULL_VALUES, "v00108": None, "v01071": "KWL%20FTF%20AD1"}
    snapshot = Snapshot.from_values(values)
    assert snapshot.raw["v00108"] is None
    assert snapshot.raw["v01071"] == "KWL%20FTF%20AD1"


def test_from_values_missing_and_none_stay_none():
    """Missing variables and None values leave the typed fields empty."""
    snapshot = Snapshot.from_values({"v00101": "0", "v00108": None})
    assert snapshot.operating_mode is OperatingMode.AUTO
    assert snapshot.fan_stage is None
    assert snapshot.outdoor_temperature is None
    assert snapshot.comfort_temperature is None
    assert dict(snapshot.raw) == {"v00101": "0", "v00108": None}


def test_from_values_unparseable_values_do_not_raise(caplog):
    """Garbage values become None with a debug log, never an exception."""
    caplog.set_level(logging.DEBUG, logger="pyeasycontrols.models")
    snapshot = Snapshot.from_values(
        {
            "v00101": "7",  # unknown operating mode
            "v00102": "three",  # not an integer
            "v00094": "yes",  # not a 0/1 flag
            "v00104": "warm",  # not a float
            "v00033": "-3",  # outside the ControlMode range
        }
    )
    assert snapshot.operating_mode is None
    assert snapshot.fan_stage is None
    assert snapshot.party_mode_active is None
    assert snapshot.outdoor_temperature is None
    assert snapshot.humidity_control is None
    assert len(caplog.records) == 5
    assert all(record.levelno == logging.DEBUG for record in caplog.records)


def test_from_values_empty_mapping():
    """An empty mapping produces an empty snapshot."""
    snapshot = Snapshot.from_values({})
    assert snapshot == Snapshot()
