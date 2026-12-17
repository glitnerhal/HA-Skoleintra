"""Fælles for alle entiteter."""

from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import slugify

from .const import CONF_HOST, DOMAIN
from .coordinator import SkoleintraCoordinator, SkoleintraEntry
from .models import Child


def account_id(entry: SkoleintraEntry) -> str:
    """Fast id for kontoen."""
    return entry.unique_id or entry.entry_id


class SkoleintraEntity(CoordinatorEntity[SkoleintraCoordinator]):
    """Grundentitet, enten fælles for kontoen eller for ét barn."""

    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: SkoleintraCoordinator,
        platform: str,
        key: str,
        child: Child | None = None,
    ) -> None:
        """Sæt id, navn og enhed."""
        super().__init__(coordinator)
        entry = coordinator.config_entry
        account = account_id(entry)
        url = f"https://{entry.data[CONF_HOST]}"
        if child is None:
            self._attr_unique_id = f"{account}_{key}"
            # Samme navne, uanset hvad enheden hedder.
            self.entity_id = f"{platform}.skoleintra_{key}"
            self._attr_device_info = DeviceInfo(
                identifiers={(DOMAIN, account)},
                name="Skoleintra",
                manufacturer="ForældreIntra",
                entry_type=DeviceEntryType.SERVICE,
                configuration_url=url,
            )
        else:
            self._attr_unique_id = f"{account}_{key}_{child.id}"
            self.entity_id = f"{platform}.skoleintra_{key}_{slugify(child.name)}"
            self._attr_device_info = DeviceInfo(
                identifiers={(DOMAIN, f"{account}_{child.id}")},
                name=child.name,
                manufacturer="ForældreIntra",
                entry_type=DeviceEntryType.SERVICE,
                configuration_url=url,
                via_device_id=coordinator.account_device_id,
            )
