# SPDX-FileContributor: Christophe Prud'homme <christophe.prudhomme@feelpp.org>
# SPDX-FileCopyrightText: 2026 University of Strasbourg
# SPDX-License-Identifier: GPL-3.0-only

"""Verify the downloadable tables and study declarations without a network or solver."""

import csv
import hashlib
import json
import math
import unittest
from xml.etree import ElementTree

from plot_physics import LOCK, RECIPES, fingerprints
from sources import MODULES

STUDIES = {
    "cantilever-2d": ("csm", "cantilever"),
    "solid-cantilever": ("csm", "cantilever"),
    "solid-le10": ("csm", "NAFEMS-le10"),
    "solid-pendulum-2d": ("csm", "pendulum2D"),
    "solid-pendulum-3d-start": ("csm", "pendulum3D"),
    "electric-quarter-turn": ("electric", "quarterturn"),
    "heat-thermo2d": ("heat", "thermo2d"),
    "thermoelectric-test": ("thermoelectric", "joule-heating"),
    "heatfluid-cavity": ("heatfluid", "naturalconvection"),
}


def directory(key):
    module, slug = STUDIES[key]
    return MODULES / module / "attachments" / slug


def rows(key, name=None):
    with (directory(key) / (name or key + ".csv")).open(encoding="utf-8") as data:
        return list(csv.DictReader(data))


class PhysicsStudies(unittest.TestCase):
    def test_verified_assets(self) -> None:
        """A recipe or output change requires a fresh comparison with the archives."""
        self.assertEqual(fingerprints(MODULES), json.loads(LOCK.read_bytes()))
        plans = json.loads(RECIPES.read_bytes())
        self.assertEqual(set(plans), set(STUDIES))
        for key, (module, topic) in STUDIES.items():
            spec = plans[key]
            self.assertEqual((spec["module"], spec["topic"]), (module, topic))
            run = json.loads((directory(key) / f"{key}.json").read_bytes())[key]
            self.assertEqual(spec["title"], run["title"])
            for name in ("scene", "archive"):
                for attr in ("file_id", "sha256"):
                    self.assertEqual(spec[name][attr], run[name][attr])
            for name in ("components", "steady"):
                self.assertEqual(spec.get(name), run.get(name))
            if "samples" in run:
                for attr in ("axis", "curves"):
                    self.assertEqual(spec["samples"][attr], run["samples"][attr])

    def test_links_and_indexes(self):
        for key, (module, slug) in STUDIES.items():
            with self.subTest(key=key):
                root = MODULES / module
                page = (root / "pages" / slug / "index.adoc").read_text()
                self.assertIn(f"*** xref:{slug}/index.adoc[", (root / "nav.adoc").read_text())
                self.assertRegex(page, rf"xref:attachment\${slug}/{key}\.json\[.+,role=study-view\]")
                index = json.loads((directory(key) / (key + ".json")).read_bytes())
                self.assertEqual(list(index), [key])
                run = index[key]
                self.assertEqual(run["scene"]["format"], "surface-1")
                for asset in (run["scene"], run["archive"]):
                    self.assertRegex(asset["file_id"], r"^[0-9a-f]{24}$")
                    self.assertRegex(asset["sha256"], r"^[0-9a-f]{64}$")
                    self.assertGreater(asset["size"], 0)
                if module != "csm":
                    name = slug + "-profiles.svg"
                    self.assertIn("image::" + name + "[", page)
                    figure = ElementTree.parse(root / "images" / name)
                    self.assertIn("viewBox", figure.getroot().attrib)

    def test_measurement_integrity(self):
        series = {
            "solid-pendulum-2d": ("time", 1001, 10),
            "solid-pendulum-3d-start": ("time", 4, 0.03),
            "heat-thermo2d": ("time", 400, 9.975),
            "electric-quarter-turn": ("position", 101, 1),
            "heatfluid-cavity": ("position", 100, 1),
        }
        for key, (axis, count, end) in series.items():
            with self.subTest(key=key):
                run = json.loads((directory(key) / (key + ".json")).read_bytes())[key]
                samples = run["samples"]
                self.assertEqual(samples["axis"], axis)
                self.assertEqual(samples["href"], key + ".csv")
                raw = (directory(key) / samples["href"]).read_bytes()
                self.assertEqual(len(raw), samples["size"])
                self.assertEqual(hashlib.sha256(raw).hexdigest(), samples["sha256"])
                data = rows(key)
                xs = [float(row[axis]) for row in data]
                self.assertEqual((len(xs), xs[0], xs[-1]), (count, 0, end))
                self.assertTrue(all(x < y for x, y in zip(xs, xs[1:])))
                for curve in samples["curves"]:
                    for field in ("column", "reference"):
                        if field in curve:
                            self.assertTrue(all(math.isfinite(float(r[curve[field]])) for r in data))

    def test_quarter_turn(self):
        for row in rows("electric-quarter-turn"):
            exact = 0.25 * float(row["position"])
            self.assertAlmostEqual(float(row["exact_V"]), exact)
            self.assertAlmostEqual(float(row["error_uV"]), 1e6 * (float(row["potential_V"]) - exact), delta=1e-6)
            self.assertAlmostEqual(float(row["exact_V_m"]), 0.5 / (math.pi * float(row["radius_m"])))
            self.assertAlmostEqual(float(row["current_MA_m2"]), 48 * float(row["field_V_m"]))

    def test_thermal_histories(self):
        data = rows("heat-thermo2d")
        self.assertAlmostEqual(float(data[-1]["probe_K"]), 298.308, places=3)
        self.assertAlmostEqual(float(data[-1]["robin_W_m"]), 426.672, places=3)
        self.assertAlmostEqual(max(float(r["robin_W_m"]) for r in data), 537.909, places=3)

    def test_electrical_support(self):
        data = rows("thermoelectric-test", "materials.csv")
        self.assertEqual(len(data), 5)
        plot = ElementTree.parse(MODULES / "thermoelectric/images/joule-heating-profiles.svg")
        labels = [node.text for node in plot.iter("{http://www.w3.org/2000/svg}text")]
        for row in data:
            self.assertEqual(labels.count(row["region"]), 2)
            active = row["region"] in {"OmegaTE", "OmegaTE2"}
            self.assertEqual(bool(row["V_min_V"]), active)
            self.assertEqual(bool(row["V_max_V"]), active)
            self.assertEqual(float(row["power_W_m"]) > 0, active)
        self.assertAlmostEqual(sum(float(r["power_W_m"]) for r in data), 4853966.01, places=2)

    def test_wall_integrals(self):
        edges = rows("heatfluid-cavity", "walls.csv")
        for wall, reference in (("hot", 4.515744), ("cold", -4.517951)):
            pieces = [r for r in edges if r["wall"] == wall]
            y = 0
            total = 0
            for edge in pieces:
                self.assertEqual(float(edge["y0"]), y)
                end = float(edge["y1"])
                self.assertGreater(end, y)
                total += (end - y) * float(edge["normal_gradient"])
                y = end
            self.assertEqual(y, 1)
            self.assertAlmostEqual(total, reference, places=6)
