# EKZ Auditor for Home Assistant

EKZ Auditor (`ekz_audit`) compares daily consumption from the myEKZ meter service with the corresponding quarter-hour load profile. It can also compare those observations with an existing Home Assistant consumption statistic. It complements `ekz_ha` and can run alongside `ekz_tariffs`. This independent project is unaffiliated with EKZ.

## What works in v0.1.2

- UI setup using one consumption installation exposed by the already configured `ekz_ha` integration. Each installation can have one audit.
- Read-only comparison of the daily meter series (`PK_VERB_TAG_METER`) and quarter-hour series (`PK_VERB_15MIN`). Missing, duplicated, non-finite, negative or non-valid observations cannot establish a matching result. A complete profile has 92, 96 or 100 aligned quarters in `Europe/Zurich`.
- Optional read-only Recorder check via `recorder.get_statistics`. With complete data the auditor compares both hourly and daily energy. If only the EKZ daily total is complete, the Recorder result explicitly describes a daily-total comparison.
- Configurable refresh interval (1–168 hours), rolling audit window (1–365 days), publication delay (1–30 days) and retention (1–3650 days). Defaults remain four hours, seven days, two days and 90 days. Retention must cover the audit window. Swiss calendar days and DST are respected. On fetch or storage failure, the previous snapshot remains available with a separate refresh error.
- A **Refresh audit** device button and the `ekz_audit.refresh` action for manual checks.
- Historical backfill via `ekz_audit.backfill`, in seven-day batches with a one-second pause between batches. Each completed backfill batch is saved; the progress sensors show completed/requested days and status. Manual, scheduled and historical checks are serialized per installation.
- Options changes reload the integration while preserving its entry ID, entity IDs and stored daily history within retention. Each new daily audit stores the selected Recorder ID and check timestamp; older days are rechecked only when requested or inside the rolling window.
- Local sensors, English and German UI translations, and a two-tab dynamic dashboard using stock Home Assistant cards.

The auditor does not import, repair, purge or reset existing statistics. It publishes snapshots without a Home Assistant state class. Recorder may keep the auditor sensors’ normal state history according to your settings.

## Requirements and installation

- Home Assistant 2026.11.0 or newer. The test suite runs on 2026.11.0 and 2026.12.0.
- A loaded [`ekz_ha` installation](https://github.com/dmoo500/ekz-ha) with myEKZ access. The bridge was checked against [dmoo500/ekz-ha at commit `1879387`](https://github.com/dmoo500/ekz-ha/tree/187938773f904e6f4d54fb56713a59ac4bb7321c), whose manifest identifies it as 0.3.1. Forks or releases exposing different client or lock interfaces may need an adapter. Live myEKZ login and responses were not exercised by the offline tests.

1. **Marketplace**. Open **Settings → Marketplace → Add from link**, add this repository’s GitHub URL and connect GitHub if prompted. Install **EKZ Auditor** and restart Home Assistant. Alternatively, copy `custom_components/ekz_audit` into the HA config directory’s `custom_components` and restart.
2. **Home Assistant**. Go to **Settings → Devices & services → Add integration → EKZ Auditor**. Choose a consumption installation from the list. The auditor uses the upstream client’s existing authentication. It never asks for a password or authenticator secret.
3. **Optional Recorder check**. Enter the Statistic ID for **actual electricity consumption for that same meter**, as shown in **Developer tools → Statistics**. The current upstream uses IDs of the form `ekz_ha:electricity_consumption_<installation>`. Legacy `sensor.<object_id>` statistics are also accepted. Choose a cumulative energy series in compatible units, such as Wh or kWh. The audit cannot infer whether a manually selected series belongs to the meter. Leave the field empty for the EKZ-only audit. To change the selected statistic or timing, open **Settings → Devices & services → EKZ Auditor → Configure**. Clear the statistic field to disable Recorder comparison. You do not need to remove the integration.

### Update from v0.1.1

Replace `custom_components/ekz_audit` with the v0.1.2 folder and restart Home Assistant. The existing integration entry and Store format are reused automatically. **Do not remove the integration**: removing it deletes its local audit history. Replace the example dashboard YAML to expose the new configuration and backfill diagnostics. Configure the actual Recorder ID, for example `ekz_ha:electricity_consumption_454111`, only if it belongs to your selected meter.

### Manual refresh and historical backfill

Under **Developer tools → Actions**, run:

```yaml
action: ekz_audit.refresh
data: {}
```

To audit an older period, first increase retention in Configure if needed, then run:

```yaml
action: ekz_audit.backfill
data:
  start_date: "2026-11-01"
  end_date: "2026-11-30"
```

Dates are inclusive and interpreted in `Europe/Zurich`. The configuration sensor exposes the current permitted date range. Dates outside retention, dates newer than the publication cutoff and reversed ranges are rejected before fetching. If multiple audits are loaded, include `entry_id` (select it in the action editor). Backfilling older days keeps the most recent audit date on the snapshot sensors. Rechecking a day replaces that day's summary; other retained days remain intact. Reducing retention trims older days on the next successful audit. Backfill progress is for the current runtime and resets after reload; saved daily summaries persist. If interrupted, rerun the desired range safely.

`refresh_status: current` means the EKZ audit was fetched and saved. Check `audit_status` and `statistics_status` separately for missing data or unavailable Recorder statistics. Incomplete days remain visible and are not counted as proven matches. The actions only read existing EKZ and Recorder consumption; they never repair or import statistics.

### Dashboard

Create a separate dashboard and paste [the two-tab YAML](examples/dashboard.yaml) into its raw configuration editor. The tabs discover audit entities and group them by integration entry. Live values, dates, and status update without YAML edits or hardcoded entity IDs. If you audit multiple installations, rename their devices in Home Assistant to label each group. English dashboard labels are supplied as an example. Home Assistant localizes the sensor names.

**Energy & Costs** shows the available consumption observations. Use an ordinary Entities card for any tariff or cost sensors already available on your system. The MVP computes no monetary values. **Data Quality & Audit** shows coverage, discrepancies, Recorder comparison, and freshness. The audit tab also shows active Recorder ID, refresh interval, window, publication delay, retention, permissible backfill dates and backfill progress. A mismatch is evidence of disagreement between sources and does not identify which source is authoritative.

### Reading the results

The meter difference is daily EKZ minus the quarter-hour sum. Recorder difference is Recorder minus the quarter-hour sum, or Recorder minus daily EKZ for the daily-only check. The absolute daily tolerance is 0.05 kWh. The hourly Recorder tolerance is 0.01 kWh. Compare the audit date and last successful refresh when investigating stale or incomplete data.

The explicit EKZ total series has precedence. When it is absent, both HT and NT series must cover an interval, with an explicit inactive zero allowed opposite a valid observation. No missing quarter is inferred as zero. Recorder deltas require consecutive hourly cumulative sums, including the hour immediately preceding the day. A gap or negative delta makes that day’s Recorder comparison incomplete. The action is queried in UTC with energy units requested in kWh. See the [Home Assistant Recorder action documentation](https://www.home-assistant.io/actions/recorder.get_statistics/).

## Roadmap

See [planned historical tariffs, costs and extended audits](ROADMAP.md). See [privacy](PRIVACY.md) and [security reporting](SECURITY.md).

## Development

Use Python 3.14. Tests run against a temporary Home Assistant configuration with synthetic readings and controlled EKZ and Recorder responses. They do not contact EKZ, start an HTTP server or touch another installation.

```sh
python3.14 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements-test.txt "homeassistant==2026.11.0"
ruff check .
ruff format --check .
python -m unittest discover -s tests -v
```

To publish a local checkout, follow [the GitHub publishing steps](PUBLISHING.md).

Licensed under the [MIT License](LICENSE).
