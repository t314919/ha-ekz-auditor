"""Snapshot and diagnostic sensors. No cumulative statistics are published."""

from datetime import date, datetime

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorEntityDescription
from homeassistant.const import EntityCategory, UnitOfEnergy
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN


def status(key, options):
    return SensorEntityDescription(
        key=key,
        translation_key=key,
        device_class=SensorDeviceClass.ENUM,
        options=options.split(),
        entity_category=EntityCategory.DIAGNOSTIC,
    )


DESCRIPTIONS = (
    status("audit_status", "match mismatch incomplete"),
    status(
        "statistics_status",
        "match mismatch incomplete not_configured unavailable daily_total_match daily_total_mismatch",
    ),
    status("refresh_status", "waiting current source_unavailable source_error storage_error"),
    SensorEntityDescription(
        key="audit_date",
        translation_key="audit_date",
        device_class=SensorDeviceClass.DATE,
    ),
    SensorEntityDescription(
        key="last_success",
        translation_key="last_success",
        device_class=SensorDeviceClass.TIMESTAMP,
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    *(
        SensorEntityDescription(
            key=key,
            translation_key=key,
            native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
            suggested_display_precision=3,
        )
        for key in (
            "daily_meter",
            "load_profile",
            "meter_difference",
            "recorded_energy",
            "statistics_difference",
        )
    ),
    *(
        SensorEntityDescription(
            key=key,
            translation_key=key,
            entity_category=EntityCategory.DIAGNOSTIC,
        )
        for key in (
            "missing_intervals",
            "expected_intervals",
            "mismatched_hours",
            "mismatch_days",
            "audited_days",
        )
    ),
)


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities(
        AuditSensor(entry.runtime_data, entry.entry_id, description) for description in DESCRIPTIONS
    )


class AuditSensor(CoordinatorEntity, SensorEntity):
    _attr_has_entity_name = True

    def __init__(self, coordinator, entry_id, description):
        super().__init__(coordinator)
        self.entity_description = description
        self._attr_unique_id = f"{entry_id}_{description.key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry_id)},
            name="EKZ Auditor",
        )

    @property
    def extra_state_attributes(self):
        return {"audit_key": self.entity_description.key}

    @property
    def native_value(self):
        key = self.entity_description.key
        value = self.coordinator.data.get(key)
        if value is not None and key == "audit_date":
            return date.fromisoformat(value)
        if value is not None and key == "last_success":
            return datetime.fromisoformat(value)
        return value
