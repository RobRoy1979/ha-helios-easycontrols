"""Fan platform for the Helios easyControls integration.

The fan is the device's main feature: one fan entity per config entry
drives the operating mode (``v00101``), the fan stage (``v00102``, the
percentage source), party mode (``v00094``) and quiet mode (``v00099``).
Turning off is only offered when the controller's minimum fan stage
(``v00020``) is 0; a stage-0 write with a higher minimum is refused with a
translated error before anything reaches the controller. The stage write
itself switches the operating mode to manual, which the library does before
writing the stage.
"""

from __future__ import annotations

import logging
import math
from typing import TYPE_CHECKING, Any

from homeassistant.components.fan import FanEntity

# FanEntityFeature is re-exported by the fan package but defined in its
# const module; mypy strict only accepts the definition module's export.
from homeassistant.components.fan.const import FanEntityFeature
from homeassistant.exceptions import ServiceValidationError
from homeassistant.util.percentage import percentage_to_ranged_value, ranged_value_to_percentage

from ._lib import pyeasycontrols
from .const import DOMAIN, FAN_VARIABLES
from .entity import HeliosEntity
from .services import catalog_range

if TYPE_CHECKING:
    from datetime import date
    from typing import NoReturn

    from homeassistant.core import HomeAssistant
    from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

    Snapshot = pyeasycontrols.Snapshot

    from . import HeliosConfigEntry
    from .coordinator import HeliosCoordinator

_LOGGER = logging.getLogger(__name__)

#: Every fan write serialises on the fan's shared Modbus request register.
PARALLEL_UPDATES = 1

#: The percentage maps onto the device's four manual stages (1..4).
_STAGE_RANGE = (1, 4)

#: The preset modes the fan entity offers; ``auto`` and ``manual`` set the
#: operating mode, ``party`` and ``quiet`` start the timed program.
PRESET_MODES = ("auto", "manual", "party", "quiet")

#: The fan variables re-read after every write (see const.py).
_REFRESH = FAN_VARIABLES


def _raise_missing_holiday_field(field: str) -> NoReturn:
    """Raise the translated missing-field error of a holiday service call.

    The check runs before any write reaches the controller, so a call
    that is missing a field the chosen mode needs changes nothing.
    """
    msg = f"The {field} field is required for this holiday mode."
    raise ServiceValidationError(
        msg,
        translation_domain=DOMAIN,
        translation_key="holiday_field_required",
        translation_placeholders={"field": field},
    )


class HeliosFan(HeliosEntity, FanEntity):
    """The ventilation fan of one Helios easyControls unit."""

    _attr_translation_key = "ventilation"
    _attr_speed_count = 4
    # The fan is the device's main feature: no entity name of its own, the
    # "ventilation" translation key carries only the preset state names.
    _attr_name = None

    def __init__(self, coordinator: HeliosCoordinator) -> None:
        """Initialise the fan entity for one config entry."""
        super().__init__(coordinator, "ventilation")

    # --- State ---------------------------------------------------------------

    @property
    def is_on(self) -> bool | None:
        """Return whether the fan runs (stage above 0); unknown while unread."""
        snapshot: Snapshot | None = self.coordinator.data
        if snapshot is None or snapshot.fan_stage is None:
            return None
        return snapshot.fan_stage > 0

    @property
    def percentage(self) -> int | None:
        """Return the fan percentage, derived from the manual stage (v00102).

        The stage drives the percentage (stages 1..4 are 25/50/75/100 %);
        the device's own percent variable (``v00103``) is a read-only
        measurement and is not used here.
        """
        snapshot: Snapshot | None = self.coordinator.data
        if snapshot is None or snapshot.fan_stage is None:
            return None
        if snapshot.fan_stage == 0:
            return 0
        return ranged_value_to_percentage(_STAGE_RANGE, snapshot.fan_stage)

    @property
    def preset_mode(self) -> str | None:
        """Return the active preset: party, quiet, or the operating mode."""
        snapshot: Snapshot | None = self.coordinator.data
        if snapshot is None:
            return None
        if snapshot.party_mode_active:
            return "party"
        if snapshot.quiet_mode_active:
            return "quiet"
        if snapshot.operating_mode is pyeasycontrols.OperatingMode.AUTO:
            return "auto"
        if snapshot.operating_mode is pyeasycontrols.OperatingMode.MANUAL:
            return "manual"
        return None

    @property
    def preset_modes(self) -> list[str]:
        """Return the preset modes the fan offers."""
        return list(PRESET_MODES)

    @property
    def supported_features(self) -> FanEntityFeature:
        """Return the supported features; turn-off needs minimum stage 0.

        The controller refuses a stage below its minimum fan stage
        (``v00020``), so turning the fan off is only offered when the
        minimum is 0. An unreadable minimum does not offer turn-off.
        """
        features = (
            FanEntityFeature.SET_SPEED | FanEntityFeature.PRESET_MODE | FanEntityFeature.TURN_ON
        )
        snapshot: Snapshot | None = self.coordinator.data
        if snapshot is not None and snapshot.minimum_fan_stage == 0:
            features |= FanEntityFeature.TURN_OFF
        return features

    # --- Writing -------------------------------------------------------------

    def _check_turn_off_allowed(self) -> None:
        """Refuse a stage-0 write when the minimum fan stage forbids it.

        The controller refuses any stage below its minimum fan stage
        (``v00020``); writing stage 0 anyway would only produce a device
        error, so the refusal happens here with an actionable message. An
        unreadable minimum (``None``) does not refuse: the state simply
        cannot be known before the first read.
        """
        snapshot: Snapshot | None = self.coordinator.data
        minimum = snapshot.minimum_fan_stage if snapshot is not None else None
        if minimum is None or minimum == 0:
            return
        msg = (
            f"The ventilation unit's minimum fan stage is {minimum}, so it "
            "cannot be switched off. Lower the minimum fan stage on the "
            "easyControls web interface, or choose a fan speed."
        )
        raise ServiceValidationError(
            msg,
            translation_domain=DOMAIN,
            translation_key="turn_off_not_allowed",
            translation_placeholders={"minimum": str(minimum)},
        )

    async def _async_set_stage(self, stage: int) -> None:
        """Write the fan stage (switching the mode to manual, in the library)."""
        if stage == 0:
            self._check_turn_off_allowed()
        client = self.coordinator.client
        await self._async_execute(lambda: client.set_fan_stage(stage), _REFRESH)

    async def async_set_percentage(self, percentage: int) -> None:
        """Set the fan percentage; 0 turns the fan off."""
        if percentage == 0:
            await self._async_set_stage(0)
            return
        stage = math.ceil(percentage_to_ranged_value(_STAGE_RANGE, percentage))
        await self._async_set_stage(stage)

    async def async_turn_off(self, **kwargs: Any) -> None:  # noqa: ARG002 - fan service API
        """Stop the fan by writing stage 0."""
        await self._async_set_stage(0)

    async def async_turn_on(
        self,
        percentage: int | None = None,
        preset_mode: str | None = None,
        **kwargs: Any,  # noqa: ARG002 - fan service API
    ) -> None:
        """Turn the fan on with the given percentage and/or preset.

        With neither argument the fan resumes at stage 1 when it is off;
        when it already runs, nothing happens.
        """
        if percentage is None and preset_mode is None:
            snapshot: Snapshot | None = self.coordinator.data
            if snapshot is not None and snapshot.fan_stage not in (None, 0):
                return
            await self._async_set_stage(1)
            return
        if preset_mode is not None:
            await self._async_apply_preset(preset_mode)
        if percentage is not None:
            await self.async_set_percentage(percentage)

    async def async_set_preset_mode(self, preset_mode: str) -> None:
        """Set the preset mode: start party/quiet, or set the operating mode."""
        await self._async_apply_preset(preset_mode)

    async def _async_apply_preset(self, preset_mode: str) -> None:
        """Apply one preset mode with one targeted refresh afterwards.

        ``auto`` and ``manual`` stop a running party or quiet program
        first (the controller would keep the timed program alive), then
        write the operating mode.
        """
        client = self.coordinator.client
        if preset_mode == "party":
            await self._async_execute(client.start_party, _REFRESH)
            return
        if preset_mode == "quiet":
            await self._async_execute(client.start_quiet, _REFRESH)
            return
        mode = (
            pyeasycontrols.OperatingMode.AUTO
            if preset_mode == "auto"
            else pyeasycontrols.OperatingMode.MANUAL
        )
        await self._async_execute(
            lambda: self._async_stop_programs_and_set_mode(client, mode), _REFRESH
        )

    async def _async_stop_programs_and_set_mode(
        self, client: pyeasycontrols.EasyControlsClient, mode: pyeasycontrols.OperatingMode
    ) -> None:
        """Stop party and quiet only while they run, then write the mode.

        The snapshot is re-checked inside this coroutine (it may have been
        refreshed between the read of the preset and this write); a
        program that is not running is left alone (no stop write goes out),
        but the operating mode write always happens.
        """
        snapshot: Snapshot | None = self.coordinator.data
        if snapshot is not None and snapshot.party_mode_active:
            await client.stop_party()
        if snapshot is not None and snapshot.quiet_mode_active:
            await client.stop_quiet()
        await client.set_operating_mode(mode)

    # --- Services --------------------------------------------------------------

    async def async_start_party(
        self, *, duration: int | None = None, fan_stage: int | None = None
    ) -> None:
        """Start the party program through the library.

        The library writes the duration (``v00091``) and the stage
        (``v00092``) only when given, then activates the program
        (``v00094``); the fan variables and the two program parameters
        are re-read so the state follows immediately.
        """
        client = self.coordinator.client
        await self._async_execute(
            lambda: client.start_party(minutes=duration, stage=fan_stage),
            (*_REFRESH, "v00091", "v00092"),
        )

    async def async_start_quiet(
        self, *, duration: int | None = None, fan_stage: int | None = None
    ) -> None:
        """Start the quiet program through the library (see start_party).

        The library writes the duration (``v00096``) and the stage
        (``v00097``) only when given, then activates the program
        (``v00099``).
        """
        client = self.coordinator.client
        await self._async_execute(
            lambda: client.start_quiet(minutes=duration, stage=fan_stage),
            (*_REFRESH, "v00096", "v00097"),
        )

    async def async_set_holiday(  # noqa: PLR0913 - the fields mirror the service parameters
        self,
        *,
        mode: str,
        start_date: date | None = None,
        end_date: date | None = None,
        fan_stage: int | None = None,
        interval_hours: int | None = None,
        on_minutes: int | None = None,
    ) -> None:
        """Program the holiday schedule and activate it, or switch it off.

        The ``off`` mode only writes ``v00601``; the other modes need the
        mode-specific fields, which are checked here - before any write -
        with a translated error. A start date in the past is allowed: the
        controller accepts it, and a program that should have run
        recently is a legitimate thing to (re)start. In constant mode the
        interval and the on-time are not taken from the call; see
        :meth:`_async_constant_holiday_params`. The library writes the
        mode (``v00601``) last, so a failed write never leaves the fan
        running a half-programmed schedule.
        """
        holiday_mode = pyeasycontrols.HolidayMode[mode.upper()]
        client = self.coordinator.client
        if holiday_mode is pyeasycontrols.HolidayMode.OFF:
            await self._async_execute(lambda: client.write("v00601", 0), ("v00601",))
            return
        if start_date is None:
            _raise_missing_holiday_field("start_date")
        if end_date is None:
            _raise_missing_holiday_field("end_date")
        if fan_stage is None:
            _raise_missing_holiday_field("fan_stage")
        if end_date < start_date:
            msg = "The holiday end date is before its start date."
            raise ServiceValidationError(
                msg, translation_domain=DOMAIN, translation_key="holiday_end_before_start"
            )
        if holiday_mode is pyeasycontrols.HolidayMode.INTERVAL:
            if interval_hours is None:
                _raise_missing_holiday_field("interval_hours")
            if on_minutes is None:
                _raise_missing_holiday_field("on_minutes")
            interval, on = interval_hours, on_minutes
        else:
            interval, on = await self._async_constant_holiday_params()
        await self._async_execute(
            lambda: client.set_holiday(
                int(holiday_mode), start_date, end_date, fan_stage, interval, on
            ),
            ("v00601",),
        )

    async def _async_constant_holiday_params(self) -> tuple[int, int]:
        """Return the interval hours and on-minutes for constant mode.

        Constant mode does not take these two values from the service
        call: the controller's current ``v00605``/``v00606`` values are
        used when they can be read, and the catalog minimum when they
        cannot. An unreadable value here is not fatal - if the fan is
        unreachable, the mode write itself fails with a translated error.
        """
        client = self.coordinator.client
        values: list[int] = []
        for name in ("v00605", "v00606"):
            raw: str | None = None
            try:
                raw = await client.read(name)
            except pyeasycontrols.EasyControlsError as err:
                _LOGGER.warning("Could not read %s for the constant holiday program: %s", name, err)
            value: int | None = None
            if raw is not None:
                try:
                    value = int(raw)
                except ValueError:
                    _LOGGER.warning("%s has an unparseable value: %r", name, raw)
            # The catalog ranges these variables as integers; the int()
            # narrows the catalog's int-or-float type for the write.
            values.append(value if value is not None else int(catalog_range(name)[0]))
        return values[0], values[1]


async def async_setup_entry(
    _hass: HomeAssistant,
    entry: HeliosConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the fan of one Helios unit."""
    async_add_entities([HeliosFan(entry.runtime_data)])
