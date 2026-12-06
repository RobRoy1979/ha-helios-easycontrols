"""Binary sensor platform for the Helios easyControls integration.

The error and warning sensors read the fault counts the coordinator polls
on every cycle; the filter sensor reports whether the filter change is due
(``v01033`` remaining minutes is zero) and exposes the controller's own
filter change flag (``v01031``) as an extra state attribute, because the
two disagreed on a real fan and the semantics of ``v01031`` are not
verified (spec chapter 9.1).
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from homeassistant.components.binary_sensor import BinarySensorEntity, BinarySensorEntityDescription
from homeassistant.components.binary_sensor.const import BinarySensorDeviceClass

from .entity import HeliosEntity

if TYPE_CHECKING:
    from collections.abc import Callable

    from homeassistant.core import HomeAssistant
    from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

    from pyeasycontrols import Snapshot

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
    attributes_fn: Callable[[Snapshot], dict[str, Any]] | None = None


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

    The spec (chapter 5) defines the sensor on ``v01033``; on a real fan
    ``v01033`` and ``v01031`` were both ``0`` at the same time and did not
    agree, so ``v01031`` is exposed as the ``filter_change_flag`` attribute
    instead of driving the state.
    """
    remaining = _raw_int(snapshot, "v01033")
    return None if remaining is None else remaining == 0


def _filter_attributes(snapshot: Snapshot) -> dict[str, Any]:
    """Expose the controller's own filter change flag for comparison."""
    flag = _raw_int(snapshot, "v01031")
    return {"filter_change_flag": None if flag is None else bool(flag)}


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
        attributes_fn=_filter_attributes,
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

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Return the description's extra state attributes, if any."""
        attributes_fn = self.entity_description.attributes_fn
        snapshot: Snapshot | None = self.coordinator.data
        if attributes_fn is None or snapshot is None:
            return None
        return attributes_fn(snapshot)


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
