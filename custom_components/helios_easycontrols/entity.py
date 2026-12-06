"""Base class for the entities of the Helios easyControls integration.

Every entity belongs to the one fan of its config entry: the device info is
built from the identity variables the coordinator read at setup (model,
serial number, software version) and from the entry's address. The fan is
identified by its MAC address; entries created outside the config flow
(hand-made test entries) may have no MAC, in which case the serial number or
the configured host is used as the identity instead.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers.device_registry import CONNECTION_NETWORK_MAC, DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from pyeasycontrols.exceptions import EasyControlsError, ReadOnlyVariableError, ValueOutOfRangeError

from .const import CONF_HOST, DOMAIN
from .coordinator import HeliosCoordinator

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable, Iterable

    from pyeasycontrols import Snapshot

_LOGGER = logging.getLogger(__name__)

#: The value the device reports for a sensor that is fitted but not reading
#: (a missing sensor answers ``-``, which the protocol layer maps to None).
MISSING_ANSWER = "-"


def raw_float(snapshot: Snapshot, name: str) -> float | None:
    """Return a raw variable value as float, or None.

    None covers a missing variable, the ``-`` answer of an unfitted sensor
    and an unparseable value: a garbage answer makes the entity unknown
    instead of breaking the state write with an exception. Shared by the
    sensor and the number platform.
    """
    raw = snapshot.raw.get(name)
    if raw is None or raw == MISSING_ANSWER:
        return None
    try:
        return float(raw)
    except ValueError:
        _LOGGER.warning("Variable %s has an unparseable value: %r", name, raw)
        return None


def raw_int(snapshot: Snapshot, name: str) -> int | None:
    """Return a raw variable value as int, or None (see :func:`raw_float`)."""
    raw = snapshot.raw.get(name)
    if raw is None or raw == MISSING_ANSWER:
        return None
    try:
        return int(float(raw))
    except ValueError:
        _LOGGER.warning("Variable %s has an unparseable value: %r", name, raw)
        return None


def _sensor_kind_exists(slots: tuple[str, ...]) -> Callable[[HeliosCoordinator], bool]:
    """Build the exists_fn of a demand-control entity (set point or select).

    The entity only matters while the fan has at least one external
    sensor of the kind it controls (the first-refresh probe found one of
    the ``slots`` fitted); without a sensor the controller ignores the
    value, so the entity is not created. Shared by the number and the
    select platform.
    """

    def exists(coordinator: HeliosCoordinator) -> bool:
        """Return whether at least one sensor of the kind is fitted."""
        return any(name in coordinator.optional_variables for name in slots)

    return exists


class HeliosEntity(CoordinatorEntity[HeliosCoordinator]):
    """A Home Assistant entity of a Helios easyControls fan.

    Subclasses pass the :class:`~.sensor.HeliosSensorEntityDescription`-like
    ``key`` of the entity as the translation key; the unique id combines it
    with the fan's identity so two fans in one installation never collide.
    """

    _attr_has_entity_name = True

    def __init__(self, coordinator: HeliosCoordinator, key: str) -> None:
        """Initialise the entity for the fan of ``coordinator``."""
        super().__init__(coordinator)
        self._attr_translation_key = key
        self._attr_unique_id = f"{_identity(coordinator)}_{key}"

    async def _async_execute(
        self, action: Callable[[], Awaitable[None]], refresh: Iterable[str]
    ) -> None:
        """Run a library write and re-read the affected variables.

        The action performs the Modbus write through the client; after it
        succeeded, the variables in ``refresh`` are re-read so the entity
        shows the new value without waiting for the next coordinator cycle
        (an empty ``refresh`` skips the re-read and the state write
        entirely, for commands whose write needs no read-back). Library
        errors are
        mapped to translated Home Assistant errors: a value the fan refuses
        is a :class:`ServiceValidationError` (the caller can fix the input),
        anything else is a :class:`HomeAssistantError` with the library
        message as the ``{error}`` placeholder. A failed refresh after a
        successful write also raises ``HomeAssistantError``: the command
        went out, but the state could not be read back.
        """
        try:
            await action()
        except ValueOutOfRangeError as err:
            msg = (
                f"The ventilation unit rejected the command: {err}. "
                "Choose a value within the allowed range."
            )
            raise ServiceValidationError(
                msg,
                translation_domain=DOMAIN,
                translation_key="value_out_of_range",
                translation_placeholders={"error": str(err)},
            ) from err
        except ReadOnlyVariableError as err:
            msg = (
                f"The ventilation unit rejected the command: {err}. "
                "This value cannot be changed from Home Assistant."
            )
            raise ServiceValidationError(
                msg,
                translation_domain=DOMAIN,
                translation_key="read_only",
                translation_placeholders={"error": str(err)},
            ) from err
        except EasyControlsError as err:
            msg = (
                f"The ventilation unit did not accept the command: {err}. "
                "Check that it is reachable and try again."
            )
            raise HomeAssistantError(
                msg,
                translation_domain=DOMAIN,
                translation_key="command_failed",
                translation_placeholders={"error": str(err)},
            ) from err
        refresh_variables = list(refresh)
        if not refresh_variables:
            return
        try:
            await self.coordinator.async_refresh_variables(refresh_variables)
        except EasyControlsError as err:
            msg = (
                f"The command was accepted, but the new state could not be read back: {err}. "
                "Check that the fan is reachable and look at the current state."
            )
            raise HomeAssistantError(
                msg,
                translation_domain=DOMAIN,
                translation_key="refresh_failed",
                translation_placeholders={"error": str(err)},
            ) from err

    @property
    def device_info(self) -> DeviceInfo:
        """Return the device info of the fan this entity belongs to."""
        fan = self.coordinator.device_info
        connections: set[tuple[str, str]] = set()
        if fan.mac_address is not None:
            connections.add((CONNECTION_NETWORK_MAC, fan.mac_address))
        host = self.coordinator.config_entry.data[CONF_HOST]
        return DeviceInfo(
            identifiers={(DOMAIN, _identity(self.coordinator))},
            connections=connections,
            manufacturer="Helios",
            model=fan.model,
            serial_number=fan.serial_number,
            sw_version=fan.software_version,
            configuration_url=f"http://{host}/",
        )


def _identity(coordinator: HeliosCoordinator) -> str:
    """Return the stable identity of the fan: MAC, else serial, else host."""
    fan = coordinator.device_info
    if fan.mac_address is not None:
        return fan.mac_address
    if fan.serial_number is not None:
        return fan.serial_number
    # The config flow refuses entries without a MAC; this is only reachable
    # for hand-made entries (tests), where the host is the only identity.
    return str(coordinator.config_entry.data[CONF_HOST])
