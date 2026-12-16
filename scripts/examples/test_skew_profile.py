# SPDX-FileCopyrightText: 2026 University of Strasbourg
# SPDX-License-Identifier: GPL-3.0-only
"""Test section extraction and range checks on analytically known P1 data."""

import unittest

try:
    import numpy as np
except ModuleNotFoundError:
    np = None


@unittest.skipIf(np is None, "Install NumPy for triangle tests")
class ProfileTests(unittest.TestCase):
    def setUp(self):
        self.xy = np.array([[0, 0], [1, 0], [1, 1], [0, 1]], dtype=float)
        self.cells = np.array([[0, 1, 2], [0, 3, 2]])

    def test_transverse_cut(self):
        """Both triangle orientations include the boundary and share a breakpoint."""
        from skew_profile import front, moments, section

        u = 1 - self.xy[:, 1]
        cut = section(self.xy, self.cells, u)
        np.testing.assert_allclose(cut, [[0, 1], [0.5, 0.5], [1, 0]])
        np.testing.assert_allclose(moments(self.xy, self.cells, u), [0.5, 1 / 3])
        self.assertAlmostEqual(front(cut)["width"], 0.8)
        self.assertAlmostEqual(front(cut)["y50"], 0.5)

    def test_aligned_cut(self):
        """A vertical edge contributes both endpoints exactly once."""
        from skew_profile import section

        u = self.xy[:, 1]
        np.testing.assert_allclose(section(self.xy, self.cells, u, 1), [[0, 0], [1, 1]])

    def test_oscillatory_cut(self):
        """Do not assign a front width to a multi-valued crossing."""
        from skew_profile import front

        cut = np.array([[0, 1], [0.2, 0], [0.4, 1], [1, 0]])
        self.assertEqual(front(cut), {"crossings": 2, "y50": None, "width": None})

    def test_jump(self):
        """Record both ambiguous vertices, but reject incorrect outflow data."""
        from skew_profile import check_edges

        xy = np.vstack([self.xy, [0, 0.2], [1, 0.5], [0.5, 0.5]])
        u = np.array([1, 1, 0, 0, 1, 0, 1.3])
        inside, jump, corner = check_edges(xy, u)
        self.assertEqual((jump, corner), (1, 1))
        self.assertEqual(inside.sum(), 1)
        u[5] = 0.1
        with self.assertRaisesRegex(ValueError, "Dirichlet"):
            check_edges(xy, u)
