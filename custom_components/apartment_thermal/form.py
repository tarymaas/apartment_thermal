"""Conversion between config-flow form values and stored settings.

This module has no Home Assistant dependency so it can be unit tested on its
own. The config flow only builds selector schemas and delegates all parsing
and default computation to the functions here.
"""

from __future__ import annotations

import math

from .const import DEFAULT_TARGETS, MAX_ROOMS, PRESETS
from .settings import validate_settings

CONNECTION_TYPES = ("none", "wall", "door")
DEFAULT_RESISTANCE = 60.0
DEFAULT_CAPACITANCE = 2.0
MINUTE_KEYS = {
    "min_on_minutes": "min_on_seconds",
    "max_on_minutes": "max_on_seconds",
    "min_off_minutes": "min_off_seconds",
}
SCALAR_DEFAULTS = {
    "radiator_resistance": 5.0,
    "radiator_capacitance": 0.25,
    "wall_resistance": 150.0,
    "door_factor": 0.3,
    "damping": 0.8,
    "frequency": 0.2,
    "sample_seconds": 60,
    "rounding_increment": 0,
    "threshold": 10.0,
    "min_on_seconds": 60,
    "max_on_seconds": 3600,
    "min_off_seconds": 60,
    "reduce_valve_actuation": True,
}


def _number(value, label) -> float:
    if isinstance(value, bool):
        raise ValueError(f"{label} must be a number")
    try:
        number = float(value)
    except (TypeError, ValueError) as err:
        raise ValueError(f"{label} must be a number") from err
    if not math.isfinite(number):
        raise ValueError(f"{label} must be finite")
    return number


def minutes_from_seconds(seconds) -> int | float:
    """Return whole minutes when possible, otherwise fractional minutes."""
    minutes = float(seconds) / 60.0
    return int(minutes) if minutes.is_integer() else minutes


def seconds_from_minutes(minutes, label="Time") -> int:
    """Convert a minute value from the form to whole seconds."""
    value = _number(minutes, label)
    if value < 0:
        raise ValueError(f"{label} must not be negative")
    return int(round(value * 60.0))


def number_text(value) -> str:
    """Render a number for a text list without a trailing '.0'."""
    number = float(value)
    return str(int(number)) if number.is_integer() else repr(number)


def integer_value(value, label) -> int:
    """Coerce a form number (selectors return floats) to an integer."""
    number = _number(value, label)
    if not number.is_integer():
        raise ValueError(f"{label} must be a whole number")
    return int(number)


def parse_float_list(values, label, count) -> list[float]:
    """Parse one text entry per room into floats."""
    if isinstance(values, str):
        values = values.split(",")
    if not isinstance(values, (list, tuple)):
        raise ValueError(f"{label} must be a list with one entry per room")
    items = [str(item).strip() for item in values if str(item).strip()]
    if len(items) != count:
        raise ValueError(f"Enter exactly one {label.lower()} per room ({count} expected, {len(items)} given)")
    return [_number(item, label) for item in items]


def pairs_from_matrix(matrix, names) -> list[dict]:
    """Return the upper-triangle non-'none' connections as room pairs."""
    pairs = []
    for i, row in enumerate(matrix):
        for j in range(i + 1, len(row)):
            if row[j] != "none" and i < len(names) and j < len(names):
                pairs.append({"room_a": names[i], "room_b": names[j], "connection": row[j]})
    return pairs


def matrix_from_pairs(pairs, names) -> list[list[str]]:
    """Build the symmetric connection matrix from room-pair entries."""
    count = len(names)
    index = {name: i for i, name in enumerate(names)}
    matrix = [["none"] * count for _ in range(count)]
    if pairs is None:
        pairs = []
    if not isinstance(pairs, (list, tuple)):
        raise ValueError("Room connections must be a list")
    for pair in pairs:
        if not isinstance(pair, dict):
            raise ValueError("Each room connection must name two rooms and a connection type")
        try:
            room_a, room_b = pair["room_a"], pair["room_b"]
        except KeyError as err:
            raise ValueError("Each room connection must name two rooms") from err
        connection = pair.get("connection", "wall")
        if room_a not in index or room_b not in index:
            unknown = room_a if room_a not in index else room_b
            raise ValueError(f"Unknown room in connection: {unknown}")
        if room_a == room_b:
            raise ValueError(f"A room cannot be connected to itself ({room_a})")
        if connection not in CONNECTION_TYPES:
            raise ValueError(f"Connection type must be one of {', '.join(CONNECTION_TYPES)}")
        i, j = index[room_a], index[room_b]
        existing = matrix[i][j]
        if existing != "none" and existing != connection:
            raise ValueError(f"Conflicting connection types for {room_a} and {room_b}")
        matrix[i][j] = matrix[j][i] = connection
    return matrix


def preset_text(presets) -> str:
    """Render presets as 'a,b;c,d;...' with one preset per semicolon group."""
    return ";".join(",".join(number_text(value) for value in preset["targets"]) for preset in presets)


def parse_presets(text, count) -> list[dict]:
    """Parse preset targets text; see preset_text for the format."""
    if not isinstance(text, str):
        raise ValueError("Preset targets must be text")
    groups = [group.strip().split(",") for group in text.split(";") if group.strip()]
    if len(groups) == 1:
        values = [value.strip() for value in groups[0]]
        if count == 1 and len(values) == len(PRESETS):
            groups = [[value] for value in values]
        else:
            groups = [values[:] for _ in PRESETS]
    if len(groups) != len(PRESETS):
        raise ValueError(f"Enter exactly {len(PRESETS)} presets separated by semicolons")
    presets = []
    for name, values in zip(PRESETS, groups, strict=True):
        values = [value.strip() for value in values if value.strip()]
        if len(values) != count:
            raise ValueError(f"Preset '{name}' must contain one target per room")
        presets.append({"name": name, "targets": [_number(value, "Target temperature") for value in values]})
    return presets


def _string_list(values, label) -> list[str]:
    if isinstance(values, str):
        values = values.split(",")
    if values is None:
        values = []
    if not isinstance(values, (list, tuple)):
        raise ValueError(f"{label} must be a list")
    return [str(value).strip() for value in values if str(value).strip()]


def parse_rooms_step(user_input) -> dict:
    """Validate the room step and return aligned room data."""
    names = _string_list(user_input.get("room_names"), "Room names")
    sensors = _string_list(user_input.get("thermometers"), "Thermometers")
    valves = _string_list(user_input.get("valves"), "Valves")
    if not names:
        raise ValueError("Enter at least one room name")
    if len(names) > MAX_ROOMS:
        raise ValueError(f"Choose at most {MAX_ROOMS} rooms")
    if len(names) != len(sensors) or len(names) != len(valves):
        raise ValueError(
            "Enter one room name, thermometer and valve per room "
            f"({len(names)} names, {len(sensors)} thermometers, {len(valves)} valves)"
        )
    if len({name.casefold() for name in names}) != len(names):
        raise ValueError("Room names must be unique")
    if len(set(sensors)) != len(sensors) or len(set(valves)) != len(valves):
        raise ValueError("Room thermometers and valves must not be repeated")
    outside = str(user_input.get("outside") or "").strip()
    furnace = str(user_input.get("furnace") or "").strip()
    if not outside:
        raise ValueError("Choose an outside thermometer")
    if not furnace:
        raise ValueError("Choose a furnace switch")
    if outside in sensors:
        raise ValueError("Outside thermometer must differ from room thermometers")
    return {"names": names, "sensors": sensors, "valves": valves, "outside": outside, "furnace": furnace}


def parse_model_step(user_input, rooms) -> dict:
    """Combine the room step with the model step into validated settings."""
    names = rooms["names"]
    count = len(names)
    resistances = parse_float_list(user_input.get("resistances"), "Room resistance", count)
    capacitances = parse_float_list(user_input.get("capacitances"), "Room capacitance", count)

    settings = {
        "rooms": [
            {"name": name, "sensor": sensor, "valve": valve,
             "resistance": resistance, "capacitance": capacitance}
            for name, sensor, valve, resistance, capacitance in
            zip(names, rooms["sensors"], rooms["valves"], resistances, capacitances, strict=True)
        ],
        "outside": rooms["outside"],
        "furnace": rooms["furnace"],
        "radiator_resistance": _number(user_input.get("radiator_resistance"), "Radiator resistance"),
        "radiator_capacitance": _number(user_input.get("radiator_capacitance"), "Radiator capacitance"),
        "wall_resistance": _number(user_input.get("wall_resistance"), "Wall resistance"),
        "door_factor": _number(user_input.get("door_factor"), "Door factor"),
        "damping": _number(user_input.get("damping"), "Damping ratio"),
        "frequency": _number(user_input.get("frequency"), "Natural frequency"),
        "sample_seconds": integer_value(user_input.get("sample_seconds"), "Sample time"),
        "rounding_increment": integer_value(user_input.get("rounding_increment"), "Valve rounding step"),
        "threshold": _number(user_input.get("threshold"), "Summed demand threshold"),
        "min_on_seconds": seconds_from_minutes(user_input.get("min_on_minutes"), "Minimum on time"),
        "max_on_seconds": seconds_from_minutes(user_input.get("max_on_minutes"), "Maximum on time"),
        "min_off_seconds": seconds_from_minutes(user_input.get("min_off_minutes"), "Minimum off time"),
        "reduce_valve_actuation": bool(user_input.get("reduce_valve_actuation", True)),
        "connections": matrix_from_pairs(user_input.get("connections") or [], names),
        "presets": parse_presets(user_input.get("preset_targets", ""), count),
    }
    validate_settings(settings)
    return settings


def rooms_defaults(data) -> dict:
    """Form defaults for the room step from stored settings (or empty)."""
    rooms = data.get("rooms", [])
    return {
        "room_names": [room["name"] for room in rooms] or ["Living room"],
        "thermometers": [room["sensor"] for room in rooms],
        "valves": [room["valve"] for room in rooms],
        "outside": data.get("outside", ""),
        "furnace": data.get("furnace", ""),
    }


def model_defaults(data, names) -> dict:
    """Form defaults for the model step, aligned to the current room names.

    Per-room values are matched by room name so that renaming, adding or
    removing rooms in the first step never produces misaligned lists.
    """
    stored_rooms = {room["name"].casefold(): room for room in data.get("rooms", [])}
    stored_names = [room["name"] for room in data.get("rooms", [])]

    def per_room(key, fallback):
        values = []
        for name in names:
            room = stored_rooms.get(name.casefold())
            values.append(room[key] if room is not None else fallback)
        return values

    stored_presets = data.get("presets") or []
    preset_by_name = {preset["name"]: preset for preset in stored_presets}
    presets = []
    for index, preset_name in enumerate(PRESETS):
        stored = preset_by_name.get(preset_name)
        targets = []
        for name in names:
            value = DEFAULT_TARGETS[index]
            if stored is not None and name.casefold() in stored_rooms:
                position = stored_names.index(stored_rooms[name.casefold()]["name"])
                if position < len(stored["targets"]):
                    value = stored["targets"][position]
            targets.append(value)
        presets.append({"name": preset_name, "targets": targets})

    valid = set(names)
    pairs = [pair for pair in pairs_from_matrix(data.get("connections", []), stored_names)
             if pair["room_a"] in valid and pair["room_b"] in valid]

    defaults = {
        "resistances": [number_text(value) for value in per_room("resistance", DEFAULT_RESISTANCE)],
        "capacitances": [number_text(value) for value in per_room("capacitance", DEFAULT_CAPACITANCE)],
        "connections": pairs,
        "preset_targets": preset_text(presets),
    }
    for key, fallback in SCALAR_DEFAULTS.items():
        if key in MINUTE_KEYS.values():
            continue
        defaults[key] = data.get(key, fallback)
    for form_key, stored_key in MINUTE_KEYS.items():
        defaults[form_key] = minutes_from_seconds(data.get(stored_key, SCALAR_DEFAULTS[stored_key]))
    return defaults
