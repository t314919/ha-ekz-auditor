# Roadmap

The v0.1.2 output reports observed energy and data quality, configurable rolling audits and a bounded, manually requested historical backfill. The following features are planned.

1. **Historical tariff catalog.** Record tariff products and effective dates, with the publication URL, revision and applicable region or network tier. Prefer official EKZ publications and supported endpoints. Coordinate with `ekz_tariffs` before adding another tariff fetcher.
2. **Historical estimates.** Join compatible tariff records to complete quarter-hour intervals using UTC instants and Swiss local tariff rules. Keep supply, network, levies, VAT and fixed charges explicit. Retain the price-source version and coverage for reproducibility. Mark unknown rates and partial coverage. Never silently fill a missing historical tariff with today’s price. Keep estimates distinct from invoiced amounts.
3. **Daily-meter-only periods.** Price daily totals only when the known rate and billing rules can be applied without inventing an interval profile. For time-varying rates, report which portion cannot be priced and why. Validate Swiss DST and price boundaries with synthetic examples.
4. **Audit history.** Extend the existing rate-limited historical scan with revision tracking and drift analysis for longer cumulative series. Export findings locally and expose period-level coverage. Preserve the read-only guarantee for existing HA statistics.
5. **Supported EKZ bridge.** Collaborate with the existing integration maintainers on a stable read API for consumption, authentication ownership and request coordination. Expand tested compatibility before claiming additional EKZ forks.
