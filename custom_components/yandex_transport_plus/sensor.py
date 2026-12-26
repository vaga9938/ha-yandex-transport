"""Stop and selected route sensors."""

from datetime import UTC, datetime

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.core import callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN, STALE_SECONDS
from .routes import route_labels


def _track_new_routes(hass, entry, coordinator, async_add_entities):
    @callback
    def add_new_routes():
        if not coordinator.data or coordinator.stale:
            return
        routes = coordinator.data.routes
        if all(route.id in coordinator.route_labels for route in routes):
            return
        labels = route_labels(routes, hass.config.language)
        new_entities = []
        for key, label in labels.items():
            if key not in coordinator.route_labels:
                coordinator.route_labels[key] = label
                new_entities.append(RouteSensor(coordinator, key, label))
        async_add_entities(new_entities, config_subentry_id=coordinator.subentry.subentry_id)

    entry.async_on_unload(coordinator.async_add_listener(add_new_routes))


async def async_setup_entry(hass, entry, async_add_entities):
    for subentry_id, coordinator in entry.runtime_data.items():
        entities = [StopSensor(coordinator)]
        entities.extend(
            RouteSensor(coordinator, route_id, label)
            for route_id, label in coordinator.route_labels.items()
        )
        async_add_entities(entities, config_subentry_id=subentry_id)
        if coordinator.all_routes:
            _track_new_routes(hass, entry, coordinator, async_add_entities)


class TransportSensor(CoordinatorEntity, SensorEntity):
    _attr_has_entity_name = True
    _attr_device_class = SensorDeviceClass.TIMESTAMP

    def __init__(self, coordinator):
        super().__init__(coordinator)
        stop_id = coordinator.subentry.unique_id
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, stop_id)}, name=coordinator.subentry.title
        )
        self.stop_id = stop_id

    @property
    def available(self):
        return (
            super().available
            and self.coordinator.data is not None
            and (datetime.now(UTC) - self.coordinator.data.fetched_at).total_seconds()
            < STALE_SECONDS
        )

    @property
    def _routes(self):
        if not self.coordinator.data:
            return []
        return [r for r in self.coordinator.data.routes if r.id in self.coordinator.route_labels]

    @property
    def _attributes(self):
        data = self.coordinator.data
        return {
            "stop_name": self.coordinator.settings["name"],
            "region": self.coordinator.settings["region"],
            "stop_id": self.stop_id,
            "last_success": data.fetched_at.isoformat() if data else None,
            "source_time": data.observed_at.isoformat() if data else None,
            "data_status": "stale"
            if self.coordinator.stale
            else "current"
            if data
            else "unavailable",
            "stale": self.coordinator.stale,
            "failures": self.coordinator.failures,
        }

    @staticmethod
    def _next(routes):
        return min(
            (a.at for r in routes for a in r.arrivals if a.at >= datetime.now(UTC)), default=None
        )


class StopSensor(TransportSensor):
    _attr_name = None
    _attr_icon = "mdi:bus-stop"

    def __init__(self, coordinator):
        super().__init__(coordinator)
        self._attr_unique_id = f"{self.stop_id}:summary"

    @property
    def native_value(self):
        return self._next(self._routes)

    @property
    def extra_state_attributes(self):
        return self._attributes | {
            "missing_route_ids": sorted(
                set(self.coordinator.route_labels) - {r.id for r in self._routes}
            ),
            "routes": [
                {
                    "id": r.id,
                    "route": r.number,
                    "type": r.transport_type,
                    "direction": r.destination,
                    "arrivals": [{"at": a.at.isoformat(), "kind": a.kind} for a in r.arrivals],
                }
                for r in self._routes
            ],
        }


class RouteSensor(TransportSensor):
    _attr_icon = "mdi:bus"

    def __init__(self, coordinator, route_id, label):
        super().__init__(coordinator)
        self.route_id = route_id
        self._attr_name = label
        self._attr_unique_id = f"{self.stop_id}:route:{route_id}"

    @property
    def native_value(self):
        return self._next([r for r in self._routes if r.id == self.route_id])

    @property
    def extra_state_attributes(self):
        return self._attributes | {
            "route_id": self.route_id,
            "route_present": any(r.id == self.route_id for r in self._routes),
            "arrivals": [
                {"at": a.at.isoformat(), "kind": a.kind}
                for r in self._routes
                if r.id == self.route_id
                for a in r.arrivals
            ],
        }
