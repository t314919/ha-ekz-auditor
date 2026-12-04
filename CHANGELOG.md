# Changelog

## 0.1.2

- Configure Recorder statistic ID, refresh interval, rolling window, publication delay and retention through integration options.
- Add manual refresh button and `ekz_audit.refresh` action.
- Add `ekz_audit.backfill` with inclusive Swiss dates, bounded batches, persisted partial progress and range validation.
- Preserve v0.1.1 Store history, entry IDs and existing entity IDs across the update and options reloads. Retention remains enforced.
- Expose active settings, backfill date limits, progress and Recorder provenance; update the example dashboard.
- Serialize scheduled, manual and historical audits and keep the last saved snapshot on failures.

## 0.1.1

- Support Home Assistant 2026.11 in Marketplace.
