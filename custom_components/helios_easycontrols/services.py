"""Entity services of the Helios easyControls integration.

The three services (``start_party``, ``start_quiet``, ``set_holiday``)
target the fan entity of an entry and run through its ``HeliosFan``
methods, so every write goes through ``HeliosEntity._async_execute``
with the translated error mapping and the immediate refresh. The schemas
are plain dicts with probatio markers (Home Assistant wraps them into
the entity-service schema); every numeric range comes from the library's
variable catalog, never from a second hand-copied table.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import probatio

# The fan domain constant lives in the fan package's const module under
# the generic name DOMAIN; the alias keeps the registration readable.
from homeassistant.components.fan.const import DOMAIN as FAN_DOMAIN
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.service import async_register_platform_entity_service

from ._lib import pyeasycontrols
from .const import DOMAIN

if TYPE_CHECKING:
    from collections.abc import Callable

    from homeassistant.core import HomeAssistant

#: The holiday program modes; the same names the holiday sensor reports.
HOLIDAY_MODE_OPTIONS = tuple(mode.name.lower() for mode in pyeasycontrols.HolidayMode)


def catalog_range(variable: str) -> tuple[float, float]:
    """Return the (minimum, maximum) of a catalog variable.

    The service schemas and the constant-mode fallback take their ranges
    from the library's variable catalog so the integration never carries
    a second copy of the device's ranges. A variable without a documented
    range is a catalog bug, raised here at import time.
    """
    entry = pyeasycontrols.get_variable(variable)
    if entry.minimum is None or entry.maximum is None:
        msg = f"The variable catalog has no range for {variable}"
        raise ValueError(msg)
    return entry.minimum, entry.maximum


def _int_field(minimum: float, maximum: float) -> Callable[..., Any]:
    """Build the validator of an integer service field with a range."""
    return probatio.All(probatio.Range(minimum, maximum), probatio.Coerce(int))


_MIN_PARTY_DURATION, _MAX_PARTY_DURATION = catalog_range("v00091")
_MIN_PARTY_STAGE, _MAX_PARTY_STAGE = catalog_range("v00092")
_MIN_QUIET_DURATION, _MAX_QUIET_DURATION = catalog_range("v00096")
_MIN_QUIET_STAGE, _MAX_QUIET_STAGE = catalog_range("v00097")
_MIN_HOLIDAY_STAGE, _MAX_HOLIDAY_STAGE = catalog_range("v00602")
_MIN_INTERVAL_HOURS, _MAX_INTERVAL_HOURS = catalog_range("v00605")
_MIN_ON_MINUTES, _MAX_ON_MINUTES = catalog_range("v00606")

START_PARTY_SCHEMA: dict[Any, Any] = {
    probatio.Optional("duration"): _int_field(_MIN_PARTY_DURATION, _MAX_PARTY_DURATION),
    probatio.Optional("fan_stage"): _int_field(_MIN_PARTY_STAGE, _MAX_PARTY_STAGE),
}

START_QUIET_SCHEMA: dict[Any, Any] = {
    probatio.Optional("duration"): _int_field(_MIN_QUIET_DURATION, _MAX_QUIET_DURATION),
    probatio.Optional("fan_stage"): _int_field(_MIN_QUIET_STAGE, _MAX_QUIET_STAGE),
}

#: The mode-dependent fields (dates, stage, interval, on-time) are checked
#: in ``HeliosFan.async_set_holiday`` before any write, because which of
#: them is required depends on the chosen mode - something the schema
#: cannot express.
SET_HOLIDAY_SCHEMA: dict[Any, Any] = {
    probatio.Required("mode"): probatio.In(HOLIDAY_MODE_OPTIONS),
    probatio.Optional("start_date"): cv.date,
    probatio.Optional("end_date"): cv.date,
    probatio.Optional("fan_stage"): _int_field(_MIN_HOLIDAY_STAGE, _MAX_HOLIDAY_STAGE),
    probatio.Optional("interval_hours"): _int_field(_MIN_INTERVAL_HOURS, _MAX_INTERVAL_HOURS),
    probatio.Optional("on_minutes"): _int_field(_MIN_ON_MINUTES, _MAX_ON_MINUTES),
}

#: The registered services, with the fan method each one runs.
_SERVICES = (
    ("start_party", START_PARTY_SCHEMA, "async_start_party"),
    ("start_quiet", START_QUIET_SCHEMA, "async_start_quiet"),
    ("set_holiday", SET_HOLIDAY_SCHEMA, "async_set_holiday"),
)


async def async_setup_services(hass: HomeAssistant) -> None:
    """Register the integration's services once per Home Assistant.

    The services are entity-targeted and belong to the integration, not
    to a config entry, so they are registered in ``async_setup`` (the
    quality scale's ``action-setup`` rule) and stay registered after the
    last entry unloads.
    """
    for name, schema, func in _SERVICES:
        async_register_platform_entity_service(
            hass, DOMAIN, name, entity_domain=FAN_DOMAIN, schema=schema, func=func
        )
