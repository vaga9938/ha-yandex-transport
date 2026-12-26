"""Native config entry and stop subentry flows."""

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.helpers import config_validation as cv

from . import get_client
from .client import SourceBlocked, SourceError
from .const import DEFAULT_INTERVAL, DOMAIN, MAX_INTERVAL, MIN_INTERVAL
from .parser import InvalidStop
from .routes import route_labels

_INTERVAL = vol.All(vol.Coerce(int), vol.Range(min=MIN_INTERVAL, max=MAX_INTERVAL))


class _StopSteps:
    async def _discover(self, user_input):
        try:
            self.snapshot = await get_client(self.hass).fetch(user_input["url"])
        except InvalidStop:
            return "invalid_url"
        except SourceBlocked:
            return "blocked"
        except SourceError:
            return "cannot_connect"
        return None

    def _url_schema(self, user_input):
        return vol.Schema({vol.Required("url", default=(user_input or {}).get("url", "")): str})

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
        return {"name": self.snapshot.name, "region": self.snapshot.region}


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
        errors = {}
        if user_input is not None:
            if error := await self._discover(user_input):
                errors["base"] = error
            else:
                return await self.async_step_routes()
        return self.async_show_form(
            step_id="user", data_schema=self._url_schema(user_input), errors=errors
        )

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
    async def async_step_user(self, user_input=None):
        errors = {}
        if user_input is not None:
            if error := await self._discover(user_input):
                errors["base"] = error
            elif any(
                s.unique_id == self.snapshot.reference.stop_id
                for s in self._get_entry().subentries.values()
            ):
                errors["base"] = "already_configured"
            else:
                return await self.async_step_routes()
        return self.async_show_form(
            step_id="user", data_schema=self._url_schema(user_input), errors=errors
        )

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
        if error := await self._discover({"url": subentry.data["url"]}):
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
