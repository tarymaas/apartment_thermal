"""Checks against closed-form matrix solutions."""

import importlib.util
import math
from pathlib import Path
import unittest


path = Path(__file__).resolve().parents[1] / "custom_components" / "apartment_thermal" / "linalg.py"
spec = importlib.util.spec_from_file_location("thermal_linalg", path)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class ThermalLinearAlgebraTests(unittest.TestCase):
    def test_exponential_diagonal_and_coupling(self):
        result = module.exponential([[-2, 1], [0, -1]])
        self.assertAlmostEqual(result[0][0], math.exp(-2))
        self.assertAlmostEqual(result[0][1], math.exp(-1) - math.exp(-2))
        self.assertAlmostEqual(result[1][0], 0)
        self.assertAlmostEqual(result[1][1], math.exp(-1))

    def test_exponential_stiff_and_zero(self):
        result = module.exponential([[-30, 0], [0, 0]])
        self.assertAlmostEqual(result[0][0], math.exp(-30), places=20)
        self.assertAlmostEqual(result[1][1], 1)

    def test_solve_pivot_and_singular(self):
        result = module.solve([[0, 1], [2, 3]], [[4], [14]])
        self.assertAlmostEqual(result[0][0], 1)
        self.assertAlmostEqual(result[1][0], 4)
        with self.assertRaises(ValueError):
            module.solve([[1, 1], [1, 1]], [[1], [1]])


if __name__ == "__main__":
    unittest.main()
