"""Yandex Transport Plus, a community integration."""

from pathlib import Path

from .client import StopClient
from .const import DEFAULT_INTERVAL, DOMAIN

PLATFORMS = ["sensor"]


def get_client(hass):
    from homeassistant.helpers.aiohttp_client import async_get_clientsession

    if DOMAIN not in hass.data:
        hass.data[DOMAIN] = StopClient(async_get_clientsession(hass))
    return hass.data[DOMAIN]


async def async_setup_entry(hass, entry):
    from homeassistant.helpers import entity_registry as er

    from .coordinator import StopCoordinator
    from .directory import setup_directory

    await _register_cards(hass)
    await setup_directory(hass, entry)
    client = get_client(hass)
    entry.runtime_data = {
        subentry.subentry_id: StopCoordinator(
            hass,
            entry,
            client,
            subentry,
            subentry.data.get("interval", entry.options.get("interval", DEFAULT_INTERVAL)),
        )
        for subentry in entry.get_subentries_of_type("stop")
    }
    registry = er.async_get(hass)
    for entity in er.async_entries_for_config_entry(registry, entry.entry_id):
        coordinator = entry.runtime_data.get(entity.config_subentry_id)
        if coordinator is None:
            continue
        prefix = f"{coordinator.subentry.unique_id}:route:"
        if not entity.unique_id.startswith(prefix):
            continue
        route_id = entity.unique_id.removeprefix(prefix)
        if coordinator.all_routes:
            coordinator.route_labels.setdefault(route_id, entity.original_name or route_id)
        elif route_id not in coordinator.route_labels:
            registry.async_remove(entity.entity_id)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    for coordinator in entry.runtime_data.values():
        entry.async_create_background_task(
            hass, coordinator.async_refresh(), "Initial stop refresh"
        )
    entry.async_on_unload(entry.add_update_listener(_reload))
    return True


async def _reload(hass, entry):
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass, entry):
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_remove_entry(hass, entry):
    from homeassistant.components.frontend import remove_extra_js_url

    marker = f"{DOMAIN}_cards_loaded"
    if hass.data.pop(marker, False):
        remove_extra_js_url(hass, f"/{DOMAIN}/transport-card.js")


async def _register_cards(hass):
    from homeassistant.components.frontend import add_extra_js_url
    from homeassistant.components.http import StaticPathConfig

    marker = f"{DOMAIN}_cards"
    if marker not in hass.data:
        path = Path(__file__).parent / "www"
        await hass.http.async_register_static_paths(
            [StaticPathConfig(f"/{DOMAIN}", str(path), cache_headers=False)]
        )
        hass.data[marker] = True
    loaded_marker = f"{DOMAIN}_cards_loaded"
    if loaded_marker not in hass.data:
        add_extra_js_url(hass, f"/{DOMAIN}/transport-card.js")
        hass.data[loaded_marker] = True
