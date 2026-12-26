"""Run against a real, isolated HA Core and a deterministic transport provider."""

import asyncio
import shutil
import socket
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from aiohttp import ClientSession, TCPConnector, ThreadedResolver
from homeassistant import loader
from homeassistant.bootstrap import async_from_config_dict
from homeassistant.components.frontend import DATA_EXTRA_MODULE_URL
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import InvalidData
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er

from custom_components.yandex_transport_plus import directory
from custom_components.yandex_transport_plus.client import SourceError, StopClient
from custom_components.yandex_transport_plus.const import DOMAIN
from custom_components.yandex_transport_plus.diagnostics import async_get_config_entry_diagnostics
from custom_components.yandex_transport_plus.parser import (
    Arrival,
    RelatedStop,
    Route,
    Snapshot,
    parse_reference,
    parse_stop,
)

URL_A = "https://yandex.ru/maps/213/moscow/stops/stop__123456/"
URL_B = "https://yandex.ru/maps/10754/serpuhov/stops/stop__234567/"


class FixtureClient:
    """Only the provider is simulated. Config entries, registries and sensors are HA."""

    def __init__(self):
        self.fail_urls = set()
        self.add_route = False
        self.calls = []

    async def fetch(self, url):
        self.calls.append(url)
        if url in self.fail_urls:
            raise SourceError("Fixture network failure")
        reference = parse_reference(url)
        region = "moscow" if url == URL_A else "serpuhov"
        now = datetime.now(UTC)
        arrivals = (Arrival(now + timedelta(minutes=5), "scheduled"),)
        routes = (
            Route("1", "a", "7", "bus", "A", arrivals),
            Route("1", "b", "7", "bus", "B", arrivals),
        )
        if self.add_route:
            routes += (Route("2", "c", "12", "minibus", "C", arrivals),)
        return Snapshot(reference, region, region, now, now, routes)


async def setup_hass(path, monkeypatch):
    # This suite must stay offline even when the bundled directory ages.
    monkeypatch.setattr(directory, "index_date", lambda: datetime.now(UTC))
    component = Path(__file__).parents[1] / "custom_components" / DOMAIN
    target = path / "custom_components" / DOMAIN
    target.parent.mkdir(parents=True, exist_ok=True)
    if not target.exists():
        shutil.copytree(component, target, ignore=shutil.ignore_patterns("__pycache__"))
    monkeypatch.syspath_prepend(str(path))
    hass = HomeAssistant(str(path))
    loader.async_setup(hass)
    hass.config.skip_pip = True
    hass.data[DOMAIN] = FixtureClient()
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    config = {
        "homeassistant": {"name": "Transport offline test"},
        "http": {"server_host": "127.0.0.1", "server_port": port},
        "frontend": {},
    }
    assert await async_from_config_dict(config, hass) is hass
    await hass.async_start()
    return hass


@pytest.mark.asyncio
async def test_prefix_and_verified_stop_selection(tmp_path, monkeypatch):
    hass = await setup_hass(tmp_path, monkeypatch)
    client = hass.data[DOMAIN]
    original = client.fetch
    requested = []
    matching_locality = False

    async def fetch(url):
        requested.append(url)
        snapshot = await original(url)
        if matching_locality and snapshot.reference.stop_id == "stop__9686173":
            return replace(
                snapshot,
                name="Прилуки",
                region="moscow-and-moscow-oblast",
                city_name="Москва и Московская область",
            )
        return replace(snapshot, region="susuman", city_name="Сусуман")

    monkeypatch.setattr(client, "fetch", fetch)
    try:
        flow = hass.config_entries.flow
        result = await flow.async_init(DOMAIN, context={"source": "user"}, data={"city": "barnaul"})
        assert result["step_id"] == "stop"
        choices = next(
            value.config["options"]
            for value in result["data_schema"].schema.values()
            if hasattr(value, "config")
        )
        assert len(choices) == 30
        labels = {item["value"]: item["label"] for item in choices}
        assert "Зоопарк" in labels["stop__9894403"]
        assert "Докучаево" in labels["stop__9894404"]
        assert requested == []
        flow.async_abort(result["flow_id"])
        result = await flow.async_init(DOMAIN, context={"source": "user"})
        result = await flow.async_configure(result["flow_id"], {"city_prefix": "Су-Су"})
        assert result["step_id"] == "city"
        assert result["data_schema"]({})["city"] == "Сусуман"
        assert requested == []
        result = await flow.async_configure(result["flow_id"], {"city": "Сусуман"})
        assert result["step_id"] == "stop"
        assert requested[0].endswith("/stops/2455349336/")
        result = await flow.async_configure(result["flow_id"], {"stop": "2455349336"})
        assert result["step_id"] == "routes"
        flow.async_abort(result["flow_id"])
        result = await flow.async_init(
            DOMAIN, context={"source": "user"}, data={"city_prefix": "Палатка"}
        )
        result = await flow.async_configure(result["flow_id"], {"city": "Палатка"})
        assert result["step_id"] == "city_url"
        result = await flow.async_configure(result["flow_id"], {"url": URL_A})
        assert result["errors"]["base"] == "wrong_city"
        flow.async_abort(result["flow_id"])
        result = await flow.async_init(
            DOMAIN, context={"source": "user"}, data={"city_prefix": "Прилуки"}
        )
        result = await flow.async_configure(result["flow_id"], {"city": "Прилуки"})
        assert result["step_id"] == "city_url"
        assert result["data_schema"]({"stop": "stop__9686173"})["stop"] == "stop__9686173"
        result = await flow.async_configure(result["flow_id"], {"stop": "stop__9686173"})
        assert requested[-1].endswith("/stops/stop__9686173/")
        assert result["errors"]["base"] == "wrong_city"
        matching_locality = True
        result = await flow.async_configure(result["flow_id"], {"stop": "stop__9686173"})
        assert result["step_id"] == "routes"
        assert result["description_placeholders"]["region"] == "Прилуки"
        flow.async_abort(result["flow_id"])
    finally:
        await hass.async_stop(force=True)


@pytest.mark.asyncio
async def test_two_cities_from_saved_pages(tmp_path, monkeypatch):
    hass = await setup_hass(tmp_path, monkeypatch)
    fixtures = Path(__file__).parents[1] / "tests" / "fixtures"

    async def fetch(url):
        reference = parse_reference(url)
        city = url.split("/")[5]
        html = (fixtures / f"{city}.html").read_text(encoding="utf-8")
        # Both anonymized pages use the same placeholder ID.
        html = html.replace('"stop__123456"', f'"{reference.stop_id}"', 1)
        snapshot = parse_stop(html, reference, datetime.now(UTC))
        # Replay an archived page as fresh without asserting live arrival times.
        return replace(snapshot, observed_at=snapshot.fetched_at)

    monkeypatch.setattr(hass.data[DOMAIN], "fetch", fetch)
    try:
        flow = hass.config_entries.flow
        result = await flow.async_init(DOMAIN, context={"source": "user"})
        result = await flow.async_configure(result["flow_id"], {})
        assert result["errors"]["base"] == "choose_city_or_url"
        result = await flow.async_configure(result["flow_id"], {"city": "moscow"})
        assert result["step_id"] == "district"
        result = await flow.async_configure(result["flow_id"], {"district": "severny"})
        assert result["step_id"] == "stop"
        assert result["description_placeholders"]["city"] == "Moscow · Severny"
        with pytest.raises(InvalidData):
            await flow.async_configure(result["flow_id"], {"stop": "stop__9641010"})
        result = await flow.async_configure(result["flow_id"], {"stop": "stop__9887464"})
        assert result["description_placeholders"]["region"] == "Moscow"
        result = await flow.async_configure(result["flow_id"], {"alias": "Moscow"})
        entry = result["result"]
        await hass.async_block_till_done()
        subflows = hass.config_entries.subentries
        result = await subflows.async_init(
            (entry.entry_id, "stop"), context={"source": "user"}, data={"city": "serpuhov"}
        )
        assert result["step_id"] == "stop"
        assert result["data_schema"]({"stop": "stop__9688757"})["stop"] == "stop__9688757"
        assert result["data_schema"]({"stop": "stop__9675938"})["stop"] == "stop__9675938"
        result = await subflows.async_configure(result["flow_id"], {"stop": "stop__9673085"})
        assert result["description_placeholders"]["region"] == "Serpukhov"
        result = await subflows.async_configure(result["flow_id"], {"alias": "Serpuhov"})
        assert result["type"] == "create_entry"
        await hass.async_block_till_done()
        result = await subflows.async_init(
            (entry.entry_id, "stop"), context={"source": "user"}, data={"city": "moscow"}
        )
        assert result["step_id"] == "district"
        result = await subflows.async_configure(result["flow_id"], {"district": "all"})
        assert len(next(iter(result["data_schema"].schema.values())).config["options"]) == 58
        assert result["data_schema"]({"stop": "stop__9641010"})["stop"] == "stop__9641010"
        assert result["data_schema"]({"stop": "stop__9640432"})["stop"] == "stop__9640432"
        result = await subflows.async_configure(result["flow_id"], {"stop": "stop__9887464"})
        assert result["errors"]["base"] == "already_configured"
        assert result["step_id"] == "stop"
        entities = er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)
        assert len(entities) == 5 + 71 + 4
        assert len(dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)) == 2
        summaries = [
            hass.states.get(entity.entity_id)
            for entity in entities
            if entity.unique_id.endswith(":summary")
        ]
        assert {
            state.attributes["region"]: len(state.attributes["routes"]) for state in summaries
        } == {
            "moscow": 5,
            "serpuhov": 71,
        }
    finally:
        await hass.async_stop(force=True)


@pytest.mark.asyncio
async def test_route_stop_discovery_without_bulk_requests(tmp_path, monkeypatch):
    hass = await setup_hass(tmp_path, monkeypatch)
    client = hass.data[DOMAIN]
    original = client.fetch
    requested = []

    async def fetch(url):
        requested.append(url)
        snapshot = await original(url)
        if snapshot.reference.stop_id == "stop__9669154":
            return replace(
                snapshot,
                region="kazan",
                related_stops=(RelatedStop("123", "Central"), RelatedStop("234", "Central")),
            )
        return replace(snapshot, region="obolensk", name="Central")

    monkeypatch.setattr(client, "fetch", fetch)
    try:
        flow = hass.config_entries.flow
        result = await flow.async_init(DOMAIN, context={"source": "user"}, data={"city": "kazan"})
        assert result["step_id"] == "stop"
        assert len(requested) == 1
        result = await flow.async_configure(result["flow_id"], {"stop": "234"})
        assert result["step_id"] == "routes"
        assert result["description_placeholders"]["region"] == "Obolensk"
        assert len(requested) == 2
        assert requested[-1].endswith("/stops/234/")
        flow.async_abort(result["flow_id"])
    finally:
        await hass.async_stop(force=True)


@pytest.mark.asyncio
async def test_all_routes_and_per_stop_interval(tmp_path, monkeypatch):
    hass = await setup_hass(tmp_path, monkeypatch)
    try:
        flow = hass.config_entries.flow
        result = await flow.async_init(DOMAIN, context={"source": "user"}, data={"url": URL_A})
        schema = result["data_schema"]
        for seconds in (59, 541):
            with pytest.raises(InvalidData):
                await flow.async_configure(result["flow_id"], {"interval": seconds})
        for seconds in (60, 540):
            assert schema({"interval": seconds})["interval"] == seconds
        result = await flow.async_configure(
            result["flow_id"], {"all_routes": True, "routes": [], "interval": 180}
        )
        entry = result["result"]
        await hass.async_block_till_done()
        subflows = hass.config_entries.subentries
        result = await subflows.async_init(
            (entry.entry_id, "stop"), context={"source": "user"}, data={"url": URL_B}
        )
        result = await subflows.async_configure(result["flow_id"], {"routes": ["bus:1:b"]})
        assert result["type"] == "create_entry"
        await hass.async_block_till_done()
        first, second = entry.runtime_data.values()
        assert first.interval == 180
        assert second.interval == 120
        options = hass.config_entries.options
        result = await options.async_init(entry.entry_id)
        result = await options.async_configure(result["flow_id"], {"interval": 240})
        assert result["type"] == "create_entry"
        await hass.async_block_till_done()
        first, second = entry.runtime_data.values()
        assert first.interval == 180
        assert second.interval == 240
        registry = er.async_get(hass)
        new_id = "stop__123456:route:minibus:2:c"
        hass.data[DOMAIN].add_route = True
        await first.async_refresh()
        await second.async_refresh()
        await first.async_refresh()
        await hass.async_block_till_done()
        entities = er.async_entries_for_config_entry(registry, entry.entry_id)
        assert len(entities) == 8
        new_sensor = next(entity.entity_id for entity in entities if entity.unique_id == new_id)
        assert hass.states.get(new_sensor).attributes["route_present"]
        assert len(second.route_labels) == 1
        diagnostics = await async_get_config_entry_diagnostics(hass, entry)
        assert diagnostics["parser_version"] == 5
        assert [stop["request_status"] for stop in diagnostics["stops"]] == ["ok", "ok"]
        assert [stop["interval_seconds"] for stop in diagnostics["stops"]] == [180, 240]
        assert [stop["selected_routes"] for stop in diagnostics["stops"]] == [3, 1]
        assert "minibus:2:c" not in str(diagnostics)
        hass.data[DOMAIN].add_route = False
        await first.async_refresh()
        assert hass.states.get(new_sensor).state == "unknown"
        assert not hass.states.get(new_sensor).attributes["route_present"]
        await hass.config_entries.async_reload(entry.entry_id)
        await hass.async_block_till_done()
        assert not hass.states.get(new_sensor).attributes["route_present"]
        first = entry.runtime_data[first.subentry.subentry_id]
        hass.data[DOMAIN].add_route = True
        await first.async_refresh()
        assert hass.states.get(new_sensor).attributes["route_present"]
        result = await subflows.async_init(
            (entry.entry_id, "stop"),
            context={"source": "reconfigure", "subentry_id": first.subentry.subentry_id},
        )
        schema = result["data_schema"]
        assert schema({})["all_routes"]
        assert schema({})["routes"] == ["bus:1:a", "bus:1:b", "minibus:2:c"]
        result = await subflows.async_configure(
            result["flow_id"], {"all_routes": False, "routes": ["bus:1:a"]}
        )
        assert result["type"] == "abort"
        await hass.async_block_till_done()
        assert entry.runtime_data[first.subentry.subentry_id].interval == 240
        assert registry.async_get(new_sensor) is None
        assert len(er.async_entries_for_config_entry(registry, entry.entry_id)) == 6
    finally:
        await hass.async_stop(force=True)


@pytest.mark.asyncio
async def test_two_stops_add_edit_remove_reload(tmp_path, monkeypatch):
    hass = await setup_hass(tmp_path, monkeypatch)
    try:
        flow = hass.config_entries.flow
        result = await flow.async_init(DOMAIN, context={"source": "user"}, data={"url": URL_A})
        assert result["step_id"] == "routes"
        result = await flow.async_configure(
            result["flow_id"], {"alias": "First", "routes": ["bus:1:a"]}
        )
        assert result["type"] == "create_entry"
        entry = result["result"]
        await hass.async_block_till_done()
        assert entry.state is ConfigEntryState.LOADED

        subflows = hass.config_entries.subentries
        result = await subflows.async_init(
            (entry.entry_id, "stop"), context={"source": "user"}, data={"url": URL_B}
        )
        assert result["step_id"] == "routes"
        result = await subflows.async_configure(
            result["flow_id"], {"alias": "Second", "routes": ["bus:1:b"]}
        )
        assert result["type"] == "create_entry"
        await hass.async_block_till_done()
        assert len(entry.subentries) == 2
        result = await subflows.async_init(
            (entry.entry_id, "stop"), context={"source": "user"}, data={"city": "serpuhov"}
        )
        assert result["data_schema"]({"stop": "stop__234567"})["stop"] == "stop__234567"
        result = await subflows.async_configure(result["flow_id"], {"stop": "stop__234567"})
        assert result["errors"]["base"] == "already_configured"
        assert result["data_schema"]({"stop": "stop__9675938"})["stop"] == "stop__9675938"
        subflows.async_abort(result["flow_id"])
        registry = er.async_get(hass)
        initial = {
            entity.unique_id: entity.entity_id
            for entity in er.async_entries_for_config_entry(registry, entry.entry_id)
        }
        assert len(initial) == 6
        assert len(dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)) == 2
        diagnostics = await async_get_config_entry_diagnostics(hass, entry)
        assert diagnostics["stop_count"] == 2
        assert URL_A not in str(diagnostics) and URL_B not in str(diagnostics)
        assert all(
            hass.states.get(entity_id).state != "unavailable" for entity_id in initial.values()
        )
        for unique_id, route in (
            ("stop__123456:summary", "bus:1:a"),
            ("stop__234567:summary", "bus:1:b"),
        ):
            assert [r["id"] for r in hass.states.get(initial[unique_id]).attributes["routes"]] == [
                route
            ]

        card_path = f"/{DOMAIN}/transport-card.js"
        assert card_path in hass.data[DATA_EXTRA_MODULE_URL].urls
        async with (
            ClientSession(connector=TCPConnector(resolver=ThreadedResolver())) as session,
            session.get(f"http://127.0.0.1:{hass.http.server_port}{card_path}") as response,
        ):
            assert response.status == 200
            assert "yandex-transport-plus-detailed-card" in await response.text()

        first = next(c for c in entry.runtime_data.values() if c.settings["url"] == URL_A)
        hass.data[DOMAIN].fail_urls.add(URL_A)
        await first.async_refresh()
        assert first.stale
        diagnostics = await async_get_config_entry_diagnostics(hass, entry)
        assert diagnostics["stops"][0]["request_status"] == "error"
        assert diagnostics["stops"][0]["consecutive_failures"] == 1
        unavailable = hass.states.get(initial["stop__123456:summary"])
        assert unavailable.state == "unavailable"
        assert "routes" not in unavailable.attributes
        assert unavailable.attributes["transport_summary"] == "stop__123456"
        stamp = hass.states.get(initial["stop__123456:last_update"])
        assert stamp.attributes["stale"]
        assert stamp.state not in ("unknown", "unavailable")
        assert not diagnostics["stops"][0]["available"]
        assert not hass.states.get(initial["stop__234567:summary"]).attributes["stale"]
        first.data = replace(first.data, fetched_at=datetime.now(UTC) - timedelta(minutes=11))
        await first.async_refresh()
        assert hass.states.get(initial["stop__123456:summary"]).state == "unavailable"
        hass.data[DOMAIN].fail_urls.clear()
        await first.async_refresh()
        assert hass.states.get(initial["stop__123456:summary"]).state != "unavailable"

        duplicate = await subflows.async_init(
            (entry.entry_id, "stop"), context={"source": "user"}, data={"url": URL_B}
        )
        assert duplicate["errors"]["base"] == "already_configured"

        second = next(s for s in entry.subentries.values() if s.data["url"] == URL_B)
        result = await subflows.async_init(
            (entry.entry_id, "stop"),
            context={"source": "reconfigure", "subentry_id": second.subentry_id},
        )
        assert result["step_id"] == "reconfigure"
        assert result["data_schema"]({})["routes"] == ["bus:1:b"]
        result = await subflows.async_configure(
            result["flow_id"], {"alias": "Edited", "routes": ["bus:1:a"]}
        )
        assert result["type"] == "abort"
        await hass.async_block_till_done()
        edited = {
            entity.unique_id: entity.entity_id
            for entity in er.async_entries_for_config_entry(registry, entry.entry_id)
        }
        assert "stop__234567:route:bus:1:b" not in edited
        assert "stop__234567:route:bus:1:a" in edited
        assert edited["stop__123456:summary"] == initial["stop__123456:summary"]

        await hass.config_entries.async_reload(entry.entry_id)
        await hass.async_block_till_done()
        assert entry.state is ConfigEntryState.LOADED
        assert {
            e.unique_id: e.entity_id
            for e in er.async_entries_for_config_entry(registry, entry.entry_id)
        } == edited
        assert list(hass.data[DATA_EXTRA_MODULE_URL].urls).count(card_path) == 1

        entry_id = entry.entry_id
        await hass.async_stop()
        hass = await setup_hass(tmp_path, monkeypatch)
        entry = hass.config_entries.async_get_entry(entry_id)
        assert entry.state is ConfigEntryState.LOADED
        registry = er.async_get(hass)
        assert {
            e.unique_id: e.entity_id
            for e in er.async_entries_for_config_entry(registry, entry.entry_id)
        } == edited
        second = next(s for s in entry.subentries.values() if s.data["url"] == URL_B)

        hass.config_entries.async_remove_subentry(entry, second.subentry_id)
        await hass.async_block_till_done()
        assert len(entry.subentries) == 1
        assert len(er.async_entries_for_config_entry(registry, entry.entry_id)) == 3
        assert len(dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)) == 1
        assert await hass.config_entries.async_unload(entry.entry_id)
        await hass.config_entries.async_remove(entry.entry_id)
        assert card_path not in hass.data[DATA_EXTRA_MODULE_URL].urls
    finally:
        await hass.async_stop(force=True)


@pytest.mark.asyncio
async def test_stop_changes_leave_other_coordinator_untouched(tmp_path, monkeypatch):
    hass = await setup_hass(tmp_path, monkeypatch)
    try:
        client = hass.data[DOMAIN]
        flow = hass.config_entries.flow
        step = await flow.async_init(DOMAIN, context={"source": "user"}, data={"url": URL_A})
        entry = (await flow.async_configure(step["flow_id"], {}))["result"]
        await hass.async_block_till_done()
        first = next(iter(entry.runtime_data.values()))
        snapshot = first.data
        assert client.calls == [URL_A]
        client.fail_urls.add(URL_A)
        sub = hass.config_entries.subentries
        key = (entry.entry_id, "stop")
        step = await sub.async_init(key, context={"source": "user"}, data={"url": URL_B})
        await sub.async_configure(step["flow_id"], {})
        await hass.async_block_till_done()
        second = list(entry.runtime_data.values())[1]
        assert client.calls == [URL_A, URL_B]
        assert entry.runtime_data[first.subentry.subentry_id] is first
        assert first.available and first.data is snapshot
        context = {"source": "reconfigure", "subentry_id": second.subentry.subentry_id}
        step = await sub.async_init(key, context=context)
        await sub.async_configure(step["flow_id"], {"alias": "New title"})
        await hass.async_block_till_done()
        device = dr.async_get(hass).async_get_device_by_identifier(
            (DOMAIN, second.subentry.unique_id), entry.entry_id
        )
        assert device.name == "New title"
        hass.config_entries.async_remove_subentry(entry, second.subentry.subentry_id)
        await hass.async_block_till_done()
        assert second._cancel_tick is None
        assert list(entry.runtime_data.values()) == [first]
        assert first.available and first.data is snapshot
        assert client.calls.count(URL_A) == 1
    finally:
        await hass.async_stop(force=True)


@pytest.mark.asyncio
async def test_arrivals_advance_and_expire_without_polling(tmp_path, monkeypatch):
    hass = await setup_hass(tmp_path, monkeypatch)
    try:
        flow = hass.config_entries.flow
        step = await flow.async_init(DOMAIN, context={"source": "user"}, data={"url": URL_A})
        entry = (await flow.async_configure(step["flow_id"], {"routes": ["bus:1:a"]}))["result"]
        await hass.async_block_till_done()
        coord = next(iter(entry.runtime_data.values()))
        ids = {
            e.unique_id.split(":", 1)[1]: e.entity_id
            for e in er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)
        }
        now = datetime.now(UTC)
        soon = now + timedelta(seconds=1)
        later = now + timedelta(minutes=3)
        route = replace(
            coord.data.routes[0],
            arrivals=(Arrival(soon, "predicted"), Arrival(later, "scheduled")),
        )
        coord.use_snapshot(replace(coord.data, routes=(route,)))
        for key in ("summary", "route:bus:1:a"):
            assert datetime.fromisoformat(hass.states.get(ids[key]).state) < later.replace(
                microsecond=0
            )
        await asyncio.sleep(1.3)
        for key in ("summary", "route:bus:1:a"):
            assert datetime.fromisoformat(hass.states.get(ids[key]).state) == later.replace(
                microsecond=0
            )
        assert len(hass.states.get(ids["summary"]).attributes["routes"][0]["arrivals"]) == 1
        assert len(hass.states.get(ids["route:bus:1:a"]).attributes["arrivals"]) == 1
        coord.use_snapshot(replace(coord.data, routes=(replace(route, arrivals=()),)))
        assert hass.states.get(ids["summary"]).state == "unknown"
        now = datetime.now(UTC)
        coord.use_snapshot(
            replace(
                coord.data,
                observed_at=now - timedelta(seconds=599),
                fetched_at=now,
                routes=(route,),
            )
        )
        stamp = hass.states.get(ids["last_update"]).state
        assert coord.available
        await asyncio.sleep(1.3)
        assert hass.states.get(ids["summary"]).state == "unavailable"
        assert hass.states.get(ids["route:bus:1:a"]).state == "unavailable"
        assert hass.states.get(ids["last_update"]).state == stamp
        assert not (await async_get_config_entry_diagnostics(hass, entry))["stops"][0]["available"]
        assert hass.data[DOMAIN].calls == [URL_A]
        await coord.async_refresh()
        assert coord.available
        assert hass.states.get(ids["last_update"]).state != stamp
    finally:
        await hass.async_stop(force=True)


@pytest.mark.asyncio
async def test_flow_rejects_stale_data(tmp_path, monkeypatch):
    hass = await setup_hass(tmp_path, monkeypatch)
    try:
        client = hass.data[DOMAIN]
        original = client.fetch

        async def stale(url):
            data = await original(url)
            return replace(data, observed_at=data.fetched_at - timedelta(hours=2))

        monkeypatch.setattr(client, "fetch", stale)
        step = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": "user"}, data={"url": URL_A}
        )
        assert step["errors"]["base"] == "cannot_connect"
        assert not hass.config_entries.async_entries(DOMAIN)
    finally:
        await hass.async_stop(force=True)


@pytest.mark.asyncio
async def test_directory_cooldown_and_unload(tmp_path, monkeypatch):
    hass = await setup_hass(tmp_path, monkeypatch)
    callbacks = []
    calls = []
    entered = asyncio.Event()
    cancelled = asyncio.Event()

    def track(_hass, action, _interval):
        callbacks.append(action)
        return lambda: callbacks.remove(action)

    class DirectorySession:
        def get(self, url, *, allow_redirects):
            assert not allow_redirects
            calls.append(url)
            if len(calls) == 1:
                raise TimeoutError
            return self

        async def __aenter__(self):
            entered.set()
            try:
                await asyncio.Event().wait()
            finally:
                cancelled.set()

        async def __aexit__(self, *args):
            pass

    try:
        monkeypatch.setattr(directory, "async_track_time_interval", track)
        monkeypatch.setattr(directory, "async_get_clientsession", lambda _: DirectorySession())
        store = directory.Store(hass, 1, directory.KEY)
        await store.async_save({"index": "invalid base64"})
        flow = hass.config_entries.flow
        step = await flow.async_init(DOMAIN, context={"source": "user"}, data={"url": URL_A})
        entry = (await flow.async_configure(step["flow_id"], {}))["result"]
        await hass.async_block_till_done(wait_background_tasks=True)
        assert calls == [directory.SOURCE]
        assert await hass.config_entries.async_reload(entry.entry_id)
        await hass.async_block_till_done(wait_background_tasks=True)
        assert len(calls) == 1
        assert len(callbacks) == 1
        hass.data.pop(directory.RETRY_AT)
        callbacks[0]()
        await asyncio.wait_for(entered.wait(), 5)
        callbacks[0]()
        assert await hass.config_entries.async_unload(entry.entry_id)
        assert cancelled.is_set()
        assert not callbacks
        assert len(calls) == 2
    finally:
        await hass.async_stop(force=True)


@pytest.mark.asyncio
async def test_bad_gateway_and_broken_json_keep_only_confirmed_time(tmp_path, monkeypatch, caplog):
    class Response:
        content_type = "text/html"
        status = 502

        def get(self, url, *, allow_redirects):
            assert url == URL_A and not allow_redirects
            self.content = self
            return self

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            pass

        async def iter_chunked(self, size):
            yield b'<script>{"config":{"masstransitStop":private-payload}}</script>'

    hass = await setup_hass(tmp_path, monkeypatch)
    try:
        flow = hass.config_entries.flow
        step = await flow.async_init(DOMAIN, context={"source": "user"}, data={"url": URL_A})
        entry = (await flow.async_configure(step["flow_id"], {}))["result"]
        await hass.async_block_till_done()
        coord = next(iter(entry.runtime_data.values()))
        snapshot = coord.data
        ids = {
            e.unique_id.split(":", 1)[1]: e.entity_id
            for e in er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)
        }
        timestamp = hass.states.get(ids["last_update"]).state
        response = Response()
        coord.client = StopClient(response, 0)
        for status in (502, 200):
            response.status = status
            caplog.clear()
            await coord.async_refresh()
            assert coord.data is snapshot and not coord.available
            assert hass.states.get(ids["last_update"]).state == timestamp
            for key in ("summary", "route:bus:1:a"):
                state = hass.states.get(ids[key])
                assert state.state == "unavailable"
                assert "routes" not in state.attributes and "arrivals" not in state.attributes
            assert "Could not retrieve stop data" in caplog.text
            assert "private-payload" not in caplog.text
            assert URL_A not in caplog.text
        coord.client = hass.data[DOMAIN]
        await coord.async_refresh()
        assert coord.available and coord.failures == 0
    finally:
        await hass.async_stop(force=True)
