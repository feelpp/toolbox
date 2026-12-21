# SPDX-FileCopyrightText: 2026 University of Strasbourg
# SPDX-License-Identifier: GPL-3.0-only
"""Cross-check the lid-driven cavity sweep, profiles and transient evidence offline."""

import csv
import json
import math
import re
import unittest
from collections import defaultdict

from fpp_catalog import RELEASE, ROOT

MODULE = ROOT.parents[2] / "cfd"
DATA = MODULE / "attachments/lid-driven-cavity"
PAGE = MODULE / "pages/lid-driven-cavity/index.adoc"


def rows(filename):
    """Group measurements by their complete fpp selector, preserving file order."""
    result = defaultdict(list)
    with (DATA / filename).open(encoding="utf-8", newline="") as stream:
        for record in csv.DictReader(stream):
            result[record["selector"]].append(record)
    return dict(result)


class CavityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.page = PAGE.read_text(encoding="utf-8")
        cls.catalog = json.loads((ROOT / RELEASE / "catalog.json").read_bytes())[
            "examples"
        ]
        cls.measurements = rows("comparison.csv")
        cls.series = {key: only for key, (only,) in cls.measurements.items()}

    def test_selectors(self):
        """Check model settings and figure links against the launcher and viewer."""
        manifest = json.loads((DATA / "datasets.json").read_bytes())
        self.assertEqual(self.series.keys(), manifest.keys())
        commands = set(re.findall(r"^fpp run fluid ([\w-]+)", self.page, re.MULTILINE))
        self.assertEqual(self.series.keys(), commands)
        self.assertIn(":page-parent: index.adoc", self.page)
        self.assertIn("xref:attachment$lid-driven-cavity/datasets.json[", self.page)
        self.assertIn("role=study-view", self.page)
        self.assertNotIn("<iframe", self.page)
        for image in re.findall(r"^image::([^\[]+)\[", self.page, re.MULTILINE):
            self.assertTrue((MODULE / "images" / image).is_file(), image)
        for key, run in self.series.items():
            with self.subTest(case=key):
                item = self.catalog["fluid " + key]
                cfg = ROOT / RELEASE / "fluid" / key / item["config"]
                source = cfg.with_suffix(".json").read_text(encoding="utf-8")
                model = json.loads(
                    re.sub(r"/\*.*?\*/|//[^\n]*", "", source, flags=re.DOTALL)
                )
                self.assertEqual(model["Parameters"]["Re"], int(run["Re"]))
                self.assertEqual(model["Materials"]["Fluid"]["mu"], "1/Re:Re")
                self.assertIn(
                    f"case.dimension={run['dim']}", cfg.read_text(encoding="utf-8")
                )
                self.assertEqual(
                    set(model["BoundaryConditions"]["fluid"]["velocity"]),
                    {"moving-wall", "noslip-wall", "noslip-corner"},
                )
                for field in ("Re", "dim", "cells", "states"):
                    self.assertEqual(manifest[key][field], int(run[field]), field)
                for role in ("scene", "figure", "recipe", "archive"):
                    asset = manifest[key][role]
                    self.assertRegex(asset["sha256"], r"^[0-9a-f]{64}$")
                    self.assertGreater(asset["size"], 0)
                    self.assertRegex(asset["file_id"], r"^[0-9a-f]{24}$")
                    self.assertIn(f"/{asset['file_id']}/download", self.page)
                self.assertLess(float(run["max_wall_error"]), 2e-6)

    def test_steady_profiles(self):
        """Recompute the benchmark gaps by interpolation at the selected stations."""
        profiles = rows("profiles.csv")
        refs = rows("validation.csv")
        common = set()
        for key, run in self.series.items():
            if run["steady"] != "True":
                continue
            with self.subTest(case=key):
                re_num = int(run["Re"])
                if int(run["cells"]) == 4766:
                    common.add(re_num)
                profile = profiles[key]
                self.assertEqual(len(profile), 100)
                self.assertEqual(int(run["states"]), 1)
                self.assertLess(float(run["residual"]), 3e-7)
                for j, p in enumerate(profile):
                    self.assertAlmostEqual(float(p["s"]), j / 99)
                for field, column in (("u", "u_at_half_x"), ("v", "v_at_half_y")):
                    values = [float(p[column]) for p in profile]
                    self.assertAlmostEqual(values[0], 0)
                    self.assertAlmostEqual(values[-1], int(field == "u"))
                    self.assertAlmostEqual(min(values), float(run[field + "_min"]))
                if re_num > 10000:
                    self.assertNotIn(key, refs)
                    self.assertEqual(run["ghia_max_abs"], "")
                    continue
                self.assertEqual(len(refs[key]), 12)
                for r in refs[key]:
                    pos = 99 * float(r["s"])
                    i = math.floor(pos)
                    column = "u_at_half_x" if r["component"] == "u" else "v_at_half_y"
                    a = float(profile[i][column])
                    b = float(profile[i + 1][column])
                    value = a + (pos - i) * (b - a)
                    self.assertAlmostEqual(value, float(r["interpolation"]), delta=1e-5)
                    self.assertAlmostEqual(
                        float(r["signed_difference"]),
                        float(r["interpolation"]) - float(r["ghia"]),
                    )
                maximum = max(abs(float(r["signed_difference"])) for r in refs[key])
                self.assertAlmostEqual(maximum, float(run["ghia_max_abs"]))
        self.assertTrue({100, 400, 1000, 3200, 5000, 7500, 10000} <= common)

    def test_high_reynolds(self):
        """Keep the high-Re extension separate from the Ghia comparison."""
        series = rows("erturk.csv")
        profiles = rows("profiles.csv")
        self.assertTrue(
            self.page.startswith("= Lid-driven cavity flow from Re = 100 to 20,000\n")
        )
        self.assertNotIn("cavity-20000-check", self.series)
        for re_num in (15000, 20000):
            key = f"cavity-{re_num}-fine"
            self.assertIn(key, series)
            self.assertEqual(int(self.series[key]["cells"]), 6824)
            self.assertEqual(int(self.series[key]["Re"]), re_num)
        self.assertEqual(
            {int(self.series[k]["Re"]) for k in series}, {10000, 15000, 20000}
        )
        for key, stations in series.items():
            with self.subTest(case=key):
                self.assertEqual(len(stations), 6)
                for r in stations:
                    pos = 99 * float(r["s"])
                    i = math.floor(pos)
                    column = "u_at_half_x" if r["component"] == "u" else "v_at_half_y"
                    a = float(profiles[key][i][column])
                    b = float(profiles[key][i + 1][column])
                    value = a + (pos - i) * (b - a)
                    self.assertAlmostEqual(value, float(r["interpolation"]), delta=1e-5)
                    self.assertAlmostEqual(
                        float(r["signed_difference"]),
                        float(r["interpolation"]) - float(r["erturk"]),
                    )

    def test_reference_tables(self):
        """Keep same-position comparisons, signs and citations visible for each mesh."""
        for chart in ("profiles", "profiles-ghia", "profiles-erturk"):
            self.assertIn(f"image::lid-driven-cavity/{chart}.png", self.page)
        for ref, filename in (("ghia", "validation.csv"), ("erturk", "erturk.csv")):
            controls = rows(filename)
            seen = {}
            for key, stations in controls.items():
                with self.subTest(reference=ref, case=key):
                    run = self.series[key]
                    re_num = int(run["Re"])
                    positions = {
                        (row["component"], row["s"]): float(row[ref])
                        for row in stations
                    }
                    self.assertEqual(len(positions), len(stations))
                    self.assertEqual(seen.setdefault(re_num, positions), positions)
                    r = max(
                        stations, key=lambda row: abs(float(row["signed_difference"]))
                    )
                    x, y = 0.5, float(r["s"])
                    if r["component"] == "v":
                        x, y = y, x
                    self.assertIn(
                        f"|{re_num:,} |{int(run['cells']):,} "
                        f"|stem:[{r['component']}({x:g},{y:g})] "
                        f"|{float(r['interpolation']):.5f} |{float(r[ref]):.5f} "
                        f"|{float(r['signed_difference']):+.5f}",
                        self.page,
                    )

    def test_transient_probes(self):
        """Check common output times and compare the square and cube mesh series."""
        histories = rows("startup.csv")
        grids = defaultdict(set)
        for key, run in self.series.items():
            if run["steady"] != "False":
                continue
            with self.subTest(case=key):
                series = histories[key]
                self.assertEqual(len(series), 40)
                self.assertEqual(len(series), int(run["states"]))
                self.assertEqual(int(run["Re"]), 10000)
                self.assertLess(float(run["max_flux"]), 1e-7)
                self.assertLess(float(run["probe_max_error"]), 1e-5)
                for i, record in enumerate(series):
                    self.assertAlmostEqual(float(record["time"]), i * 0.025)
                    self.assertTrue(
                        all(
                            math.isfinite(float(record[k]))
                            for k in ("u_center", "u_below_lid")
                        )
                    )
                self.assertAlmostEqual(float(series[0]["u_center"]), 0)
                self.assertAlmostEqual(float(series[0]["u_below_lid"]), 0)
                self.assertAlmostEqual(
                    float(series[-1]["u_center"]), float(run["last_u_center"])
                )
                self.assertAlmostEqual(
                    float(series[-1]["u_below_lid"]), float(run["last_u_near_lid"])
                )
                grids[int(run["dim"])].add(int(run["cells"]))
        self.assertGreaterEqual(len(grids[2]), 3)
        self.assertGreaterEqual(len(grids[3]), 2)
