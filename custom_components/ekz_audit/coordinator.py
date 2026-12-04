"""Schedule the audit, read Recorder, and persist bounded daily summaries."""

import logging
from asyncio import Lock, sleep, timeout
from datetime import UTC, datetime, timedelta

from homeassistant.const import EVENT_HOMEASSISTANT_STARTED
from homeassistant.core import Context
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator

from .audit import HOUR, ZURICH, compare, slots
from .const import (
    DOMAIN,
    INSTALLATION,
    PUBLICATION_LAG_DAYS,
    REFRESH_HOURS,
    RETENTION_DAYS,
    SOURCE_ENTRY,
    STATISTIC,
    WINDOW_DAYS,
    settings_for,
)
from .source import fetch, get_source

LOGGER = logging.getLogger(__name__)
BATCH_DAYS = 7


def store_for(hass, entry):
    return Store(hass, 1, f"{DOMAIN}.{entry.entry_id}", private=True)


class AuditCoordinator(DataUpdateCoordinator):
    def __init__(self, hass, entry):
        super().__init__(
            hass,
            LOGGER,
            name=DOMAIN,
            config_entry=entry,
            update_interval=timedelta(hours=settings_for(entry)[REFRESH_HOURS]),
        )
        self.settings = settings_for(entry)
        self.operation_lock = Lock()
        self.backfill_status = "idle"
        self.backfill_completed = 0
        self.backfill_total = 0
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
            "backfill_status": self.backfill_status,
            "backfill_completed": self.backfill_completed,
            "backfill_total": self.backfill_total,
        }

    def retained_range(self):
        last = datetime.now(UTC).astimezone(ZURICH).date() - timedelta(
            days=self.settings[PUBLICATION_LAG_DAYS]
        )
        return last - timedelta(days=self.settings[RETENTION_DAYS] - 1), last

    async def _async_update_data(self):
        async with self.operation_lock:
            _, last = self.retained_range()
            first = last - timedelta(days=self.settings[WINDOW_DAYS] - 1)
            status = await self._async_audit_range(first, last)
            return self._view(status)

    async def _async_audit_range(self, first, last):
        # Recorder and borrowed upstream sessions may be unavailable at startup.
        if not self.hass.is_running:
            return "waiting"
        source = get_source(self.hass)
        installation = self.settings[INSTALLATION]
        if (
            source is None
            or source.entry_id != self.settings[SOURCE_ENTRY]
            or installation not in source.installations
        ):
            return "source_unavailable"

        now = datetime.now(UTC)
        updates = {}
        try:
            # Bound every upstream request, including large configured windows.
            batch_first = first
            while batch_first <= last:
                batch_last = min(last, batch_first + timedelta(days=BATCH_DAYS - 1))
                async with timeout(90):
                    daily, quarter = await fetch(
                        self.hass,
                        source,
                        installation,
                        batch_first,
                        batch_last + timedelta(days=1),
                    )
                rows, recorder_status = await self._async_read_statistics(batch_first, batch_last)
                for offset in range((batch_last - batch_first).days + 1):
                    day = batch_first + timedelta(days=offset)
                    result = compare(day, daily, quarter, rows)
                    if recorder_status:
                        result["statistics_status"] = recorder_status
                    # Keep provenance when a different Recorder series is selected later.
                    result["statistic_id"] = self.settings[STATISTIC]
                    result["checked_at"] = now.isoformat()
                    updates[day.isoformat()] = result
                batch_first = batch_last + timedelta(days=1)
                if batch_first <= last:
                    await sleep(1)
        except Exception:
            # Upstream exceptions can contain URLs and installation IDs.
            LOGGER.debug("Could not refresh EKZ audit")
            return "source_error"

        cutoff, eligible_last = self.retained_range()
        days = {
            key: row
            for key, row in {**self.snapshot.get("days", {}), **updates}.items()
            if cutoff.isoformat() <= key <= eligible_last.isoformat()
        }
        snapshot = {
            "days": days,
            "latest": max(days, default=None),
            "last_success": now.isoformat(),
        }
        try:
            await self.store.async_save(snapshot)
        except Exception:
            LOGGER.warning("Could not save EKZ audit state")
            return "storage_error"
        self.snapshot = snapshot
        return "current"

    async def async_backfill(self, first, last):
        """Persist seven-day batches; serialize with scheduled and manual audits."""
        async with self.operation_lock:
            self.backfill_status = "running"
            self.backfill_completed = 0
            self.backfill_total = (last - first).days + 1
            self.async_set_updated_data(self._view(self.data.get("refresh_status", "waiting")))
            try:
                while first <= last:
                    batch_last = min(last, first + timedelta(days=BATCH_DAYS - 1))
                    status = await self._async_audit_range(first, batch_last)
                    if status != "current":
                        self.backfill_status = "failed"
                        self.async_set_updated_data(self._view(status))
                        return status
                    self.backfill_completed += (batch_last - first).days + 1
                    self.async_set_updated_data(self._view(status))
                    first = batch_last + timedelta(days=1)
                    if first <= last:
                        await sleep(1)
                self.backfill_status = "completed"
                return "current"
            finally:
                if self.backfill_status == "running":
                    self.backfill_status = "cancelled"
                self.async_set_updated_data(
                    self._view((self.data or {}).get("refresh_status", "waiting"))
                )


def refresh_after_start(hass, entry, coordinator):
    if not hass.is_running:
        entry.async_on_unload(
            hass.bus.async_listen_once(
                EVENT_HOMEASSISTANT_STARTED,
                coordinator.async_refresh_on_start,
            )
        )
