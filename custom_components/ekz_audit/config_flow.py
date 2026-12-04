"""Select a consumption installation and configure read-only audits."""

import re

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.helpers.selector import SelectSelector, SelectSelectorConfig

from .const import (
    DEFAULTS,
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
from .source import get_source

STATISTIC_ID = re.compile(r"(?:sensor\.|ekz_ha:)[a-z0-9_]+")


def options_schema(settings):
    return vol.Schema(
        {
            vol.Optional(STATISTIC, default=settings[STATISTIC] or ""): str,
            vol.Required(REFRESH_HOURS, default=settings[REFRESH_HOURS]): vol.All(
                vol.Coerce(int), vol.Range(min=1, max=168)
            ),
            vol.Required(WINDOW_DAYS, default=settings[WINDOW_DAYS]): vol.All(
                vol.Coerce(int), vol.Range(min=1, max=365)
            ),
            vol.Required(PUBLICATION_LAG_DAYS, default=settings[PUBLICATION_LAG_DAYS]): vol.All(
                vol.Coerce(int), vol.Range(min=1, max=30)
            ),
            vol.Required(RETENTION_DAYS, default=settings[RETENTION_DAYS]): vol.All(
                vol.Coerce(int), vol.Range(min=1, max=3650)
            ),
        }
    )


def validate(settings):
    errors = {}
    if settings.get(STATISTIC) and not STATISTIC_ID.fullmatch(settings[STATISTIC]):
        errors[STATISTIC] = "invalid_statistic"
    if settings[WINDOW_DAYS] > settings[RETENTION_DAYS]:
        errors[RETENTION_DAYS] = "retention_too_short"
    return errors


class EkzAuditConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        return EkzAuditOptionsFlow()

    async def async_step_user(self, user_input=None):
        source = get_source(self.hass)
        if source is None:
            return self.async_abort(reason="source_unavailable")
        if not source.installations:
            return self.async_abort(reason="no_installations")
        errors = {}
        if user_input is not None:
            installation = user_input[INSTALLATION]
            statistic = user_input.get(STATISTIC, "").strip() or None
            if installation not in source.installations:
                errors[INSTALLATION] = "invalid_installation"
            errors.update(validate({**DEFAULTS, STATISTIC: statistic}))
            if not errors:
                await self.async_set_unique_id(f"{source.entry_id}:{installation}")
                self._abort_if_unique_id_configured()
                return self.async_create_entry(
                    title="EKZ Auditor",
                    data={
                        SOURCE_ENTRY: source.entry_id,
                        INSTALLATION: installation,
                        STATISTIC: statistic,
                    },
                )

        schema = vol.Schema(
            {
                vol.Required(INSTALLATION): SelectSelector(
                    SelectSelectorConfig(options=sorted(source.installations))
                ),
                vol.Optional(STATISTIC): str,
            }
        )
        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(schema, user_input),
            errors=errors,
        )


class EkzAuditOptionsFlow(config_entries.OptionsFlow):
    async def async_step_init(self, user_input=None):
        settings = settings_for(self.config_entry)
        errors = {}
        if user_input is not None:
            settings.update(user_input)
            settings[STATISTIC] = user_input.get(STATISTIC, "").strip()
            errors = validate(settings)
            if not errors:
                return self.async_create_entry(
                    title="", data={key: settings[key] for key in DEFAULTS}
                )
        return self.async_show_form(
            step_id="init", data_schema=options_schema(settings), errors=errors
        )
