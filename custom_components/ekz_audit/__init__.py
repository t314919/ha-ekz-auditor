"""EKZ Auditor for Home Assistant."""

from homeassistant.const import Platform

from .coordinator import AuditCoordinator, refresh_after_start, store_for

PLATFORMS = [Platform.SENSOR]


async def async_setup_entry(hass, entry):
    coordinator = AuditCoordinator(hass, entry)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    refresh_after_start(hass, entry, coordinator)
    return True


async def async_unload_entry(hass, entry):
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_remove_entry(hass, entry):
    await store_for(hass, entry).async_remove()
