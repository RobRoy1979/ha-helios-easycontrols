"""Tests for the integration's entity services, against the simulated fan.

Step 3d ships ``start_party``, ``start_quiet`` and ``set_holiday``, all
registered once per Home Assistant and targeted at the fan entity. The
tests assert the exact write sequence with the simulator's write log,
the immediate state update after each call, the schema's range rejection
(probatio's ``Invalid``, which the service registry re-raises), and the
mode-dependent field checks that refuse before any write.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

import probatio
import pytest
import yaml
from custom_components.helios_easycontrols.const import DOMAIN, FAN_VARIABLES
from custom_components.helios_easycontrols.services import HOLIDAY_MODE_OPTIONS
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import ATTR_ENTITY_ID
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from pytest_homeassistant_custom_component.common import MockConfigEntry

from pyeasycontrols import get_variable
from pyeasycontrols.testing import FakeEasyControls

from .test_init import _entry
from .test_sensor import _find

#: The services.yaml file of the integration, next to the custom component.
SERVICES_YAML = (
    Path(__file__).parent.parent / "custom_components" / "helios_easycontrols" / "services.yaml"
)

#: Every number field of services.yaml and the catalog variable whose
#: documented range its selector must mirror.
YAML_FIELD_VARIABLES = {
    ("start_party", "duration"): "v00091",
    ("start_party", "fan_stage"): "v00092",
    ("start_quiet", "duration"): "v00096",
    ("start_quiet", "fan_stage"): "v00097",
    ("set_holiday", "fan_stage"): "v00602",
    ("set_holiday", "interval_hours"): "v00605",
    ("set_holiday", "on_minutes"): "v00606",
}

#: The three services the integration registers in ``async_setup``.
SERVICES = ("start_party", "start_quiet", "set_holiday")

#: The holiday dates the interval/constant tests program (the fixture's
#: controller date format is v00052 = 2, "yyyy.mm.dd").
_START = date(2027, 1, 1)
_END = date(2027, 1, 14)
_START_TEXT = "2027.01.01"
_END_TEXT = "2027.01.14"


async def _setup(hass: HomeAssistant, fan: FakeEasyControls) -> tuple[MockConfigEntry, str]:
    """Set up the entry and return it with the fan entity id."""
    entry = _entry(hass, fan)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    entity = _find(hass, entry.entry_id, "ventilation")
    assert entity is not None
    return entry, entity.entity_id


async def _call(hass: HomeAssistant, service: str, entity_id: str, **data: object) -> None:
    """Call one integration service on the fan entity, blocking."""
    await hass.services.async_call(
        DOMAIN, service, {ATTR_ENTITY_ID: entity_id, **data}, blocking=True
    )


def _holiday_state(hass: HomeAssistant, entry: MockConfigEntry) -> str | None:
    """Return the holiday program sensor's state, if it exists."""
    entity = _find(hass, entry.entry_id, "holiday_program")
    assert entity is not None
    state = hass.states.get(entity.entity_id)
    assert state is not None
    return state.state


async def test_services_registered_and_survive_unload(
    hass: HomeAssistant, fake_fan: FakeEasyControls
) -> None:
    """The services exist after the entry is set up and still after unloading.

    They belong to the integration, not to a config entry, so unloading
    the entry (or having no entry at all) does not remove them.
    """
    entry, _entity_id = await _setup(hass, fake_fan)
    for service in SERVICES:
        assert hass.services.has_service(DOMAIN, service)

    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    for service in SERVICES:
        assert hass.services.has_service(DOMAIN, service)


async def test_start_party_with_all_fields(hass: HomeAssistant, fake_fan: FakeEasyControls) -> None:
    """Duration and stage write v00091/v00092, then activate v00094."""
    _entry_ref, entity_id = await _setup(hass, fake_fan)
    fake_fan.commands.clear()

    await _call(hass, "start_party", entity_id, duration=120, fan_stage=3)
    assert fake_fan.write_commands == ["v00091=120", "v00092=3", "v00094=1"]
    assert set(fake_fan.read_commands) <= set(FAN_VARIABLES) | {"v00091", "v00092"}
    state = hass.states.get(entity_id)
    assert state is not None
    assert state.attributes["preset_mode"] == "party"


async def test_start_party_without_optional_fields(
    hass: HomeAssistant, fake_fan: FakeEasyControls
) -> None:
    """Without the optional fields only the activation write goes out."""
    _entry_ref, entity_id = await _setup(hass, fake_fan)
    fake_fan.commands.clear()

    await _call(hass, "start_party", entity_id)
    assert fake_fan.write_commands == ["v00094=1"]
    state = hass.states.get(entity_id)
    assert state is not None
    assert state.attributes["preset_mode"] == "party"


async def test_start_quiet_with_all_fields(hass: HomeAssistant, fake_fan: FakeEasyControls) -> None:
    """Duration and stage write v00096/v00097, then activate v00099."""
    _entry_ref, entity_id = await _setup(hass, fake_fan)
    fake_fan.commands.clear()

    await _call(hass, "start_quiet", entity_id, duration=90, fan_stage=1)
    assert fake_fan.write_commands == ["v00096=90", "v00097=1", "v00099=1"]
    assert set(fake_fan.read_commands) <= set(FAN_VARIABLES) | {"v00096", "v00097"}
    state = hass.states.get(entity_id)
    assert state is not None
    assert state.attributes["preset_mode"] == "quiet"


async def test_start_quiet_without_optional_fields(
    hass: HomeAssistant, fake_fan: FakeEasyControls
) -> None:
    """Without the optional fields only the activation write goes out."""
    _entry_ref, entity_id = await _setup(hass, fake_fan)
    fake_fan.commands.clear()

    await _call(hass, "start_quiet", entity_id)
    assert fake_fan.write_commands == ["v00099=1"]
    state = hass.states.get(entity_id)
    assert state is not None
    assert state.attributes["preset_mode"] == "quiet"


async def test_set_holiday_off_writes_only_the_mode(
    hass: HomeAssistant, fake_fan: FakeEasyControls
) -> None:
    """The off mode writes v00601 = 0 only, and the sensor follows."""
    # A running interval program first, so the switch-off is visible.
    fake_fan.values["v00601"] = "1"
    entry, entity_id = await _setup(hass, fake_fan)
    assert _holiday_state(hass, entry) == "interval"
    fake_fan.commands.clear()

    await _call(hass, "set_holiday", entity_id, mode="off")
    assert fake_fan.write_commands == ["v00601=0"]
    assert set(fake_fan.read_commands) <= {"v00601"}
    assert _holiday_state(hass, entry) == "off"
    # The off mode ignores every other field it may have been given.
    fake_fan.commands.clear()
    await _call(hass, "set_holiday", entity_id, mode="off", fan_stage=4, interval_hours=3)
    assert fake_fan.write_commands == ["v00601=0"]


async def test_set_holiday_interval(hass: HomeAssistant, fake_fan: FakeEasyControls) -> None:
    """The interval mode programs the schedule with the mode written last."""
    entry, entity_id = await _setup(hass, fake_fan)
    fake_fan.commands.clear()

    await _call(
        hass,
        "set_holiday",
        entity_id,
        mode="interval",
        start_date=_START,
        end_date=_END,
        fan_stage=2,
        interval_hours=3,
        on_minutes=30,
    )
    # The dates go out in the controller's v00052 format (fixture: 2),
    # the parameters before the mode, so a failed write never leaves a
    # half-programmed schedule running.
    assert fake_fan.write_commands == [
        f"v00603={_START_TEXT}",
        f"v00604={_END_TEXT}",
        "v00602=2",
        "v00605=3",
        "v00606=30",
        "v00601=1",
    ]
    # The date format read (v00052) and the targeted mode refresh.
    assert "v00052" in fake_fan.read_commands
    assert "v00601" in fake_fan.read_commands
    assert _holiday_state(hass, entry) == "interval"


async def test_set_holiday_constant_reads_the_current_params(
    hass: HomeAssistant, fake_fan: FakeEasyControls
) -> None:
    """Constant mode uses the controller's v00605/v00606 values."""
    entry, entity_id = await _setup(hass, fake_fan)
    fake_fan.commands.clear()

    await _call(
        hass,
        "set_holiday",
        entity_id,
        mode="constant",
        start_date=_START,
        end_date=_END,
        fan_stage=1,
    )
    # The fixture holds v00605 = 2 and v00606 = 60; the call gives neither.
    assert fake_fan.write_commands == [
        f"v00603={_START_TEXT}",
        f"v00604={_END_TEXT}",
        "v00602=1",
        "v00605=2",
        "v00606=60",
        "v00601=2",
    ]
    assert _holiday_state(hass, entry) == "constant"


async def test_set_holiday_constant_falls_back_to_catalog_minimum(
    hass: HomeAssistant, fake_fan: FakeEasyControls
) -> None:
    """Unreadable v00605/v00606 fall back to the catalog minimums."""
    fake_fan.values["v00605"] = "-"
    fake_fan.values["v00606"] = "-"
    _entry_ref, entity_id = await _setup(hass, fake_fan)
    fake_fan.commands.clear()

    await _call(
        hass,
        "set_holiday",
        entity_id,
        mode="constant",
        start_date=_START,
        end_date=_END,
        fan_stage=1,
    )
    assert "v00605=1" in fake_fan.write_commands
    assert "v00606=5" in fake_fan.write_commands
    assert fake_fan.write_commands[-1] == "v00601=2"


@pytest.mark.parametrize(
    ("service", "data"),
    [
        ("start_party", {"duration": 200}),
        ("start_party", {"duration": 4}),
        ("start_party", {"fan_stage": 5}),
        ("start_quiet", {"duration": 181}),
        ("start_quiet", {"fan_stage": -1}),
        ("set_holiday", {"mode": "interval", "fan_stage": 0}),
        ("set_holiday", {"mode": "interval", "fan_stage": 5}),
        ("set_holiday", {"mode": "interval", "interval_hours": 25}),
        ("set_holiday", {"mode": "interval", "on_minutes": 4}),
        ("set_holiday", {"mode": "turbo"}),
    ],
)
async def test_schema_rejects_out_of_range_values(
    hass: HomeAssistant, fake_fan: FakeEasyControls, service: str, data: dict[str, object]
) -> None:
    """The schema's ranges (from the catalog) refuse bad values.

    Home Assistant's service registry re-raises probatio's ``Invalid``
    (it is not a voluptuous error and not a ServiceValidationError), so
    the test asserts that type and that nothing reached the fan.
    """
    _entry_ref, entity_id = await _setup(hass, fake_fan)
    fake_fan.commands.clear()

    with pytest.raises(probatio.Invalid):
        await _call(hass, service, entity_id, **data)
    assert fake_fan.write_commands == []


@pytest.mark.parametrize(
    ("mode", "missing"),
    [
        ("interval", "start_date"),
        ("interval", "end_date"),
        ("interval", "fan_stage"),
        ("interval", "interval_hours"),
        ("interval", "on_minutes"),
        ("constant", "start_date"),
        ("constant", "end_date"),
        ("constant", "fan_stage"),
    ],
)
async def test_missing_holiday_field_refused_before_any_write(
    hass: HomeAssistant, fake_fan: FakeEasyControls, mode: str, missing: str
) -> None:
    """A field the mode needs raises the translated error, writing nothing."""
    _entry_ref, entity_id = await _setup(hass, fake_fan)
    fake_fan.commands.clear()
    data: dict[str, object] = {"mode": mode, "start_date": _START, "end_date": _END, "fan_stage": 2}
    if mode == "interval":
        data["interval_hours"] = 3
        data["on_minutes"] = 30
    del data[missing]

    with pytest.raises(ServiceValidationError) as excinfo:
        await _call(hass, "set_holiday", entity_id, **data)
    assert excinfo.value.translation_key == "holiday_field_required"
    assert excinfo.value.translation_placeholders == {"field": missing}
    assert fake_fan.write_commands == []


async def test_holiday_end_before_start_refused(
    hass: HomeAssistant, fake_fan: FakeEasyControls
) -> None:
    """An end date before the start date raises, writing nothing."""
    _entry_ref, entity_id = await _setup(hass, fake_fan)
    fake_fan.commands.clear()

    with pytest.raises(ServiceValidationError) as excinfo:
        await _call(
            hass,
            "set_holiday",
            entity_id,
            mode="interval",
            start_date=_END,
            end_date=_START,
            fan_stage=2,
            interval_hours=3,
            on_minutes=30,
        )
    assert excinfo.value.translation_key == "holiday_end_before_start"
    assert fake_fan.write_commands == []


async def test_holiday_start_in_the_past_is_allowed(
    hass: HomeAssistant, fake_fan: FakeEasyControls
) -> None:
    """A past start date programs and activates like any other date.

    The controller accepts past dates (a program that should have run
    recently is a legitimate thing to start), so the integration does not
    refuse them either.
    """
    entry, entity_id = await _setup(hass, fake_fan)
    fake_fan.commands.clear()

    await _call(
        hass,
        "set_holiday",
        entity_id,
        mode="interval",
        start_date=date(2020, 1, 1),
        end_date=date(2020, 1, 2),
        fan_stage=1,
        interval_hours=2,
        on_minutes=10,
    )
    assert fake_fan.write_commands == [
        "v00603=2020.01.01",
        "v00604=2020.01.02",
        "v00602=1",
        "v00605=2",
        "v00606=10",
        "v00601=1",
    ]
    assert _holiday_state(hass, entry) == "interval"


async def test_write_failure_raises_homeassistant_error(
    hass: HomeAssistant, fake_fan: FakeEasyControls
) -> None:
    """A service write through a dropped connection maps to the translated error."""
    _entry_ref, entity_id = await _setup(hass, fake_fan)
    fake_fan.drop_connection = True

    with pytest.raises(HomeAssistantError) as excinfo:
        await _call(hass, "start_party", entity_id, duration=60)
    assert excinfo.value.translation_key == "command_failed"


def test_services_yaml_ranges_match_the_catalog() -> None:
    """Every number selector of services.yaml mirrors its catalog range.

    The schemas take their ranges from the library's variable catalog;
    services.yaml (the UI-facing copy) repeats them by hand, so this
    test loads the file and compares every number field against the
    catalog. A field missing from the mapping fails too: a new number
    field without a range check would slip through silently.
    """
    data: dict[str, object] = yaml.safe_load(SERVICES_YAML.read_text(encoding="utf-8"))
    services = data if isinstance(data, dict) else {}
    number_fields: set[tuple[str, str]] = set()
    for service, service_data in services.items():
        if not isinstance(service_data, dict):
            continue
        fields = service_data.get("fields")
        if not isinstance(fields, dict):
            continue
        for field, field_data in fields.items():
            if not isinstance(field_data, dict):
                continue
            selector = field_data.get("selector")
            if isinstance(selector, dict) and "number" in selector:
                number_fields.add((str(service), str(field)))
    assert number_fields == set(YAML_FIELD_VARIABLES)
    for (service, field), variable in YAML_FIELD_VARIABLES.items():
        service_data = services[service]
        assert isinstance(service_data, dict)
        fields = service_data["fields"]
        assert isinstance(fields, dict)
        selector = fields[field]["selector"]["number"]
        entry = get_variable(variable)
        assert selector["min"] == entry.minimum, f"{service}.{field} minimum drifted"
        assert selector["max"] == entry.maximum, f"{service}.{field} maximum drifted"


def test_services_yaml_holiday_mode_options_match_the_schema() -> None:
    """The holiday mode selector lists exactly the modes the schema accepts.

    hassfest requires ``options`` on a select selector; the translated labels
    come from ``selector.holiday_mode`` in the translations.
    """
    data = yaml.safe_load(SERVICES_YAML.read_text(encoding="utf-8"))
    select = data["set_holiday"]["fields"]["mode"]["selector"]["select"]
    assert tuple(select["options"]) == HOLIDAY_MODE_OPTIONS
    assert select["translation_key"] == "holiday_mode"
