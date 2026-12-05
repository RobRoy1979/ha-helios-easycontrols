"""Tests for the pure protocol encoding/decoding functions."""

from datetime import date, time

import pytest

from pyeasycontrols import get_variable
from pyeasycontrols.exceptions import (
    EasyControlsProtocolError,
    ReadOnlyVariableError,
    UnsupportedVariableError,
    ValueOutOfRangeError,
)
from pyeasycontrols.protocol import (
    REQUEST_REGISTER,
    answer_matches,
    check_value_range,
    check_writable,
    convert_value,
    encode_name_request,
    encode_value_request,
    extract_value,
    format_date,
    format_time,
    format_write_value,
    normalize_mac_address,
    parse_date,
    strip_nulls,
    times_match,
)


def test_request_register_address():
    assert REQUEST_REGISTER == 1


def test_encode_name_request_pads_to_even():
    # "v00104" (6 bytes) + NUL = 7 bytes, padded to one whole register pair.
    assert encode_name_request("v00104") == b"v00104\x00\x00"


def test_encode_name_request_odd_length_name():
    # A 7-character name already ends on an even boundary after the NUL.
    assert encode_name_request("v00104x") == b"v00104x\x00"


def test_encode_value_request_pads_to_exact_count():
    payload = encode_value_request("v00102", "3", 5)
    assert len(payload) == 10
    assert payload.startswith(b"v00102=3\x00")
    assert set(payload[8:]) == {0}


def test_encode_value_request_rejects_too_long():
    with pytest.raises(ValueError, match="does not fit"):
        encode_value_request("v00102", "1234567890", 5)


def test_encode_value_request_rejects_equals_in_value():
    with pytest.raises(ValueError, match="must not contain"):
        encode_value_request("v00102", "1=2", 5)


def test_encode_value_request_rejects_non_ascii():
    with pytest.raises(ValueError, match="ASCII"):
        encode_value_request("v00102", "árvíztűrő", 10)


def test_strip_nulls():
    assert strip_nulls(b"v00104=0.2\x00\x00\x00") == "v00104=0.2"
    assert strip_nulls(b"\x00\x00\x00\x00") == ""


def test_answer_matches():
    assert answer_matches(b"v00104=0.2\x00", "v00104")
    assert answer_matches(b"v00104\x00\x00", "v00104")
    assert not answer_matches(b"v00105=18.4\x00", "v00104")
    assert not answer_matches(b"\x00\x00", "v00104")


def test_extract_value():
    assert extract_value("v00104", b"v00104=0.2\x00\x00") == "0.2"


def test_extract_value_missing_sensor():
    assert extract_value("v00108", b"v00108=-\x00\x00") is None


def test_extract_value_empty_value():
    assert extract_value("v00108", b"v00108=\x00\x00") is None
    assert extract_value("v00108", b"v00108\x00\x00") is None


def test_extract_value_unsupported():
    with pytest.raises(UnsupportedVariableError):
        extract_value("v01120", b"\x00\x00\x00\x00")


def test_extract_value_wrong_name():
    with pytest.raises(EasyControlsProtocolError, match="another client"):
        extract_value("v00104", b"v00105=18.4\x00")


def test_extract_value_url_decodes():
    assert extract_value("v01071", b"v01071=KWL%20FTF%20AD1\x00") == "KWL FTF AD1"


@pytest.mark.parametrize(
    ("value", "expected"),
    [(True, "1"), (False, "0"), (3, "3"), (17.0, "17.0"), (17.5, "17.5"), ("text", "text")],
)
def test_format_write_value(value, expected):
    assert format_write_value(value) == expected


@pytest.mark.parametrize(
    ("name", "wire", "expected"),
    [
        ("v00101", "1", 1),
        ("v00104", "0.2", 0.2),
        ("v00094", "1", True),
        ("v00094", "0", False),
        ("v00000", "KWL EC 300W R", "KWL EC 300W R"),
        ("v00004", "04.12.26", "04.12.26"),
        ("v00005", "15:49:58", "15:49:58"),
        ("v01303", "00000000", "00000000"),
    ],
)
def test_convert_value(name, wire, expected):
    variable = get_variable(name)
    assert convert_value(variable, wire) == expected


def test_convert_value_rejects_garbage():
    with pytest.raises(EasyControlsProtocolError, match="not a valid"):
        convert_value(get_variable("v00104"), "warm")


def test_check_writable():
    check_writable(get_variable("v00102"))
    with pytest.raises(ReadOnlyVariableError):
        check_writable(get_variable("v00303"))


def test_check_value_range():
    variable = get_variable("v00102")
    check_value_range(variable, 3)
    check_value_range(variable, "3")
    with pytest.raises(ValueOutOfRangeError):
        check_value_range(variable, 7)
    with pytest.raises(ValueOutOfRangeError):
        check_value_range(variable, -1)


def test_check_value_range_without_bounds():
    check_value_range(get_variable("v00000"), "whatever")


def test_check_value_range_skips_non_numeric():
    check_value_range(get_variable("v00102"), "text")


def test_normalize_mac_address():
    assert normalize_mac_address("00:11:22:33:44:55") == "00:11:22:33:44:55"
    assert normalize_mac_address("001122334455") == "00:11:22:33:44:55"
    assert normalize_mac_address("00-11-22-33-44-55") == "00:11:22:33:44:55"
    assert normalize_mac_address(" a0:b1:c2:d3:e4:f5 ") == "A0:B1:C2:D3:E4:F5"


def test_normalize_mac_address_invalid():
    assert normalize_mac_address("not-a-mac") is None
    assert normalize_mac_address("00:11:22:33:44") is None


def test_format_date_and_time():
    assert format_date(date(2026, 12, 4)) == "04.12.26"
    assert format_time(time(15, 49, 58)) == "15:49:58"


def test_format_date_in_every_controller_format():
    # v00052: 0 dd.mm.yy, 1 mm.dd.yyyy, 2 yyyy.mm.dd.
    day = date(2026, 12, 4)
    assert format_date(day, 0) == "04.12.26"
    assert format_date(day, 1) == "12.04.2026"
    assert format_date(day, 2) == "2026.12.04"
    # An unknown format falls back to dd.mm.yy.
    assert format_date(day, 7) == "04.12.26"


def test_parse_date_in_every_controller_format():
    assert parse_date("04.12.26", 0) == date(2026, 12, 4)
    assert parse_date("12.04.2026", 1) == date(2026, 12, 4)
    assert parse_date("2026.12.04", 2) == date(2026, 12, 4)


def test_parse_date_returns_none_when_it_does_not_fit():
    assert parse_date("04.12.26", 2) is None
    assert parse_date("yesterday", 0) is None
    # A dash (value not available) is not a date.
    assert parse_date("-", 0) is None


def test_times_match_within_tolerance():
    written = time(15, 49, 58)
    assert times_match(written, "15:49:58")
    assert times_match(written, "15:49:59")
    assert times_match(written, "15:50:00")
    assert not times_match(written, "15:50:01")
    # The difference wraps on the 24-hour clock.
    assert times_match(time(23, 59, 59), "00:00:01")
    assert not times_match(time(23, 59, 59), "00:00:03")
    # Text that is not hh:mm:ss never matches.
    assert not times_match(written, "15:49")
    assert not times_match(written, "-")
