"""HTTP behavior with an in-memory client, without external traffic."""

import asyncio
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest
from aiohttp import ClientPayloadError
from test_plus_parser import REF, page

from custom_components.yandex_transport_plus import client as provider
from custom_components.yandex_transport_plus.client import (
    SourceBlocked,
    SourceBusy,
    SourceError,
    StopClient,
    _retry_delay,
    fetch_snapshot,
    is_current,
)
from custom_components.yandex_transport_plus.parser import parse_stop


class Response:
    def __init__(self, status=200, body=None, headers=None, content_type="text/html"):
        self.status = status
        self.body = body if body is not None else page([]).encode()
        self.headers = headers or {}
        self.content_type = content_type
        self.content = self

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        pass

    async def iter_chunked(self, size):
        if isinstance(self.body, Exception):
            raise self.body
        yield self.body


class Session:
    def __init__(self, *responses):
        self.responses = iter(responses)
        self.calls = 0

    def get(self, url, *, allow_redirects):
        assert url == REF.url
        assert not allow_redirects
        self.calls += 1
        return next(self.responses)


@pytest.mark.parametrize(
    "response",
    [
        Response(401),
        Response(403),
        Response(body=b"<title>Captcha</title>"),
        Response(body=b'<TITLE lang="en">Captcha</TITLE>'),
        Response(302, headers={"Location": "/showcaptcha"}),
        Response(body=b"<html><form id='captcha-form'></form></html>"),
    ],
)
def test_access_block_stops_future_requests(response):
    async def scenario():
        session = Session(response)
        client = StopClient(session, 0)
        for _ in range(2):
            with pytest.raises(SourceBlocked):
                await client.fetch(REF.url)
        assert session.calls == 1

    asyncio.run(scenario())


@pytest.mark.parametrize("status", [429, 503])
def test_rate_limit_shared_and_can_recover(status, monkeypatch):
    clock = [1000.0]
    monkeypatch.setattr(provider, "monotonic", lambda: clock[0])

    async def scenario():
        session = Session(Response(status, headers={"Retry-After": "120"}), Response())
        client = StopClient(session, 0)
        with pytest.raises(SourceError):
            await client.fetch(REF.url)
        clock[0] += 119
        with pytest.raises(SourceBusy):
            await client.fetch(REF.url.replace("123456", "234567"))
        assert session.calls == 1
        clock[0] += 1
        assert (await client.fetch(REF.url)).routes == ()

    asyncio.run(scenario())


def test_gap_and_queue_timeout(monkeypatch):
    clock = [1000.0]
    monkeypatch.setattr(provider, "monotonic", lambda: clock[0])

    async def advance(seconds):
        clock[0] += seconds

    async def scenario():
        session = Session(Response(), Response())
        client = StopClient(session)
        monkeypatch.setattr(asyncio, "sleep", advance)
        await asyncio.gather(client.fetch(REF.url), client.fetch(REF.url))
        assert clock[0] == 1010
        monkeypatch.setattr(provider, "QUEUE_TIMEOUT", 0)
        async with client.lock:
            with pytest.raises(SourceBusy):
                await client.fetch(REF.url)
        assert session.calls == 2
        assert not client.lock.locked()

    asyncio.run(scenario())


def test_legitimate_title_containing_robot_is_not_a_block():
    body = ("<title>Остановка Робототехника</title>" + page([])).encode()
    client = StopClient(Session(Response(body=body)))
    assert asyncio.run(client.fetch(REF.url)).routes == ()
    assert not client.blocked


@pytest.mark.parametrize(
    "response",
    [
        Response(502),
        Response(body=TimeoutError()),
        Response(body=b'<script>{"config":{"masstransitStop":BROKEN}}</script>'),
        Response(body=b"private-page-marker"),
    ],
)
def test_failures_warn_without_page_contents_or_url(response, caplog):
    client = StopClient(Session(response))
    with pytest.raises(SourceError):
        asyncio.run(fetch_snapshot(client, REF.url))
    assert "Could not retrieve stop data" in caplog.text
    assert "private-page-marker" not in caplog.text
    assert REF.url not in caplog.text


def test_freshness_uses_earlier_time_and_rejects_clock_skew():
    now = datetime.now(UTC)
    snap = replace(parse_stop(page([]), REF, now), observed_at=now - timedelta(seconds=590))
    assert is_current(snap, now + timedelta(seconds=9))
    assert not is_current(snap, now + timedelta(seconds=10))
    assert not is_current(snap, now + timedelta(seconds=11))
    assert not is_current(replace(snap, observed_at=now + timedelta(seconds=31)), now)
    assert not is_current(replace(snap, fetched_at=now - timedelta(seconds=600)), now)


def test_fetch_snapshot_checks_source_timestamp():
    now = datetime.now(UTC)
    html = page([], currentTime=int(now.timestamp() * 1000))
    client = StopClient(
        Session(Response(body=html.encode()), Response(body=page([], currentTime=0).encode())), 0
    )

    async def scenario():
        assert (await fetch_snapshot(client, REF.url)).routes == ()
        with pytest.raises(SourceError, match="timestamp"):
            await fetch_snapshot(client, REF.url)

    asyncio.run(scenario())


@pytest.mark.parametrize(
    "response",
    [
        Response(302),
        Response(500),
        Response(body=b"not a stop"),
        Response(content_type="application/json"),
        Response(body=ClientPayloadError()),
        Response(body=b"x" * 4_000_001),
    ],
)
def test_failed_response_does_not_create_empty_snapshot(response):
    async def scenario():
        client = StopClient(Session(response), 0)
        with pytest.raises(SourceError):
            await client.fetch(REF.url)

    asyncio.run(scenario())


def test_retry_delay_invalid_or_date():
    assert _retry_delay(None) == 300
    assert _retry_delay("invalid") == 300
    assert _retry_delay("Sun, 06 Nov 1994 08:49:37 GMT") == 60
    assert _retry_delay("10") == 60
    assert _retry_delay("inf") == 300
