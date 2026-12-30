"""Tests for the HA-free form conversion layer."""

import importlib
from pathlib import Path
import sys
import types
import unittest


pkg_dir = Path(__file__).resolve().parents[1] / "custom_components" / "apartment_thermal"
pkg = types.ModuleType("thermal_pkg")
pkg.__path__ = [str(pkg_dir)]
sys.modules["thermal_pkg"] = pkg
form = importlib.import_module("thermal_pkg.form")

AREAS = {"living": "Living", "bedroom": "Bedroom", "kitchen": "Kitchen", "a": "A", "b": "B", "c": "C"}


def stored():
    return {
        "rooms": [
            {"area": "living", "name": "Living", "sensor": "sensor.living", "valve": "number.living",
             "resistance": 60, "capacitance": 2},
            {"area": "bedroom", "name": "Bedroom", "sensor": "sensor.bedroom", "valve": "number.bedroom",
             "resistance": 80.5, "capacitance": 1.5},
        ],
        "outside": "sensor.outside", "furnace": "switch.furnace",
        "radiator_resistance": 5, "radiator_capacitance": 0.25,
        "wall_resistance": 150, "door_factor": 0.3,
        "damping": 0.8, "frequency": 0.2, "sample_seconds": 60,
        "rounding_increment": 7, "threshold": 10, "min_on_seconds": 60,
        "max_on_seconds": 3600, "min_off_seconds": 90,
        "reduce_valve_actuation": True,
        "connections": [["none", "door"], ["door", "none"]],
        "presets": [{"name": name, "targets": [20 + i, 18 + i]}
                    for i, name in enumerate(("home", "eco", "away", "sleep", "comfort"))],
    }


def rooms_input(areas, sensors, valves):
    return {"rooms": areas, "thermometers": sensors, "valves": valves,
            "outside": "sensor.outside", "furnace": "switch.furnace"}


def parse_rooms(areas, sensors, valves):
    return form.parse_rooms_step(rooms_input(areas, sensors, valves), AREAS)


def model_input(count, **overrides):
    values = {
        "resistances": ["60"] * count, "capacitances": ["2"] * count,
        "radiator_resistance": 5.0, "radiator_capacitance": 0.25, "wall_resistance": 150.0,
        "door_factor": 0.3, "damping": 0.8, "frequency": 0.2, "sample_seconds": 60.0,
        "rounding_increment": 0.0, "threshold": 10.0, "min_on_minutes": 1.0,
        "max_on_minutes": 60.0, "min_off_minutes": 1.0, "reduce_valve_actuation": True,
        "connections": [], "preset_targets": "21,19,17,18,22" if count == 1 else
        ";".join(",".join(["20"] * count) for _ in range(5)),
    }
    values.update(overrides)
    return values


class PairsMatrixTests(unittest.TestCase):
    names = ["A", "B", "C"]

    def test_round_trip(self):
        pairs = [{"room_a": "A", "room_b": "B", "connection": "wall"},
                 {"room_a": "B", "room_b": "C", "connection": "door"}]
        matrix = form.matrix_from_pairs(pairs, self.names)
        self.assertEqual(matrix, [["none", "wall", "none"],
                                  ["wall", "none", "door"],
                                  ["none", "door", "none"]])
        self.assertEqual(form.pairs_from_matrix(matrix, self.names), pairs)

    def test_reversed_pair_is_symmetric(self):
        matrix = form.matrix_from_pairs([{"room_a": "C", "room_b": "A", "connection": "wall"}], self.names)
        self.assertEqual(matrix[0][2], "wall")
        self.assertEqual(matrix[2][0], "wall")

    def test_self_connection_rejected(self):
        with self.assertRaises(ValueError):
            form.matrix_from_pairs([{"room_a": "A", "room_b": "A", "connection": "wall"}], self.names)

    def test_conflicting_duplicate_rejected_identical_accepted(self):
        same = [{"room_a": "A", "room_b": "B", "connection": "wall"}] * 2
        self.assertEqual(form.matrix_from_pairs(same, self.names)[0][1], "wall")
        conflicting = [{"room_a": "A", "room_b": "B", "connection": "wall"},
                       {"room_a": "B", "room_b": "A", "connection": "door"}]
        with self.assertRaises(ValueError):
            form.matrix_from_pairs(conflicting, self.names)

    def test_unknown_room_and_type_rejected(self):
        with self.assertRaises(ValueError):
            form.matrix_from_pairs([{"room_a": "A", "room_b": "Z", "connection": "wall"}], self.names)
        with self.assertRaises(ValueError):
            form.matrix_from_pairs([{"room_a": "A", "room_b": "B", "connection": "window"}], self.names)

    def test_empty_and_none_pairs(self):
        self.assertEqual(form.matrix_from_pairs([], ["A"]), [["none"]])
        self.assertEqual(form.matrix_from_pairs(None, self.names), [["none"] * 3] * 3)
        with_none = form.matrix_from_pairs([{"room_a": "A", "room_b": "B", "connection": "none"}], self.names)
        self.assertEqual(with_none[0][1], "none")


class ConversionTests(unittest.TestCase):
    def test_minutes(self):
        self.assertEqual(form.minutes_from_seconds(3600), 60)
        self.assertIsInstance(form.minutes_from_seconds(3600), int)
        self.assertEqual(form.minutes_from_seconds(90), 1.5)
        self.assertEqual(form.seconds_from_minutes(1.5), 90)
        self.assertEqual(form.seconds_from_minutes(60.0), 3600)
        with self.assertRaises(ValueError):
            form.seconds_from_minutes(-1)
        with self.assertRaises(ValueError):
            form.seconds_from_minutes("abc")

    def test_integer_coercion(self):
        self.assertEqual(form.integer_value(7.0, "x"), 7)
        self.assertIsInstance(form.integer_value(7.0, "x"), int)
        with self.assertRaises(ValueError):
            form.integer_value(7.5, "x")

    def test_number_text(self):
        self.assertEqual(form.number_text(60.0), "60")
        self.assertEqual(form.number_text(0.25), "0.25")

    def test_float_list(self):
        self.assertEqual(form.parse_float_list(["60", " 80.5 "], "R", 2), [60.0, 80.5])
        with self.assertRaises(ValueError):
            form.parse_float_list(["60"], "R", 2)
        with self.assertRaises(ValueError):
            form.parse_float_list(["60", "abc"], "R", 2)


class StepParsingTests(unittest.TestCase):
    def test_rooms_step_resolves_area_names(self):
        rooms = parse_rooms(["living", "bedroom"], ["sensor.a", "sensor.b"], ["number.a", "number.b"])
        self.assertEqual(rooms["areas"], ["living", "bedroom"])
        self.assertEqual(rooms["names"], ["Living", "Bedroom"])

    def test_unknown_or_duplicate_area_rejected(self):
        with self.assertRaises(ValueError):
            parse_rooms(["living", "garage"], ["sensor.a", "sensor.b"], ["number.a", "number.b"])
        with self.assertRaises(ValueError):
            parse_rooms(["living", "living"], ["sensor.a", "sensor.b"], ["number.a", "number.b"])
        with self.assertRaises(ValueError):
            parse_rooms([], [], [])

    def test_mismatched_room_lists_raise(self):
        with self.assertRaises(ValueError):
            parse_rooms(["a", "b"], ["sensor.a"], ["number.a", "number.b"])
        with self.assertRaises(ValueError):
            parse_rooms(["a"], ["sensor.outside"], ["number.a"])

    def test_mismatched_model_lists_raise(self):
        rooms = parse_rooms(["a", "b"], ["sensor.a", "sensor.b"], ["number.a", "number.b"])
        with self.assertRaises(ValueError):
            form.parse_model_step(model_input(2, resistances=["60"]), rooms)

    def test_model_step_converts_units_and_types(self):
        rooms = parse_rooms(["a", "b"], ["sensor.a", "sensor.b"], ["number.a", "number.b"])
        user_input = model_input(2, rounding_increment=7.0, min_off_minutes=1.5,
                                 connections=[{"room_a": "a", "room_b": "b", "connection": "door"}])
        settings = form.parse_model_step(user_input, rooms)
        self.assertEqual(settings["rooms"][0]["area"], "a")
        self.assertEqual(settings["rooms"][0]["name"], "A")
        self.assertEqual(settings["min_on_seconds"], 60)
        self.assertEqual(settings["max_on_seconds"], 3600)
        self.assertEqual(settings["min_off_seconds"], 90)
        self.assertEqual(settings["rounding_increment"], 7)
        self.assertIsInstance(settings["rounding_increment"], int)
        self.assertIsInstance(settings["sample_seconds"], int)
        self.assertEqual(settings["connections"], [["none", "door"], ["door", "none"]])
        self.assertEqual([preset["name"] for preset in settings["presets"]],
                         ["home", "eco", "away", "sleep", "comfort"])
        with self.assertRaises(ValueError):
            form.parse_model_step(model_input(2, rounding_increment=7.5), rooms)
        with self.assertRaises(ValueError):
            form.parse_model_step(model_input(2, max_on_minutes=0.5), rooms)
        with self.assertRaises(ValueError):
            form.parse_model_step(model_input(2, connections=[
                {"room_a": "A", "room_b": "B", "connection": "wall"}]), rooms)

    def test_single_room_preset_shorthand(self):
        rooms = parse_rooms(["a"], ["sensor.a"], ["number.a"])
        settings = form.parse_model_step(model_input(1), rooms)
        self.assertEqual([preset["targets"] for preset in settings["presets"]],
                         [[21.0], [19.0], [17.0], [18.0], [22.0]])


class DefaultsTests(unittest.TestCase):
    def test_empty_defaults(self):
        rooms_form = form.rooms_defaults({})
        self.assertEqual(rooms_form["rooms"], [])
        self.assertEqual(rooms_form["thermometers"], [])
        rooms = parse_rooms(["living"], ["sensor.a"], ["number.a"])
        model = form.model_defaults({}, rooms)
        self.assertEqual(model["resistances"], ["60"])
        self.assertEqual(model["capacitances"], ["2"])
        self.assertEqual(model["preset_targets"], "21;19;17;18;22")
        self.assertEqual(model["min_on_minutes"], 1)
        self.assertEqual(model["max_on_minutes"], 60)
        self.assertEqual(model["connections"], [])

    def test_full_round_trip(self):
        data = stored()
        rooms_form = form.rooms_defaults(data)
        self.assertEqual(rooms_form["rooms"], ["living", "bedroom"])
        rooms = form.parse_rooms_step(rooms_form, AREAS)
        model_form = form.model_defaults(data, rooms)
        self.assertEqual(model_form["min_off_minutes"], 1.5)
        self.assertEqual(model_form["connections"],
                         [{"room_a": "living", "room_b": "bedroom", "connection": "door"}])
        settings = form.parse_model_step(model_form, rooms)
        expected = stored()
        for room in expected["rooms"]:
            room["resistance"] = float(room["resistance"])
            room["capacitance"] = float(room["capacitance"])
        for key in ("radiator_resistance", "radiator_capacitance", "wall_resistance", "threshold"):
            expected[key] = float(expected[key])
        for preset in expected["presets"]:
            preset["targets"] = [float(value) for value in preset["targets"]]
        self.assertEqual(settings, expected)
        self.assertIsInstance(settings["rounding_increment"], int)
        self.assertIsInstance(settings["min_off_seconds"], int)

    def test_defaults_realign_when_rooms_change(self):
        data = stored()
        rooms = parse_rooms(["bedroom", "kitchen"], ["sensor.b", "sensor.k"], ["number.b", "number.k"])
        model = form.model_defaults(data, rooms)
        self.assertEqual(model["resistances"], ["80.5", "60"])
        self.assertEqual(model["capacitances"], ["1.5", "2"])
        self.assertEqual(model["connections"], [])
        self.assertEqual(model["preset_targets"], "18,21;19,19;20,17;21,18;22,22")

    def test_legacy_entry_without_areas_aligns_by_name(self):
        data = stored()
        for room in data["rooms"]:
            del room["area"]
        self.assertEqual(form.rooms_defaults(data)["rooms"], [])
        rooms = parse_rooms(["bedroom", "living"], ["sensor.b", "sensor.l"], ["number.b", "number.l"])
        model = form.model_defaults(data, rooms)
        self.assertEqual(model["resistances"], ["80.5", "60"])
        # Pairs keep the stored room order; the matrix is symmetric either way.
        self.assertEqual(model["connections"],
                         [{"room_a": "living", "room_b": "bedroom", "connection": "door"}])
        self.assertEqual(model["preset_targets"], "18,20;19,21;20,22;21,23;22,24")


if __name__ == "__main__":
    unittest.main()
