"""Synthetic offline fixtures constrained to the observed stop-page schema."""

import json
from datetime import UTC, datetime
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

import pytest

from custom_components.yandex_transport_plus.catalog import CITIES
from custom_components.yandex_transport_plus.city_search import city_options, find_cities
from custom_components.yandex_transport_plus.parser import (
    InvalidPage,
    InvalidStop,
    parse_reference,
    parse_stop,
)
from custom_components.yandex_transport_plus.route_stops import ROUTE_STOPS
from custom_components.yandex_transport_plus.routes import route_labels
from custom_components.yandex_transport_plus.settlements import build_index, read_index

FETCHED = datetime(2026, 12, 19, 21, 0, tzinfo=UTC)
REF = parse_reference("https://yandex.ru/maps/213/moscow/stops/stop__123456/")


def test_city_prefix_search_and_population_order():
    options = city_options(CITIES, "ru")
    assert list(options.values())[:5] == [
        "Москва",
        "Санкт-Петербург",
        "Новосибирск",
        "Екатеринбург",
        "Казань",
    ]
    assert find_cities("Су-Су", {}) == {"Сусуман": "Сусуман"}
    assert find_cities("  су су ", {}) == {"Сусуман": "Сусуман"}
    assert "Орёл" in find_cities("орел", {})
    assert "Палатка" in find_cities("Палат", {})
    assert "Сусуман" not in find_cities("суман", {})
    assert next(iter(find_cities("Су", {}))) == "Сургут"
    assert not find_cities("---", {})


def test_settlement_archive_filters_places_and_retains_largest_population():
    def row(alias, kind, population):
        fields = [""] * 19
        fields[1], fields[3], fields[6], fields[7], fields[14] = (
            "Test",
            alias,
            "P",
            kind,
            str(population),
        )
        return "\t".join(fields)

    archive = BytesIO()
    with ZipFile(archive, "w") as source:
        source.writestr(
            "RU.txt",
            "\n".join(
                [
                    row("Test,Палатка", "PPL", 10),
                    row("Палатка", "PPLA2", 30),
                    row("Старое", "PPLQ", 99),
                    row("Район", "PPLX", 50),
                ]
            ),
        )
    index = read_index(build_index(archive))
    assert index == {"Палатка": 30}
    assert find_cities("Палат", {}, index) == {"Палатка": "Палатка"}


def test_stop_page_from_a_new_city_preserves_local_name():
    html = page([], region={"seoname": "test-city", "names": {"nominative": "Тестовый"}})
    assert parse_stop(html, REF, FETCHED).city_name == "Тестовый"


def test_catalog_stop_urls_are_valid_and_unique():
    seen = set()
    for city in CITIES.values():
        assert city["ru"] and city["en"] and city["stops"]
        for district in city.get("districts", {}).values():
            assert district["ru"] and district["en"] and district["stops"]
            assert set(district["stops"]) <= set(city["stops"])
        for stop_id, (name, url) in city["stops"].items():
            assert name and parse_reference(url).stop_id == stop_id
            assert stop_id not in seen
            seen.add(stop_id)
    for city, stops in ROUTE_STOPS.items():
        assert city in CITIES
        for stop_id, name in stops.items():
            assert (
                name
                and parse_reference(f"https://yandex.ru/maps/213/moscow/stops/{stop_id}/").stop_id
                == stop_id
            )


def test_related_stops_are_deduplicated_and_restricted_to_valid_ids():
    direction = thread("a", "Terminal", [])
    direction["EssentialStops"] = [
        {"id": REF.stop_id, "name": "Here"},
        {"id": "stop__123", "name": "Terminal", "info": {"lastStop": True}},
        {"id": "stop__123", "name": "Terminal"},
        {"id": "1234", "name": "Terminal"},
        {"id": "https://example.org/", "name": "Invalid"},
        {"id": "../123", "name": "Invalid"},
        {"id": "1235", "name": ""},
        {"name": "No ID"},
    ]
    html = page(
        [transport("1", "bus", [direction])],
        searchResult={
            "stops": [
                {"id": REF.stop_id, "name": "Here"},
                {"id": "stop__123", "name": "Terminal"},
                {"id": "stop__456", "name": "Nearby platform"},
                {"id": "123#wrong", "name": "Invalid"},
                None,
            ],
        },
        compositeName={"additionalName": "2A"},
    )
    snapshot = parse_stop(html, REF, FETCHED)
    assert [(s.stop_id, s.name) for s in snapshot.related_stops] == [
        ("stop__123", "Terminal"),
        ("1234", "Terminal"),
        ("stop__456", "Nearby platform"),
    ]
    assert snapshot.platform == "2A"
    assert snapshot.routes[0].destination == "Terminal"


def thread(identifier, destination, events):
    return {
        "threadId": identifier,
        "EssentialStops": [{"name": destination, "info": {"lastStop": True}}],
        "BriefSchedule": {"Events": events},
    }


def transport(identifier, kind, threads):
    return {"lineId": identifier, "type": kind, "name": "7", "threads": threads}


def event(kind, seconds):
    return {kind: {"value": str(int(FETCHED.timestamp()) + seconds), "tzOffset": 10800}}


def page(transports, **overrides):
    stop = {
        "id": REF.stop_id,
        "name": "Synthetic stop",
        "region": {"seoname": "moscow"},
        "currentTime": int(FETCHED.timestamp() * 1000),
        "transports": transports,
        **overrides,
    }
    payload = json.dumps({"config": {"masstransitStop": stop}})
    return f'<script type="application/json">{payload}</script>'


@pytest.mark.parametrize(
    "url",
    [
        "http://yandex.ru/maps/213/moscow/stops/123456/",
        "https://yandex.ru.evil.example/maps/213/moscow/stops/123456/",
        "https://someone@yandex.ru/maps/213/moscow/stops/123456/",
        "https://yandex.ru/maps/213/moscow/?stop=123456",
        "123456",
        None,
    ],
)
def test_reject_unsafe_or_incomplete_url(url):
    with pytest.raises(InvalidStop):
        parse_reference(url)


def test_reference_keeps_exact_stop_namespace_and_removes_query():
    ref = parse_reference("https://yandex.ru/maps/20/arkhangelsk/stops/1543209162/?foo=1#x")
    assert ref.stop_id == "1543209162"
    assert ref.url.endswith("/1543209162/")
    assert REF.stop_id == "stop__123456"


def test_routes_same_number_separate_by_line_type_and_thread():
    routes = [
        transport(
            "1",
            "bus",
            [
                thread("a", "A", [event("Estimated", 600), event("Scheduled", 120)]),
                thread("b", "B", []),
            ],
        ),
        transport("2", "minibus", [thread("a", "C", [event("Scheduled", 3600)])]),
    ]
    snapshot = parse_stop(page(routes), REF, FETCHED)
    assert len({route.id for route in snapshot.routes}) == 3
    assert all(route.number == "7" for route in snapshot.routes)
    assert snapshot.routes[0].arrivals[0].kind == "scheduled"
    assert snapshot.routes[0].arrivals[1].kind == "predicted"
    assert snapshot.routes[0].arrivals[0].at.hour == 0
    assert snapshot.routes[1].arrivals == ()
    assert snapshot.routes[2].transport_type == "minibus"


def test_empty_stop_is_valid():
    assert parse_stop(page([]), REF, FETCHED).routes == ()


@pytest.mark.parametrize("bad", [{}, "", None, 1, False])
def test_wrong_nested_container_is_not_an_empty_timetable(bad):
    with pytest.raises(InvalidPage):
        parse_stop(page([transport("1", "bus", bad)]), REF, FETCHED)
    with pytest.raises(InvalidPage):
        parse_stop(page([transport("1", "bus", [thread("a", "A", bad)])]), REF, FETCHED)


@pytest.mark.parametrize(
    "bad",
    [None, {}, {"Estimated": {}}, {"unknown": True}, {"Scheduled": {"tzOffset": 0, "value": True}}],
)
def test_broken_event_is_not_a_valid_empty_schedule(bad):
    with pytest.raises(InvalidPage):
        parse_stop(page([transport("1", "bus", [thread("a", "A", [bad])])]), REF, FETCHED)


def test_broken_optional_label_does_not_destroy_valid_arrivals():
    direction = thread("a", {"invalid": True}, [event("Scheduled", 25)])
    direction["EssentialStops"].append(None)
    snapshot = parse_stop(page([transport("1", "bus", [direction])]), REF, FETCHED)
    assert snapshot.routes[0].destination is None
    assert len(snapshot.routes[0].arrivals) == 1
    assert route_labels(snapshot.routes, "en") == {"bus:1:a": "7 · bus"}


def test_nonfinite_json_is_rejected():
    with pytest.raises(InvalidPage):
        parse_stop(page([], extra=float("nan")), REF, FETCHED)


def test_invalid_timestamp_or_duplicate_direction_is_rejected():
    malformed = thread("a", "A", [{"Scheduled": {"value": "invalid", "tzOffset": 0}}])
    with pytest.raises(InvalidPage, match="Invalid arrival time"):
        parse_stop(page([transport("1", "bus", [malformed])]), REF, FETCHED)
    repeated = thread("a", "A", [])
    with pytest.raises(InvalidPage, match="Duplicate route"):
        parse_stop(page([transport("1", "bus", [repeated, repeated])]), REF, FETCHED)


@pytest.mark.parametrize(
    "html", ["<html>Captcha</html>", "<script>{bad}</script>", page(None), page([], id="other")]
)
def test_invalid_page_is_error_not_empty(html):
    with pytest.raises(InvalidPage):
        parse_stop(html, REF, FETCHED)


@pytest.mark.parametrize(
    "city,count,types",
    [
        ("arkhangelsk", 11, {"bus"}),
        ("serpuhov", 71, {"bus", "minibus"}),
        ("moscow", 5, {"bus"}),
    ],
)
def test_sanitized_real_source_fixture(city, count, types):
    html = (Path(__file__).parent / "fixtures" / f"{city}.html").read_text(encoding="utf-8")
    snapshot = parse_stop(html, REF, FETCHED)
    assert snapshot.region == city
    assert len(snapshot.routes) == count
    assert {route.transport_type for route in snapshot.routes} == types
    assert len({route.id for route in snapshot.routes}) == count
    for language in ("ru", "en"):
        labels = route_labels(snapshot.routes, language)
        assert len(set(labels.values())) == count
