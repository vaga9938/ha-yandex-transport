"""One network poll and one local clock per stop."""

import asyncio
import logging
from datetime import UTC, datetime, timedelta

from homeassistant.core import callback
from homeassistant.helpers.event import async_track_point_in_utc_time
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .client import SourceBlocked, SourceBusy, SourceError, expires_at, fetch_snapshot, is_current

_LOGGER = logging.getLogger(__name__)


class StopCoordinator(DataUpdateCoordinator):
    def __init__(self, hass, entry, client, subentry, interval):
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=subentry.unique_id,
            update_interval=timedelta(seconds=interval),
        )
        self.client = client
        self.settings = subentry.data
        self.all_routes = self.settings.get("all_routes", False)
        self.route_labels = dict(self.settings["routes"])
        self.routes_by_id = {}
        self.subentry = subentry
        self.interval = interval
        self.stale = False
        self.failures = 0
        self.request_status = "pending"
        self._cancel_tick = None
        self._fetch_task = None
        self.unsubscribe_routes = None

    @property
    def available(self):
        return bool(
            self.data
            and self.last_update_success
            and not self.stale
            and is_current(self.data, datetime.now(UTC))
        )

    @callback
    def _clear_timer(self):
        if self._cancel_tick:
            self._cancel_tick()
            self._cancel_tick = None

    async def async_shutdown(self):
        self._clear_timer()
        if self.unsubscribe_routes:
            self.unsubscribe_routes()
            self.unsubscribe_routes = None
        if self._fetch_task and self._fetch_task is not asyncio.current_task():
            self._fetch_task.cancel()
        await super().async_shutdown()

    @callback
    def _schedule_tick(self, data):
        """Advance through departures locally, even while a poll is in flight."""
        self._clear_timer()
        now = datetime.now(UTC)
        deadline = expires_at(data)
        next_tick = min(
            (
                arrival.at
                for route in data.routes
                if self.all_routes or route.id in self.route_labels
                for arrival in route.arrivals
                if now < arrival.at < deadline
            ),
            default=deadline,
        )
        self._cancel_tick = async_track_point_in_utc_time(self.hass, self._tick, next_tick)

    @callback
    def _tick(self, _now):
        self._cancel_tick = None
        if not self.data or self.stale:
            return
        if self.available:
            self._schedule_tick(self.data)
        else:
            self.stale = True
            self.request_status = "expired"
        self.async_update_listeners()

    @callback
    def _accept(self, data):
        self.stale = False
        self.failures = 0
        self.request_status = "ok"
        self.update_interval = timedelta(seconds=self.interval)
        self.routes_by_id = {route.id: route for route in data.routes}
        self._schedule_tick(data)

    @callback
    def use_snapshot(self, data):
        """Reuse the validated config flow result without a second HTTP call."""
        self._accept(data)
        self.async_set_updated_data(data)

    async def _async_update_data(self):
        self._fetch_task = asyncio.current_task()
        try:
            data = await fetch_snapshot(self.client, self.settings["url"])
        except SourceError as err:
            self.request_status = "blocked" if isinstance(err, SourceBlocked) else "error"
            if isinstance(err, SourceBusy):
                self.request_status = "waiting"
            self.failures += 1
            self.stale = True
            self._clear_timer()
            self.update_interval = timedelta(
                seconds=min(3600, self.interval * 2 ** min(5, self.failures))
            )
            # HA rounds scheduled refreshes to seconds. Leave a margin so the
            # shared cooldown has ended before we retry.
            retry = None
            if isinstance(err, SourceBusy):
                retry = max(self.interval, err.retry_after + 1)
            # Keep the last snapshot for its timestamps only. HA hides all arrival
            # states and attributes until a successful poll restores availability.
            raise UpdateFailed(str(err), retry_after=retry) from err
        finally:
            self._fetch_task = None
        self._accept(data)
        return data
