"""Stop and selected route sensors."""

from datetime import UTC, datetime, timedelta

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.core import callback
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.restore_state import RestoreEntity
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util.dt import parse_datetime

from . import get_client
from .client import expires_at, is_current
from .const import DEFAULT_INTERVAL, DOMAIN, MAX_INTERVAL, MIN_INTERVAL, PENDING_SNAPSHOTS
from .coordinator import StopCoordinator
from .routes import route_labels


def _track_new_routes(hass, coordinator, async_add_entities):
    @callback
    def add_new_routes():
        if not coordinator.available or not coordinator.all_routes:
            return
        if coordinator.routes_by_id.keys() <= coordinator.route_labels.keys():
            return
        labels = route_labels(coordinator.data.routes, hass.config.language)
        new_entities = []
        for key, label in labels.items():
            if key not in coordinator.route_labels:
                coordinator.route_labels[key] = label
                new_entities.append(RouteSensor(coordinator, key, label))
        async_add_entities(new_entities, config_subentry_id=coordinator.subentry.subentry_id)

    return coordinator.async_add_listener(add_new_routes)


def _sync_routes(hass, entry, coordinator, initial):
    """Preserve selected registry identities and remove only deselected routes."""
    registry = er.async_get(hass)
    subentry = coordinator.subentry
    prefix = f"{subentry.unique_id}:route:"
    previous = set() if initial else set(coordinator.route_labels)
    labels = dict(subentry.data["routes"])
    for entity in er.async_entries_for_config_entry(registry, entry.entry_id):
        if entity.config_subentry_id != subentry.subentry_id:
            continue
        if not entity.unique_id.startswith(prefix):
            continue
        route_id = entity.unique_id.removeprefix(prefix)
        if coordinator.all_routes:
            labels.setdefault(route_id, entity.original_name or route_id)
        elif route_id not in labels:
            registry.async_remove(entity.entity_id)
    coordinator.route_labels = labels
    return [RouteSensor(coordinator, k, v) for k, v in labels.items() if k not in previous]


async def async_setup_entry(hass, entry, async_add_entities):
    """Reconcile stop changes without unloading unrelated devices or polling them."""
    client = get_client(hass)
    coordinators = entry.runtime_data

    async def sync_stops(hass, entry):
        stops = {s.subentry_id: s for s in entry.get_subentries_of_type("stop")}
        for key in coordinators.keys() - stops.keys():
            removed = coordinators.pop(key)
            await removed.async_shutdown()
            # HA retains the shutdown callback until the parent entry unloads.
            removed.data = None
            removed.routes_by_id.clear()

        for key, stop in stops.items():
            seconds = stop.data.get("interval", entry.options.get("interval", DEFAULT_INTERVAL))
            interval = max(MIN_INTERVAL, min(MAX_INTERVAL, seconds))
            coordinator = coordinators.get(key)
            initial = coordinator is None
            if initial:
                coordinator = StopCoordinator(hass, entry, client, stop, interval)
                coordinators[key] = coordinator
            elif coordinator.settings == stop.data and coordinator.interval == interval:
                continue
            else:
                coordinator.settings = stop.data
                coordinator.all_routes = stop.data.get("all_routes", False)
                coordinator.interval = interval
                if not coordinator.failures:
                    coordinator.update_interval = timedelta(seconds=interval)
                devices = dr.async_get(hass)
                device = devices.async_get_device_by_identifier(
                    (DOMAIN, stop.unique_id), entry.entry_id
                )
                if device and device.name != stop.title:
                    devices.async_update_device(device.id, name=stop.title)

            entities = [StopSensor(coordinator), LastUpdateSensor(coordinator)] if initial else []
            entities.extend(_sync_routes(hass, entry, coordinator, initial))
            if entities:
                async_add_entities(entities, config_subentry_id=key)
            if coordinator.all_routes and not coordinator.unsubscribe_routes:
                coordinator.unsubscribe_routes = _track_new_routes(
                    hass, coordinator, async_add_entities
                )
            elif not coordinator.all_routes and coordinator.unsubscribe_routes:
                coordinator.unsubscribe_routes()
                coordinator.unsubscribe_routes = None

            snapshot = hass.data.get(PENDING_SNAPSHOTS, {}).pop(stop.data["url"], None)
            if snapshot and is_current(snapshot, datetime.now(UTC)):
                coordinator.use_snapshot(snapshot)
            elif initial:
                entry.async_create_background_task(
                    hass, coordinator.async_refresh(), "Initial stop refresh"
                )
            elif coordinator.available:
                coordinator.use_snapshot(coordinator.data)

    await sync_stops(hass, entry)
    entry.async_on_unload(entry.add_update_listener(sync_stops))


def _upcoming(route):
    now = datetime.now(UTC)
    return [{"at": a.at.isoformat(), "kind": a.kind} for a in route.arrivals if a.at > now]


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
        return self.coordinator.available

    @property
    def _attributes(self):
        data = self.coordinator.data
        return {
            "stop_name": self.coordinator.settings["name"],
            "region": self.coordinator.settings["region"],
            "stop_id": self.stop_id,
            "last_success": data.fetched_at.isoformat(),
            "source_time": data.observed_at.isoformat(),
            "expires_at": expires_at(data).isoformat(),
            "data_status": "current",
            "stale": False,
            "failures": self.coordinator.failures,
        }

    @staticmethod
    def _next(routes):
        now = datetime.now(UTC)
        return min((a.at for r in routes for a in r.arrivals if a.at > now), default=None)


class LastUpdateSensor(TransportSensor, RestoreEntity):
    """Keep the last confirmed source time visible when HA hides arrival attributes."""

    _attr_translation_key = "last_update"
    _attr_icon = "mdi:clock-check-outline"
    _restored = None

    def __init__(self, coordinator):
        super().__init__(coordinator)
        self._attr_unique_id = f"{self.stop_id}:last_update"

    async def async_added_to_hass(self):
        await super().async_added_to_hass()
        if previous := await self.async_get_last_state():
            stamp = parse_datetime(previous.state)
            if stamp and stamp.tzinfo and stamp <= datetime.now(UTC):
                self._restored = stamp

    @property
    def available(self):
        return True

    @property
    def native_value(self):
        if data := self.coordinator.data:
            return min(data.observed_at, data.fetched_at)
        return self._restored

    @property
    def extra_state_attributes(self):
        return {
            "transport_last_update": self.stop_id,
            "request_status": self.coordinator.request_status,
            "stale": not self.coordinator.available,
            "last_success": (
                self.coordinator.data.fetched_at.isoformat() if self.coordinator.data else None
            ),
        }


class StopSensor(TransportSensor):
    _attr_name = None
    _attr_icon = "mdi:bus-stop"
    _unrecorded_attributes = frozenset({"routes"})

    def __init__(self, coordinator):
        super().__init__(coordinator)
        self._attr_unique_id = f"{self.stop_id}:summary"

    @property
    def capability_attributes(self):
        # Static identity survives unavailable, so the card can find the timestamp.
        return {"transport_summary": self.stop_id}

    @property
    def _routes(self):
        return [r for r in self.coordinator.data.routes if r.id in self.coordinator.route_labels]

    @property
    def native_value(self):
        return self._next(self._routes)

    @property
    def extra_state_attributes(self):
        return self._attributes | {
            "missing_route_ids": sorted(
                self.coordinator.route_labels.keys() - self.coordinator.routes_by_id.keys()
            ),
            "routes": [
                {
                    "id": r.id,
                    "route": r.number,
                    "type": r.transport_type,
                    "direction": r.destination,
                    "arrivals": _upcoming(r),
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
        route = self.coordinator.routes_by_id.get(self.route_id)
        return self._next([route]) if route else None

    @property
    def extra_state_attributes(self):
        route = self.coordinator.routes_by_id.get(self.route_id)
        return self._attributes | {
            "route_id": self.route_id,
            "route_present": route is not None,
            "arrivals": _upcoming(route) if route else [],
        }
