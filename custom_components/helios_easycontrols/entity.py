"""Base class for the entities of the Helios easyControls integration.

Every entity belongs to the one fan of its config entry: the device info is
built from the identity variables the coordinator read at setup (model,
serial number, software version) and from the entry's address. The fan is
identified by its MAC address; entries created outside the config flow
(hand-made test entries) may have no MAC, in which case the serial number or
the configured host is used as the identity instead.
"""

from __future__ import annotations

from homeassistant.helpers.device_registry import CONNECTION_NETWORK_MAC, DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import CONF_HOST, DOMAIN
from .coordinator import HeliosCoordinator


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
