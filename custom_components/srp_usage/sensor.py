"""Sensors for SRP Usage."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, time

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import EntityCategory, UnitOfEnergy
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .api import PHOENIX
from .const import BUCKET_LABELS, BUCKET_TOTAL, BUCKETS
from .coordinator import SrpUsageConfigEntry, SrpUsageCoordinator
from .entity import SrpUsageEntity

PARALLEL_UPDATES = 0

# Enabled by default; the rest are opt-in to avoid clutter.
_DEFAULT_ENABLED = {BUCKET_TOTAL, "on_peak", "off_peak"}


@dataclass(frozen=True, kw_only=True)
class SrpSensorDescription(SensorEntityDescription):
    """Describes a yesterday-usage sensor."""

    bucket: str
    kind: str  # "energy" or "cost"


def _descriptions() -> list[SrpSensorDescription]:
    result: list[SrpSensorDescription] = []
    for bucket in BUCKETS:
        enabled = bucket in _DEFAULT_ENABLED
        result.append(
            SrpSensorDescription(
                key=f"yesterday_{bucket}_energy",
                translation_key="yesterday_energy",
                translation_placeholders={"bucket": BUCKET_LABELS[bucket]},
                device_class=SensorDeviceClass.ENERGY,
                native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
                state_class=SensorStateClass.TOTAL,
                suggested_display_precision=2,
                entity_registry_enabled_default=enabled,
                bucket=bucket,
                kind="energy",
            )
        )
        result.append(
            SrpSensorDescription(
                key=f"yesterday_{bucket}_cost",
                translation_key="yesterday_cost",
                translation_placeholders={"bucket": BUCKET_LABELS[bucket]},
                device_class=SensorDeviceClass.MONETARY,
                native_unit_of_measurement="USD",
                state_class=SensorStateClass.TOTAL,
                suggested_display_precision=2,
                entity_registry_enabled_default=enabled and bucket == BUCKET_TOTAL,
                bucket=bucket,
                kind="cost",
            )
        )
    return result


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SrpUsageConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up sensors."""
    coordinator = entry.runtime_data
    entities: list[SensorEntity] = [
        SrpYesterdaySensor(coordinator, d) for d in _descriptions()
    ]
    entities.append(SrpLastDataSensor(coordinator))
    async_add_entities(entities)


class SrpYesterdaySensor(SrpUsageEntity, SensorEntity):
    """Yesterday's usage for one bucket."""

    entity_description: SrpSensorDescription

    def __init__(
        self, coordinator: SrpUsageCoordinator, description: SrpSensorDescription
    ) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator)
        self.entity_description = description
        self._attr_unique_id = f"{coordinator.account_id}_{description.key}"

    @property
    def native_value(self) -> float | None:
        """Return yesterday's value, or None if SRP has not reported it."""
        data = self.coordinator.data
        source = data.kwh if self.entity_description.kind == "energy" else data.cost
        value = source.get(self.entity_description.bucket)
        return None if value is None else round(value, 4)

    @property
    def last_reset(self) -> datetime | None:
        """Local midnight of the day the value covers."""
        if (day := self.coordinator.data.day) is None:
            return None
        return datetime.combine(day, time.min, tzinfo=PHOENIX)


class SrpLastDataSensor(SrpUsageEntity, SensorEntity):
    """Timestamp of the newest hour SRP has reported."""

    _attr_translation_key = "last_data"
    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator: SrpUsageCoordinator) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.account_id}_last_data"

    @property
    def native_value(self) -> datetime | None:
        """Return the newest imported hour."""
        return self.coordinator.data.last_data
