"""The data update coordinator of the Helios easyControls integration.

The fan is slow (~250 ms per variable) and its request register is shared,
so the coordinator reads the fast variables on every cycle and the slow
ones only every N-th cycle, merging the last slow values in between. The
first cycle probes the optional sensors (heater duct and external); later
cycles read only the ones the probe found fitted.
"""

from __future__ import annotations

import logging
from datetime import timedelta
from typing import TYPE_CHECKING

from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from pyeasycontrols import EasyControlsClient, Snapshot
from pyeasycontrols.exceptions import EasyControlsError

from .const import (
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
)

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping

    from homeassistant.core import HomeAssistant

    from pyeasycontrols import DeviceInfo

    from . import HeliosConfigEntry

_LOGGER = logging.getLogger(__name__)


class HeliosCoordinator(DataUpdateCoordinator[Snapshot]):
    """Polls the fan and keeps the latest :class:`Snapshot` up to date."""

    config_entry: HeliosConfigEntry

    def __init__(
        self,
        hass: HomeAssistant,
        entry: HeliosConfigEntry,
        client: EasyControlsClient,
        device_info: DeviceInfo,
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
        self._cycle = 0
        self._slow_every = int(entry.options.get(CONF_SLOW_REFRESH_EVERY, SLOW_REFRESH_CYCLES))
        self._last_slow: dict[str, str | None] = {}
        self._was_unavailable = False

    @property
    def cycle_count(self) -> int:
        """Number of update cycles run since the entry was loaded."""
        return self._cycle

    @property
    def slow_refresh_every(self) -> int:
        """Read the slow variables every N-th cycle (1 = every cycle)."""
        return self._slow_every

    async def _async_update_data(self) -> Snapshot:
        """Read the fast variables (and every N-th cycle the slow ones)."""
        self._cycle += 1
        try:
            values = await self.client.read_many(self._fast_cycle_variables())
            # The fault bit-strings cost ~250 ms each; a zero count means
            # no set bits, so they are read only while their count is set.
            bit_strings = self._bitstring_variables(values)
            if bit_strings:
                values.update(await self.client.read_many(bit_strings))
            slow = dict(self._last_slow)
            if (self._cycle - 1) % self._slow_every == 0:
                fresh = await self.client.read_many(self._slow_cycle_variables())
                slow.update(fresh)
                self._last_slow = slow
        except EasyControlsError as err:
            self._was_unavailable = True
            raise UpdateFailed(str(err)) from err
        snapshot = Snapshot.from_values({**slow, **values})
        if self._cycle == 1:
            # Probe the optional sensors once: a sensor that answered a
            # value on the first read exists and gets entities.
            self.optional_variables = frozenset(
                name for name in OPTIONAL_SENSOR_VARIABLES if snapshot.raw.get(name) is not None
            )
        if self._was_unavailable:
            self._was_unavailable = False
            _LOGGER.info(
                "The connection to the fan at %s:%s is back", self.client.host, self.client.port
            )
        return snapshot

    def _fast_cycle_variables(self) -> list[str]:
        """Fast variables of this cycle, filtered by the sensor probe.

        The first cycle reads every optional sensor so the probe can find
        the fitted ones; later cycles read only the base set plus the
        optional sensors that exist (an absent sensor answers ``-`` on
        every read, which would waste ~250 ms each).
        """
        if self._cycle == 1:
            return [*FAST_VARIABLES, *OPTIONAL_HEATER_SENSORS, *EXTERNAL_SENSOR_VALUES]
        variables = list(FAST_VARIABLES)
        variables += [name for name in OPTIONAL_HEATER_SENSORS if name in self.optional_variables]
        variables += [name for name in EXTERNAL_SENSOR_VALUES if name in self.optional_variables]
        return variables

    def _slow_cycle_variables(self) -> list[str]:
        """Slow variables of this cycle, filtered by the sensor probe.

        The first cycle reads every external sensor name; later slow
        cycles read the settings plus the names of the fitted sensors
        only. Names answer even without a sensor, so they carry no
        presence information and are only useful for fitted sensors.
        """
        if self._cycle == 1:
            return [*SLOW_VARIABLES, *EXTERNAL_SENSOR_NAME_VARIABLES]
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
        value without waiting for the next full cycle. Values that read
        back as ``None`` (sensor not fitted) keep their previous raw entry.
        Library errors propagate to the caller, which owns the write.
        """
        values = await self.client.read_many(list(names))
        merged: dict[str, str | None] = dict(self.data.raw) if self.data is not None else {}
        merged.update((name, value) for name, value in values.items() if value is not None)
        self.async_set_updated_data(Snapshot.from_values(merged))
