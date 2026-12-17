"""Skoleintra: beskeder, lektier og ugeplaner fra ForældreIntra."""

from __future__ import annotations

from datetime import datetime

from homeassistant.const import CONF_PASSWORD, CONF_USERNAME, Platform
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.aiohttp_client import async_create_clientsession
from homeassistant.helpers.event import async_call_later
from homeassistant.helpers.start import async_at_started
from homeassistant.helpers.storage import Store

from .api import SkoleintraClient
from .const import CONF_CHILDREN, CONF_HOST, DOMAIN
from .coordinator import SkoleintraCoordinator, SkoleintraEntry
from .entity import account_id
from .models import Child

PLATFORMS = [Platform.SENSOR, Platform.TODO]


async def async_setup_entry(hass: HomeAssistant, entry: SkoleintraEntry) -> bool:
    """Start integrationen."""
    client = SkoleintraClient(
        async_create_clientsession(hass),
        entry.data[CONF_HOST],
        entry.data[CONF_USERNAME],
        entry.data[CONF_PASSWORD],
    )
    children = [Child(**child) for child in entry.data[CONF_CHILDREN]]
    coordinator = SkoleintraCoordinator(hass, entry, client, children)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    # Den fælles enhed skal findes, før børnenes enheder kan høre under den.
    account_device = dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={(DOMAIN, account_id(entry))},
        name="Skoleintra",
        manufacturer="ForældreIntra",
        entry_type=dr.DeviceEntryType.SERVICE,
    )
    coordinator.account_device_id = account_device.id
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    # Tilføjes efter sensorerne, så teksten er klar, når hændelsen kommer.
    entry.async_on_unload(coordinator.async_add_listener(coordinator.fire_new_messages))

    @callback
    def ready(_: datetime) -> None:
        coordinator.ready = True
        coordinator.fire_new_messages()

    @callback
    def started(_: HomeAssistant) -> None:
        entry.async_on_unload(async_call_later(hass, 15, ready))

    entry.async_on_unload(async_at_started(hass, started))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: SkoleintraEntry) -> bool:
    """Stop integrationen."""
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        await entry.runtime_data.async_flush()
    return unloaded


async def async_remove_entry(hass: HomeAssistant, entry: SkoleintraEntry) -> None:
    """Ryd op, når integrationen fjernes."""
    await Store(hass, 1, f"{DOMAIN}.{entry.entry_id}").async_remove()
