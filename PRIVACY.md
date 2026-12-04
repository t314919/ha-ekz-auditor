# Privacy

EKZ Auditor does not request or persist credentials. It borrows the authenticated in-memory client of the installed `ekz_ha` integration. That integration remains responsible for credentials, MFA, sessions and requests to myEKZ. Requests carry the selected installation identifier to myEKZ and retrieve daily and quarter-hour consumption. EKZ Auditor adds no analytics or other external destination.

Home Assistant stores the upstream entry ID, selected installation identifier and optional statistic ID in its local configuration. The auditor stores per-day aggregates, comparison results and timestamps in its own private HA storage item. It retains up to 90 calendar days of summaries after a successful refresh and does not store the raw interval-level API responses. HA may record the auditor sensor states and include local files in backups. Treat the configuration, backups and dashboard as personal consumption data.

Removing the auditor entry deletes its private audit snapshot. HA Recorder history and historical backups follow their own retention policies. Avoid sharing raw API payloads, configuration storage, logs, or screenshots containing identifiers or consumption.
