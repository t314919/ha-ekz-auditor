"""Exercise the actual HA config flow, sensor platform, storage and templates."""

import asyncio
import json
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import yaml
from homeassistant import loader
from homeassistant.bootstrap import async_load_base_functionality
from homeassistant.config_entries import ConfigEntries, ConfigEntryState
from homeassistant.core import HomeAssistant, SupportsResponse
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers.template import Template
from test_audit import reply, series

from custom_components.ekz_audit.audit import HOUR, QUARTER, slots
from custom_components.ekz_audit.const import DEFAULTS, DOMAIN
from custom_components.ekz_audit.sensor import DESCRIPTIONS

ROOT = Path(__file__).resolve().parents[1]
STATISTIC = "ekz_ha:test_consumption"


class HomeAssistantTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        config = Path(folder.name)
        (config / "custom_components").symlink_to(
            ROOT / "custom_components", target_is_directory=True
        )
        self.hass = HomeAssistant(str(config))
        self.hass.config_entries = ConfigEntries(self.hass, {})
        loader.async_setup(self.hass)
        self.assertTrue(await async_load_base_functionality(self.hass))
        await self.hass.async_start()
        self.addAsyncCleanup(self.hass.async_stop, force=True)

        self.api = SimpleNamespace(
            get_consumption_daily=AsyncMock(return_value=reply("UNKNOWN")),
            get_consumption_15min=AsyncMock(return_value=reply("UNKNOWN")),
        )
        self.upstream = {
            "conf": SimpleNamespace(entry_id="test-source", state=ConfigEntryState.LOADED),
            "coordinator": SimpleNamespace(
                installations={"synthetic-meter": {}},
                api_client=self.api,
                _reset_lock=asyncio.Lock(),
            ),
        }
        self.hass.data["ekz_ha"] = self.upstream

    async def test_config_flow_sensors_storage_and_dashboard(self):
        calls = []

        async def get_daily(_installation, start, end):
            days = [start + timedelta(days=offset) for offset in range((end - start).days)]
            meter = series([slots(day, QUARTER)[0] for day in days], 0.0)
            for day, reading in zip(days, meter.values, strict=True):
                reading.value = len(slots(day, QUARTER)) * 0.25
            return reply("DAY", meter)

        async def get_quarters(_installation, start, end):
            days = [start + timedelta(days=offset) for offset in range((end - start).days)]
            quarters = [quarter for day in days for quarter in slots(day, QUARTER)]
            return reply("QUARTER_HOUR", series(quarters, 0.25))

        self.api.get_consumption_daily.side_effect = get_daily
        self.api.get_consumption_15min.side_effect = get_quarters

        async def get_statistics(call):
            calls.append(dict(call.data))
            first = datetime.fromisoformat(call.data["start_time"])
            end = datetime.fromisoformat(call.data["end_time"])
            return {
                "statistics": {
                    STATISTIC: [
                        {
                            "start": (first + HOUR * offset).isoformat(),
                            "end": (first + HOUR * (offset + 1)).isoformat(),
                            "sum": 100 + offset,
                        }
                        for offset in range((end - first) // HOUR)
                    ]
                }
            }

        self.hass.services.async_register(
            "recorder",
            "get_statistics",
            get_statistics,
            supports_response=SupportsResponse.ONLY,
        )
        flow = await self.hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
        self.assertEqual(flow["type"], FlowResultType.FORM)
        self.assertEqual(flow["step_id"], "user")
        result = await self.hass.config_entries.flow.async_configure(
            flow["flow_id"],
            {"installation": "synthetic-meter", "statistic_id": STATISTIC},
        )
        self.assertEqual(result["type"], FlowResultType.CREATE_ENTRY)
        entry = result["result"]
        self.assertEqual(entry.state, ConfigEntryState.LOADED)
        await self.hass.async_block_till_done()

        self.assertEqual(calls[0]["statistic_ids"], [STATISTIC])
        self.assertEqual(calls[0]["types"], ["sum"])
        self.assertEqual(calls[0]["units"], {"energy": "kWh"})
        self.api.get_consumption_daily.assert_awaited_once()
        self.api.get_consumption_15min.assert_awaited_once()
        self.assertEqual(len(entry.runtime_data.snapshot["days"]), 7)

        self.assertEqual(entry.runtime_data.data["audit_status"], "match")
        self.assertEqual(entry.runtime_data.data["statistics_status"], "match")
        second_flow = await self.hass.config_entries.flow.async_init(
            DOMAIN,
            context={"source": "user"},
        )
        duplicate = await self.hass.config_entries.flow.async_configure(
            second_flow["flow_id"],
            {"installation": "synthetic-meter"},
        )
        self.assertEqual(duplicate["reason"], "already_configured")

        dashboard = yaml.safe_load((ROOT / "examples" / "dashboard.yaml").read_text())
        self.assertEqual(len(dashboard["views"]), 2)
        for view in dashboard["views"]:
            rendered = Template(view["cards"][0]["content"], self.hass).async_render()
            self.assertIn("Audit date", rendered)
            self.assertNotIn("Add an EKZ Auditor", rendered)

        saved = entry.runtime_data.snapshot
        self.api.get_consumption_daily.side_effect = TimeoutError
        await entry.runtime_data.async_refresh()
        self.assertEqual(entry.runtime_data.data["refresh_status"], "source_error")
        self.assertEqual(entry.runtime_data.snapshot, saved)

        self.hass.data.pop("ekz_ha")
        self.assertTrue(await self.hass.config_entries.async_reload(entry.entry_id))
        self.assertEqual(entry.runtime_data.snapshot, saved)
        self.assertEqual(entry.runtime_data.data["refresh_status"], "source_unavailable")
        path = Path(self.hass.config.path(".storage", f"{DOMAIN}.{entry.entry_id}"))
        self.assertTrue(path.exists())
        self.assertEqual(
            await self.hass.config_entries.async_remove(entry.entry_id),
            {
                "require_restart": False,
            },
        )
        self.assertFalse(path.exists())

    async def create_entry(self):
        flow = await self.hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
        result = await self.hass.config_entries.flow.async_configure(
            flow["flow_id"], {"installation": "synthetic-meter", "statistic_id": STATISTIC}
        )
        await self.hass.async_block_till_done()
        return result["result"]

    async def test_options_reload_preserves_v011_history_and_exposes_settings(self):
        entry = await self.create_entry()
        coordinator = entry.runtime_data
        _, last = coordinator.retained_range()
        older = (last - timedelta(days=20)).isoformat()
        # Existing v0.1.1 rows have no statistic provenance fields.
        coordinator.snapshot["days"][older] = {"audit_status": "match"}
        await coordinator.store.async_save(coordinator.snapshot)
        options = await self.hass.config_entries.options.async_init(entry.entry_id)
        invalid = await self.hass.config_entries.options.async_configure(
            options["flow_id"], {**DEFAULTS, "window_days": 8, "retention_days": 7}
        )
        self.assertEqual(invalid["errors"], {"retention_days": "retention_too_short"})
        invalid = await self.hass.config_entries.options.async_configure(
            options["flow_id"], {**DEFAULTS, "statistic_id": "sensor.not valid"}
        )
        self.assertIn("statistic_id", invalid["errors"])
        result = await self.hass.config_entries.options.async_configure(
            options["flow_id"],
            {**DEFAULTS, "refresh_hours": 6, "window_days": 3, "statistic_id": ""},
        )
        self.assertEqual(result["type"], FlowResultType.CREATE_ENTRY)
        await self.hass.async_block_till_done()
        self.assertIsNot(entry.runtime_data, coordinator)
        self.assertEqual(entry.runtime_data.update_interval, timedelta(hours=6))
        self.assertIn(older, entry.runtime_data.snapshot["days"])
        self.assertEqual(entry.runtime_data.data["statistics_status"], "not_configured")
        configuration = next(
            state
            for state in self.hass.states.async_all("sensor")
            if state.attributes.get("audit_key") == "configuration"
        )
        self.assertEqual(configuration.state, "0.1.2")
        self.assertEqual(configuration.attributes["window_days"], 3)
        self.assertEqual(configuration.attributes["statistic_id"], "")
        dashboard = yaml.safe_load((ROOT / "examples" / "dashboard.yaml").read_text())
        content = Template(dashboard["views"][1]["cards"][0]["content"], self.hass).async_render()
        self.assertIn("Refresh: 6 h", content)
        self.assertIn("Window: 3 days", content)
        self.assertIn("Not configured", content)

    async def test_refresh_button_services_and_unload_cleanup(self):
        entry = await self.create_entry()
        self.api.get_consumption_daily.reset_mock()
        await self.hass.services.async_call(DOMAIN, "refresh", {}, blocking=True)
        self.api.get_consumption_daily.assert_awaited_once()
        button = self.hass.states.async_all("button")[0]
        await self.hass.services.async_call(
            "button", "press", {"entity_id": button.entity_id}, blocking=True
        )
        # Coordinator debounce may coalesce back-to-back manual requests.
        await self.hass.async_block_till_done()
        with self.assertRaises(ServiceValidationError):
            await self.hass.services.async_call(
                DOMAIN, "refresh", {"entry_id": "missing"}, blocking=True
            )
        self.assertTrue(await self.hass.config_entries.async_unload(entry.entry_id))
        self.assertFalse(self.hass.services.has_service(DOMAIN, "refresh"))
        self.assertFalse(self.hass.services.has_service(DOMAIN, "backfill"))

    async def test_backfill_batches_limits_and_latest_date(self):
        entry = await self.create_entry()
        coordinator = entry.runtime_data
        earliest, latest = coordinator.retained_range()
        first = latest - timedelta(days=20)
        last = first + timedelta(days=9)
        self.api.get_consumption_daily.reset_mock()
        with patch("custom_components.ekz_audit.coordinator.sleep", new=AsyncMock()):
            await self.hass.services.async_call(
                DOMAIN,
                "backfill",
                {"start_date": first.isoformat(), "end_date": last.isoformat()},
                blocking=True,
            )
        self.assertEqual(self.api.get_consumption_daily.await_count, 2)
        self.assertEqual(coordinator.data["backfill_status"], "completed")
        self.assertEqual(coordinator.data["backfill_completed"], 10)
        self.assertEqual(coordinator.data["audit_date"], latest.isoformat())
        self.assertEqual(len(coordinator.snapshot["days"]), 17)
        self.assertIn(first.isoformat(), coordinator.snapshot["days"])
        snapshot = coordinator.snapshot
        for start, end in [
            (last, first),
            (earliest - timedelta(days=1), last),
            (latest, latest + timedelta(days=1)),
        ]:
            with self.assertRaises(ServiceValidationError):
                await self.hass.services.async_call(
                    DOMAIN, "backfill", {"start_date": start, "end_date": end}, blocking=True
                )
        self.assertIs(coordinator.snapshot, snapshot)

    async def test_backfill_partial_failure_preserves_completed_batches(self):
        entry = await self.create_entry()
        coordinator = entry.runtime_data
        _, latest = coordinator.retained_range()
        first = latest - timedelta(days=30)
        self.api.get_consumption_daily.side_effect = [reply("UNKNOWN"), TimeoutError()]
        with patch("custom_components.ekz_audit.coordinator.sleep", new=AsyncMock()):
            with self.assertRaises(HomeAssistantError):
                await self.hass.services.async_call(
                    DOMAIN,
                    "backfill",
                    {"start_date": first, "end_date": first + timedelta(days=9)},
                    blocking=True,
                )
        self.assertEqual(coordinator.data["backfill_status"], "failed")
        self.assertEqual(coordinator.data["backfill_completed"], 7)
        self.assertEqual(coordinator.data["refresh_status"], "source_error")
        saved = await coordinator.store.async_load()
        self.assertIn(first.isoformat(), saved["days"])
        self.assertNotIn((first + timedelta(days=7)).isoformat(), saved["days"])
        self.assertEqual(saved["latest"], latest.isoformat())

    async def test_storage_failure_and_serialized_refresh(self):
        entry = await self.create_entry()
        coordinator = entry.runtime_data
        saved = coordinator.snapshot
        with patch.object(coordinator.store, "async_save", new=AsyncMock(side_effect=OSError)):
            await coordinator.async_refresh()
        self.assertIs(coordinator.snapshot, saved)
        self.assertEqual(coordinator.data["refresh_status"], "storage_error")
        entered, release = asyncio.Event(), asyncio.Event()

        async def blocked_daily(*args):
            entered.set()
            await release.wait()
            return reply("UNKNOWN")

        self.api.get_consumption_daily.side_effect = blocked_daily
        self.api.get_consumption_daily.reset_mock()
        _, latest = coordinator.retained_range()
        backfill = asyncio.create_task(coordinator.async_backfill(latest, latest))
        await entered.wait()
        refresh = asyncio.create_task(coordinator.async_refresh())
        await asyncio.sleep(0)
        self.assertEqual(self.api.get_consumption_daily.await_count, 1)
        release.set()
        await asyncio.gather(backfill, refresh)
        self.assertEqual(self.api.get_consumption_daily.await_count, 2)

    async def test_multiple_entries_require_selection_and_keep_services_on_unload(self):
        first = await self.create_entry()
        self.upstream["coordinator"].installations["second-meter"] = {}
        flow = await self.hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
        result = await self.hass.config_entries.flow.async_configure(
            flow["flow_id"], {"installation": "second-meter"}
        )
        second = result["result"]
        await self.hass.async_block_till_done()
        with self.assertRaises(ServiceValidationError):
            await self.hass.services.async_call(DOMAIN, "refresh", {}, blocking=True)
        self.api.get_consumption_daily.reset_mock()
        await self.hass.services.async_call(
            DOMAIN, "refresh", {"entry_id": second.entry_id}, blocking=True
        )
        self.assertEqual(self.api.get_consumption_daily.await_args.args[0], "second-meter")
        self.assertTrue(await self.hass.config_entries.async_unload(first.entry_id))
        self.assertTrue(self.hass.services.has_service(DOMAIN, "refresh"))
        self.assertTrue(await self.hass.config_entries.async_unload(second.entry_id))
        self.assertFalse(self.hass.services.has_service(DOMAIN, "refresh"))

    async def test_unload_cancels_running_backfill_before_reload(self):
        entry = await self.create_entry()
        coordinator = entry.runtime_data
        saved = coordinator.snapshot
        entered = asyncio.Event()

        async def blocked_daily(*args):
            entered.set()
            await asyncio.Event().wait()

        self.api.get_consumption_daily.side_effect = blocked_daily
        _, latest = coordinator.retained_range()
        service = asyncio.create_task(
            self.hass.services.async_call(
                DOMAIN, "backfill", {"start_date": latest, "end_date": latest}, blocking=True
            )
        )
        await entered.wait()
        self.assertTrue(await self.hass.config_entries.async_unload(entry.entry_id))
        result = await asyncio.gather(service, return_exceptions=True)
        self.assertIsInstance(result[0], asyncio.CancelledError)
        self.assertIs(coordinator.snapshot, saved)
        self.assertEqual(coordinator.backfill_status, "cancelled")

    async def test_unavailable_incompatible_source_aborts_setup(self):
        self.upstream["coordinator"].api_client = object()
        flow = await self.hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
        self.assertEqual(flow["type"], FlowResultType.ABORT)
        self.assertEqual(flow["reason"], "source_unavailable")


class MetadataTests(unittest.TestCase):
    def test_hacs_and_translations(self):
        integration = ROOT / "custom_components" / DOMAIN
        manifest = json.loads((integration / "manifest.json").read_text())
        hacs = json.loads((ROOT / "hacs.json").read_text())
        self.assertEqual(manifest["domain"], DOMAIN)
        self.assertEqual(manifest["name"], hacs["name"])
        self.assertTrue((integration / "brand" / "icon.png").is_file())
        english = json.loads((integration / "strings.json").read_text())
        for language in ("en", "de"):
            text = json.loads((integration / "translations" / f"{language}.json").read_text())
            self.assertEqual(text["config"]["abort"].keys(), english["config"]["abort"].keys())
            self.assertEqual(text["config"]["error"].keys(), english["config"]["error"].keys())
            sensors = text["entity"]["sensor"]
            self.assertEqual(set(sensors), {desc.key for desc in DESCRIPTIONS})
            for desc in DESCRIPTIONS:
                self.assertEqual(set(sensors[desc.key].get("state", {})), set(desc.options or ()))
