"""Native config entry and stop subentry flows."""

from collections import Counter

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.selector import SelectSelector, SelectSelectorConfig, SelectSelectorMode

from . import get_client
from .catalog import CITIES
from .city_search import city_options, find_cities, normalize_city
from .client import SourceBlocked, SourceError
from .const import DEFAULT_INTERVAL, DOMAIN, MAX_INTERVAL, MIN_INTERVAL
from .directory import KEY as DIRECTORY_KEY
from .parser import InvalidStop
from .route_stops import ROUTE_STOPS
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
                label = data.get("city_name") or data["region"]
                _, stops = cities.setdefault(data["region"], (label, {}))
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

    def _select(self, options, *, by_population=False):
        if not by_population:
            options = dict(sorted(options.items(), key=lambda item: item[1]))
        return SelectSelector(
            SelectSelectorConfig(
                options=[{"value": key, "label": label} for key, label in options.items()],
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
            elif prefix := user_input.get("city_prefix", "").strip():
                self.city_keys = {
                    CITIES[key]["ru"] if key in CITIES else label: key
                    for key, (label, _) in self.cities.items()
                }
                self.matches = await self.hass.async_add_executor_job(
                    find_cities, prefix, self.city_keys, self.hass.data.get(DIRECTORY_KEY)
                )
                if self.matches:
                    return await self.async_step_city()
                errors["base"] = "city_not_found"
            elif city := user_input.get("city"):
                if city in self.cities:
                    return await self._choose_city(city)
                self.selected_name = city.split(" · ", 1)[0]
                return await self.async_step_city_url()
            else:
                errors["base"] = "choose_city_or_url"
        labels = city_options(CITIES, self.language)
        for key, (label, _) in self.cities.items():
            labels.setdefault(key, label)
        schema = vol.Schema(
            {
                vol.Optional("city_prefix", default=""): str,
                vol.Optional("city"): self._select(labels, by_population=True),
                vol.Optional("url", default=""): str,
            }
        )
        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(schema, user_input),
            errors=errors,
        )

    async def async_step_city(self, user_input=None):
        if user_input is not None:
            self.selected_name = self.matches[user_input["city"]]
            if self.selected_name in self.city_keys:
                return await self._choose_city(self.city_keys[self.selected_name])
            return await self.async_step_city_url()
        labels = {key: key for key in self.matches}
        default = next(iter(labels)) if len(labels) == 1 else vol.UNDEFINED
        return self.async_show_form(
            step_id="city",
            data_schema=vol.Schema(
                {vol.Required("city", default=default): self._select(labels, by_population=True)}
            ),
        )

    async def _choose_city(self, city):
        self.city = city
        self.districts = CITIES.get(city, {}).get("districts", {})
        if self.districts:
            return await self.async_step_district()
        return await self.async_step_stop()

    async def async_step_city_url(self, user_input=None):
        errors = {}
        if user_input is not None:
            error = await self._discover(user_input)
            if not error:
                city = CITIES.get(self.snapshot.region)
                name = city["ru"] if city else self.snapshot.city_name
                if name and normalize_city(name) == normalize_city(self.selected_name):
                    return await self.async_step_routes()
                error = "wrong_city"
            errors["base"] = error
        return self.async_show_form(
            step_id="city_url",
            data_schema=vol.Schema(
                {vol.Required("url", default=(user_input or {}).get("url", "")): str}
            ),
            description_placeholders={"city": self.selected_name},
            errors=errors,
        )

    async def async_step_district(self, user_input=None):
        if user_input is not None:
            self.district = user_input["district"]
            return await self.async_step_stop()
        labels = {key: district[self.language] for key, district in self.districts.items()}
        labels["all"] = "Все районы" if self.language == "ru" else "All districts"
        return self.async_show_form(
            step_id="district",
            data_schema=vol.Schema({vol.Required("district", default="all"): self._select(labels)}),
            description_placeholders={"city": self.cities[self.city][0]},
        )

    def _add_related(self, stops, reference, related):
        # Only the stop ID comes from the route data. Retain the validated HTTPS origin.
        base = reference.rsplit("/", 2)[0]
        for key, name in related.items():
            if key not in self.known_stops:
                stops.setdefault(key, (name, f"{base}/{key}/"))

    async def _stop_choices(self):
        _, catalog = self.cities[self.city]
        self.known_stops = {key for _, stops in self.cities.values() for key in stops}
        if self.districts and self.district != "all":
            ids = self.districts[self.district]["stops"]
            return {key: catalog[key] for key in ids}, None

        stops = dict(catalog)
        anchor = next(iter(catalog.values()))[1]
        self._add_related(stops, anchor, ROUTE_STOPS.get(self.city, {}))
        has_snapshot = False
        for key in catalog:
            active = self.active_stops.get(key)
            if active and active.data and not active.stale:
                has_snapshot = True
                self._add_related(
                    stops,
                    active.data.reference.url,
                    {stop.stop_id: stop.name for stop in active.data.related_stops},
                )

        # A city without a local route sample needs only one page, never a crawl.
        if self.city not in ROUTE_STOPS and not has_snapshot:
            if error := await self._discover({"url": anchor}, check_duplicate=False):
                return stops, error
            if self.snapshot.region != self.city:
                return stops, "wrong_city"
            self._add_related(
                stops,
                self.snapshot.reference.url,
                {stop.stop_id: stop.name for stop in self.snapshot.related_stops},
            )
        return stops, None

    async def async_step_stop(self, user_input=None):
        city = self.cities[self.city][0]
        if self.districts and self.district != "all":
            city = f"{city} · {self.districts[self.district][self.language]}"
        errors = {}
        if user_input is None:
            self.stops, error = await self._stop_choices()
            if error:
                errors["base"] = error
        else:
            stop_id = user_input["stop"]
            if stop_id in self._configured_ids():
                error = "already_configured"
            else:
                error = await self._discover({"url": self.stops[stop_id][1]})
            if not error and stop_id in self.known_stops and self.snapshot.region != self.city:
                error = "wrong_city"
            if not error:
                return await self.async_step_routes()
            errors["base"] = error

        counts = Counter(name for name, _ in self.stops.values())
        labels = {
            key: f"{name} · {key}" if counts[name] > 1 else name
            for key, (name, _) in self.stops.items()
        }
        schema = vol.Schema({vol.Required("stop"): self._select(labels)})
        return self.async_show_form(
            step_id="stop",
            data_schema=self.add_suggested_values_to_schema(schema, user_input),
            description_placeholders={"city": city},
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
            "city_name": self.snapshot.city_name,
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
        region = city[self.language] if city else self.snapshot.city_name or self.snapshot.region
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
