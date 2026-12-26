"""Parse the public stop page's observed embedded data without HA dependencies."""

import json
import re
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta, timezone
from html.parser import HTMLParser
from urllib.parse import urlsplit, urlunsplit

PARSER_VERSION = 5


class InvalidStop(ValueError):
    """The supplied reference is not a supported stop URL."""


class InvalidPage(ValueError):
    """The response does not contain a valid stop snapshot."""


@dataclass(frozen=True)
class StopReference:
    stop_id: str
    url: str


@dataclass(frozen=True)
class Arrival:
    at: datetime
    kind: str


@dataclass(frozen=True)
class Route:
    line_id: str
    thread_id: str
    number: str
    transport_type: str
    destination: str | None
    arrivals: tuple[Arrival, ...]

    @property
    def id(self) -> str:
        return f"{self.transport_type}:{self.line_id}:{self.thread_id}"


@dataclass(frozen=True)
class RelatedStop:
    stop_id: str
    name: str


@dataclass(frozen=True)
class Snapshot:
    reference: StopReference
    name: str
    region: str
    observed_at: datetime
    fetched_at: datetime
    routes: tuple[Route, ...]
    related_stops: tuple[RelatedStop, ...] = ()
    city_name: str | None = None
    platform: str | None = None
    locality: str | None = None


def parse_reference(raw: str) -> StopReference:
    """Accept only known HTTPS stop paths; preserve the source ID namespace."""
    if not isinstance(raw, str):
        raise InvalidStop("A complete stop URL is required")
    try:
        url = urlsplit(raw.strip())
        if url.scheme != "https" or url.netloc != "yandex.ru":
            raise InvalidStop("Unsupported host or scheme")
    except ValueError as err:
        raise InvalidStop("Invalid stop URL") from err
    match = re.fullmatch(r"/maps/\d+/[a-z0-9-]+/stops/((?:stop__)?\d+)/?", url.path)
    if not match:
        raise InvalidStop("A complete stop URL is required")
    return StopReference(
        match[1], urlunsplit(("https", "yandex.ru", url.path.rstrip("/") + "/", "", ""))
    )


class _Scripts(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=False)
        self.current: list[str] | None = None
        self.scripts: list[str] = []

    def handle_starttag(self, tag, attrs):
        if tag == "script":
            self.current = []

    def handle_data(self, data):
        if self.current is not None:
            self.current.append(data)

    def handle_endtag(self, tag):
        if tag == "script" and self.current is not None:
            self.scripts.append("".join(self.current))
            self.current = None


def _invalid_constant(_value):
    raise InvalidPage("Non-finite JSON number")


def _read_stop(html: str) -> dict:
    parser = _Scripts()
    parser.feed(html)
    for script in parser.scripts:
        if '"masstransitStop"' not in script:
            continue
        try:
            payload = json.loads(script, parse_constant=_invalid_constant)
            stop = payload["config"]["masstransitStop"]
        except (ValueError, KeyError, TypeError, RecursionError):
            continue
        if isinstance(stop, dict):
            return stop
    raise InvalidPage("Missing embedded stop data")


def _arrival(event: dict) -> Arrival | None:
    if not isinstance(event, dict) or not event:
        raise InvalidPage("Invalid schedule event")
    for key, kind in (("Estimated", "predicted"), ("Scheduled", "scheduled")):
        if key not in event:
            continue
        value = event[key]
        try:
            offset = timezone(timedelta(seconds=_integer(value["tzOffset"])))
            at = datetime.fromtimestamp(_integer(value["value"]), tz=offset)
        except (ValueError, TypeError, KeyError, OverflowError, OSError) as err:
            raise InvalidPage("Invalid arrival time") from err
        return Arrival(at, kind)
    if "Frequencies" in event:
        # A frequency by itself is not a forecast.
        return None
    raise InvalidPage("Unrecognized schedule event")


def _integer(value) -> int:
    if type(value) is int or (isinstance(value, str) and re.fullmatch(r"-?[0-9]+", value)):
        return int(value)
    raise InvalidPage("Expected integer")


def _required_list(parent, key):
    value = parent[key]
    if not isinstance(value, list):
        raise InvalidPage(f"Invalid {key} container")
    return value


def _route_field(value):
    if not isinstance(value, (str, int)) or isinstance(value, bool) or not str(value).strip():
        raise InvalidPage("Incomplete route direction identity")
    return str(value).strip()


def _add_related_stop(related, item, current_id):
    if not isinstance(item, dict):
        return
    stop_id = str(item.get("id", ""))
    name = item.get("name")
    if (
        stop_id != current_id
        and re.fullmatch(r"(?:stop__)?\d+", stop_id)
        and isinstance(name, str)
        and name.strip()
    ):
        related.setdefault(stop_id, RelatedStop(stop_id, name.strip()))


def parse_stop(html: str, reference: StopReference, fetched_at: datetime) -> Snapshot:
    """Parse only the referenced stop, retaining separate lines and directions."""
    if fetched_at.tzinfo is None or fetched_at.utcoffset() is None:
        raise ValueError("fetched_at must be timezone aware")
    stop = _read_stop(html)
    try:
        if str(stop["id"]) != reference.stop_id:
            raise InvalidPage("Response stop ID differs from requested ID")
        name = stop["name"]
        region = stop["region"]["seoname"]
        names = stop["region"].get("names")
        city_name = names.get("nominative") if isinstance(names, dict) else None
        observed_at = datetime.fromtimestamp(_integer(stop["currentTime"]) / 1000, tz=UTC)
        transports = stop["transports"]
        if (
            not isinstance(name, str)
            or not name.strip()
            or not isinstance(region, str)
            or not region.strip()
            or not isinstance(transports, list)
        ):
            raise InvalidPage("Invalid stop metadata")
        routes = {}
        related = {}
        composite_name = stop.get("compositeName")
        platform = (
            composite_name.get("additionalName") if isinstance(composite_name, dict) else None
        )
        for transport in transports:
            line_id = _route_field(transport["lineId"])
            number = _route_field(transport["name"])
            kind = _route_field(transport["type"])
            for thread in _required_list(transport, "threads"):
                events = _required_list(thread["BriefSchedule"], "Events")
                arrivals = tuple(
                    sorted(
                        {
                            arrival
                            for event in events
                            if (arrival := _arrival(event)) is not None
                        },
                        key=lambda arrival: arrival.at,
                    )
                )
                essential = thread.get("EssentialStops")
                destination = None
                if isinstance(essential, list):
                    for item in essential:
                        if not isinstance(item, dict):
                            continue
                        _add_related_stop(related, item, reference.stop_id)
                        info, label = item.get("info"), item.get("name")
                        if (
                            isinstance(info, dict)
                            and info.get("lastStop")
                            and isinstance(label, str)
                            and label.strip()
                        ):
                            destination = label.strip()
                route = Route(
                    line_id,
                    _route_field(thread["threadId"]),
                    number,
                    kind,
                    destination,
                    arrivals,
                )
                if route.id in routes:
                    raise InvalidPage("Duplicate route direction identity")
                routes[route.id] = route
        search_result = stop.get("searchResult")
        nearby = search_result.get("stops") if isinstance(search_result, dict) else None
        address = search_result.get("compositeAddress") if isinstance(search_result, dict) else None
        locality = address.get("locality") if isinstance(address, dict) else None
        if isinstance(nearby, list):
            for item in nearby:
                _add_related_stop(related, item, reference.stop_id)
    except (AttributeError, KeyError, TypeError, ValueError, OverflowError, OSError) as err:
        if isinstance(err, InvalidPage):
            raise
        raise InvalidPage("Unexpected stop structure") from err
    return Snapshot(
        reference,
        name,
        region,
        observed_at,
        fetched_at,
        tuple(routes.values()),
        tuple(related.values()),
        city_name if isinstance(city_name, str) else None,
        platform.strip() if isinstance(platform, str) and platform.strip() else None,
        locality.strip() if isinstance(locality, str) and locality.strip() else None,
    )
