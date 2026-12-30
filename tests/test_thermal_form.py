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


def stored():
    return {
        "rooms": [
            {"name": "Living", "sensor": "sensor.living", "valve": "number.living",
             "resistance": 60, "capacitance": 2},
            {"name": "Bedroom", "sensor": "sensor.bedroom", "valve": "number.bedroom",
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


def rooms_input(names, sensors, valves):
    return {"room_names": names, "thermometers": sensors, "valves": valves,
            "outside": "sensor.outside", "furnace": "switch.furnace"}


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
    def test_mismatched_room_lists_raise(self):
        with self.assertRaises(ValueError):
            form.parse_rooms_step(rooms_input(["A", "B"], ["sensor.a"], ["number.a", "number.b"]))
        with self.assertRaises(ValueError):
            form.parse_rooms_step(rooms_input(["A", "a"], ["sensor.a", "sensor.b"], ["number.a", "number.b"]))
        bad_outside = rooms_input(["A"], ["sensor.outside"], ["number.a"])
        with self.assertRaises(ValueError):
            form.parse_rooms_step(bad_outside)

    def test_mismatched_model_lists_raise(self):
        rooms = form.parse_rooms_step(rooms_input(["A", "B"], ["sensor.a", "sensor.b"], ["number.a", "number.b"]))
        with self.assertRaises(ValueError):
            form.parse_model_step(model_input(2, resistances=["60"]), rooms)

    def test_model_step_converts_units_and_types(self):
        rooms = form.parse_rooms_step(rooms_input(["A", "B"], ["sensor.a", "sensor.b"], ["number.a", "number.b"]))
        user_input = model_input(2, rounding_increment=7.0, min_off_minutes=1.5,
                                 connections=[{"room_a": "A", "room_b": "B", "connection": "door"}])
        settings = form.parse_model_step(user_input, rooms)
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

    def test_single_room_preset_shorthand(self):
        rooms = form.parse_rooms_step(rooms_input(["A"], ["sensor.a"], ["number.a"]))
        settings = form.parse_model_step(model_input(1), rooms)
        self.assertEqual([preset["targets"] for preset in settings["presets"]],
                         [[21.0], [19.0], [17.0], [18.0], [22.0]])


class DefaultsTests(unittest.TestCase):
    def test_empty_defaults(self):
        rooms = form.rooms_defaults({})
        self.assertEqual(rooms["room_names"], ["Living room"])
        self.assertEqual(rooms["thermometers"], [])
        model = form.model_defaults({}, ["Living room"])
        self.assertEqual(model["resistances"], ["60"])
        self.assertEqual(model["capacitances"], ["2"])
        self.assertEqual(model["preset_targets"], "21;19;17;18;22")
        self.assertEqual(model["min_on_minutes"], 1)
        self.assertEqual(model["max_on_minutes"], 60)
        self.assertEqual(model["connections"], [])

    def test_full_round_trip(self):
        data = stored()
        rooms_form = form.rooms_defaults(data)
        rooms = form.parse_rooms_step(rooms_form)
        model_form = form.model_defaults(data, rooms["names"])
        self.assertEqual(model_form["min_off_minutes"], 1.5)
        self.assertEqual(model_form["connections"],
                         [{"room_a": "Living", "room_b": "Bedroom", "connection": "door"}])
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
        model = form.model_defaults(data, ["Bedroom", "Kitchen"])
        self.assertEqual(model["resistances"], ["80.5", "60"])
        self.assertEqual(model["capacitances"], ["1.5", "2"])
        self.assertEqual(model["connections"], [])
        self.assertEqual(model["preset_targets"], "18,21;19,19;20,17;21,18;22,22")


if __name__ == "__main__":
    unittest.main()
