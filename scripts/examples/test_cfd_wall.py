# SPDX-FileCopyrightText: 2026 University of Strasbourg
# SPDX-License-Identifier: GPL-3.0-only
"""Verify the oscillating wall independently of the browser and the volume mesh."""

import csv
import json
import math
import runpy
import unittest

from cfd_records import MODULES

CFD = MODULES / "cfd"
DATA = CFD / "attachments/oscillating_cylinder"
CHECK = runpy.run_path(str(DATA / "check-wall.py"))
MESHES = json.loads((DATA / "wall-meshes.json").read_text())


class OscillatingWall(unittest.TestCase):
    def test_reference_surfaces(self):
        self.assertEqual(MESHES, list(CHECK["reference_meshes"]()))
        self.assertEqual([(m["sectors"], m["layers"]) for m in MESHES],
                         [(16, 5), (32, 10), (64, 20)])
        for mesh in MESHES:
            n, layers = mesh["sectors"], mesh["layers"]
            points, cells = mesh["points"], mesh["polys"]
            self.assertEqual(len(points), 3 * n * (layers + 1))
            self.assertEqual(len(cells), 8 * n * layers)
            self.assertEqual(set(cells[::4]), {3})
            vertices = list(zip(*[iter(points)] * 3))
            triangles = [(a, b, c) for _, a, b, c in zip(*[iter(cells)] * 4)]
            self.assertEqual({i for face in triangles for i in face}, set(range(len(vertices))))
            self.assertEqual(len(set(triangles)), len(triangles))
            for i, (x, y, z) in enumerate(vertices):
                self.assertAlmostEqual(math.hypot(x, y), 0.1, places=11)
                self.assertAlmostEqual(z, (i // n) * 0.2 / layers, places=11)
            # A cylinder wall is open only at the two rims.
            boundary = set()
            for a, b, c in triangles:
                for i, j in ((a, b), (b, c), (c, a)):
                    if (j, i) in boundary:
                        boundary.remove((j, i))
                    else:
                        self.assertNotIn((i, j), boundary)
                        boundary.add((i, j))
            self.assertEqual(len(boundary), 2 * n)
            for i, j in boundary:
                self.assertEqual(vertices[i][2], vertices[j][2])
                self.assertIn(vertices[i][2], (0, 0.2))

    def test_two_cycles(self):
        with (DATA / "wall-quality.csv").open(newline="") as stream:
            rows = list(csv.DictReader(stream))
        self.assertEqual(len(rows), 243)
        for mesh in MESHES:
            n, layers = mesh["sectors"], mesh["layers"]
            samples = [row for row in rows if int(row["sectors"]) == n]
            self.assertEqual(len(samples), 81)
            chord = 0.2 * math.sin(math.pi / n)
            height = 0.2 / layers
            angle = math.degrees(math.atan2(min(chord, height), max(chord, height)))
            gap = 0.1 - math.sqrt(0.1**2 - (chord / 2)**2)
            for i, (sample, regenerated) in enumerate(
                zip(samples, CHECK["records"](n, layers), strict=True)
            ):
                self.assertEqual(list(sample.values()), list(map(str, regenerated)))
                self.assertEqual(int(sample["triangles"]), len(mesh["polys"]) // 4)
                self.assertEqual(int(sample["layers"]), layers)
                t = i / 800
                shift = 0.2 * math.sin(40 * math.pi * t)
                self.assertEqual(float(sample["time_s"]), t)
                self.assertAlmostEqual(float(sample["delta_y_m"]), shift, places=9)
                self.assertAlmostEqual(float(sample["max_travel_m"]), abs(shift), places=9)
                self.assertAlmostEqual(float(sample["min_angle_deg"]), angle, places=6)
                self.assertAlmostEqual(float(sample["max_chord_gap_m"]), gap, places=9)
                self.assertAlmostEqual(float(sample["area_m2"]), 0.2 * n * chord, places=9)

    def test_viewer_inputs(self):
        page = (CFD / "pages/oscillating_cylinder/index.adoc").read_text()
        self.assertIn('src="../_attachments/oscillating_cylinder/index.html"', page)
        viewer = (DATA / "index.html").read_text()
        self.assertIn('src="viewer.js"', viewer)
        self.assertTrue((DATA / "../TurekHron/viewer.css").is_file())
        for case in ("TurekHron", "oscillating_cylinder", "elman-step"):
            reader = (DATA.parent / case / "viewer.js").read_text()
            self.assertIn("../../../../../_/js/vtk-scene.js", reader)
            self.assertNotIn("populations/vtk-modules", reader)
        for name in ("wall-history.png", "wall-meshes.png"):
            self.assertIn("image::oscillating_cylinder/" + name, page)
            self.assertTrue((CFD / "images/oscillating_cylinder" / name).is_file())
