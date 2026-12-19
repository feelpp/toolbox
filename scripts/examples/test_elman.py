# SPDX-FileCopyrightText: 2026 University of Strasbourg
# SPDX-License-Identifier: GPL-3.0-only
"""Check the Elman–Tuminaro inlet traces and wall crossings without a solver."""

import csv
import json
import unittest
from collections import defaultdict
from itertools import pairwise
from zipfile import ZipFile

from fpp_catalog import ROOT

CFD = ROOT.parents[2] / "cfd"
DATA = CFD / "attachments/elman-step"


def records(name):
    with (DATA / name).open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


class ElmanStepTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.datasets = json.loads((DATA / "datasets.json").read_text())
        cls.lines = defaultdict(list)
        for row in records("profiles.csv"):
            cls.lines[row["case"], row["line"]].append(
                (float(row["coordinate"]), float(row["u"]))
            )

    def test_inlet_against_boundary_data(self):
        """Check the prescribed trace at all 101 heights in each mesh."""
        counts = defaultdict(int)
        for row in records("inlet.csv"):
            key = row["case"]
            y, u = self.lines[key, "inletLine"][counts[key]]
            self.assertAlmostEqual(y, counts[key] / 100)
            self.assertEqual(y, float(row["y"]))
            self.assertEqual(u, float(row["u"]))
            imposed = 6 * y * (1 - y)
            self.assertAlmostEqual(float(row["prescribed"]), imposed)
            self.assertAlmostEqual(float(row["signed_difference"]), u - imposed)
            self.assertLess(abs(u - imposed), 4e-4 if "3d" in key else 1e-12)
            counts[key] += 1
        self.assertEqual(counts, dict.fromkeys(self.datasets, 101))

    def test_wall_estimate(self):
        """Recover the last crossing by fitting the two measured points around it."""
        self.assertEqual(len(self.datasets), 4)
        cases = records("lengths.csv")
        self.assertEqual({row["case"] for row in cases}, set(self.datasets))
        for row in cases:
            key = row["case"]
            run = self.datasets[key]
            self.assertEqual(run["cells"], int(row["cells"]))
            self.assertLess(float(row["final_residual"]), 1.0e-8)
            crossings = []
            for level in ("1", "2", "4"):
                samples = self.lines[key, "floor" + level]
                self.assertEqual(len(samples), 491)
                changes = [
                    (x * v - y * u) / (v - u)
                    for (x, u), (y, v) in pairwise(samples)
                    if u < 0 <= v
                ]
                self.assertTrue(changes)
                crossings.append(changes[-1])
                self.assertAlmostEqual(changes[-1], float(row["d0" + level]))
            self.assertAlmostEqual(run["xr"], crossings[1])
            self.assertAlmostEqual(run["wall"], 2 * crossings[0] - crossings[1])
            self.assertAlmostEqual(run["wall"], float(row["wall"]))

    def test_downloads(self):
        page = (CFD / "pages/backwardstep/elman.adoc").read_text()
        for run in self.datasets.values():
            for kind in ("archive", "scene", "figure", "recipe"):
                asset = run[kind]
                self.assertRegex(asset["sha256"], r"^[0-9a-f]{64}$")
                self.assertIn(asset["file_id"] + "/download", page)
        for figure in ("inlet.png", "reattachment.png"):
            self.assertTrue((CFD / "images/backwardstep" / figure).is_file())
            self.assertIn("image::backwardstep/" + figure, page)
        with ZipFile(DATA / "verify-profiles.zip") as archive:
            for name in (
                "inlet.csv",
                "profiles.csv",
                "lengths.csv",
                "check_elman.py",
                "compare_elman.py",
            ):
                self.assertEqual(archive.read(name), (DATA / name).read_bytes())
