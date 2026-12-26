"""Refresh the open place index in the background without delaying the stop flow."""

import asyncio
import logging
from base64 import b64decode, b64encode
from datetime import UTC, datetime, timedelta
from io import BytesIO
from zipfile import BadZipFile
from zlib import error as ZlibError

from aiohttp import ClientError
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.helpers.storage import Store

from .const import DOMAIN
from .settlements import SOURCE, build_index, index_date, read_index

_LOGGER = logging.getLogger(__name__)
KEY = f"{DOMAIN}.settlements"
RETRY_AT = f"{KEY}.retry_at"
INTERVAL = timedelta(days=30)
RETRY_DELAY = timedelta(days=1)
MAX_BYTES = 32_000_000


async def setup_directory(hass, entry):
    store = Store(hass, 1, KEY)
    task = None

    async def refresh():
        now = datetime.now(UTC)
        if now < hass.data.get(RETRY_AT, now):
            return
        try:
            cached = await store.async_load()
            if cached:
                data = b64decode(cached["index"], validate=True)
                hass.data[KEY] = await hass.async_add_executor_job(read_index, data)
                if now - datetime.fromisoformat(cached["updated"]) < INTERVAL:
                    return
            elif now - await hass.async_add_executor_job(index_date) < INTERVAL:
                return
        except (OSError, EOFError, ZlibError, ValueError, TypeError, KeyError) as err:
            _LOGGER.warning("Cannot read settlement cache: %s", type(err).__name__)

        try:
            session = async_get_clientsession(hass)
            async with (
                asyncio.timeout(45),
                session.get(SOURCE, allow_redirects=False) as response,
            ):
                if response.status != 200:
                    raise ValueError(f"GeoNames HTTP {response.status}")
                download = bytearray()
                async for chunk in response.content.iter_chunked(65536):
                    download.extend(chunk)
                    if len(download) > MAX_BYTES:
                        raise ValueError("GeoNames archive too large")
            data = await hass.async_add_executor_job(build_index, BytesIO(download))
            names = await hass.async_add_executor_job(read_index, data)
            await store.async_save({"updated": now.isoformat(), "index": b64encode(data).decode()})
            hass.data[KEY] = names
            hass.data.pop(RETRY_AT, None)
        except (ClientError, OSError, BadZipFile, ZlibError, EOFError, ValueError, KeyError) as err:
            hass.data[RETRY_AT] = now + RETRY_DELAY
            _LOGGER.warning("Using the available settlement directory: %s", type(err).__name__)

    @callback
    def start_refresh(_now=None):
        nonlocal task
        if task is None or task.done():
            task = entry.async_create_background_task(
                hass, refresh(), "Refresh settlement directory"
            )

    entry.async_on_unload(async_track_time_interval(hass, start_refresh, RETRY_DELAY))
    start_refresh()
