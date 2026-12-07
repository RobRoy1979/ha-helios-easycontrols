"""The data update coordinator of the Helios easyControls integration.

The fan is slow (~250 ms per variable) and its request register is shared,
so the coordinator reads the fast variables on every cycle and the slow
ones only every N-th cycle, merging the last slow values in between. The
first cycle probes the optional sensors (heater duct and external); later
cycles read only the ones the probe found fitted.
"""

from __future__ import annotations

import logging
from datetime import datetime, time, timedelta
from typing import TYPE_CHECKING

from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from ._lib import protocol, pyeasycontrols
from .const import (
    CLOCK_DRIFT_THRESHOLD_MINUTES,
    CONF_SCAN_INTERVAL,
    CONF_SLOW_REFRESH_EVERY,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    EXTERNAL_SENSOR_NAME_BY_VALUE,
    EXTERNAL_SENSOR_NAME_VARIABLES,
    EXTERNAL_SENSOR_VALUES,
    FAST_VARIABLES,
    FAULT_BITSTRINGS,
    OPTIONAL_HEATER_SENSORS,
    OPTIONAL_SENSOR_VARIABLES,
    SLOW_REFRESH_CYCLES,
    SLOW_VARIABLES,
    UNREACHABLE_AFTER,
    clock_drift_issue_id,
    unreachable_issue_id,
)

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping

    from homeassistant.core import HomeAssistant

    from . import HeliosConfigEntry

_LOGGER = logging.getLogger(__name__)


class HeliosCoordinator(DataUpdateCoordinator[pyeasycontrols.Snapshot]):
    """Polls the fan and keeps the latest :class:`pyeasycontrols.Snapshot` up to date."""

    config_entry: HeliosConfigEntry

    def __init__(
        self,
        hass: HomeAssistant,
        entry: HeliosConfigEntry,
        client: pyeasycontrols.EasyControlsClient,
        device_info: pyeasycontrols.DeviceInfo,
    ) -> None:
        """Set up the coordinator for one config entry."""
        super().__init__(
            hass,
            _LOGGER,
            name=DOMAIN,
            config_entry=entry,
            update_interval=timedelta(
                seconds=entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)
            ),
        )
        #: The Modbus client of this fan; closed when the entry unloads.
        self.client = client
        #: Identity read once during setup.
        self.device_info = device_info
        #: Optional sensor variables whose first read returned a value.
        self.optional_variables: frozenset[str] = frozenset()
        #: Whether the optional-sensor probe has run. It is keyed on this
        #: flag, not on the cycle number: a cycle that fails before the
        #: probe must not lock the probe out.
        self._probed = False
        self._cycle = 0
        self._slow_every = int(entry.options.get(CONF_SLOW_REFRESH_EVERY, SLOW_REFRESH_CYCLES))
        self._last_slow: dict[str, str | None] = {}
        self._was_unavailable = False
        #: When the current uninterrupted run of failed updates started.
        self._first_failure: datetime | None = None
        self._unreachable_issued = False
        self._clock_issue = False
        #: Whether the unparseable-controller-clock debug line was logged
        #: since the last successful parse (log once per episode).
        self._clock_debug_logged = False

    @property
    def cycle_count(self) -> int:
        """Number of update cycles run since the entry was loaded."""
        return self._cycle

    @property
    def slow_refresh_every(self) -> int:
        """Read the slow variables every N-th cycle (1 = every cycle)."""
        return self._slow_every

    async def _async_update_data(self) -> pyeasycontrols.Snapshot:
        """Read the fast variables (and every N-th cycle the slow ones)."""
        self._cycle += 1
        slow_read = False
        try:
            values = await self.client.read_many(self._fast_cycle_variables())
            # The fault bit-strings cost ~250 ms each; a zero count means
            # no set bits, so they are read only while their count is set.
            bit_strings = self._bitstring_variables(values)
            if bit_strings:
                values.update(await self.client.read_many(bit_strings))
            if not self._probed:
                # Probe the optional sensors from the fast values, before
                # the slow read: a sensor that answered a value exists and
                # gets entities, and this cycle's slow read can then skip
                # the names of the absent sensors (~250 ms each).
                self.optional_variables = frozenset(
                    name for name in OPTIONAL_SENSOR_VARIABLES if values.get(name) is not None
                )
                self._probed = True
            slow = dict(self._last_slow)
            if (self._cycle - 1) % self._slow_every == 0:
                fresh = await self.client.read_many(self._slow_cycle_variables())
                slow.update(fresh)
                self._last_slow = slow
                slow_read = True
        except pyeasycontrols.EasyControlsError as err:
            self._was_unavailable = True
            await self._async_track_failure()
            raise UpdateFailed(str(err)) from err
        snapshot = pyeasycontrols.Snapshot.from_values({**slow, **values})
        await self._async_track_recovery()
        if slow_read:
            await self._async_check_clock(snapshot)
        if self._was_unavailable:
            self._was_unavailable = False
            _LOGGER.info(
                "The connection to the fan at %s:%s is back", self.client.host, self.client.port
            )
        return snapshot

    async def _async_track_failure(self) -> None:
        """Remember the first failure and raise the issue after an hour.

        The timer starts with the first update of an uninterrupted run of
        failures; a success resets it (see :meth:`_async_track_recovery`).
        """
        now = dt_util.utcnow()
        if self._first_failure is None:
            self._first_failure = now
        if self._unreachable_issued or self._first_failure is None:
            return
        if now - self._first_failure < UNREACHABLE_AFTER:
            return
        ir.async_create_issue(
            self.hass,
            DOMAIN,
            unreachable_issue_id(self.config_entry.entry_id),
            is_fixable=False,
            severity=ir.IssueSeverity.ERROR,
            translation_key="unreachable",
            translation_placeholders={"host": self.client.host, "port": str(self.client.port)},
            data={"entry_id": self.config_entry.entry_id},
        )
        self._unreachable_issued = True

    async def _async_track_recovery(self) -> None:
        """Reset the failure timer and delete the issue after a success."""
        if self._first_failure is None and not self._unreachable_issued:
            return
        self._first_failure = None
        if self._unreachable_issued:
            self._unreachable_issued = False
            ir.async_delete_issue(
                self.hass, DOMAIN, unreachable_issue_id(self.config_entry.entry_id)
            )

    async def _async_check_clock(self, snapshot: pyeasycontrols.Snapshot) -> None:
        """Compare the controller's clock with HA's and manage the issue.

        The date (``v00004``) is parsed in the controller's own format
        (``v00052``, falling back to the library default when the format
        cannot be read), the time (``v00005``) as ``hh:mm:ss``. A drift
        above :data:`CLOCK_DRIFT_THRESHOLD_MINUTES` raises the fixable
        ``clock_drift`` issue; a clock back within the threshold deletes
        it. An unparseable value creates no issue and logs once at debug
        level. The check is skipped within one minute of midnight: the
        date and the time are read a couple of hundred milliseconds
        apart, so right after midnight the pair can straddle the day
        change and look like a ~24-hour drift.
        """
        raw = snapshot.raw
        raw_date = raw.get("v00004")
        raw_time = raw.get("v00005")
        if raw_date is None or raw_time is None:
            return
        raw_format = raw.get("v00052")
        date_format = protocol.DEFAULT_DATE_FORMAT
        if raw_format is not None:
            try:
                date_format = int(raw_format)
            except ValueError:
                date_format = protocol.DEFAULT_DATE_FORMAT
        day = protocol.parse_date(raw_date, date_format)
        moment: time | None = None
        try:
            moment = datetime.strptime(raw_time, "%H:%M:%S").time()  # noqa: DTZ007
        except ValueError:
            day = None
        if moment is not None and (moment.hour, moment.minute) in ((23, 59), (0, 0)):
            # Within one minute of midnight the date and the time may
            # belong to different days (they are read ~250 ms apart);
            # the check is skipped and no issue is created or deleted.
            return
        if day is None or moment is None:
            # An unparseable time already nulled the day; both are the
            # "unreadable clock" case.
            if not self._clock_debug_logged:
                self._clock_debug_logged = True
                _LOGGER.debug(
                    "The controller clock could not be read (date %r, time %r); "
                    "the clock drift check is skipped",
                    raw_date,
                    raw_time,
                )
            return
        self._clock_debug_logged = False
        controller_now = datetime.combine(day, moment)
        ha_now = dt_util.now().replace(tzinfo=None)
        drift_minutes = abs(controller_now - ha_now).total_seconds() / 60
        issue_id = clock_drift_issue_id(self.config_entry.entry_id)
        if drift_minutes > CLOCK_DRIFT_THRESHOLD_MINUTES:
            ir.async_create_issue(
                self.hass,
                DOMAIN,
                issue_id,
                is_fixable=True,
                severity=ir.IssueSeverity.WARNING,
                translation_key="clock_drift",
                translation_placeholders={"drift": str(round(drift_minutes))},
                data={"entry_id": self.config_entry.entry_id, "drift": str(round(drift_minutes))},
            )
            self._clock_issue = True
        elif self._clock_issue:
            self._clock_issue = False
            ir.async_delete_issue(self.hass, DOMAIN, issue_id)

    def _fast_cycle_variables(self) -> list[str]:
        """Fast variables of this cycle, filtered by the sensor probe.

        Until the probe has run, every optional sensor is read so the
        probe can find the fitted ones; later cycles read only the base
        set plus the optional sensors that exist (an absent sensor
        answers ``-`` on every read, which would waste ~250 ms each).
        """
        if not self._probed:
            return [*FAST_VARIABLES, *OPTIONAL_HEATER_SENSORS, *EXTERNAL_SENSOR_VALUES]
        variables = list(FAST_VARIABLES)
        variables += [name for name in OPTIONAL_HEATER_SENSORS if name in self.optional_variables]
        variables += [name for name in EXTERNAL_SENSOR_VALUES if name in self.optional_variables]
        return variables

    def _slow_cycle_variables(self) -> list[str]:
        """Slow variables of this cycle, filtered by the sensor probe.

        The settings plus the names of the fitted sensors only, on every
        slow cycle including the first one: the probe runs in the fast
        read of the same cycle, before this list is used. Names answer
        even without a sensor, so they carry no presence information and
        are only useful for fitted sensors.
        """
        present_names = {
            name
            for value, name in EXTERNAL_SENSOR_NAME_BY_VALUE.items()
            if value in self.optional_variables
        }
        return [
            *SLOW_VARIABLES,
            *(name for name in EXTERNAL_SENSOR_NAME_VARIABLES if name in present_names),
        ]

    def _bitstring_variables(self, values: Mapping[str, str | None]) -> list[str]:
        """Return the fault bit-string variables whose count is non-zero.

        A zero count means no set bits, so the ~250 ms bit-string read is
        skipped; a missing or unparseable count also skips it (the count
        sensor reports the bits as unknown then).
        """
        result = []
        for count_name, bitstring_name in FAULT_BITSTRINGS.items():
            raw = values.get(count_name)
            if raw is None or raw == "-":
                continue
            try:
                active = int(float(raw)) > 0
            except ValueError:
                _LOGGER.warning("Fault count %s has an unparseable value: %r", count_name, raw)
                continue
            if active:
                result.append(bitstring_name)
        return result

    async def async_refresh_variables(self, names: Iterable[str]) -> None:
        """Re-read only ``names`` and push an updated snapshot.

        Used right after a write so the affected entities show the new
        value without waiting for the next full cycle. What the fan
        answers is stored as it is, ``None`` included: a variable that
        now reads back as missing (``-``) becomes ``None`` here, exactly
        like in a full cycle, instead of keeping a stale value. Library
        errors propagate to the caller, which owns the write.
        """
        values = await self.client.read_many(list(names))
        merged: dict[str, str | None] = dict(self.data.raw) if self.data is not None else {}
        merged.update(values)
        self.async_set_updated_data(pyeasycontrols.Snapshot.from_values(merged))
