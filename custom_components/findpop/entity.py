"""Base entity for the FindPop integration."""

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN, MANUFACTURER
from .coordinator import FindPopCoordinator


class FindPopEntity(CoordinatorEntity[FindPopCoordinator]):
    """Base class for FindPop entities."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: FindPopCoordinator) -> None:
        """Initialize the entity."""
        super().__init__(coordinator)
        info = coordinator.data
        led_count = info.led_count
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, coordinator.device_id)},
            manufacturer=MANUFACTURER,
            model=f"CL{led_count}" if led_count else "Curtain light",
            name=info.name,
            sw_version=info.version,
        )
