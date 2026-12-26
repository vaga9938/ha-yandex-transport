"""Bounded HTTP access to the observed public stop pages."""

import asyncio
import logging
import re
from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime
from math import isfinite
from time import monotonic

from aiohttp import ClientError

from .const import MAX_INTERVAL, STALE_SECONDS
from .parser import InvalidPage, Snapshot, parse_reference, parse_stop

_LOGGER = logging.getLogger(__name__)
MIN_REQUEST_GAP = 10
# A cold start queues every stop. Do not drop the fifth stop after only 30s.
QUEUE_TIMEOUT = MAX_INTERVAL
CLOCK_SKEW = timedelta(seconds=30)
_TITLE = re.compile(r"<title\b[^>]*>(.*?)</title\s*>", re.I | re.S)
_CHALLENGE = re.compile(r"\b(?:captcha|капча|robot|робот)\b|ой!", re.I)


class SourceError(Exception):
    """The provider could not deliver a valid response."""


class SourceBlocked(SourceError):
    """The provider explicitly rejected access or returned a challenge."""


class SourceBusy(SourceError):
    """Local queue is full or the shared provider cooldown is active."""

    def __init__(self, message, retry_after=MIN_REQUEST_GAP):
        super().__init__(message)
        self.retry_after = retry_after


class SourcePaused(SourceBusy):
    """The provider sent a new cooldown, as opposed to a local deferral."""


def expires_at(snapshot: Snapshot) -> datetime:
    return min(snapshot.observed_at, snapshot.fetched_at) + timedelta(seconds=STALE_SECONDS)


def is_current(snapshot: Snapshot, now: datetime) -> bool:
    return (
        snapshot.observed_at <= snapshot.fetched_at + CLOCK_SKEW
        and snapshot.fetched_at <= now + CLOCK_SKEW
        and now < expires_at(snapshot)
    )


async def fetch_snapshot(client, url: str) -> Snapshot:
    """Apply identical freshness checks in config flows and polling."""
    try:
        snapshot = await client.fetch(url)
        if not is_current(snapshot, datetime.now(UTC)):
            raise SourceError("Stop page timestamp is stale or in the future")
        return snapshot
    except SourceError as err:
        # A local deferral is not another failed HTTP request.
        if not isinstance(err, SourceBusy) or isinstance(err, SourcePaused):
            _LOGGER.warning("Could not retrieve stop data: %s", err)
        raise


class StopClient:
    """Share one HA-managed session and rate limit between all stops."""

    def __init__(self, session, minimum_interval: float = MIN_REQUEST_GAP) -> None:
        self.session = session
        self.lock = asyncio.Lock()
        self.minimum_interval = minimum_interval
        self.next_request = 0.0
        self.blocked = False
        self.retry_after = 0.0

    async def fetch(self, url: str) -> Snapshot:
        reference = parse_reference(url)
        try:
            async with asyncio.timeout(QUEUE_TIMEOUT):
                await self.lock.acquire()
        except TimeoutError as err:
            raise SourceBusy("Stop request queue timed out") from err
        try:
            if self.blocked:
                raise SourceBlocked("Source access has been suspended")
            if (remaining := self.retry_after - monotonic()) > 0:
                raise SourceBusy("Source cooldown is active", remaining)
            await asyncio.sleep(max(0, self.next_request - monotonic()))
            self.next_request = monotonic() + self.minimum_interval
            try:
                async with (
                    asyncio.timeout(20),
                    self.session.get(reference.url, allow_redirects=False) as response,
                ):
                    if response.status in (401, 403):
                        self.blocked = True
                        raise SourceBlocked(f"Access rejected: HTTP {response.status}")
                    if (
                        300 <= response.status < 400
                        and "captcha" in response.headers.get("Location", "").lower()
                    ):
                        self.blocked = True
                        raise SourceBlocked("Source returned a challenge redirect")
                    if response.status in (429, 503):
                        delay = _retry_delay(response.headers.get("Retry-After"))
                        self.retry_after = monotonic() + delay
                        raise SourcePaused(f"HTTP {response.status}, stop requests paused", delay)
                    if response.status != 200 or response.content_type != "text/html":
                        raise SourceError(f"Unexpected response: HTTP {response.status}")
                    chunks = bytearray()
                    async for chunk in response.content.iter_chunked(65536):
                        chunks.extend(chunk)
                        if len(chunks) > 4_000_000:
                            raise SourceError("Response exceeds size limit")
                    html = chunks.decode("utf-8")
            except (ClientError, TimeoutError, OSError, UnicodeError) as err:
                raise SourceError("Source request failed") from err
            title = _TITLE.search(html)
            if title and _CHALLENGE.search(title[1]):
                self.blocked = True
                raise SourceBlocked("Source returned a challenge")
            try:
                return await asyncio.to_thread(parse_stop, html, reference, datetime.now(UTC))
            except InvalidPage as err:
                if any(
                    marker in html.lower()
                    for marker in ("showcaptcha", "captcha-form", "smart-captcha")
                ):
                    self.blocked = True
                    raise SourceBlocked("Source returned a challenge") from err
                raise SourceError("Unexpected stop page structure") from err
        finally:
            self.lock.release()


def _retry_delay(header: str | None) -> float:
    if header:
        try:
            delay = float(header)
            return max(60, delay) if isfinite(delay) else 300
        except ValueError:
            try:
                retry_time = parsedate_to_datetime(header)
                return max(60, (retry_time - datetime.now(UTC)).total_seconds())
            except (TypeError, ValueError, OverflowError):
                pass
    return 300
