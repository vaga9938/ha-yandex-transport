"""One update coordinator per configured stop."""

import logging
from datetime import UTC, datetime, timedelta

from homeassistant.core import callback
from homeassistant.helpers.event import async_track_point_in_utc_time
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .client import SourceBlocked, SourceError
from .const import STALE_SECONDS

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
        self.subentry = subentry
        self.interval = interval
        self.stale = False
        self.failures = 0
        self.request_status = "pending"
        self._cancel_expiry = None
        entry.async_on_unload(self._clear_expiry)

    @callback
    def _clear_expiry(self):
        if self._cancel_expiry is not None:
            self._cancel_expiry()
            self._cancel_expiry = None

    @callback
    def _expire(self, _now):
        self._cancel_expiry = None
        self.stale = True
        self.async_update_listeners()

    async def _async_update_data(self):
        try:
            data = await self.client.fetch(self.settings["url"])
            if data.fetched_at - data.observed_at >= timedelta(seconds=STALE_SECONDS):
                raise SourceError("Source snapshot is outdated")
        except SourceError as err:
            self.request_status = "blocked" if isinstance(err, SourceBlocked) else "error"
            self.failures += 1
            self.stale = True
            self.update_interval = timedelta(
                seconds=min(3600, self.interval * 2 ** min(5, self.failures))
            )
            if (
                self.data
                and (datetime.now(UTC) - self.data.fetched_at).total_seconds() < STALE_SECONDS
            ):
                return self.data
            raise UpdateFailed(str(err)) from err
        self.stale = False
        self.failures = 0
        self.request_status = "ok"
        self.update_interval = timedelta(seconds=self.interval)
        self._clear_expiry()
        self._cancel_expiry = async_track_point_in_utc_time(
            self.hass, self._expire, data.fetched_at + timedelta(seconds=STALE_SECONDS)
        )
        return data
