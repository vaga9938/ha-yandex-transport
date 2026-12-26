"""Native config entry and stop subentry flows."""

from collections import Counter

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.selector import SelectSelector, SelectSelectorConfig, SelectSelectorMode

from . import get_client
from .catalog import CITIES
from .client import SourceBlocked, SourceError
from .const import DEFAULT_INTERVAL, DOMAIN, MAX_INTERVAL, MIN_INTERVAL
from .parser import InvalidStop
from .routes import route_labels

_INTERVAL = vol.All(vol.Coerce(int), vol.Range(min=MIN_INTERVAL, max=MAX_INTERVAL))


class _StopSteps:
    @property
    def language(self):
        return "ru" if self.hass.config.language == "ru" else "en"

    def _catalog(self):
        cities = {key: (city[self.language], dict(city["stops"])) for key, city in CITIES.items()}
        self.active_stops = {}
        for entry in self.hass.config_entries.async_entries(DOMAIN):
            for subentry in entry.get_subentries_of_type("stop"):
                data = subentry.data
                _, stops = cities.setdefault(data["region"], (data["region"], {}))
                stops[subentry.unique_id] = (data["name"], data["url"])
                coordinator = getattr(entry, "runtime_data", {}).get(subentry.subentry_id)
                if coordinator:
                    self.active_stops[subentry.unique_id] = coordinator
        return cities

    async def _discover(self, user_input, *, check_duplicate=True):
        try:
            self.snapshot = await get_client(self.hass).fetch(user_input["url"])
        except InvalidStop:
            return "invalid_url"
        except SourceBlocked:
            return "blocked"
        except SourceError:
            return "cannot_connect"
        if check_duplicate and self.snapshot.reference.stop_id in self._configured_ids():
            return "already_configured"
        return None

    def _configured_ids(self):
        return set()

    def _select(self, options):
        return SelectSelector(
            SelectSelectorConfig(
                options=[
                    {"value": key, "label": label}
                    for key, label in sorted(options.items(), key=lambda item: item[1])
                ],
                mode=SelectSelectorMode.DROPDOWN,
            )
        )

    async def async_step_user(self, user_input=None):
        errors = {}
        self.cities = self._catalog()
        if user_input is not None:
            if user_input.get("url", "").strip():
                if not (error := await self._discover(user_input)):
                    return await self.async_step_routes()
                errors["base"] = error
            elif city := user_input.get("city"):
                self.city = city
                return await self.async_step_stop()
            else:
                errors["base"] = "choose_city_or_url"
        labels = {key: city[0] for key, city in self.cities.items()}
        schema = vol.Schema(
            {
                vol.Optional("city"): self._select(labels),
                vol.Optional("url", default=""): str,
            }
        )
        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(schema, user_input),
            errors=errors,
        )

    async def async_step_stop(self, user_input=None):
        city, stops = self.cities[self.city]
        errors = {}
        if user_input is not None:
            stop_id = user_input["stop"]
            url = stops[stop_id][1]
            browse = user_input["browse_routes"]
            active = self.active_stops.get(stop_id)
            if browse and active and active.data and not active.stale:
                self.snapshot = active.data
                error = None
            else:
                error = await self._discover({"url": url}, check_duplicate=not browse)
            if not error and self.snapshot.region != self.city:
                error = "wrong_city"
            if not error and not browse:
                return await self.async_step_routes()
            if not error:
                self.anchor = self.snapshot
                configured = self._configured_ids()
                self.related = {
                    stop.stop_id: stop.name
                    for stop in self.anchor.related_stops
                    if stop.stop_id not in configured
                }
                if self.related:
                    return await self.async_step_related()
                error = "no_related"
            errors["base"] = error
        labels = {key: stop[0] for key, stop in stops.items()}
        schema = vol.Schema(
            {
                vol.Required("stop"): self._select(labels),
                vol.Optional("browse_routes", default=False): bool,
            }
        )
        return self.async_show_form(
            step_id="stop",
            data_schema=self.add_suggested_values_to_schema(schema, user_input),
            description_placeholders={"city": city},
            errors=errors,
        )

    async def async_step_related(self, user_input=None):
        errors = {}
        if user_input is not None:
            # The source provides IDs, not city names. Check the selected page before saving.
            base = self.anchor.reference.url.rsplit("/", 2)[0]
            url = f"{base}/{user_input['stop']}/"
            if not (error := await self._discover({"url": url})):
                return await self.async_step_routes()
            errors["base"] = error
        counts = Counter(self.related.values())
        labels = {
            key: f"{name} · {key}" if counts[name] > 1 else name
            for key, name in self.related.items()
        }
        schema = vol.Schema({vol.Required("stop"): self._select(labels)})
        return self.async_show_form(
            step_id="related",
            data_schema=self.add_suggested_values_to_schema(schema, user_input),
            description_placeholders={"name": self.anchor.name},
            errors=errors,
        )

    def _routes_schema(self, saved=None):
        choices = route_labels(self.snapshot.routes, self.hass.config.language)
        if saved is not None:
            for key, label in saved["routes"].items():
                choices.setdefault(key, label)
        self.choices = choices
        selected = (
            list(choices) if saved is None or saved.get("all_routes") else list(saved["routes"])
        )
        return vol.Schema(
            {
                vol.Optional("alias", default=saved["alias"] if saved else ""): str,
                vol.Optional("interval"): _INTERVAL,
                vol.Optional("all_routes", default=bool(saved and saved.get("all_routes"))): bool,
                vol.Required("routes", default=selected): cv.multi_select(choices),
            }
        )

    def _settings(self, user_input):
        settings = {
            "url": self.snapshot.reference.url,
            "name": self.snapshot.name,
            "region": self.snapshot.region,
            "alias": user_input["alias"],
            "all_routes": user_input["all_routes"],
            "routes": self.choices
            if user_input["all_routes"]
            else {key: self.choices[key] for key in user_input["routes"]},
        }
        if "interval" in user_input:
            settings["interval"] = user_input["interval"]
        return settings

    def _placeholders(self):
        city = CITIES.get(self.snapshot.region)
        region = city[self.language] if city else self.snapshot.region
        return {"name": self.snapshot.name, "region": region}


class TransportConfigFlow(_StopSteps, config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1

    @classmethod
    @callback
    def async_get_supported_subentry_types(cls, config_entry):
        return {"stop": StopFlow}

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        return GlobalOptions()

    async def async_step_user(self, user_input=None):
        await self.async_set_unique_id(DOMAIN)
        self._abort_if_unique_id_configured()
        return await super().async_step_user(user_input)

    async def async_step_routes(self, user_input=None):
        if user_input is not None:
            settings = self._settings(user_input)
            return self.async_create_entry(
                title="Yandex Transport Plus",
                data={},
                subentries=[
                    {
                        "subentry_type": "stop",
                        "unique_id": self.snapshot.reference.stop_id,
                        "title": settings["alias"] or settings["name"],
                        "data": settings,
                    }
                ],
            )
        return self.async_show_form(
            step_id="routes",
            data_schema=self._routes_schema(),
            description_placeholders=self._placeholders(),
        )


class StopFlow(_StopSteps, config_entries.ConfigSubentryFlow):
    def _configured_ids(self):
        return {s.unique_id for s in self._get_entry().subentries.values()}

    async def async_step_routes(self, user_input=None):
        if user_input is not None:
            settings = self._settings(user_input)
            return self.async_create_entry(
                title=settings["alias"] or settings["name"],
                data=settings,
                unique_id=self.snapshot.reference.stop_id,
            )
        return self.async_show_form(
            step_id="routes",
            data_schema=self._routes_schema(),
            description_placeholders=self._placeholders(),
        )

    async def async_step_reconfigure(self, user_input=None):
        subentry = self._get_reconfigure_subentry()
        if user_input is not None:
            settings = self._settings(user_input)
            return self.async_update_and_abort(
                self._get_entry(),
                subentry,
                data=settings,
                title=settings["alias"] or settings["name"],
            )
        if error := await self._discover({"url": subentry.data["url"]}, check_duplicate=False):
            return self.async_abort(reason=error)
        schema = self._routes_schema(subentry.data)
        if "interval" in subentry.data:
            schema = self.add_suggested_values_to_schema(
                schema, {"interval": subentry.data["interval"]}
            )
        return self.async_show_form(
            step_id="reconfigure", data_schema=schema, description_placeholders=self._placeholders()
        )


class GlobalOptions(config_entries.OptionsFlow):
    async def async_step_init(self, user_input=None):
        if user_input is not None:
            return self.async_create_entry(title="", data=user_input)
        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema(
                {
                    vol.Required(
                        "interval",
                        default=self.config_entry.options.get("interval", DEFAULT_INTERVAL),
                    ): _INTERVAL,
                }
            ),
        )
