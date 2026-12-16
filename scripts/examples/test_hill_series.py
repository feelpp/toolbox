# SPDX-FileCopyrightText: 2026 University of Strasbourg
# SPDX-License-Identifier: GPL-3.0-only
"""Test local DG traces and the reference solution without VTK or a solver."""

import unittest
from io import StringIO

try:
    import numpy as np
except ModuleNotFoundError:
    np = None


@unittest.skipIf(np is None, "Install NumPy to test the offline extraction tool")
class HillTests(unittest.TestCase):
    def test_clockwise_rotation(self):
        """Check the rotation direction, period and initial Gaussian width."""
        from hill_series import centre, gaussian

        np.testing.assert_allclose(centre(np.pi / 2), [0.3, -0.3])
        np.testing.assert_allclose(centre(2 * np.pi), [0.3, 0.3])
        samples = gaussian(np.array([[0.3, 0.3], [0.4, 0.3]]), 0)
        np.testing.assert_allclose(samples, [1.0, np.exp(-0.1)])

    def test_traces(self):
        """Keep two different values at each shared vertex and integrate both cells."""
        from hill_series import TriangleChecks, reconstruct

        # On the unit square the lower triangle carries x, the upper one 2 - y.
        # The second set of corners also reverses the orientation.
        vertices = np.array([[[0, 0], [1, 0], [0, 1]], [[0, 1], [1, 1], [1, 0]]])
        averages = np.array([1 / 3, 4 / 3])
        u = reconstruct(vertices, averages, np.array([[1, 0], [0, -1]]))
        np.testing.assert_allclose(u, [[0, 1, 0], [1, 1, 2]])
        check = TriangleChecks(vertices)
        # Integrate x and x² on the lower half, (2-y) and (2-y)² on the upper.
        np.testing.assert_allclose(check.integrals(u, 0)[:2], [5 / 6, 1])
        with self.assertRaisesRegex(ValueError, "Degenerate"):
            TriangleChecks(np.zeros((1, 3, 2)))

    def test_reference_integral(self):
        """Integrate the squared Gaussian for a zero field via a separable formula."""
        from math import erf, pi, sqrt

        from hill_series import TriangleChecks

        # Two small triangles form a square centred at the initial peak.
        vertices = np.array([[[2, 2], [4, 2], [2, 4]], [[2, 4], [4, 4], [4, 2]]]) / 10
        expected = pi / 20 * erf(sqrt(20) * 0.1) ** 2
        error2 = TriangleChecks(vertices).integrals(np.zeros((2, 3)), 0)[2]
        self.assertAlmostEqual(error2, expected, places=8)

    def test_match_solver_times(self):
        """Accept intermediate steps but reject missing or duplicate timestamps."""
        from hill_series import measurements

        source = StringIO(
            "time,Statistics_mass_integrate,Statistics_squared_integrate,"
            "Statistics_error2_integrate\n"
            "0,1,2,0\n0.02,0.9,1,0.01\n0.04,0.8,1,0.02\n0.06,0.7,1,0.03\n"
        )
        times = np.array([0, 0.04])
        np.testing.assert_allclose(
            measurements(source, times), [[1, 2, 0], [0.8, 1, 0.02]]
        )
        source.seek(0)
        with self.assertRaisesRegex(ValueError, "Missing"):
            measurements(source, times + 0.01)
        source.seek(0, 2)
        source.write("0.06,0.7,1,0.03\n")
        source.seek(0)
        with self.assertRaisesRegex(ValueError, "increasing"):
            measurements(source, times)
