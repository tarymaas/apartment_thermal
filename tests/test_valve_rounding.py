"""Tests for normalized valve command rounding."""

import importlib.util
from pathlib import Path
import unittest


path = Path(__file__).resolve().parents[1] / "custom_components" / "apartment_thermal" / "rounding.py"
spec = importlib.util.spec_from_file_location("valve_rounding", path)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
rounded_percent = module.rounded_percent


class ValveRoundingTests(unittest.TestCase):
    def test_disabled_rounding_and_limits(self):
        self.assertEqual(rounded_percent(25.3, 0), 25.3)
        self.assertEqual(rounded_percent(-3, 0), 0)
        self.assertEqual(rounded_percent(103, 0), 100)

    def test_non_divisor_and_tie(self):
        self.assertEqual(rounded_percent(98, 7), 98)
        self.assertEqual(rounded_percent(99, 7), 100)
        self.assertEqual(rounded_percent(3.5, 7), 7)
        self.assertEqual(rounded_percent(49, 100), 0)
        self.assertEqual(rounded_percent(50, 100), 100)

    def test_invalid_values_rejected(self):
        for value in (float("nan"), float("inf"), float("-inf")):
            with self.assertRaises(ValueError):
                rounded_percent(value, 5)
        for increment in (-1, 101, 2.5, True):
            with self.assertRaises(ValueError):
                rounded_percent(10, increment)


if __name__ == "__main__":
    unittest.main()
