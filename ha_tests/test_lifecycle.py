"""Run against a real, isolated HA Core and a deterministic transport provider."""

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

from custom_components.yandex_transport_plus.client import SourceError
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

    async def fetch(self, url):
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
        assert len(entities) == 5 + 71 + 2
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
        assert len(entities) == 6
        new_sensor = next(entity.entity_id for entity in entities if entity.unique_id == new_id)
        assert hass.states.get(new_sensor).attributes["route_present"]
        assert len(second.route_labels) == 1
        diagnostics = await async_get_config_entry_diagnostics(hass, entry)
        assert diagnostics["parser_version"] == 4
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
        assert len(er.async_entries_for_config_entry(registry, entry.entry_id)) == 4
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
        assert len(initial) == 4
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
        assert hass.states.get(initial["stop__123456:summary"]).attributes["stale"]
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
        assert len(er.async_entries_for_config_entry(registry, entry.entry_id)) == 2
        assert len(dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)) == 1
        assert await hass.config_entries.async_unload(entry.entry_id)
        await hass.config_entries.async_remove(entry.entry_id)
        assert card_path not in hass.data[DATA_EXTRA_MODULE_URL].urls
    finally:
        await hass.async_stop(force=True)
