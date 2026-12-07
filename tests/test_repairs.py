"""Tests for the two repair issues of the Helios easyControls integration.

The clock drift issue is raised by the coordinator when the controller's
clock (``v00004``/``v00005`` in the ``v00052`` format) differs from the
Home Assistant time by more than the threshold, and the fix flow writes
the HA time to the fan. The unreachable issue is raised when a run of
failed updates lasts an hour. The tests freeze time (pytest-freezer) and
set the simulated fan's clock values directly.
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from custom_components.helios_easycontrols.const import (
    CLOCK_DRIFT_THRESHOLD_MINUTES,
    DOMAIN,
    clock_drift_issue_id,
    unreachable_issue_id,
)
from custom_components.helios_easycontrols.coordinator import HeliosCoordinator
from custom_components.helios_easycontrols.repairs import ClockDriftFixFlow, async_create_fix_flow
from freezegun.api import FrozenDateTimeFactory
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers import issue_registry as ir
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry

from pyeasycontrols.exceptions import EasyControlsError
from pyeasycontrols.protocol import DATE_FORMAT_STRFTIME
from pyeasycontrols.testing import FakeEasyControls

from .test_init import _entry


@pytest.fixture(autouse=True)
def _no_retry_backoff(monkeypatch: pytest.MonkeyPatch) -> None:
    """Zero the library's race-retry backoff for every test in this file.

    freezegun also patches ``time.monotonic``, which stops the event
    loop's clock: under the freezer any ``asyncio.sleep`` would wait
    forever, and the shared-register race fails a read by sleeping
    between retries. The backoff is irrelevant here - the tests drive
    the coordinator's failure tracking, not the library's retry timing.
    """
    monkeypatch.setattr("pyeasycontrols.client.READ_RETRY_DELAY", 0.0)


async def _setup(
    hass: HomeAssistant, fan: FakeEasyControls, **options: object
) -> tuple[MockConfigEntry, HeliosCoordinator]:
    """Set up the entry and return it with the coordinator."""
    entry = _entry(hass, fan, **options)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    assert entry.runtime_data is not None
    return entry, entry.runtime_data


def _issue(hass: HomeAssistant, issue_id: str) -> ir.RepairIssue | None:
    """Return the repair issue of the integration, or None when absent."""
    return ir.async_get(hass).async_get_issue(DOMAIN, issue_id)


def _set_controller_clock(fan: FakeEasyControls, moment: datetime, date_format: int = 2) -> None:
    """Make the simulated fan report ``moment`` as its clock.

    The date is written in the controller's own ``v00052`` format, the
    time as ``hh:mm:ss``; both are naive local values, like the fan's.
    """
    fan.values["v00052"] = str(date_format)
    fan.values["v00004"] = moment.strftime(DATE_FORMAT_STRFTIME[date_format])
    fan.values["v00005"] = moment.strftime("%H:%M:%S")


def _ha_naive() -> datetime:
    """Return the Home Assistant time as a naive local datetime."""
    return dt_util.now().replace(tzinfo=None)


def _controller_moment(time_str: str) -> datetime:
    """Return a naive local datetime from an ``hh:mm:ss`` wall-clock string.

    The simulated controller clock is naive by design (like the fan's
    own), so the naive construction is intentional.
    """
    return datetime.strptime(time_str, "%H:%M:%S")  # noqa: DTZ007


async def test_drift_above_threshold_creates_issue(
    hass: HomeAssistant, fake_fan: FakeEasyControls, freezer: FrozenDateTimeFactory
) -> None:
    """A controller clock off by more than the threshold raises the issue."""
    freezer.move_to("2026-12-06 12:00:00+01:00")
    _set_controller_clock(fake_fan, _ha_naive() - timedelta(minutes=30))
    entry, _coordinator = await _setup(hass, fake_fan)

    issue = _issue(hass, clock_drift_issue_id(entry.entry_id))
    assert issue is not None
    assert issue.is_fixable
    assert issue.severity == ir.IssueSeverity.WARNING
    assert issue.translation_key == "clock_drift"
    assert issue.translation_placeholders == {"drift": "30"}
    assert issue.data == {"entry_id": entry.entry_id, "drift": "30"}


async def test_drift_within_threshold_creates_no_issue(
    hass: HomeAssistant, fake_fan: FakeEasyControls, freezer: FrozenDateTimeFactory
) -> None:
    """A controller clock within the threshold raises nothing."""
    freezer.move_to("2026-12-06 12:00:00+01:00")
    _set_controller_clock(
        fake_fan, _ha_naive() + timedelta(minutes=CLOCK_DRIFT_THRESHOLD_MINUTES - 1)
    )
    entry, _coordinator = await _setup(hass, fake_fan)

    assert _issue(hass, clock_drift_issue_id(entry.entry_id)) is None


@pytest.mark.parametrize("controller_time", ["23:58:59", "00:01:00"])
async def test_just_outside_the_midnight_window_still_checks(
    hass: HomeAssistant,
    fake_fan: FakeEasyControls,
    freezer: FrozenDateTimeFactory,
    controller_time: str,
) -> None:
    """A drifted clock one second outside the window raises the issue."""
    freezer.move_to("2026-12-06 12:00:00+01:00")
    _set_controller_clock(fake_fan, _controller_moment(controller_time))
    entry, _coordinator = await _setup(hass, fake_fan)

    assert _issue(hass, clock_drift_issue_id(entry.entry_id)) is not None


@pytest.mark.parametrize("controller_time", ["23:59:00", "23:59:59", "00:00:00", "00:00:59"])
async def test_within_one_minute_of_midnight_skips_the_check(
    hass: HomeAssistant,
    fake_fan: FakeEasyControls,
    freezer: FrozenDateTimeFactory,
    controller_time: str,
) -> None:
    """No issue is created near midnight, however large the apparent drift.

    The date and the time are read ~250 ms apart, so just after midnight
    the pair can straddle the day change and look like a ~24-hour drift;
    within 23:59:00-00:00:59 the check is skipped.
    """
    freezer.move_to("2026-12-06 12:00:00+01:00")
    _set_controller_clock(fake_fan, _controller_moment(controller_time))
    entry, coordinator = await _setup(hass, fake_fan)

    assert _issue(hass, clock_drift_issue_id(entry.entry_id)) is None
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    assert _issue(hass, clock_drift_issue_id(entry.entry_id)) is None


async def test_near_midnight_does_not_delete_an_existing_issue(
    hass: HomeAssistant, fake_fan: FakeEasyControls, freezer: FrozenDateTimeFactory
) -> None:
    """The skip creates no issue and deletes none: an open issue stays."""
    freezer.move_to("2026-12-06 12:00:00+01:00")
    _set_controller_clock(fake_fan, _ha_naive() - timedelta(hours=2))
    entry, coordinator = await _setup(hass, fake_fan, slow_refresh_every=1)
    issue_id = clock_drift_issue_id(entry.entry_id)
    assert _issue(hass, issue_id) is not None

    _set_controller_clock(fake_fan, _controller_moment("23:59:30"))
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    assert _issue(hass, issue_id) is not None


@pytest.mark.parametrize(
    ("drift", "creates_issue"), [(6, True), (CLOCK_DRIFT_THRESHOLD_MINUTES, False), (4, False)]
)
async def test_threshold_boundary(
    hass: HomeAssistant,
    fake_fan: FakeEasyControls,
    freezer: FrozenDateTimeFactory,
    drift: int,
    creates_issue: bool,
) -> None:
    """The issue needs a drift strictly above the five-minute threshold."""
    freezer.move_to("2026-12-06 12:00:00+01:00")
    _set_controller_clock(fake_fan, _ha_naive() + timedelta(minutes=drift))
    entry, _coordinator = await _setup(hass, fake_fan)

    issue = _issue(hass, clock_drift_issue_id(entry.entry_id))
    assert (issue is not None) is creates_issue
    if issue is not None:
        assert issue.translation_placeholders == {"drift": str(drift)}


async def test_issue_deleted_when_clock_comes_back(
    hass: HomeAssistant, fake_fan: FakeEasyControls, freezer: FrozenDateTimeFactory
) -> None:
    """After a sync the next slow cycle deletes the issue."""
    freezer.move_to("2026-12-06 12:00:00+01:00")
    _set_controller_clock(fake_fan, _ha_naive() - timedelta(hours=2))
    entry, coordinator = await _setup(hass, fake_fan, slow_refresh_every=1)
    assert _issue(hass, clock_drift_issue_id(entry.entry_id)) is not None

    _set_controller_clock(fake_fan, _ha_naive())
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    assert _issue(hass, clock_drift_issue_id(entry.entry_id)) is None


async def test_unparseable_controller_clock_creates_no_issue(
    hass: HomeAssistant, fake_fan: FakeEasyControls, freezer: FrozenDateTimeFactory
) -> None:
    """A garbage date or time skips the check instead of raising."""
    freezer.move_to("2026-12-06 12:00:00+01:00")
    fake_fan.values["v00004"] = "not a date"
    entry, coordinator = await _setup(hass, fake_fan, slow_refresh_every=1)
    assert _issue(hass, clock_drift_issue_id(entry.entry_id)) is None

    fake_fan.values["v00004"] = "2026.12.04"
    fake_fan.values["v00005"] = "25:99:99"
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    assert _issue(hass, clock_drift_issue_id(entry.entry_id)) is None


@pytest.mark.parametrize("date_format", [0, 1, 2])
async def test_every_date_format_parses(
    hass: HomeAssistant,
    fake_fan: FakeEasyControls,
    freezer: FrozenDateTimeFactory,
    date_format: int,
) -> None:
    """Each v00052 date format is parsed: a drift raises, a match does not."""
    # The frozen local time (America/Los_Angeles in the test environment)
    # minus three hours must not land in the midnight skip window.
    freezer.move_to("2026-12-06 13:00:00+01:00")
    _set_controller_clock(fake_fan, _ha_naive() - timedelta(hours=3), date_format)
    entry, coordinator = await _setup(hass, fake_fan, slow_refresh_every=1)

    issue = _issue(hass, clock_drift_issue_id(entry.entry_id))
    assert issue is not None, f"format {date_format} did not parse"
    assert issue.translation_placeholders == {"drift": str(3 * 60)}

    _set_controller_clock(fake_fan, _ha_naive(), date_format)
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    assert _issue(hass, clock_drift_issue_id(entry.entry_id)) is None


async def test_fix_flow_syncs_the_clock(
    hass: HomeAssistant, fake_fan: FakeEasyControls, freezer: FrozenDateTimeFactory
) -> None:
    """The fix flow writes the HA date and time and finishes."""
    freezer.move_to("2026-12-06 12:00:00+01:00")
    _set_controller_clock(fake_fan, _ha_naive() - timedelta(hours=2))
    entry, _coordinator = await _setup(hass, fake_fan)

    flow = await async_create_fix_flow(
        hass, clock_drift_issue_id(entry.entry_id), {"entry_id": entry.entry_id, "drift": "120"}
    )
    assert isinstance(flow, ClockDriftFixFlow)
    flow.hass = hass
    result = await flow.async_step_init()
    assert result["type"] == "form"
    assert result["step_id"] == "confirm"
    assert result["description_placeholders"] == {"drift": "120"}

    result = await flow.async_step_confirm({})
    assert result["type"] == "create_entry"
    now = dt_util.now()
    assert "v00004=" + now.strftime("%d.%m.%y") in fake_fan.write_commands
    assert "v00005=" + now.strftime("%H:%M:%S") in fake_fan.write_commands


async def test_fix_flow_aborts_when_fan_unreachable(
    hass: HomeAssistant,
    fake_fan: FakeEasyControls,
    freezer: FrozenDateTimeFactory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A library error during the sync aborts with cannot_connect."""
    freezer.move_to("2026-12-06 12:00:00+01:00")
    entry, coordinator = await _setup(hass, fake_fan)

    async def refuse(_now: datetime) -> None:
        """Pretend the fan did not answer the clock write."""
        msg = "injected failure"
        raise EasyControlsError(msg)

    monkeypatch.setattr(coordinator.client, "sync_clock", refuse)
    flow = await async_create_fix_flow(
        hass, clock_drift_issue_id(entry.entry_id), {"entry_id": entry.entry_id}
    )
    assert flow is not None
    flow.hass = hass
    result = await flow.async_step_confirm({})
    assert result["type"] == "abort"
    assert result["reason"] == "cannot_connect"


async def test_fix_flow_aborts_when_entry_gone(
    hass: HomeAssistant, fake_fan: FakeEasyControls, freezer: FrozenDateTimeFactory
) -> None:
    """An unloaded or removed entry aborts the fix flow with entry_not_loaded."""
    freezer.move_to("2026-12-06 12:00:00+01:00")
    entry, _coordinator = await _setup(hass, fake_fan)

    flow = await async_create_fix_flow(
        hass, clock_drift_issue_id(entry.entry_id), {"entry_id": entry.entry_id}
    )
    assert flow is not None
    flow.hass = hass
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()

    result = await flow.async_step_confirm({})
    assert result["type"] == "abort"
    assert result["reason"] == "entry_not_loaded"


async def test_unreachable_issue_after_one_hour_of_failures(
    hass: HomeAssistant, fake_fan: FakeEasyControls, freezer: FrozenDateTimeFactory
) -> None:
    """The issue appears only after an uninterrupted hour of failures.

    The failures are the shared-request-register race: every answer
    carries another variable's name, so the library gives up with a
    protocol error on every update.
    """
    freezer.move_to("2026-12-06 10:00:00")
    entry, coordinator = await _setup(hass, fake_fan)
    issue_id = unreachable_issue_id(entry.entry_id)

    fake_fan.race_always = True
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    assert _issue(hass, issue_id) is None

    freezer.move_to(dt_util.utcnow() + timedelta(minutes=59))
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    assert _issue(hass, issue_id) is None

    freezer.move_to(dt_util.utcnow() + timedelta(minutes=1))
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    issue = _issue(hass, issue_id)
    assert issue is not None
    assert not issue.is_fixable
    assert issue.severity == ir.IssueSeverity.ERROR
    assert issue.translation_placeholders == {"host": fake_fan.host, "port": str(fake_fan.port)}
    assert issue.data == {"entry_id": entry.entry_id}

    # The first success deletes the issue and resets the timer: a new
    # failure run starts counting from zero again.
    fake_fan.race_always = False
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    assert _issue(hass, issue_id) is None

    fake_fan.race_always = True
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    freezer.move_to(dt_util.utcnow() + timedelta(minutes=59))
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    assert _issue(hass, issue_id) is None


async def test_removing_the_entry_deletes_both_issues(
    hass: HomeAssistant, fake_fan: FakeEasyControls, freezer: FrozenDateTimeFactory
) -> None:
    """Entry removal clears the clock drift and the unreachable issues."""
    # Two hours behind the frozen local time must not land in the
    # midnight skip window of the clock drift check.
    freezer.move_to("2026-12-06 11:00:00")
    _set_controller_clock(fake_fan, _ha_naive() - timedelta(hours=2))
    entry, coordinator = await _setup(hass, fake_fan, slow_refresh_every=1)
    drift_id = clock_drift_issue_id(entry.entry_id)
    unreachable_id = unreachable_issue_id(entry.entry_id)
    assert _issue(hass, drift_id) is not None

    # The failure run starts counting at its first failure, so fail once
    # before the clock jump.
    fake_fan.race_always = True
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    freezer.move_to(dt_util.utcnow() + timedelta(hours=1))
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    assert _issue(hass, unreachable_id) is not None

    await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()
    assert _issue(hass, drift_id) is None
    assert _issue(hass, unreachable_id) is None


_EN_TRANSLATIONS = (
    Path(__file__).resolve().parent.parent
    / "custom_components"
    / "helios_easycontrols"
    / "translations"
    / "en.json"
)

#: ``{name}`` placeholders, as HA substitutes them in the issue texts.
_PLACEHOLDER = re.compile(r"\{(\w+)\}")


def _en_issue_placeholders(translation_key: str) -> set[str]:
    """Return the ``{name}`` placeholders used by an issue's English texts.

    The placeholders of the title, the description and the fix flow's step
    descriptions together are what the code must pass: a name missing
    there renders literally in the repairs UI. A fixable issue has no
    issue-level description (hassfest allows either it or a fix flow).
    """
    texts = json.loads(_EN_TRANSLATIONS.read_text(encoding="utf-8"))["issues"][translation_key]
    strings = [texts["title"], texts.get("description", "")]
    strings.extend(
        step.get("description", "") for step in texts.get("fix_flow", {}).get("step", {}).values()
    )
    found: set[str] = set()
    for text in strings:
        found.update(_PLACEHOLDER.findall(text))
    return found


async def test_issue_placeholders_match_the_english_texts(
    hass: HomeAssistant, fake_fan: FakeEasyControls, freezer: FrozenDateTimeFactory
) -> None:
    """The placeholders the code passes are exactly the English texts' ones."""
    freezer.move_to("2026-12-06 12:00:00+01:00")
    _set_controller_clock(fake_fan, _ha_naive() - timedelta(hours=2))
    entry, coordinator = await _setup(hass, fake_fan)

    drift_issue = _issue(hass, clock_drift_issue_id(entry.entry_id))
    assert drift_issue is not None
    assert set(drift_issue.translation_placeholders) == _en_issue_placeholders("clock_drift")

    fake_fan.race_always = True
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    freezer.move_to(dt_util.utcnow() + timedelta(hours=1))
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    unreachable = _issue(hass, unreachable_issue_id(entry.entry_id))
    assert unreachable is not None
    assert set(unreachable.translation_placeholders) == _en_issue_placeholders("unreachable")


async def test_fix_flow_without_stored_drift_shows_a_question_mark(hass: HomeAssistant) -> None:
    """An issue raised before the drift was stored in its data still opens."""
    flow = await async_create_fix_flow(hass, clock_drift_issue_id("x"), {"entry_id": "x"})
    assert isinstance(flow, ClockDriftFixFlow)
    flow.hass = hass
    result = await flow.async_step_init()
    assert result["description_placeholders"] == {"drift": "?"}


def test_fixable_issue_has_no_issue_level_description() -> None:
    """hassfest rejects a fixable issue with both a description and a fix flow."""
    for path in (
        _EN_TRANSLATIONS,
        _EN_TRANSLATIONS.parent / "hu.json",
        _EN_TRANSLATIONS.parents[1] / "strings.json",
    ):
        issue = json.loads(path.read_text(encoding="utf-8"))["issues"]["clock_drift"]
        assert "description" not in issue, path.name
        assert "{drift}" in issue["fix_flow"]["step"]["confirm"]["description"], path.name
