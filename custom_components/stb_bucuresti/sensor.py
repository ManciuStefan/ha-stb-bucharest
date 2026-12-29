"""One sensor for each followed line at each stop."""

from datetime import datetime
from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.config_entries import ConfigSubentry
from homeassistant.const import UnitOfTime
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import dt as dt_util

from .arrivals import Arrival
from .const import (
    CONF_LINES,
    CONF_STOP_ID,
    DEPARTED_GRACE,
    DOMAIN,
    MAX_NEXT_ARRIVALS,
    SUBENTRY_TYPE_STOP,
)
from .coordinator import StbConfigEntry, StbCoordinator
from .timetable import Line

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: StbConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the sensors."""
    registry = er.async_get(hass)
    for subentry in entry.get_subentries_of_type(SUBENTRY_TYPE_STOP):
        sensors = [
            StbArrivalSensor(entry.runtime_data, subentry, route_id)
            for route_id in subentry.data[CONF_LINES]
        ]
        wanted = {sensor.unique_id for sensor in sensors}
        for entity in er.async_entries_for_config_entry(registry, entry.entry_id):
            if (
                entity.config_subentry_id == subentry.subentry_id
                and entity.unique_id not in wanted
            ):
                registry.async_remove(entity.entity_id)
        async_add_entities(sensors, config_subentry_id=subentry.subentry_id)


class StbArrivalSensor(CoordinatorEntity[StbCoordinator], SensorEntity):
    """Minutes until the next vehicle of a line reaches a stop."""

    _attr_has_entity_name = True
    _attr_attribution = "Date: TPBI, STB SA"
    _attr_device_class = SensorDeviceClass.DURATION
    _attr_native_unit_of_measurement = UnitOfTime.MINUTES
    _attr_suggested_display_precision = 0
    _unrecorded_attributes = frozenset({"destination", "arrival", "next_arrivals"})

    def __init__(
        self, coordinator: StbCoordinator, subentry: ConfigSubentry, route_id: str
    ) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator)
        self._stop_id: str = subentry.data[CONF_STOP_ID]
        self._route_id = route_id
        # A line dropped from the timetable keeps its sensor, which stays unknown.
        line = coordinator.timetable.lines.get(route_id, Line(route_id, "bus"))
        self._line = line.name
        self._attr_unique_id = f"{self._stop_id}_{route_id}"
        self._attr_translation_key = line.vehicle
        self._attr_translation_placeholders = {"line": line.name}
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, self._stop_id)},
            name=subentry.title,
            manufacturer="STB",
            entry_type=DeviceEntryType.SERVICE,
        )

    def _upcoming(self, now: datetime) -> list[Arrival]:
        """Return the vehicles still to come that go on from this stop."""
        timetable = self.coordinator.timetable
        stop = timetable.stops.get(self._stop_id)
        return [
            arrival
            for arrival in self.coordinator.data.get(self._stop_id, [])
            if arrival.route_id == self._route_id
            and arrival.time >= now - DEPARTED_GRACE
            # A pattern the timetable lacks is shown: it is a detour, not a terminus.
            and (
                stop is None
                or arrival.pattern in stop.patterns
                or arrival.pattern not in timetable.destinations
            )
        ]

    @property
    def native_value(self) -> int | None:
        """Return the minutes until the next arrival."""
        now = dt_util.utcnow()
        upcoming = self._upcoming(now)
        return _minutes(upcoming[0], now) if upcoming else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return the destination and the arrivals after the next one."""
        now = dt_util.utcnow()
        arrivals = [
            {
                "minutes": _minutes(arrival, now),
                "destination": self.coordinator.timetable.destination(
                    arrival.trip_id, arrival.pattern
                ),
                "arrival": dt_util.as_local(arrival.time).isoformat(),
            }
            for arrival in self._upcoming(now)[:MAX_NEXT_ARRIVALS]
        ]
        return {
            "line": self._line,
            "destination": arrivals[0]["destination"] if arrivals else None,
            "arrival": arrivals[0]["arrival"] if arrivals else None,
            "next_arrivals": arrivals,
        }


def _minutes(arrival: Arrival, now: datetime) -> int:
    return max(0, int((arrival.time - now).total_seconds() // 60))
