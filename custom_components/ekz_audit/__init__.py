"""EKZ Auditor for Home Assistant."""

import voluptuous as vol
from homeassistant.const import Platform
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import config_validation as cv

from .const import DOMAIN
from .coordinator import AuditCoordinator, refresh_after_start, store_for

PLATFORMS = [Platform.SENSOR, Platform.BUTTON]


def register_services(hass):
    async def handle(call):
        coordinators = hass.data.get(DOMAIN, {})
        entry_id = call.data.get("entry_id")
        if entry_id is None:
            if len(coordinators) != 1:
                raise ServiceValidationError(
                    "Specify entry_id when multiple audits are configured."
                )
            coordinator = next(iter(coordinators.values()))
        else:
            coordinator = coordinators.get(entry_id)
            if coordinator is None:
                raise ServiceValidationError("The selected EKZ Auditor entry is not loaded.")
        if call.service == "refresh":
            await coordinator.async_request_refresh()
            status = coordinator.data["refresh_status"]
        else:
            first, last = call.data["start_date"], call.data["end_date"]
            earliest, latest = coordinator.retained_range()
            if first > last or first < earliest or last > latest:
                raise ServiceValidationError(
                    f"Choose an inclusive date range between {earliest} and {latest}."
                )
            status = await coordinator.config_entry.async_create_background_task(
                hass, coordinator.async_backfill(first, last), "EKZ audit backfill"
            )
        if status != "current":
            raise HomeAssistantError(f"EKZ audit did not complete: {status}")

    base = {vol.Optional("entry_id"): str}
    hass.services.async_register(DOMAIN, "refresh", handle, schema=vol.Schema(base))
    hass.services.async_register(
        DOMAIN,
        "backfill",
        handle,
        schema=vol.Schema(
            {**base, vol.Required("start_date"): cv.date, vol.Required("end_date"): cv.date}
        ),
    )


async def async_reload_entry(hass, entry):
    await hass.config_entries.async_reload(entry.entry_id)


async def async_setup_entry(hass, entry):
    coordinator = AuditCoordinator(hass, entry)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = coordinator
    if not hass.services.has_service(DOMAIN, "refresh"):
        register_services(hass)
    entry.async_on_unload(entry.add_update_listener(async_reload_entry))
    refresh_after_start(hass, entry, coordinator)
    return True


async def async_unload_entry(hass, entry):
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        coordinators = hass.data.get(DOMAIN, {})
        coordinators.pop(entry.entry_id, None)
        if not coordinators:
            for service in ("refresh", "backfill"):
                hass.services.async_remove(DOMAIN, service)
    return unloaded


async def async_remove_entry(hass, entry):
    await store_for(hass, entry).async_remove()
