"""Select a consumption installation and optional Recorder series."""

import re

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.helpers.selector import SelectSelector, SelectSelectorConfig

from .const import DOMAIN, INSTALLATION, SOURCE_ENTRY, STATISTIC
from .source import get_source

STATISTIC_ID = re.compile(r"(?:sensor\.|ekz_ha:)[a-z0-9_]+")


class EkzAuditConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1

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
            if statistic and not STATISTIC_ID.fullmatch(statistic):
                errors[STATISTIC] = "invalid_statistic"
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
                    SelectSelectorConfig(
                        options=sorted(source.installations),
                    )
                ),
                vol.Optional(STATISTIC): str,
            }
        )
        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(schema, user_input),
            errors=errors,
        )
