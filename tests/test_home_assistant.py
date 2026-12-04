"""Exercise the actual HA config flow, sensor platform, storage and templates."""

import asyncio
import json
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import yaml
from homeassistant import loader
from homeassistant.bootstrap import async_load_base_functionality
from homeassistant.config_entries import ConfigEntries, ConfigEntryState
from homeassistant.core import HomeAssistant, SupportsResponse
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers.template import Template
from test_audit import reply, series

from custom_components.ekz_audit.audit import HOUR, QUARTER, slots
from custom_components.ekz_audit.const import DOMAIN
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
