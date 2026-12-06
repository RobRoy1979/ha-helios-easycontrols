"""Binary sensor platform for the Helios easyControls integration.

The error and warning sensors read the fault counts the coordinator polls
on every cycle; the filter sensor reports whether the filter change is due
(``v01033`` remaining minutes is zero), matching the web interface's own
filter change notice.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import TYPE_CHECKING

from homeassistant.components.binary_sensor import BinarySensorEntity, BinarySensorEntityDescription
from homeassistant.components.binary_sensor.const import BinarySensorDeviceClass

from .entity import HeliosEntity

if TYPE_CHECKING:
    from collections.abc import Callable

    from homeassistant.core import HomeAssistant
    from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

    from ._lib import pyeasycontrols

    Snapshot = pyeasycontrols.Snapshot

    from . import HeliosConfigEntry
    from .coordinator import HeliosCoordinator

_LOGGER = logging.getLogger(__name__)

#: The fan is read by the coordinator on a serial Modbus link; every binary
#: sensor reads from the shared snapshot, none of them issues its own request.
PARALLEL_UPDATES = 0

#: The value the device reports for a sensor that is fitted but not reading.
_MISSING = "-"


@dataclass(kw_only=True, frozen=True)
class HeliosBinarySensorEntityDescription(BinarySensorEntityDescription):
    """Description of a Helios binary sensor: how to read its state."""

    value_fn: Callable[[Snapshot], bool | None]


def _raw_int(snapshot: Snapshot, name: str) -> int | None:
    """Return a raw variable value as int, or None.

    None covers a missing variable, the ``-`` answer of an unfitted sensor
    and an unparseable value: a garbage answer makes the entity unknown
    instead of breaking the state write with an exception.
    """
    raw = snapshot.raw.get(name)
    if raw is None or raw == _MISSING:
        return None
    try:
        return int(float(raw))
    except ValueError:
        _LOGGER.warning("Variable %s has an unparseable value: %r", name, raw)
        return None


def _count_positive(count: int | None) -> bool | None:
    """Return whether a fault count is positive; unknown stays unknown."""
    return None if count is None else count > 0


def _filter_change_due(snapshot: Snapshot) -> bool | None:
    """Return whether the filter change is due (remaining minutes are zero).

    The remaining time (``v01033``) is what the controller's web interface
    uses for its own filter change notice, so the sensor follows it.
    """
    remaining = _raw_int(snapshot, "v01033")
    return None if remaining is None else remaining == 0


BINARY_SENSOR_DESCRIPTIONS: tuple[HeliosBinarySensorEntityDescription, ...] = (
    HeliosBinarySensorEntityDescription(
        key="error",
        translation_key="error",
        device_class=BinarySensorDeviceClass.PROBLEM,
        value_fn=lambda snapshot: _count_positive(snapshot.error_count),
    ),
    HeliosBinarySensorEntityDescription(
        key="warning",
        translation_key="warning",
        device_class=BinarySensorDeviceClass.PROBLEM,
        value_fn=lambda snapshot: _count_positive(snapshot.warning_count),
    ),
    HeliosBinarySensorEntityDescription(
        key="filter_change_due",
        translation_key="filter_change_due",
        device_class=BinarySensorDeviceClass.PROBLEM,
        value_fn=_filter_change_due,
    ),
)


class HeliosBinarySensor(HeliosEntity, BinarySensorEntity):
    """A single binary sensor of the Helios fan; reads from the snapshot."""

    entity_description: HeliosBinarySensorEntityDescription

    def __init__(
        self, coordinator: HeliosCoordinator, description: HeliosBinarySensorEntityDescription
    ) -> None:
        """Initialise the binary sensor from its description and coordinator."""
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @property
    def is_on(self) -> bool | None:
        """Return the binary sensor state from the latest snapshot."""
        # HA types ``coordinator.data`` as non-optional, but it is None
        # before the first refresh; the guard stays for that window.
        snapshot: Snapshot | None = self.coordinator.data
        if snapshot is None:
            return None
        return self.entity_description.value_fn(snapshot)


async def async_setup_entry(
    _hass: HomeAssistant,
    entry: HeliosConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the binary sensors of one Helios fan."""
    coordinator = entry.runtime_data
    async_add_entities(
        HeliosBinarySensor(coordinator, description) for description in BINARY_SENSOR_DESCRIPTIONS
    )
