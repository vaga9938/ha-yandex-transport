"""Yandex Transport Plus, a community integration."""

from pathlib import Path

from .client import StopClient
from .const import DOMAIN, PENDING_SNAPSHOTS

PLATFORMS = ["sensor"]


def get_client(hass):
    from homeassistant.helpers.aiohttp_client import async_get_clientsession

    if DOMAIN not in hass.data:
        hass.data[DOMAIN] = StopClient(async_get_clientsession(hass))
    return hass.data[DOMAIN]


async def async_setup_entry(hass, entry):
    from .directory import setup_directory

    await _register_cards(hass)
    await setup_directory(hass, entry)
    entry.runtime_data = {}
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass, entry):
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_remove_entry(hass, entry):
    from homeassistant.components.frontend import remove_extra_js_url

    hass.data.pop(PENDING_SNAPSHOTS, None)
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
