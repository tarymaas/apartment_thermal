"""Validation for the proposed multi-room controller configuration."""

import math


def _finite(value, label, low, high):
    if isinstance(value, bool):
        raise ValueError(f"{label} must be a number")
    try:
        number = float(value)
    except (TypeError, ValueError) as err:
        raise ValueError(f"{label} must be a number") from err
    if not math.isfinite(number) or not low <= number <= high:
        raise ValueError(f"{label} must be between {low} and {high}")
    return number


def _integer(value, label, low, high):
    number = _finite(value, label, low, high)
    if not number.is_integer():
        raise ValueError(f"{label} must be an integer")
    return int(number)


def _entity(value, domain, label):
    if not isinstance(value, str) or not value.startswith(domain + ".") or len(value) <= len(domain) + 1:
        raise ValueError(f"{label} must be a {domain} entity ID")
    return value


def validate_settings(settings):
    """Validate structural and numerical settings independently of HA."""
    rooms = settings["rooms"]
    if not isinstance(rooms, list) or not 1 <= len(rooms) <= 8:
        raise ValueError("Choose between one and eight rooms")
    sensors, valves, names = set(), set(), set()
    for room in rooms:
        name = room["name"]
        if not isinstance(name, str) or not name.strip() or name.strip().casefold() in names:
            raise ValueError("Room names must be nonempty and unique")
        names.add(name.strip().casefold())
        sensor = _entity(room["sensor"], "sensor", "Room thermometer")
        valve = _entity(room["valve"], "number", "Valve")
        if sensor in sensors or valve in valves:
            raise ValueError("Room sensors and valves must not be repeated")
        sensors.add(sensor)
        valves.add(valve)
        _finite(room["resistance"], "Room resistance", 0.001, 1e6)
        _finite(room["capacitance"], "Room capacitance", 0.001, 1e6)
    outside = _entity(settings["outside"], "sensor", "Outside thermometer")
    if outside in sensors:
        raise ValueError("Outside thermometer must differ from room thermometers")
    _entity(settings["furnace"], "switch", "Furnace")

    for key in ("radiator_resistance", "radiator_capacitance", "wall_resistance"):
        _finite(settings[key], key, 0.001, 1e6)
    _finite(settings["door_factor"], "Door factor", 0.001, 0.999)
    _finite(settings["damping"], "Damping ratio", 0.001, 0.999)
    _finite(settings["frequency"], "Natural frequency", 0.001, 10)
    _integer(settings["sample_seconds"], "Sample time", 1, 3600)
    _integer(settings["rounding_increment"], "Rounding increment", 0, 100)
    _finite(settings["threshold"], "Summed demand threshold", 0, 100 * len(rooms))
    minimum_on = _integer(settings["min_on_seconds"], "Minimum on time", 0, 86400)
    maximum_on = _integer(settings["max_on_seconds"], "Maximum on time", 1, 86400)
    _integer(settings["min_off_seconds"], "Minimum off time", 0, 86400)
    if maximum_on < minimum_on:
        raise ValueError("Maximum on time must not be less than minimum on time")
    if not isinstance(settings["reduce_valve_actuation"], bool):
        raise ValueError("Reduce valve actuation must be a boolean")

    graph = settings["connections"]
    if not isinstance(graph, list) or len(graph) != len(rooms) or any(
        not isinstance(row, list) or len(row) != len(rooms) for row in graph
    ):
        raise ValueError("Connection matrix must be square and match the room count")
    for i, row in enumerate(graph):
        for j, connection in enumerate(row):
            if connection not in ("none", "wall", "door") or connection != graph[j][i]:
                raise ValueError("Room connections must be symmetric and valid")
            if i == j and connection != "none":
                raise ValueError("A room cannot be connected to itself")

    presets = settings["presets"]
    if not isinstance(presets, list) or len(presets) != 5:
        raise ValueError("Exactly five presets are required")
    preset_names = set()
    for preset in presets:
        name, targets = preset["name"], preset["targets"]
        if not isinstance(name, str) or not name.strip() or name.strip().casefold() in preset_names:
            raise ValueError("Preset names must be nonempty and unique")
        preset_names.add(name.strip().casefold())
        if not isinstance(targets, list) or len(targets) != len(rooms):
            raise ValueError("Each preset must have one target per room")
        for target in targets:
            _finite(target, "Target temperature in Celsius", 5, 35)
