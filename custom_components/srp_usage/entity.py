"""Base entity for SRP Usage."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import SrpUsageCoordinator


class SrpUsageEntity(CoordinatorEntity[SrpUsageCoordinator]):
    """Base class: one service device per SRP account."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: SrpUsageCoordinator) -> None:
        """Initialize the entity."""
        super().__init__(coordinator)
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, coordinator.account_id)},
            name=f"SRP {coordinator.account_id}",
            manufacturer="Salt River Project",
            entry_type=DeviceEntryType.SERVICE,
        )
