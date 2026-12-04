# EKZ Auditor for Home Assistant

EKZ Auditor (`ekz_audit`) compares daily consumption from the myEKZ meter service with the corresponding quarter-hour load profile. It can also compare those observations with an existing Home Assistant consumption statistic. It complements `ekz_ha` and can run alongside `ekz_tariffs`. This independent project is unaffiliated with EKZ.

## What works in v0.1

- UI setup using one consumption installation exposed by the already configured `ekz_ha` integration. Each installation can have one audit.
- Read-only comparison of the daily meter series (`PK_VERB_TAG_METER`) and quarter-hour series (`PK_VERB_15MIN`). Missing, duplicated, non-finite, negative or non-valid observations cannot establish a matching result. A complete profile has 92, 96 or 100 aligned quarters in `Europe/Zurich`.
- Optional read-only Recorder check via `recorder.get_statistics`. With complete data the auditor compares both hourly and daily energy. If only the EKZ daily total is complete, the Recorder result explicitly describes a daily-total comparison.
- A four-hour refresh over seven Swiss calendar days, ending two days before today to allow for publication lag. The latest target day is displayed even when data are incomplete. The audit rechecks the window for late data and retains up to 90 days of local summaries as it runs. On a fetch failure it exposes the previous snapshot and a separate refresh error.
- Local sensors, English and German UI translations, and a two-tab dynamic dashboard using stock Home Assistant cards.

The auditor does not import, repair, purge or reset existing statistics. It publishes snapshots without a Home Assistant state class. Recorder may keep the auditor sensors’ normal state history according to your settings.

## Requirements and installation

- Home Assistant 2026.11.0 or newer. The test suite runs on 2026.11.0 and 2026.12.0.
- A loaded [`ekz_ha` installation](https://github.com/dmoo500/ekz-ha) with myEKZ access. The bridge was checked against [dmoo500/ekz-ha at commit `1879387`](https://github.com/dmoo500/ekz-ha/tree/187938773f904e6f4d54fb56713a59ac4bb7321c), whose manifest identifies it as 0.3.1. Forks or releases exposing different client or lock interfaces may need an adapter. Live myEKZ login and responses were not exercised by the offline tests.

1. **Marketplace**. Open **Settings → Marketplace → Add from link**, add this repository’s GitHub URL and connect GitHub if prompted. Install **EKZ Auditor** and restart Home Assistant. Alternatively, copy `custom_components/ekz_audit` into the HA config directory’s `custom_components` and restart.
2. **Home Assistant**. Go to **Settings → Devices & services → Add integration → EKZ Auditor**. Choose a consumption installation from the list. The auditor uses the upstream client’s existing authentication. It never asks for a password or authenticator secret.
3. **Optional Recorder check**. Enter the Statistic ID for **actual electricity consumption for that same meter**, as shown in **Developer tools → Statistics**. The current upstream uses IDs of the form `ekz_ha:electricity_consumption_<installation>`. Legacy `sensor.<object_id>` statistics are also accepted. Choose a cumulative energy series in compatible units, such as Wh or kWh. The audit cannot infer whether a manually selected series belongs to the meter. Leave the field empty for the EKZ-only audit. To change the selected statistic, remove and re-add the audit entry. That clears its local snapshot.

### Dashboard

Create a separate dashboard and paste [the two-tab YAML](examples/dashboard.yaml) into its raw configuration editor. The tabs discover audit entities and group them by integration entry. Live values, dates, and status update without YAML edits or hardcoded entity IDs. If you audit multiple installations, rename their devices in Home Assistant to label each group. English dashboard labels are supplied as an example. Home Assistant localizes the sensor names.

**Energy & Costs** shows the available consumption observations. Use an ordinary Entities card for any tariff or cost sensors already available on your system. The MVP computes no monetary values. **Data Quality & Audit** shows coverage, discrepancies, Recorder comparison, and freshness. A mismatch is evidence of disagreement between sources and does not identify which source is authoritative.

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
