# SPDX-FileCopyrightText: 2026 University of Strasbourg
# SPDX-License-Identifier: GPL-3.0-only
"""Test the P1 integration used for the Cahn–Hilliard studies without a solver."""

import unittest
from math import comb, factorial

try:
    import numpy as np
except ModuleNotFoundError:
    np = None


@unittest.skipIf(np is None, "Install NumPy to test the offline extraction tool")
class PhaseIntegralTests(unittest.TestCase):
    def test_linear_field(self):
        """For c=x use the exact moments of x on a right simplex of unit measure."""
        from phase_series import Integrals

        for dimension in (2, 3):
            with self.subTest(dimension=dimension):
                scale = factorial(dimension) ** (1 / dimension)
                vertices = scale * np.vstack((np.zeros(dimension), np.eye(dimension)))
                cells = np.arange(dimension + 1)[None, :]
                integrals = Integrals(vertices, cells)
                mass, bulk, gradient = integrals.evaluate(vertices[:, 0], 10.0, 0.01)

                moments = [scale**k / comb(dimension + k, k) for k in range(5)]

                self.assertAlmostEqual(mass, moments[1])
                self.assertAlmostEqual(
                    bulk, 10 * (moments[2] - 2 * moments[3] + moments[4])
                )
                self.assertAlmostEqual(gradient, 0.005)

    def test_constant_mixture(self):
        """A uniform half mixture has potential A/16 and zero gradient energy."""
        from phase_series import Integrals

        points = np.array([[0, 0], [1, 0], [0, 1], [1, 1]])
        cells = np.array([[0, 1, 2], [1, 2, 3]])
        self.assertEqual(
            Integrals(points, cells).evaluate(np.full(4, 0.5), 100, 0.01),
            (0.5, 6.25, 0.0),
        )

    def test_missing_element(self):
        """Reject a partial export before reporting mass for the entire domain."""
        from phase_series import Integrals

        with self.assertRaisesRegex(ValueError, "unit area"):
            Integrals(np.array([[0, 0], [1, 0], [0, 1]]), np.array([[0, 1, 2]]))
