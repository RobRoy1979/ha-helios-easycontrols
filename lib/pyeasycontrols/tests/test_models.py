"""Tests for the typed data models."""

import dataclasses

import pytest

from pyeasycontrols import ControlMode, DeviceInfo, HolidayMode, OperatingMode, Snapshot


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
