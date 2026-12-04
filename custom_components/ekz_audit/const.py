"""Integration settings and defaults."""

DOMAIN = "ekz_audit"
VERSION = "0.1.2"
SOURCE_ENTRY = "source_entry"
INSTALLATION = "installation"
STATISTIC = "statistic_id"
REFRESH_HOURS = "refresh_hours"
WINDOW_DAYS = "window_days"
PUBLICATION_LAG_DAYS = "publication_lag_days"
RETENTION_DAYS = "retention_days"
DEFAULTS = {
    STATISTIC: "",
    REFRESH_HOURS: 4,
    WINDOW_DAYS: 7,
    PUBLICATION_LAG_DAYS: 2,
    RETENTION_DAYS: 90,
}


def settings_for(entry):
    return {**DEFAULTS, **entry.data, **entry.options}
