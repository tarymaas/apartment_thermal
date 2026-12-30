"""Config and options flows for the apartment thermal controller.

Both flows share two steps: ``rooms`` (names and entities) and ``model``
(thermal parameters, furnace timing, room connections and presets). All
parsing and default computation lives in :mod:`.form`; this module only
builds the selector schemas and drives the Home Assistant flow machinery.
"""

from __future__ import annotations

import voluptuous as vol

from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.data_entry_flow import FlowResult
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers.selector import (
    AreaSelector,
    AreaSelectorConfig,
    BooleanSelector,
    EntitySelector,
    EntitySelectorConfig,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    ObjectSelector,
    ObjectSelectorConfig,
    TextSelector,
    TextSelectorConfig,
)

from . import form
from .const import DOMAIN


def _required(key: str, default):
    """Required key; omit the default when the stored value is empty."""
    if default in ("", None, []):
        return vol.Required(key)
    return vol.Required(key, default=default)


def _number(minimum: float, maximum: float, step: float | str = "any", unit: str | None = None) -> NumberSelector:
    config: dict = {"min": minimum, "max": maximum, "step": step, "mode": NumberSelectorMode.BOX}
    if unit is not None:
        config["unit_of_measurement"] = unit
    return NumberSelector(NumberSelectorConfig(**config))


def rooms_schema(defaults: dict) -> vol.Schema:
    """Room areas plus the entity pickers for sensors, valves and furnace."""
    return vol.Schema({
        _required("rooms", defaults["rooms"]): AreaSelector(AreaSelectorConfig(multiple=True, reorder=True)),
        _required("thermometers", defaults["thermometers"]): EntitySelector(
            EntitySelectorConfig(domain="sensor", device_class="temperature", multiple=True, reorder=True)
        ),
        _required("valves", defaults["valves"]): EntitySelector(
            EntitySelectorConfig(domain="number", multiple=True, reorder=True)
        ),
        _required("outside", defaults["outside"]): EntitySelector(
            EntitySelectorConfig(domain="sensor", device_class="temperature")
        ),
        _required("furnace", defaults["furnace"]): EntitySelector(EntitySelectorConfig(domain="switch")),
    })


def _connections_selector(rooms: dict) -> ObjectSelector:
    options = [{"value": area, "label": name}
               for area, name in zip(rooms["areas"], rooms["names"], strict=True)]
    room_select = {"select": {"options": options, "mode": "dropdown"}}
    return ObjectSelector(ObjectSelectorConfig(
        multiple=True,
        label_field="room_a",
        description_field="connection",
        fields={
            "room_a": {"selector": room_select, "required": True, "label": "Room A"},
            "room_b": {"selector": room_select, "required": True, "label": "Room B"},
            "connection": {
                "selector": {"select": {
                    "options": list(form.CONNECTION_TYPES),
                    "mode": "dropdown",
                    "translation_key": "connection_type",
                }},
                "required": True,
                "default": "wall",
                "label": "Connection type (wall or door)",
            },
        },
    ))


def model_schema(defaults: dict, rooms: dict) -> vol.Schema:
    """Thermal model, controller tuning, furnace timing, connections, presets."""
    names = rooms["names"]
    schema: dict = {
        vol.Required("resistances", default=defaults["resistances"]): TextSelector(TextSelectorConfig(multiple=True)),
        vol.Required("capacitances", default=defaults["capacitances"]): TextSelector(TextSelectorConfig(multiple=True)),
        vol.Required("radiator_resistance", default=defaults["radiator_resistance"]): _number(0.001, 1e6),
        vol.Required("radiator_capacitance", default=defaults["radiator_capacitance"]): _number(0.001, 1e6),
        vol.Required("wall_resistance", default=defaults["wall_resistance"]): _number(0.001, 1e6),
        vol.Required("door_factor", default=defaults["door_factor"]): _number(0.001, 0.999),
        vol.Required("damping", default=defaults["damping"]): _number(0.001, 0.999),
        vol.Required("frequency", default=defaults["frequency"]): _number(0.001, 10, unit="rad/h"),
        vol.Required("sample_seconds", default=defaults["sample_seconds"]): _number(1, 3600, 1, "s"),
        vol.Required("rounding_increment", default=defaults["rounding_increment"]): _number(0, 100, 1, "%"),
        vol.Required("threshold", default=defaults["threshold"]): _number(0, 100 * len(names), unit="%"),
        vol.Required("min_on_minutes", default=defaults["min_on_minutes"]): _number(0, 1440, unit="min"),
        vol.Required("max_on_minutes", default=defaults["max_on_minutes"]): _number(0, 1440, unit="min"),
        vol.Required("min_off_minutes", default=defaults["min_off_minutes"]): _number(0, 1440, unit="min"),
        vol.Required("reduce_valve_actuation", default=defaults["reduce_valve_actuation"]): BooleanSelector(),
    }
    if len(names) >= 2:
        schema[vol.Optional("connections", default=defaults["connections"])] = _connections_selector(rooms)
    schema[vol.Required("preset_targets", default=defaults["preset_targets"])] = TextSelector()
    return vol.Schema(schema)


class _ThermalStepsMixin:
    """Shared two-step form logic for the config and options flows."""

    _rooms: dict | None = None

    def _stored(self) -> dict:
        raise NotImplementedError

    async def _finish(self, settings: dict) -> FlowResult:
        raise NotImplementedError

    def _show(self, step_id: str, schema: vol.Schema, user_input=None, error: str | None = None) -> FlowResult:
        if user_input is not None:
            schema = self.add_suggested_values_to_schema(schema, user_input)
        return self.async_show_form(
            step_id=step_id,
            data_schema=schema,
            errors={"base": "invalid"} if error else None,
            description_placeholders={"error": error or ""},
        )

    async def async_step_rooms(self, user_input=None) -> FlowResult:
        schema = rooms_schema(form.rooms_defaults(self._stored()))
        if user_input is None:
            return self._show("rooms", schema)
        area_names = {area.id: area.name for area in ar.async_get(self.hass).async_list_areas()}
        try:
            self._rooms = form.parse_rooms_step(user_input, area_names)
        except (TypeError, ValueError, KeyError) as err:
            return self._show("rooms", schema, user_input, str(err))
        return await self.async_step_model()

    async def async_step_model(self, user_input=None) -> FlowResult:
        if self._rooms is None:
            return await self.async_step_rooms()
        schema = model_schema(form.model_defaults(self._stored(), self._rooms), self._rooms)
        if user_input is None:
            return self._show("model", schema)
        try:
            settings = form.parse_model_step(user_input, self._rooms)
        except (TypeError, ValueError, KeyError) as err:
            return self._show("model", schema, user_input, str(err))
        return await self._finish(settings)


class ApartmentThermalConfigFlow(_ThermalStepsMixin, config_entries.ConfigFlow, domain=DOMAIN):
    """Handle initial setup."""

    VERSION = 1

    async def async_step_user(self, user_input=None) -> FlowResult:
        await self.async_set_unique_id(DOMAIN)
        self._abort_if_unique_id_configured()
        return await self.async_step_rooms()

    def _stored(self) -> dict:
        return {}

    async def _finish(self, settings: dict) -> FlowResult:
        return self.async_create_entry(title="Apartment Thermal Control", data=settings)

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: config_entries.ConfigEntry) -> ApartmentThermalOptionsFlow:
        return ApartmentThermalOptionsFlow()


class ApartmentThermalOptionsFlow(_ThermalStepsMixin, config_entries.OptionsFlow):
    """Handle editable integration settings."""

    async def async_step_init(self, user_input=None) -> FlowResult:
        return await self.async_step_rooms()

    def _stored(self) -> dict:
        return dict(self.config_entry.data)

    async def _finish(self, settings: dict) -> FlowResult:
        self.hass.config_entries.async_update_entry(self.config_entry, data=settings)
        return self.async_create_entry(title="", data={})
