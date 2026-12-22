"""Base entity for Mammutmarsch."""
from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN, WEBSITE
from .coordinator import MammutCoordinator


class MammutEntity(CoordinatorEntity[MammutCoordinator]):
    """One service device per config entry."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: MammutCoordinator, key: str) -> None:
        super().__init__(coordinator)
        entry = coordinator.config_entry
        self._attr_unique_id = f"{entry.unique_id or entry.entry_id}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.unique_id or entry.entry_id)},
            name="Mammutmarsch",
            manufacturer="Mammutmarsch (unofficial)",
            model="mammutmarsch.de account" if coordinator.client.has_login else "mammutmarsch.de events",
            entry_type=DeviceEntryType.SERVICE,
            configuration_url=WEBSITE,
        )
