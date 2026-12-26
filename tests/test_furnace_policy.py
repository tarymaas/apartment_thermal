"""Tests for furnace coordination independent of Home Assistant."""

import importlib.util
from pathlib import Path
import unittest


path = Path(__file__).resolve().parents[1] / "custom_components" / "apartment_thermal" / "furnace_policy.py"
spec = importlib.util.spec_from_file_location("furnace_policy", path)
module = importlib.util.module_from_spec(spec)
import sys
sys.modules[spec.name] = module
spec.loader.exec_module(module)


def decision(**changes):
    values = dict(enabled=True, healthy=True, observed_furnace="off",
                  elapsed_seconds=500, desired_valves=[20.0, 15.0],
                  observed_valves=[0.0, 0.0], threshold=10, min_on=60,
                  max_on=3600, min_off=120, reduce_actuation=True)
    values.update(changes)
    return module.decide(**values)


class FurnacePolicyTests(unittest.TestCase):
    def test_disabled_never_commands_hardware(self):
        result = decision(enabled=False, healthy=False, observed_furnace=None)
        self.assertEqual((result.furnace, result.valves, result.status),
                         (None, None, "disabled"))

    def test_valve_preparation_precedes_start(self):
        preparing = decision()
        self.assertEqual((preparing.furnace, preparing.valves, preparing.status),
                         (None, (20.0, 15.0), "preparing_valves"))
        start = decision(observed_valves=[20.0, 15.0])
        self.assertEqual((start.furnace, start.valves), ("on", None))

    def test_threshold_uses_sum_and_is_strict(self):
        result = decision(threshold=35, reduce_actuation=True)
        self.assertEqual((result.furnace, result.valves, result.status),
                         (None, None, "idle"))
        self.assertEqual(decision(threshold=34).status, "preparing_valves")

    def test_minimum_and_maximum_deadlines(self):
        result = decision(elapsed_seconds=100)
        self.assertEqual((result.status, result.reevaluate_after),
                         ("minimum_off_time", 20))
        result = decision(observed_furnace="on", elapsed_seconds=30, threshold=35)
        self.assertEqual((result.status, result.reevaluate_after),
                         ("minimum_on_time", 30))
        self.assertIsNone(result.valves)
        self.assertEqual(decision(observed_furnace="on", elapsed_seconds=3600).furnace, "off")

    def test_fault_overrides_minimum_on_time(self):
        result = decision(observed_furnace="on", elapsed_seconds=1, healthy=False)
        self.assertEqual((result.furnace, result.valves, result.status),
                         ("off", None, "fault"))
        self.assertEqual(decision(observed_furnace=None).furnace, "off")

    def test_unknown_valve_is_fault_not_zero(self):
        self.assertEqual(decision(observed_valves=None).status, "fault")
        self.assertEqual(decision(observed_valves=[float("nan"), 0]).status, "fault")


if __name__ == "__main__":
    unittest.main()
