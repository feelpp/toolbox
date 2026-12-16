# SPDX-FileCopyrightText: 2026 University of Strasbourg
# SPDX-License-Identifier: GPL-3.0-only
"""Test Taylor–Green field extraction with synthetic data, without VTK or a solver."""

import unittest
from io import StringIO

try:
    import numpy as np
except ModuleNotFoundError:
    np = None


@unittest.skipIf(np is None, "Install NumPy to test the offline extraction tool")
class TransportTests(unittest.TestCase):
    def test_pulses(self):
        """Check the three peaks, a half-radius sample and the absorbing wall."""
        from taylor_series import pulses

        for dim in (2, 3):
            points = np.array([[x] * dim for x in (-0.6, 0, 0.6, 0, -0.6)])
            points[3, -1] = 0.2
            points[4, -1] = -1
            np.testing.assert_allclose(pulses(points), [1, 1, 1, 5 / 16, 0])

    def test_history(self):
        """Use the measured integrals, preserve undershoots and reject shifted times."""
        from taylor_series import history

        measures = StringIO(
            "time,Statistics_mass_integrate,Statistics_squared_integrate,"
            "Statistics_outflux_integrate\n"
            + "".join(f"{i / 100},{10 - i},{(7 - i)**2},{i}\n" for i in range(7))
        )
        values = np.array([[0, 1], [-0.001, 0.4]])
        result = history([0, 0.05], values, measures)
        np.testing.assert_allclose(
            result, [[0, 10, 100, 7, 0, 0, 1], [0.05, 5, 50, 2, 5, -0.001, 0.4]]
        )
        measures.seek(0)
        with self.assertRaises(AssertionError):
            history([0, 0.04], values, measures)
