# SPDX-FileCopyrightText: 2026 University of Strasbourg
# SPDX-License-Identifier: GPL-3.0-only
"""Cross-check the isothermal step studies without a solver or network access."""

import csv
import hashlib
import json
import re
import subprocess
import sys
import unittest
from pathlib import Path
from zipfile import ZipFile

MODULES = Path(__file__).resolve().parents[2] / "toolboxes/modules"
CFD = MODULES / "cfd"
CASE = "laminar_isothermal_backward_facing_step"
ATT = CFD / "attachments" / CASE
INPUTS = MODULES / "ROOT/attachments/fpp/v0.112.0"


def rows(name):
    """Read the exact CSV delivered with the manual."""
    with (ATT / name).open(encoding="utf-8") as stream:
        return list(csv.DictReader(stream))


class IsothermalStepTests(unittest.TestCase):
    def setUp(self):
        self.views = json.loads((ATT / "datasets.json").read_text())

    def test_gallery_and_legacy_pages(self):
        """Keep both URLs and one entry in the gallery."""
        hub = (CFD / "pages/backwardstep/index.adoc").read_text()
        detail = (CFD / "pages" / CASE / "index.adoc").read_text()
        self.assertIn(":tags: case", hub)
        self.assertIn(f"xref:{CASE}/index.adoc[", hub)
        self.assertIn("xref:backwardstep/elman.adoc[", hub)
        self.assertNotIn(":page-tags:", detail)
        self.assertIn(":page-parent: backwardstep/index.adoc", detail)
        self.assertIn(f":step-data: {CASE}", detail)
        self.assertIn("xref:attachment${step-data}/datasets.json[", detail)
        self.assertIn("role=study-view", detail)
        self.assertNotIn("<iframe", detail)
        self.assertEqual(next(iter(self.views)), "step-389-1-profile")
        for anchor in (
            "app-A",
            "data-reattach",
            "_velocity_profiles_at_re1095",
            "_references",
        ):
            self.assertIn(f"[[{anchor}]]", detail)
        for selector in re.findall(
            r"^fpp run fluid (step-\S+)", detail, flags=re.MULTILINE
        ):
            self.assertIn(selector, self.views)

    def test_downloads_match_the_selected_run(self):
        """Keep each field ZIP, archive, figure and recipe on the correct row."""
        page = (CFD / "pages" / CASE / "index.adoc").read_text()
        self.assertIn(":step-files: https://girder.math.unistra.fr/api/v1/file", page)
        for key, run in self.views.items():
            with self.subTest(key=key):
                marker = f"|{run['title']}\n|`{key}`\n|"
                self.assertEqual(page.count(marker), 1)
                links = page.split(marker)[1].splitlines()[0]
                ids = re.findall(r"\{step-files\}/([0-9a-f]{24})/download", links)
                roles = ("archive", "scene", "figure", "recipe")
                self.assertEqual(ids, [run[role]["file_id"] for role in roles])

    def test_download_replays_every_matched_station(self):
        """Check the downloadable script and its inputs against the page attachments."""
        names = {
            "check_step.py",
            "matched.csv",
            "profiles.csv",
            "comparison.csv",
            "mesh-study.csv",
            "reattachment.csv",
        }
        with ZipFile(ATT / "checks.zip") as archive:
            self.assertEqual(set(archive.namelist()), names)
            for name in names:
                self.assertEqual(archive.read(name), (ATT / name).read_bytes())
        subprocess.run(
            [sys.executable, "-IS", str(ATT / "check_step.py")],
            check=True,
            capture_output=True,
        )
        disputed = [r for r in rows("profiles.csv") if r["status"] == "disputed"]
        self.assertEqual(len(disputed), 19)
        for row in disputed:
            self.assertEqual(
                (row["Re_D"], row["x_over_S"], row["x_over_S_Armaly"], row["x_m"]),
                ("1095", "0", "-1.76", ""),
            )

    def test_view_matches_staged_flow_and_references(self):
        """Use bulk velocity and twice the inlet height for every named run."""
        entries = json.loads((INPUTS / "catalog.json").read_text())["examples"]
        lengths = {float(r["Re_S"]): r for r in rows("comparison.csv")}
        self.assertEqual(len(self.views), 12)
        matched = set()
        for key, run in self.views.items():
            entry = entries["fluid " + key]
            self.assertEqual(entry["config"], "step.cfg")
            source = INPUTS / "fluid" / key
            for name in ("step.cfg", "step.json", "step.geo"):
                raw = (source / name).read_bytes()
                self.assertEqual(hashlib.sha256(raw).hexdigest(), entry["files"][name])
            model = json.loads((source / "step.json").read_text())
            velocity = model["Parameters"]["ubar"]
            material = model["Materials"]["Fluid"]
            nu = material["mu"] / material["rho"]
            self.assertAlmostEqual(run["mean"], velocity)
            self.assertAlmostEqual(run["rd"], velocity * 0.0104 / nu)
            self.assertAlmostEqual(run["rs"], velocity * 0.0049 / nu)
            self.assertEqual(
                model["BoundaryConditions"]["fluid"]["pressure"]["outlet"]["expr"], 0
            )
            if run["reference"] is None:
                self.assertIn(run["rd"], (389, 1095))
                continue
            row = lengths[round(run["rs"], 2)]
            self.assertAlmostEqual(float(row["Re_S"]), run["rs"])
            self.assertEqual(float(row["reference_xr_S"]), run["reference"])
            self.assertAlmostEqual(float(row["computed_xr_S"]), run["xr"], delta=5.1e-7)
            matched.add(float(row["Re_S"]))
        self.assertEqual(set(lengths), matched)

    def test_overlays_use_the_solver_probe_coordinates(self):
        """Every plotted pair uses the same station and height as the JSON probe."""
        matches = rows("matched.csv")
        self.assertEqual(len(matches), 304)
        for key, run in self.views.items():
            samples = [r for r in matches if r["selector"] == key]
            if run["reference"] is not None:
                self.assertEqual(samples, [])
                continue
            model = json.loads((INPUTS / "fluid" / key / "step.json").read_text())
            points = model["PostProcess"]["fluid"]["Measures"]["Points"]
            expected = {0, 5.41, 11.84} if run["rd"] == 389 else {7.04, 19.04}
            self.assertEqual({float(r["x_over_S"]) for r in samples}, expected)
            for row in samples:
                probe = points[row["sample"]]
                self.assertEqual(probe["fields"], "velocity")
                x, y = map(float, probe["coord"].strip("{}").split(","))
                self.assertAlmostEqual(x, float(row["x_over_S"]) * 0.0049, places=10)
                self.assertAlmostEqual(y, float(row["y_m"]), places=10)

    def test_mesh_sensitivity_uses_comparable_data(self):
        """The two adaptations change target sizes while keeping the same probes."""
        study = {r["selector"]: r for r in rows("mesh-study.csv")}
        self.assertEqual(
            set(study), {k for k, r in self.views.items() if r["rd"] == 389}
        )
        for key, row in study.items():
            self.assertEqual(int(row["triangles"]), self.views[key]["cells"])
            self.assertAlmostEqual(float(row["xr_S"]), self.views[key]["xr"])
            self.assertLess(float(row["relative_flux_imbalance"]), 1e-7)
        base = json.loads((INPUTS / "fluid/step-389-1-profile/step.json").read_text())
        for mode, hw, hb in (("a", 0.00030, 0.00120), ("b", 0.00015, 0.00085)):
            key = "step-389-adapt-" + mode
            model = json.loads((INPUTS / "fluid" / key / "step.json").read_text())
            self.assertEqual(model["PostProcess"], base["PostProcess"])
            self.assertEqual(model["Materials"], base["Materials"])
            self.assertEqual(model["InitialConditions"], base["InitialConditions"])
            fluid = model["Meshes"]["fluid"]
            self.assertEqual(fluid["DistanceToRange"]["wall"]["markers"], "stepwall")
            self.assertEqual(fluid["MeshAdaptation"][0]["event"], "after_import")
            walls = model["BoundaryConditions"]["fluid"]["velocity"]
            self.assertEqual(walls["wall"], walls["stepwall"])
            self.assertEqual(
                (model["Parameters"]["hw"], model["Parameters"]["hb"]), (hw, hb)
            )
        coarse, fine = (study["step-389-adapt-" + mode] for mode in "ab")
        self.assertLess(
            float(fine["floor_median_edge_mm"]), float(coarse["floor_median_edge_mm"])
        )
        self.assertLess(abs(float(fine["xr_S"]) / float(coarse["xr_S"]) - 1), 0.0005)

    def test_field_archive_metadata(self):
        """Each scene has a distinct checksum, a source archive and a recipe."""
        digests = set()
        files = set()
        published = any("folder_id" in run for run in self.views.values())
        for run in self.views.values():
            self.assertRegex(run["folder"], r"^cfd/nafems-step/[\w-]+/v0\.112\.0/r\d+$")
            if published:
                self.assertRegex(run["folder_id"], r"^[0-9a-f]{24}$")
            for role in ("scene", "figure", "recipe", "archive"):
                item = run[role]
                self.assertRegex(item["sha256"], r"^[0-9a-f]{64}$")
                self.assertGreater(item["size"], 0)
                if published:
                    self.assertRegex(item["file_id"], r"^[0-9a-f]{24}$")
                    files.add(item["file_id"])
            digests.add(run["scene"]["sha256"])
        self.assertEqual(len(digests), len(self.views))
        if published:
            self.assertEqual(len(files), 4 * len(self.views))


if __name__ == "__main__":
    unittest.main()
