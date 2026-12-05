"""Tests for the easyControls variable catalog."""

import json
import re
from pathlib import Path

import pytest

from pyeasycontrols import VARIABLES, UnsupportedVariableError, ValueType, Variable, get_variable

FIXTURE_PATH = Path(__file__).resolve().parents[3] / "tests" / "fixtures" / "kwl_ec_300w_r.json"

# Variables present in the recorded fixture but named nowhere in the reference
# document; they must not be catalogued.
UNDOCUMENTED_IN_FIXTURE = {"v00007", "v00008"}

# The manufacturer's "never write" list, expanded to single names.
NEVER_WRITE = {
    "v00000",
    "v00001",
    "v00003",
    *(f"v{n:05d}" for n in range(12, 20)),
    *(f"v{n:05d}" for n in (21, 22, 23, 25, 26, 27, 28, 29, 30, 31, 32)),
    "v00053",
    "v00303",
    "v00304",
    *(f"v{n:05d}" for n in range(1017, 1022)),
    "v01041",
    "v01042",
    "v01050",
    "v01051",
    *(f"v{n:05d}" for n in range(1061, 1069)),
    "v02013",
}

# Variables the reference table marks writable (RW) and that are not on the
# never-write list.
EXPECTED_WRITABLE = {
    "v00004",
    "v00005",
    "v00006",
    "v00020",
    "v00024",
    "v00033",
    "v00034",
    "v00035",
    "v00036",
    "v00037",
    "v00038",
    "v00039",
    "v00040",
    "v00041",
    "v00042",
    "v00043",
    "v00051",
    "v00052",
    "v00091",
    "v00092",
    "v00094",
    "v00096",
    "v00097",
    "v00099",
    "v00101",
    "v00102",
    "v00201",
    "v00601",
    "v00602",
    "v00603",
    "v00604",
    "v00605",
    "v00606",
    "v01010",
    "v01031",
    "v01032",
    "v01035",
    "v01036",
    "v01037",
    "v02015",
}


def load_fixture() -> dict[str, str | None]:
    """Return the recorded variable values of the KWL EC 300 W R."""
    fixture = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))
    variables: dict[str, str | None] = fixture["variables"]
    return variables


def test_names_are_well_formed():
    """Every catalog name is a vNNNNN identifier."""
    for name in VARIABLES:
        assert re.fullmatch(r"v\d{5}", name)


def test_every_documented_fixture_variable_is_catalogued():
    """The catalog covers every fixture variable the reference documents."""
    fixture = load_fixture()
    documented = set(fixture) - UNDOCUMENTED_IN_FIXTURE
    missing = documented - set(VARIABLES)
    assert not missing


def test_undocumented_fixture_variables_are_not_catalogued():
    """Variables the reference never names stay out of the catalog."""
    fixture = load_fixture()
    for name in UNDOCUMENTED_IN_FIXTURE:
        assert name in fixture
        assert name not in VARIABLES


@pytest.mark.parametrize(
    ("name", "count"),
    [
        ("v00000", 20),
        ("v00002", 13),
        ("v00104", 8),
        ("v00111", 6),
        ("v00119", 8),
        ("v00128", 6),
        ("v00136", 6),
        ("v01071", 12),
        ("v02020", 5),
        ("v01303", 20),
        ("v01304", 8),
        ("v02015", 5),
    ],
)
def test_documented_counts(name, count):
    """Spot-checks of the register counts from the reference table."""
    assert VARIABLES[name].count == count


def test_never_write_list_is_catalogued_and_not_writable():
    """Nothing on the never-write list may be writable."""
    assert NEVER_WRITE.issubset(VARIABLES)
    for name in NEVER_WRITE:
        assert not VARIABLES[name].writable, name


def test_rw_table_variables_are_writable():
    """Variables the table marks RW (and that are not never-write) are writable."""
    for name in EXPECTED_WRITABLE:
        assert VARIABLES[name].writable, name


def test_read_only_table_variables():
    """Variables the table marks R only are not writable."""
    for name in ("v00002", "v00103", "v00104", "v00348", "v01101", "v01300"):
        assert VARIABLES[name].readable
        assert not VARIABLES[name].writable, name


def test_clear_error_is_write_only():
    """v02015 is the one write-only variable."""
    variable = VARIABLES["v02015"]
    assert variable.writable
    assert not variable.readable


def test_ranges_are_consistent():
    """Documented ranges are ordered and writable variables have a count."""
    for variable in VARIABLES.values():
        assert variable.count is None or variable.count > 0
        if variable.minimum is not None and variable.maximum is not None:
            assert variable.minimum <= variable.maximum, variable.name
        if variable.writable:
            assert variable.count is not None, variable.name


@pytest.mark.parametrize(
    ("name", "minimum", "maximum"),
    [
        ("v00051", -12, 14),
        ("v00052", 0, 2),
        ("v00020", 0, 1),
        ("v00101", 0, 1),
        ("v00102", 0, 4),
        ("v00103", 0, 100),
        ("v00091", 5, 180),
        ("v00092", 0, 4),
        ("v00093", 0, 180),
        ("v00096", 5, 180),
        ("v00097", 0, 4),
        ("v00098", 0, 180),
        ("v00601", 0, 2),
        ("v00602", 1, 4),
        ("v00605", 1, 24),
        ("v00606", 5, 300),
        ("v00033", 0, 2),
        ("v00034", 20, 80),
        ("v00035", 5, 20),
        ("v00036", 0, 24),
        ("v00037", 0, 2),
        ("v00038", 300, 2000),
        ("v00039", 50, 400),
        ("v00040", 0, 2),
        ("v00041", 300, 2000),
        ("v00042", 50, 400),
        ("v00043", 10, 25),
        ("v00201", 0, 6),
        ("v01010", 1, 4),
        ("v01035", 10, 40),
        ("v01036", 5, 20),
        ("v01037", 3, 10),
        ("v01032", 0, 12),
    ],
)
def test_documented_ranges(name, minimum, maximum):
    """Spot-checks of the documented value ranges."""
    variable = VARIABLES[name]
    assert variable.minimum == minimum
    assert variable.maximum == maximum


def test_fixture_values_match_catalog_types():
    """Every recorded value parses as the catalog's value type."""
    date_re = re.compile(r"\d{2,4}\.\d{2}\.\d{2,4}")
    time_re = re.compile(r"\d{2}:\d{2}:\d{2}")
    checked = 0
    for name, value in load_fixture().items():
        variable = VARIABLES.get(name)
        if variable is None or value is None or value == "-":
            continue
        checked += 1
        match variable.value_type:
            case ValueType.INT:
                int(value)
            case ValueType.FLOAT:
                float(value)
            case ValueType.STR:
                assert value
            case ValueType.BOOL:
                assert value in {"0", "1"}
            case ValueType.DATE:
                assert date_re.fullmatch(value), value
            case ValueType.TIME:
                assert time_re.fullmatch(value), value
            case ValueType.BITSTRING:
                assert set(value) <= {"0", "1"}
            case _:  # pragma: no cover - ValueType is closed
                pytest.fail(f"unhandled value type {variable.value_type}")
    assert checked > 100


def test_get_variable_returns_entry():
    """get_variable returns the catalog entry of a known name."""
    assert get_variable("v00104") is VARIABLES["v00104"]


def test_get_variable_unknown_name():
    """An unknown name raises UnsupportedVariableError."""
    with pytest.raises(UnsupportedVariableError):
        get_variable("v99999")


@pytest.mark.parametrize(
    "overrides",
    [
        {"count": 0},
        {"count": -1},
        {"minimum": 5, "maximum": 1},
        {"count": None, "writable": True},
        {"readable": False, "writable": False},
    ],
)
def test_variable_validation(overrides):
    """Inconsistent catalog entries are rejected at construction."""
    fields = {"name": "v00001", "count": 5, "value_type": ValueType.INT, **overrides}
    with pytest.raises(ValueError, match="v00001"):
        Variable(**fields)
