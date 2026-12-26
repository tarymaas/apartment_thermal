"""Config and options flows for the apartment thermal controller."""

from __future__ import annotations

import voluptuous as vol

from homeassistant import config_entries
from homeassistant.data_entry_flow import FlowResult

from .const import DOMAIN
from .settings import validate_settings


def _split_entities(value: str, domain: str) -> list[str]:
    return [item.strip() for item in value.split(",") if item.strip().startswith(domain + ".")]


def _base_schema(data: dict) -> vol.Schema:
    rooms = data.get("rooms", [])
    names = ",".join(room["name"] for room in rooms)
    sensors = ",".join(room["sensor"] for room in rooms)
    valves = ",".join(room["valve"] for room in rooms)
    resistances = ",".join(str(room["resistance"]) for room in rooms)
    capacitances = ",".join(str(room["capacitance"]) for room in rooms)
    graph = ";".join(",".join(row) for row in data.get("connections", [["none"]]))
    preset_text = ";".join(",".join(str(value) for value in preset["targets"])
                           for preset in data.get("presets", []))

    return vol.Schema({
        vol.Required("room_names", default=names or "Living room"): str,
        vol.Required("thermometers", default=sensors): str,
        vol.Required("valves", default=valves): str,
        vol.Required("outside", default=data.get("outside", "sensor.outside")): str,
        vol.Required("furnace", default=data.get("furnace", "switch.furnace")): str,
        vol.Required("resistances", default=resistances or "60"): str,
        vol.Required("capacitances", default=capacitances or "2"): str,
        vol.Required("radiator_resistance", default=data.get("radiator_resistance", 5)): vol.Coerce(float),
        vol.Required("radiator_capacitance", default=data.get("radiator_capacitance", 0.25)): vol.Coerce(float),
        vol.Required("wall_resistance", default=data.get("wall_resistance", 150)): vol.Coerce(float),
        vol.Required("door_factor", default=data.get("door_factor", 0.3)): vol.Coerce(float),
        vol.Required("damping", default=data.get("damping", 0.8)): vol.Coerce(float),
        vol.Required("frequency", default=data.get("frequency", 0.2)): vol.Coerce(float),
        vol.Required("sample_seconds", default=data.get("sample_seconds", 60)): vol.Coerce(int),
        vol.Required("rounding_increment", default=data.get("rounding_increment", 0)): vol.Coerce(int),
        vol.Required("threshold", default=data.get("threshold", 10)): vol.Coerce(float),
        vol.Required("min_on_seconds", default=data.get("min_on_seconds", 60)): vol.Coerce(int),
        vol.Required("max_on_seconds", default=data.get("max_on_seconds", 3600)): vol.Coerce(int),
        vol.Required("min_off_seconds", default=data.get("min_off_seconds", 60)): vol.Coerce(int),
        vol.Required("reduce_valve_actuation", default=data.get("reduce_valve_actuation", True)): bool,
        vol.Required("connections", default=graph or "none"): str,
        vol.Required("preset_targets", default=preset_text or "21,19,17,18,22"): str,
    })


def _settings_from_form(user_input: dict) -> dict:
    names = [value.strip() for value in user_input["room_names"].split(",") if value.strip()]
    sensors = _split_entities(user_input["thermometers"], "sensor")
    valves = _split_entities(user_input["valves"], "number")
    resistances = [float(value) for value in user_input["resistances"].split(",")]
    capacitances = [float(value) for value in user_input["capacitances"].split(",")]
    count = len(names)
    if count != len(sensors) or count != len(valves):
        raise ValueError("Enter one room name, thermometer and valve per room")
    if len(resistances) != count or len(capacitances) != count:
        raise ValueError("Enter one resistance and capacitance per room")

    graph_rows = [row.strip().split(",") for row in user_input["connections"].split(";")]
    if len(graph_rows) == 1 and len(graph_rows[0]) == 1 and count > 1:
        graph_rows = [["none"] * count for _ in range(count)]
    if len(graph_rows) != count or any(len(row) != count for row in graph_rows):
        raise ValueError("The connection matrix must contain exactly one row per room")

    preset_names = ("home", "eco", "away", "sleep", "comfort")
    preset_parts = [row.strip().split(",") for row in user_input["preset_targets"].split(";")]
    if len(preset_parts) == 1:
        values = [value.strip() for value in preset_parts[0]]
        if count == 1 and len(values) == 5:
            preset_parts = [[value] for value in values]
        else:
            preset_parts = [values[:] for _ in range(5)]
    if len(preset_parts) != 5:
        raise ValueError("Enter exactly five presets")
    presets = []
    for name, values in zip(preset_names, preset_parts, strict=True):
        if len(values) != count:
            raise ValueError("Each preset must contain one target per room")
        presets.append({"name": name, "targets": [float(value) for value in values]})

    settings = {
        "rooms": [
            {"name": name, "sensor": sensor, "valve": valve,
             "resistance": resistance, "capacitance": capacitance}
            for name, sensor, valve, resistance, capacitance in
            zip(names, sensors, valves, resistances, capacitances, strict=True)
        ],
        "outside": user_input["outside"],
        "furnace": user_input["furnace"],
        "radiator_resistance": user_input["radiator_resistance"],
        "radiator_capacitance": user_input["radiator_capacitance"],
        "wall_resistance": user_input["wall_resistance"],
        "door_factor": user_input["door_factor"],
        "damping": user_input["damping"],
        "frequency": user_input["frequency"],
        "sample_seconds": user_input["sample_seconds"],
        "rounding_increment": user_input["rounding_increment"],
        "threshold": user_input["threshold"],
        "min_on_seconds": user_input["min_on_seconds"],
        "max_on_seconds": user_input["max_on_seconds"],
        "min_off_seconds": user_input["min_off_seconds"],
        "reduce_valve_actuation": user_input["reduce_valve_actuation"],
        "connections": graph_rows,
        "presets": presets,
    }
    validate_settings(settings)
    return settings


class ApartmentThermalConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle initial setup."""

    async def async_step_user(self, user_input=None) -> FlowResult:
        if user_input is not None:
            try:
                settings = _settings_from_form(user_input)
            except (TypeError, ValueError) as err:
                return self.async_show_form(
                    step_id="user",
                    data_schema=_base_schema({}),
                    errors={"base": "invalid"},
                    description_placeholders={"error": str(err)},
                )
            await self.async_set_unique_id(DOMAIN)
            self._abort_if_unique_id_configured()
            return self.async_create_entry(title="Apartment Thermal Control", data=settings)
        return self.async_show_form(step_id="user", data_schema=_base_schema({}))


class ApartmentThermalOptionsFlow(config_entries.OptionsFlow):
    """Handle editable integration settings."""

    def __init__(self, entry: config_entries.ConfigEntry) -> None:
        self.entry = entry

    async def async_step_init(self, user_input=None) -> FlowResult:
        if user_input is not None:
            try:
                settings = _settings_from_form(user_input)
            except (TypeError, ValueError) as err:
                return self.async_show_form(
                    step_id="init",
                    data_schema=_base_schema(self.entry.data),
                    errors={"base": "invalid"},
                    description_placeholders={"error": str(err)},
                )
            self.hass.config_entries.async_update_entry(self.entry, data=settings)
            return self.async_create_entry(title="", data={})
        return self.async_show_form(
            step_id="init",
            data_schema=_base_schema(self.entry.data),
        )


async def async_get_options_flow(entry: config_entries.ConfigEntry):
    return ApartmentThermalOptionsFlow(entry)
