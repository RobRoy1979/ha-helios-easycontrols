"""Constants for the Helios easyControls integration.

The variable groups follow chapter 5 of the project specification: the fast
group is read on every coordinator cycle, the slow group every N-th cycle
(see :data:`SLOW_REFRESH_CYCLES`). Optional sensors (heater duct sensors and
external sensors) are probed on the first refresh: a sensor whose first value
is not ``None`` (not ``-``, not unsupported) gets entities.
"""

from __future__ import annotations

from datetime import timedelta

DOMAIN = "helios_easycontrols"

#: Config-entry data and option keys.
CONF_HOST = "host"
CONF_PORT = "port"
CONF_SCAN_INTERVAL = "scan_interval"
CONF_SLOW_REFRESH_EVERY = "slow_refresh_every"

#: Modbus-TCP port of the easyControls controller.
DEFAULT_PORT = 502

#: Coordinator scan interval in seconds; the options flow clamps to
#: ``MIN_SCAN_INTERVAL``..``MAX_SCAN_INTERVAL``.
DEFAULT_SCAN_INTERVAL = 30
MIN_SCAN_INTERVAL = 15
MAX_SCAN_INTERVAL = 300

#: Read the slow variables every N-th cycle (statistics, settings, external
#: sensors); the fast variables are read on every cycle in between.
SLOW_REFRESH_CYCLES = 10


def _variables(start: int, end: int) -> tuple[str, ...]:
    """Build a tuple of variable names from ``vNNNNN`` start to end, inclusive."""
    return tuple(f"v{number:05d}" for number in range(start, end + 1))


#: Heater duct sensors that only some models fit (T5 pre-heater, T6/T7
#: after-heater); probed on the first refresh and read on later cycles
#: only if the probe found them.
OPTIONAL_HEATER_SENSORS = ("v00108", "v00146", "v00110")

#: External sensor value slots, 8 per kind (spec chapter 5: v00111-v00143).
#: They are measurements and belong to the fast group; the coordinator only
#: reads the slots the first-refresh probe found fitted.
EXTERNAL_HUMIDITY_SENSORS = _variables(111, 118)
EXTERNAL_TEMPERATURE_SENSORS = _variables(119, 126)
EXTERNAL_CO2_SENSORS = _variables(128, 135)
EXTERNAL_VOC_SENSORS = _variables(136, 143)

#: All external sensor value slots, in slot order.
EXTERNAL_SENSOR_VALUES = (
    *EXTERNAL_HUMIDITY_SENSORS,
    *EXTERNAL_TEMPERATURE_SENSORS,
    *EXTERNAL_CO2_SENSORS,
    *EXTERNAL_VOC_SENSORS,
)

#: The controller-stored names of the external sensors (URL-decoded by the
#: protocol layer). The names are answered even without a fitted sensor, so
#: they must not be used for presence detection; the coordinator reads a
#: name only while its value slot was probed as fitted.
EXTERNAL_FTF_SENSOR_NAMES = _variables(1071, 1078)
EXTERNAL_CO2_SENSOR_NAMES = _variables(1081, 1088)
EXTERNAL_VOC_SENSOR_NAMES = _variables(1091, 1098)

#: All name variables, in the order of :data:`EXTERNAL_SENSOR_NAME_BY_VALUE`.
EXTERNAL_SENSOR_NAME_VARIABLES = (
    *EXTERNAL_FTF_SENSOR_NAMES,
    *EXTERNAL_CO2_SENSOR_NAMES,
    *EXTERNAL_VOC_SENSOR_NAMES,
)

#: Value slot -> its name variable. The reference does not pair the name
#: slots with the value slots explicitly; the positional pairing assumed
#: here (FTF name 1-i with humidity value 1-i, CO2 with CO2, VOC with VOC,
#: and no name slot for the temperature values) is taken from the
#: reference's slot order and was NOT verified on a real device. An FTF
#: sensor reports both humidity and temperature, so the FTF name of a slot
#: also belongs to the temperature value slot of the same index.
EXTERNAL_SENSOR_NAME_BY_VALUE: dict[str, str] = {
    **dict(zip(EXTERNAL_HUMIDITY_SENSORS, EXTERNAL_FTF_SENSOR_NAMES, strict=True)),
    **dict(zip(EXTERNAL_CO2_SENSORS, EXTERNAL_CO2_SENSOR_NAMES, strict=True)),
    **dict(zip(EXTERNAL_VOC_SENSORS, EXTERNAL_VOC_SENSOR_NAMES, strict=True)),
}

#: All optional sensors whose presence is probed on the first refresh.
OPTIONAL_SENSOR_VARIABLES = (*OPTIONAL_HEATER_SENSORS, *EXTERNAL_SENSOR_VALUES)

#: Fault/warning/info bit-string variables, keyed by their count variable.
#: A zero count means no set bits, so the coordinator reads the bit string
#: in the same cycle only while its count is non-zero (~250 ms per read).
FAULT_BITSTRINGS: dict[str, str] = {
    "v01300": "v01303",  # errors: 32-character 0/1 string
    "v01301": "v01304",  # warnings: 8-character 0/1 string
    "v01302": "v01305",  # infos: 8-character 0/1 string
}

#: Variables read on every coordinator cycle (spec chapter 5, coordinator):
#: operating mode, stage, percent, minimum stage, party/quiet state and
#: remaining time, holiday program, fault counts, temperatures and the fan
#: speeds. The optional sensors are appended by the coordinator once the
#: first-refresh probe knows which ones are fitted.
FAST_VARIABLES = (
    "v00101",  # operating mode
    "v00102",  # fan stage
    "v00103",  # fan percent
    "v00020",  # minimum fan stage
    "v00093",  # party remaining
    "v00094",  # party on/off
    "v00098",  # quiet remaining
    "v00099",  # quiet on/off
    "v00601",  # holiday program
    "v01300",  # error count
    "v01301",  # warning count
    "v01302",  # info count
    "v00104",  # outdoor temperature
    "v00105",  # supply temperature
    "v00106",  # exhaust temperature
    "v00107",  # extract temperature
    "v00348",  # supply fan rpm
    "v00349",  # extract fan rpm
)

#: Variables read every :data:`SLOW_REFRESH_CYCLES`-th cycle: settings,
#: demand-control set points, party/quiet parameters, filter and
#: operating-time statistics.
SLOW_VARIABLES = (
    "v00004",  # controller date (clock drift check)
    "v00005",  # controller time (clock drift check)
    "v00052",  # controller date format (v00004 read format)
    "v00024",  # pre-heater enabled
    "v00043",  # comfort temperature
    "v01035",  # bypass room temperature
    "v01036",  # bypass minimum outdoor temperature
    "v00033",  # humidity control
    "v00034",  # humidity set point
    "v00037",  # CO2 control
    "v00038",  # CO2 set point
    "v00040",  # VOC control
    "v00041",  # VOC set point
    "v00091",  # party duration
    "v00092",  # party fan stage
    "v00096",  # quiet duration
    "v00097",  # quiet fan stage
    "v01031",  # filter change flag
    "v01032",  # filter interval
    "v01033",  # filter remaining
    "v01103",  # supply fan operating time
    "v01104",  # extract fan operating time
    "v01105",  # pre-heater operating time
    "v01106",  # after-heater operating time
)

#: The controller's clock counts as drifted when it differs from the Home
#: Assistant time by more than this many minutes (the repair issue).
CLOCK_DRIFT_THRESHOLD_MINUTES = 5

#: Create the "unreachable" repair issue when the fan has refused every
#: update for at least this long without interruption.
UNREACHABLE_AFTER = timedelta(hours=1)


def clock_drift_issue_id(entry_id: str) -> str:
    """Return the issue id of the clock drift issue of one config entry."""
    return f"clock_drift_{entry_id}"


def unreachable_issue_id(entry_id: str) -> str:
    """Return the issue id of the long connection failure issue of one entry."""
    return f"unreachable_{entry_id}"


#: Variables re-read after the clear-error button: the three fault counts
#: and their three bit strings, so the fault sensors update at once.
ERROR_CLEAR_VARIABLES = (
    "v01300",  # error count
    "v01301",  # warning count
    "v01302",  # info count
    "v01303",  # error bit string
    "v01304",  # warning bit string
    "v01305",  # info bit string
)

#: Variables re-read right after a fan write (targeted refresh, no full
#: coordinator cycle): operating mode, stage, percent, minimum stage and
#: the party/quiet state and remaining times the fan entity derives from.
FAN_VARIABLES = (
    "v00101",  # operating mode
    "v00102",  # fan stage
    "v00103",  # fan percent
    "v00020",  # minimum fan stage
    "v00093",  # party remaining
    "v00094",  # party on/off
    "v00098",  # quiet remaining
    "v00099",  # quiet on/off
)

#: Variables re-read after the operating mode select write: the mode itself
#: and the fan stage (the controller may pick a stage when leaving manual).
OPERATING_MODE_VARIABLES = (
    "v00101",  # operating mode
    "v00102",  # fan stage
)
