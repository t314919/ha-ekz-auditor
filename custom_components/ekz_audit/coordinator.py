"""Schedule the audit, read Recorder, and persist bounded daily summaries."""

import logging
from asyncio import timeout
from datetime import UTC, datetime, timedelta

from homeassistant.const import EVENT_HOMEASSISTANT_STARTED
from homeassistant.core import Context
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator

from .audit import HOUR, ZURICH, compare, slots
from .const import DOMAIN, INSTALLATION, SOURCE_ENTRY, STATISTIC
from .source import fetch, get_source

LOGGER = logging.getLogger(__name__)
WINDOW_DAYS = 7
PUBLICATION_LAG_DAYS = 2
RETENTION_DAYS = 90


def store_for(hass, entry):
    return Store(hass, 1, f"{DOMAIN}.{entry.entry_id}", private=True)


class AuditCoordinator(DataUpdateCoordinator):
    def __init__(self, hass, entry):
        super().__init__(
            hass,
            LOGGER,
            name=DOMAIN,
            config_entry=entry,
            update_interval=timedelta(hours=4),
        )
        self.settings = entry.data
        self.store = store_for(hass, entry)
        self.snapshot = {}

    async def _async_setup(self):
        self.snapshot = await self.store.async_load() or {}

    async def async_refresh_on_start(self, _event):
        await self.async_request_refresh()

    async def _async_read_statistics(self, first, last):
        statistic = self.settings[STATISTIC]
        if not statistic:
            return None, None
        if not self.hass.services.has_service("recorder", "get_statistics"):
            return None, "unavailable"
        try:
            async with timeout(30):
                response = await self.hass.services.async_call(
                    "recorder",
                    "get_statistics",
                    {
                        "statistic_ids": [statistic],
                        "start_time": (slots(first, HOUR)[0] - HOUR).isoformat(),
                        "end_time": (slots(last, HOUR)[-1] + HOUR).isoformat(),
                        "period": "hour",
                        "types": ["sum"],
                        "units": {"energy": "kWh"},
                    },
                    blocking=True,
                    return_response=True,
                    context=Context(),
                )
            return response["statistics"].get(statistic, []), None
        except Exception:
            LOGGER.debug("Could not read Recorder statistics")
            return None, "unavailable"

    def _view(self, refresh_status):
        days = self.snapshot.get("days", {})
        latest = self.snapshot.get("latest")
        return {
            **days.get(latest, {}),
            "audit_date": latest,
            "last_success": self.snapshot.get("last_success"),
            "refresh_status": refresh_status,
            "mismatch_days": sum(r["audit_status"] == "mismatch" for r in days.values()),
            "audited_days": len(days),
        }

    async def _async_update_data(self):
        # Recorder queries and borrowed upstream sessions can be unavailable at startup.
        if not self.hass.is_running:
            return self._view("waiting")
        source = get_source(self.hass)
        installation = self.settings[INSTALLATION]
        if (
            source is None
            or source.entry_id != self.settings[SOURCE_ENTRY]
            or installation not in source.installations
        ):
            return self._view("source_unavailable")

        now = datetime.now(UTC)
        last = now.astimezone(ZURICH).date() - timedelta(days=PUBLICATION_LAG_DAYS)
        first = last - timedelta(days=WINDOW_DAYS - 1)
        try:
            async with timeout(90):
                daily, quarter = await fetch(
                    self.hass,
                    source,
                    installation,
                    first,
                    last + timedelta(days=1),
                )
            rows, recorder_status = await self._async_read_statistics(first, last)
            updates = {}
            for offset in range(WINDOW_DAYS):
                day = first + timedelta(days=offset)
                result = compare(day, daily, quarter, rows)
                if recorder_status:
                    result["statistics_status"] = recorder_status
                updates[day.isoformat()] = result
        except Exception:
            # Upstream exceptions can contain request URLs and installation IDs.
            LOGGER.debug("Could not refresh EKZ audit")
            return self._view("source_error")

        cutoff = (last - timedelta(days=RETENTION_DAYS - 1)).isoformat()
        days = {
            key: row
            for key, row in {**self.snapshot.get("days", {}), **updates}.items()
            if cutoff <= key <= last.isoformat()
        }
        snapshot = {"days": days, "latest": last.isoformat(), "last_success": now.isoformat()}
        try:
            await self.store.async_save(snapshot)
        except Exception:
            LOGGER.warning("Could not save EKZ audit state")
            return self._view("storage_error")
        self.snapshot = snapshot
        return self._view("current")


def refresh_after_start(hass, entry, coordinator):
    if not hass.is_running:
        entry.async_on_unload(
            hass.bus.async_listen_once(
                EVENT_HOMEASSISTANT_STARTED,
                coordinator.async_refresh_on_start,
            )
        )
