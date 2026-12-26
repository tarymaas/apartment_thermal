"""Independent validation of planned GUI settings."""

import importlib.util
from pathlib import Path
import unittest


path = Path(__file__).resolve().parents[1] / "custom_components" / "apartment_thermal" / "settings.py"
spec = importlib.util.spec_from_file_location("thermal_settings", path)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


def fixture():
    return {
        "rooms": [{"name": "Room", "sensor": "sensor.room", "valve": "number.valve",
                   "resistance": 60, "capacitance": 2}],
        "outside": "sensor.outside", "furnace": "switch.furnace",
        "radiator_resistance": 5, "radiator_capacitance": 0.25,
        "wall_resistance": 150, "door_factor": 0.3,
        "damping": 0.8, "frequency": 0.2, "sample_seconds": 60,
        "rounding_increment": 7, "threshold": 10, "min_on_seconds": 60,
        "max_on_seconds": 3600, "min_off_seconds": 60,
        "reduce_valve_actuation": True, "connections": [["none"]],
        "presets": [{"name": str(i), "targets": [20 + i]} for i in range(5)],
    }


class ThermalSettingsTests(unittest.TestCase):
    def test_valid_config(self):
        module.validate_settings(fixture())

    def test_invalid_furnace_timing(self):
        settings = fixture()
        settings["max_on_seconds"] = 30
        with self.assertRaises(ValueError):
            module.validate_settings(settings)

    def test_invalid_preset_and_outside(self):
        settings = fixture()
        settings["presets"][0]["targets"] = []
        with self.assertRaises(ValueError):
            module.validate_settings(settings)
        settings = fixture()
        settings["outside"] = "sensor.room"
        with self.assertRaises(ValueError):
            module.validate_settings(settings)

    def test_invalid_matrix_and_rounding(self):
        settings = fixture()
        settings["connections"] = [["wall"]]
        with self.assertRaises(ValueError):
            module.validate_settings(settings)
        settings = fixture()
        settings["rounding_increment"] = 2.5
        with self.assertRaises(ValueError):
            module.validate_settings(settings)


if __name__ == "__main__":
    unittest.main()
