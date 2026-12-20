"""Bounded HTTP access to the observed public stop pages."""

import asyncio
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from math import isfinite
from time import monotonic

from aiohttp import ClientError

from .parser import InvalidPage, Snapshot, parse_reference, parse_stop


class SourceError(Exception):
    """The provider could not deliver a valid response."""


class SourceBlocked(SourceError):
    """The provider explicitly rejected access or returned a challenge."""


class StopClient:
    """Share one HA-managed session and rate limit between all stops."""

    def __init__(self, session, minimum_interval: float = 10) -> None:
        self.session = session
        self.lock = asyncio.Lock()
        self.minimum_interval = minimum_interval
        self.next_request = 0.0
        self.blocked = False
        self.retry_after = 0.0

    async def fetch(self, url: str) -> Snapshot:
        reference = parse_reference(url)
        async with self.lock:
            if self.blocked:
                raise SourceBlocked("Source access has been suspended")
            if monotonic() < self.retry_after:
                raise SourceError("Source is rate limited")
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
                    if response.status == 429:
                        self.retry_after = monotonic() + _retry_delay(
                            response.headers.get("Retry-After")
                        )
                        raise SourceError("Source is rate limited")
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
            title = html.partition("<title>")[2].partition("</title>")[0].lower()
            if any(marker in title for marker in ("captcha", "капча", "robot", "робот", "ой!")):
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


def _retry_delay(header: str | None) -> float:
    if header:
        try:
            delay = float(header)
            return max(60, delay) if isfinite(delay) else 300
        except ValueError:
            try:
                retry_time = parsedate_to_datetime(header)
                return max(60, (retry_time - datetime.now(UTC)).total_seconds())
            except (TypeError, ValueError):
                pass
    return 300
