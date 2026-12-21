# SPDX-FileCopyrightText: 2026 University of Strasbourg
# SPDX-License-Identifier: GPL-3.0-only
"""Cross-check the Stokes study, its archived inputs and numerical tables offline."""

import csv
import hashlib
import json
import math
import re
import unittest
from pathlib import Path
from zipfile import ZipFile

MODULE = Path(__file__).resolve().parents[2] / "toolboxes/modules/cfd"
VARIANTS = {
    "stokes-layer",
    "stokes-small-step",
    "stokes-mesh",
    "stokes-coarse",
    "stokes-wall-5",
    "stokes-wall-8",
}
CASE = "stokes_boundary_layer"
ANCHORS = {
    "_introduction",
    "_objectives",
    "_geometry",
    "_case_definition",
    "_fluid_properties",
    "_initial_conditions",
    "_boundary_conditions",
    "_output",
    "_references",
}


class StokesStudyTests(unittest.TestCase):
    """Read only the Antora source tree. No downloads or simulation tools are needed."""

    @classmethod
    def setUpClass(cls):
        cls.view = MODULE / "attachments" / CASE
        cls.index = json.loads((cls.view / "datasets.json").read_text())
        cls.page = (MODULE / "pages" / CASE / "index.adoc").read_text()

    def test_links(self):
        """Keep anchors, gallery links and figures alongside the shared viewer."""
        for anchor in ANCHORS:
            self.assertIn("[[" + anchor + "]]", self.page)
        for link in (
            "xref:theory.adoc[",
            "xref:manual.adoc[",
            "xref:fluid.adoc[",
            "xref:index.adoc[",
            "xref:ROOT:fpp-studies.adoc[",
        ):
            self.assertIn(link, self.page)
        self.assertIn(":page-parent: index.adoc", self.page)
        self.assertNotRegex(self.page, r"(?m)^=+ .*0\.112")
        self.assertIn("fpp run fluid stokes-layer --dry-run", self.page)
        self.assertNotIn("prepare.py", self.page)
        self.assertNotRegex(self.page, r"@[A-Z]+@|127\.0\.0\.1|localhost")
        for img in re.findall("image::([^[]+)\\[", self.page):
            self.assertEqual(
                (MODULE / "images" / img).read_bytes()[:8], b"\x89PNG\r\n\x1a\n"
            )
        for path in re.findall(r"xref:attachment\$([^[]+)\[", self.page):
            self.assertTrue((MODULE / "attachments" / path).is_file())
        self.assertIn(
            "xref:attachment$stokes_boundary_layer/datasets.json[", self.page
        )
        self.assertIn("role=study-view", self.page)
        self.assertNotIn("<iframe", self.page)
        self.assertEqual(next(iter(self.index)), "stokes-layer")

    def test_inputs(self):
        """Each selector must contain a checked transient Fluid configuration."""
        self.assertEqual(set(self.index), VARIANTS)
        with ZipFile(self.view / "inputs.zip") as z:
            catalog = json.loads(z.read("catalog.json"))
            self.assertEqual(catalog["release"], "v0.112.0")
            self.assertEqual(
                set(catalog["examples"]), {"fluid " + run for run in self.index}
            )
            for run in self.index:
                folder = f"fluid/{run}/"
                entry = catalog["examples"]["fluid " + run]
                for filename, digest in entry["files"].items():
                    self.assertEqual(
                        hashlib.sha256(z.read(folder + filename)).hexdigest(), digest
                    )
                model = json.loads(z.read(folder + "stokes.json"))
                self.assertEqual(
                    model["Models"]["fluid"]["setup"]["equation"], "StokesTransient"
                )
                self.assertEqual(
                    model["BoundaryConditions"]["fluid"]["velocity"]["ends"],
                    {"markers": ["left", "right"], "component": "y", "expr": "0"},
                )
                self.assertIn(
                    b"case.discretization=P2P1G1", z.read(folder + "stokes.cfg")
                )
                self.assertIn(
                    ("directory=" + entry["directory"] + "\n").encode(),
                    z.read(folder + "stokes.cfg"),
                )
                self.assertIn(b'Physical Curve("plate")', z.read(folder + "stokes.geo"))
                if run.startswith("stokes-wall-"):
                    cfg = model["Meshes"]["fluid"]
                    self.assertEqual(cfg["MeshAdaptation"][0]["event"], "after_import")
                    self.assertIn(
                        "meshes_fluid_distanceToRange_plate",
                        cfg["MeshAdaptation"][0]["metric"],
                    )

    def test_dataset_links(self):
        """Each link must point to a listed artifact and use the Girder file ID if published."""
        for run, items in self.index.items():
            self.assertIn(run, self.page)
            self.assertRegex(
                items["path"],
                r"^cfd/stokes-boundary-layer/fluid-2d-p2p1g1-[a-z0-9-]+/v0\.112\.0/r01$",
            )
            expected = {"archive", "recipe", "figure"}
            if run == "stokes-layer":
                expected.add("scene")
            self.assertEqual(set(items) - {"path", "folder_id", "view"}, expected)
            if run == "stokes-layer":
                self.assertEqual(
                    items["view"], {"isolines": {"field": "velocity-x", "value": 0}}
                )
            else:
                self.assertNotIn("view", items)
            for key in expected:
                item = items[key]
                self.assertRegex(item["sha256"], r"^[0-9a-f]{64}$")
                self.assertGreater(item["size"], 0)
                url = f"../_attachments/{CASE}/data/{run}/{item['name']}"
                if "folder_id" in items:
                    self.assertRegex(item["file_id"], r"^[0-9a-f]{24}$")
                    url = (
                        "https://girder.math.unistra.fr/api/v1/file/"
                        + item["file_id"]
                        + "/download"
                    )
                self.assertIn(url + "[", self.page)

    def test_tables(self):
        """Check all analytical values and signed measurement errors, including displayed rounding."""
        with (self.view / "comparison.csv").open() as source:
            data = list(csv.DictReader(source))
        self.assertEqual(len(data), 5 * len(self.index))
        for name in self.index:
            rows = [r for r in data if r["selector"] == name]
            self.assertEqual(
                [float(r["height_m"]) for r in rows], [0.1, 0.2, 0.4, 0.8, 2]
            )
            for row in rows:
                amp = float(row["amplitude_measured_m_s"])
                ref = float(row["amplitude_reference_m_s"])
                err, lag = (
                    float(row[f]) for f in ("amplitude_error_percent", "delay_ms")
                )
                exact = math.exp(-math.sqrt(math.pi) * float(row["height_m"]))
                self.assertAlmostEqual(exact, ref, places=12)
                self.assertAlmostEqual(100 * (amp / ref - 1), err)
                self.assertTrue(math.isfinite(lag) and abs(lag) <= 500)
                if name != "stokes-layer" and row != rows[-1]:
                    continue
                self.assertIn(f"|{err:+.3f} |{lag:+.3f}".replace("-", "−"), self.page)
                if name == "stokes-layer":
                    self.assertIn(f"|{ref:.6f} |{amp:.6f}", self.page)
        rms = {
            r["selector"]: float(r["full_rmse_m_s"])
            for r in data
            if r["height_m"] == "2.0"
        }
        for coarse, fine in (
            ("stokes-coarse", "stokes-layer"),
            ("stokes-layer", "stokes-small-step"),
        ):
            ratio = rms[coarse] / rms[fine]
            self.assertTrue(3.7 < ratio < 4.1)

    def test_remesh(self):
        """Only mesh settings and the output folder vary between the two MMG runs."""
        names = {name for name in self.index if name.startswith("stokes-wall-")}
        self.assertEqual(names, {"stokes-wall-5", "stokes-wall-8"})
        self.assertIn("[[plate-mesh]]", self.page)
        self.assertIn("wall-comparison.png", self.page)
        with ZipFile(self.view / "inputs.zip") as z:
            base = "fluid/stokes-layer/stokes."
            baseline = json.loads(z.read(base + "json"))
            for name in sorted(names):
                prefix = "fluid/" + name + "/stokes."
                self.assertEqual(z.read(base + "geo"), z.read(prefix + "geo"))
                self.assertEqual(
                    z.read(base + "cfg").splitlines()[1:],
                    z.read(prefix + "cfg").splitlines()[1:],
                )
                model = json.loads(z.read(prefix + "json"))
                for key in (
                    "Materials",
                    "Models",
                    "InitialConditions",
                    "BoundaryConditions",
                    "PostProcess",
                ):
                    self.assertEqual(model[key], baseline[key])
                params = model["Parameters"]
                self.assertAlmostEqual(params["hw"] * int(name[-1]), 0.5641895835477563)
                self.assertAlmostEqual(params["band"], 3 * 0.5641895835477563)
                self.assertEqual(params["hb"], 0.36)
                self.assertIn(f"fpp run fluid {name}", self.page)


if __name__ == "__main__":
    unittest.main()
