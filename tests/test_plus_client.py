"""HTTP behavior with an in-memory client, without external traffic."""

import asyncio

import pytest
from aiohttp import ClientPayloadError
from test_plus_parser import REF, page

from custom_components.yandex_transport_plus.client import (
    SourceBlocked,
    SourceError,
    StopClient,
    _retry_delay,
)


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


def test_rate_limit_shared_and_can_recover():
    async def scenario():
        session = Session(Response(429, headers={"Retry-After": "120"}), Response())
        client = StopClient(session, 0)
        with pytest.raises(SourceError):
            await client.fetch(REF.url)
        with pytest.raises(SourceError):
            await client.fetch(REF.url)
        assert session.calls == 1
        client.retry_after = 0
        assert (await client.fetch(REF.url)).routes == ()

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
