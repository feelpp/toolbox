# SPDX-FileCopyrightText: 2026 University of Strasbourg
# SPDX-License-Identifier: GPL-3.0-only
"""Check manual inputs and the commands readers can copy, without a solver."""

import csv
import hashlib
import json
import math
import re
import tempfile
import unittest
import zipfile
from itertools import pairwise
from pathlib import Path
from typing import ClassVar

from fpp_catalog import CONDUCTOR_RELEASE, RELEASE, ROOT, catalog_archive, render


class CatalogTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name) / RELEASE
        self.case = self.root / "fluid" / "example"
        self.case.mkdir(parents=True)
        self.cfg = self.case / "case.cfg"
        self.cfg.write_text(
            "directory=fluid/case\n[fluid]\nfilename=$cfgdir/model.json\n"
        )
        (self.case / "model.json").write_text('{"filename":"$cfgdir/mesh.geo"}\n')
        (self.case / "mesh.geo").write_text("// geometry\n")

    def test_published_catalog(self):
        """Detect changed input bytes and missing or extra variants in the manifest."""
        root = ROOT / RELEASE
        actual = (root / "catalog.json").read_text()
        self.assertEqual(render(root), actual)
        entries = json.loads(actual)["examples"]
        for key in (
            "heat motor",
            "fluid stokes-layer",
            "cfpdes predator-waves",
            "fluid step-389-1-profile",
        ):
            self.assertIn(key, entries)
        pages = ROOT.parents[1] / "pages"
        guide = (pages / "fpp-studies.adoc").read_text()
        for key in entries:
            self.assertRegex(guide, rf"fpp(?: --release 0\.112\.0)? run {re.escape(key)}\b", key)

    def test_release_catalog_archives(self):
        """A frozen edition downloads every hashed input in its local layout."""
        for release in (RELEASE, CONDUCTOR_RELEASE):
            root = ROOT / release
            manifest = render(root)
            path = ROOT / f"catalog-{release}.zip"
            self.assertEqual(path.read_bytes(), catalog_archive(root, manifest))
            with zipfile.ZipFile(path) as archive:
                self.assertEqual(archive.read("catalog.json"), manifest.encode())
                names = {"catalog.json"}
                for selector, recipe in json.loads(manifest)["examples"].items():
                    model, case = selector.split()
                    for filename, digest in recipe["files"].items():
                        relative = f"{model}/{case}/{filename}"
                        names.add(relative)
                        self.assertEqual(hashlib.sha256(archive.read(relative)).hexdigest(), digest)
                self.assertCountEqual(archive.namelist(), names)

    def test_heatfluid_manifest(self):
        """Check that the coupled driver has its own Noble profile."""
        self.cfg.write_text(self.cfg.read_text().replace("fluid/case", "heatfluid/case"))
        (self.root / "fluid").rename(self.root / "heatfluid")
        entries = json.loads(render(self.root))["examples"]
        self.assertEqual(list(entries), ["heatfluid example"])
        self.assertEqual(entries["heatfluid example"]["profiles"], ["noble"])
        self.assertEqual(entries["heatfluid example"]["directory"], "heatfluid/case")

    def test_changed_input(self):
        before = render(self.root)
        (self.case / "mesh.geo").write_text("// updated geometry\n")
        self.assertNotEqual(before, render(self.root))

    def test_missing_geometry(self):
        (self.case / "mesh.geo").unlink()
        with self.assertRaisesRegex(ValueError, "Missing sibling"):
            render(self.root)

    def test_unsafe_directory(self):
        self.cfg.write_text(self.cfg.read_text().replace("fluid/case", "../other"))
        with self.assertRaisesRegex(ValueError, "global CFG"):
            render(self.root)

    def test_unrelated_file(self):
        (self.case / "other.json").write_text("{}")
        with self.assertRaisesRegex(ValueError, "Unreferenced"):
            render(self.root)

    def test_symlink(self):
        (self.case / "redirect.geo").symlink_to(self.cfg)
        with self.assertRaisesRegex(ValueError, "symbolic link"):
            render(self.root)


class MotorTests(unittest.TestCase):
    """Relate the launch inputs to the full 3D balance and both section histories."""

    heat = ROOT.parents[2] / "heat"
    data = heat / "attachments/motor"
    case = ROOT / RELEASE / "heat/motor"

    def rows(self, name):
        with (self.data / name).open(newline="") as stream:
            return list(csv.DictReader(stream))

    def test_motor_inputs(self):
        model = json.loads((self.case / "motor.json").read_text())
        cfg = (self.case / "motor.cfg").read_text().splitlines()
        for line in (
            "case.dimension=3",
            "case.discretization=P1",
            "time-stepping=BDF",
            "order=2",
            "time-initial=285",
            "time-step=32",
            "time-final=4000",
        ):
            self.assertIn(line, cfg)
        grid = model["Meshes"]["heat"]["Import"]
        self.assertEqual(grid["filename"], "girder:{file:5b2a3040b0e9570499f6717f}")
        self.assertIs(grid["partition"], True)
        rows = self.rows("mesh.csv")
        bulk = {r["material_or_wall"]: r for r in rows if r["volume_mm3"]}
        film = [r for r in rows if r["area_mm2"]]
        self.assertEqual(sum(int(r["elements"]) for r in bulk.values()), 3635346)
        self.assertEqual(sum(int(r["elements"]) for r in film), 21996)
        wall = model["BoundaryConditions"]["heat"]["convective_heat_flux"]["ambient"]
        self.assertCountEqual(wall["markers"], [r["material_or_wall"] for r in film])
        self.assertEqual((float(wall["h"]), float(wall["Text"])), (0.00435, 293))
        self.assertCountEqual(model["Materials"], bulk)
        for name, material in model["Materials"].items():
            capacity = float(material["rho"]) * float(material["Cp"])
            self.assertAlmostEqual(
                float(bulk[name]["capacity_J_per_K"]),
                0.001 * capacity * float(bulk[name]["volume_mm3"]),
            )
        hot, passive = model["Models"]["heat"]
        self.assertEqual(hot["materials"], ["tekercs"])
        self.assertCountEqual(hot["materials"] + passive["materials"], bulk)
        self.assertEqual(
            hot["setup"]["heat-sources"]["expr"], "1000*(195+0.05379*t)*(t<1854)/111440.013:t"
        )
        sensors = model["PostProcess"]["heat"]["Measures"]["Points"]
        points = self.rows("sensors.csv")
        self.assertEqual(len(points), 29)
        self.assertEqual(sum(" " in p["touching_materials"] for p in points), 18)
        self.assertCountEqual(sensors, [p["sensor"] for p in points])
        for p in points:
            self.assertTrue(p["touching_materials"])
            self.assertTrue(set(p["touching_materials"].split()) <= bulk.keys())
            expected = sensors[p["sensor"]]["coord"].strip("{}").split(",")
            self.assertEqual([float(p[a + "_mm"]) for a in "xyz"], list(map(float, expected)))

    def test_motor_balance(self):
        rows = self.rows("balance.csv")
        self.assertEqual([float(r["time_s"]) for r in rows], list(range(285, 4000, 32)))
        volume = next(
            float(r["volume_mm3"])
            for r in self.rows("mesh.csv")
            if r["material_or_wall"] == "tekercs"
        )
        self.assertAlmostEqual(volume, 111440.013, delta=0.00012)
        energy = [0.0, 0.0]
        for i, r in enumerate(rows):
            t = float(r["time_s"])
            power = (195 + 0.05379 * t) * (t < 1854) * volume / 111440.013
            self.assertAlmostEqual(float(r["input_W"]), power, delta=1e-7)
            self.assertLess(float(r["max_probe_error_K"]), 1.53e-5)
            self.assertLess(abs(float(r["field_dE_J"])), 0.0027)
            self.assertLess(abs(float(r["field_dQ_W"])), 5.4e-7)
            energy.append(float(r["stored_J"]))
            if i:
                dt = (3 * energy[-1] - 4 * energy[-2] + energy[-3]) / 64
                defect = dt + float(r["outward_W"]) - float(r["input_W"])
                self.assertAlmostEqual(float(r["bdf2_defect_W"]), defect, delta=1e-11)
                self.assertLess(abs(defect), 1.95e-8)
        for key, peak, time in (
            ("winding_K", 425.75, 1853),
            ("magnets_K", 333.28, 2909),
            ("outward_W", 22.76, 3229),
        ):
            row = max(rows, key=lambda x: float(x[key]))
            self.assertAlmostEqual(float(row[key]), peak, places=2)
            self.assertEqual(float(row["time_s"]), time)
        sampled = sum(
            16 * (float(a["input_W"]) + float(b["input_W"])) for a, b in pairwise(rows)
        )
        exact = (1854 - 285) * (195 + 0.05379 * (285 + 1854) / 2)
        self.assertAlmostEqual(100 * (sampled / exact - 1), 1.12, places=2)
        released = sum(
            16 * (float(a["outward_W"]) + float(b["outward_W"])) for a, b in pairwise(rows)
        )
        self.assertAlmostEqual(100 * ((energy[-1] + released) / exact - 1), 0.266, places=3)

    def test_motor_views(self):
        page = (self.heat / "pages/motor/index.adoc").read_text()
        self.assertIn("fpp run heat motor\n", page)
        self.assertIn("xref:attachment$motor/heat-motor.json[", page)
        self.assertIn("role=study-view", page)
        self.assertIn("{files}/6b2a0f5c2db54981c18bc06a/download[", page)
        self.assertIn("{files}/6b2a0f602db54981c18bc076/download[", page)
        runs = json.loads((self.data / "heat-motor.json").read_text())
        self.assertEqual(set(runs), {"transverse", "axial"})
        self.assertEqual(len({run["scene"]["file_id"] for run in runs.values()}), 2)
        for name, run in runs.items():
            rows = self.rows(name + ".csv")
            self.assertEqual(run["scene"]["format"], "paired-p1-1")
            self.assertRegex(run["scene"]["file_id"], r"^[0-9a-f]{24}$")
            self.assertNotIn("href", run["scene"])
            self.assertLessEqual(run["scene"]["size"], 32 * 1024**2)
            self.assertRegex(run["scene"]["sha256"], r"^[0-9a-f]{64}$")
            self.assertEqual(run["states"], len(rows))
            self.assertEqual([float(r["time_s"]) for r in rows], list(range(317, 4000, 32)))
            self.assertEqual(float(rows[run["initial"]]["time_s"]), 1853)
            previous = 293.0
            for row in rows:
                current = float(row["area_mean_K"])
                rate = float(row["area_mean_rate_K_per_s"])
                self.assertAlmostEqual((current - previous) / 32, rate, delta=1e-10)
                previous = current

    def test_motor_scaling(self):
        samples = self.rows("scaling.csv")
        self.assertEqual([int(row["ranks"]) for row in samples], [8, 16, 32, 64, 128])
        baseline = float(samples[0]["mean_s"])
        for row in samples:
            p = int(row["ranks"])
            elapsed = [float(row[f"step{i}_s"]) for i in range(1, 6)]
            self.assertGreater(min(elapsed), 0)
            self.assertGreater(float(row["init_s"]), 0)
            mean = sum(elapsed) / len(elapsed)
            self.assertAlmostEqual(float(row["mean_s"]), mean)
            self.assertAlmostEqual(float(row["speedup"]), baseline / mean)
            self.assertAlmostEqual(float(row["efficiency_pct"]), 800 * baseline / mean / p)
            self.assertLess(float(row["max_delta_T_K"]), 2.04e-6)
            self.assertLess(float(row["max_delta_E_J"]), 5.3e-7)
            self.assertLess(float(row["max_delta_loss_W"]), 1.4e-8)
            self.assertLess(float(row["max_defect_W"]), 2e-8)


class CycloneTests(unittest.TestCase):
    """Keep the hydraulic inputs, mesh levels and recorded frames in agreement."""

    module = ROOT.parents[2] / "cfd"
    data = module / "attachments/cyclone"
    cases = ROOT / RELEASE / "fluid"

    def test_cyclone_runs(self):
        """Check each command, inlet target, mesh event and dataset offline."""
        page = (self.module / "pages/cyclone/index.adoc").read_text()
        with (self.data / "comparison.csv").open(newline="") as stream:
            rows = {
                r["example"].removeprefix("cyclone-"): r for r in csv.DictReader(stream)
            }
        datasets = json.loads((self.data / "datasets.json").read_text())
        self.assertEqual(len(rows), 14)
        self.assertEqual(sum(int(row["states"]) for row in rows.values()), 285)
        self.assertCountEqual(datasets, rows)
        self.assertIn("xref:attachment$cyclone/datasets.json[", page)
        self.assertIn("role=study-view", page)
        self.assertNotIn("<iframe", page)
        self.assertIn(":page-parent: index.adoc", page)
        files = set()
        for key, row in rows.items():
            with self.subTest(case=key):
                folder = self.cases / row["example"]
                model = json.loads((folder / "cyclone.json").read_text())
                cfg = (folder / "cyclone.cfg").read_text()
                self.assertIn("fpp run fluid " + row["example"] + "\n", page)
                self.assertNotIn("turbulence", model["Models"]["fluid"]["setup"])
                props = model["Materials"]["internal_volume"]
                target = (
                    float(row["Re"])
                    * props["mu"]
                    * (0.0021 + 0.0044)
                    / (2 * props["rho"])
                )
                self.assertAlmostEqual(model["Parameters"]["Q"] / target, 1)
                self.assertLess(float(row["max_relative_flux_error"]), 2e-11)
                self.assertEqual(
                    (row["inlet_faces"], row["outlet_faces"]), ("50", "34")
                )
                if row["last_s"]:
                    step = float(re.search(r"^time-step=(.+)$", cfg, re.MULTILINE)[1])
                    self.assertAlmostEqual(
                        (int(row["states"]) - 1) * step, float(row["last_s"])
                    )
                else:
                    self.assertEqual(row["states"], "1")
                    self.assertNotIn("[ts]", cfg)
                mesh = model["Meshes"]["fluid"]
                if key.isdigit():
                    self.assertEqual(model["Parameters"]["Re"], int(key))
                    self.assertEqual(mesh["DistanceToRange"]["wall"]["markers"], "wall")
                    (rule,) = mesh["MeshAdaptation"]
                    self.assertEqual(rule["event"], "after_import")
                    self.assertIn("meshes_fluid_distanceToRange_wall", rule["metric"])
                    self.assertCountEqual(
                        rule["required_markers"], ["inlet", "gas_outlet"]
                    )
                    base = rows[key + "-base"]
                    self.assertEqual(base["last_s"], row["last_s"])
                    self.assertLess(
                        float(row["wall_height_mm"]), float(base["wall_height_mm"])
                    )
                    self.assertGreater(int(row["tetrahedra"]), int(base["tetrahedra"]))
                    self.assertTrue((self.data / f"re{key}.png").is_file())
                else:
                    self.assertNotIn("MeshAdaptation", mesh)
                    self.assertEqual(row["tetrahedra"], "6065")
                entry = datasets[key]
                self.assertTrue(entry["folder"].startswith("cfd/cyclone/"))
                self.assertTrue(entry["folder"].endswith(f"/{RELEASE}/r01"))
                for kind in ("archive", "figure", "scene", "recipe"):
                    record = entry[kind]
                    self.assertRegex(record["sha256"], r"^[0-9a-f]{64}$")
                    self.assertGreater(record["size"], 0)
                    self.assertRegex(record["file_id"], r"^[0-9a-f]{24}$")
                    self.assertIn(record["file_id"], page)
                    files.add(record["file_id"])
        self.assertEqual(len(files), 56)


class CoefficientFormTests(unittest.TestCase):
    """Check the study links, input provenance and numerical claims without a solver."""

    module = ROOT.parents[2] / "cfpdes"
    pages = module / "pages"
    data = module / "attachments"
    runs: ClassVar[dict] = {
        "predator-waves": (8, 0.5, 250),
        "predator-h8-dt025": (8, 0.25, 50),
        "predator-h5-dt05": (5, 0.5, 50),
        "predator-pilot": (5, 0.25, 50),
    }

    skew: ClassVar[dict] = {
        f"skew-{method}{suffix}": (method, h, cells)
        for method in ("galerkin", "supg", "shock")
        for suffix, h, cells in (
            ("-coarse", 0.06, 703),
            ("", 0.03, 2706),
            ("-fine", 0.015, 10509),
        )
    }

    hills: ClassVar[dict] = {
        # Target size, step, final L² error, mass change (%) and peak distance.
        "rotating-hill-wide": (0.1, 0.01, 0.013725, -0.2362, 0.00473),
        "rotating-hill-coarse": (0.05, 0.01, 0.003903, -0.1349, 0.02418),
        "rotating-hill": (0.025, 0.01, 0.002071, -0.0729, 0.00321),
        "rotating-hill-dt02": (0.05, 0.02, 0.004002, -0.1349, 0.02418),
        "rotating-hill-dt04": (0.05, 0.04, 0.005426, -0.1349, 0.02418),
    }

    transport: ClassVar[dict] = {
        # Dimension, Péclet number and retained mass (%) at the last export.
        "taylor-2d-pe10": (2, 10, 67.58),
        "taylor-2d-pe30": (2, 30, 82.67),
        "taylor-2d-pe50": (2, 50, 89.00),
        "taylor-3d-pe10": (3, 10, 74.53),
        "taylor-3d-pe30": (3, 30, 88.03),
        "taylor-3d-pe50": (3, 50, 92.29),
        "taylor-3d-pe30-fine": (3, 30, 99.598),
    }

    def test_gallery(self):
        """Every tile has a unique target, an image and a route back in Antora."""
        gallery = (self.pages / "index.adoc").read_text()
        nav = (self.module / "nav.adoc").read_text()
        catalog = (self.pages / "case-catalog.adoc").read_text()
        self.assertIn(":page-cards-layout: topics", gallery)
        self.assertIn(":page-cards-filter: true", gallery)
        self.assertNotIn("<script", gallery)
        tags = re.search(r"^:page-cards-tag: (.*)$", gallery, re.MULTILINE)[1].split(", ")
        targets, images, categories = [], [], []
        for path in self.pages.rglob("*.adoc"):
            attrs = dict(re.findall(r"^:([\w-]+): (.+)$", path.read_text(), re.MULTILINE))
            groups = set(tags).intersection(attrs.get("page-tags", "").split(", "))
            if not groups:
                continue
            self.assertEqual(len(groups), 1)
            targets.append(str(path.relative_to(self.pages).with_suffix("")))
            images.append(attrs["page-illustration"])
            categories.extend(attrs["page-card-types"].split(", "))
            self.assertTrue(attrs["page-card-title"] and attrs["page-card-keywords"])
        self.assertEqual(categories.count("Computed fields"), 9)
        self.assertEqual(categories.count("Model inputs"), 13)
        self.assertEqual(categories.count("Benchmarks"), 2)
        self.assertEqual(len(targets), 23)
        self.assertEqual(len(set(targets)), len(targets))
        self.assertEqual(len(images), len(targets))
        self.assertEqual(catalog.count("* anchor:solver-"), 26)
        self.assertTrue(nav.startswith("* xref:index.adoc[Coefficient Form PDEs"))
        groups = re.findall(r"^\*\* (.+)$", nav, re.MULTILINE)
        self.assertEqual(
            groups,
            [
                "Reference",
                "Transport and diffusion",
                "Nonlinear problems",
                "Flow and heat transfer",
                "Meshes and mechanics",
                "Electromagnetism",
            ],
        )
        # A page must have one parent for Antora to build its breadcrumb trail.
        entries = re.findall(r"^\*\*\* xref:(.+?)\.adoc\[", nav, re.MULTILINE)
        reference = ["theory", "manual", "coefficientformpdes", "case-catalog"]
        self.assertCountEqual(entries, [*targets, *reference, "toolbox", "unit-square"])
        for image in images:
            self.assertTrue((self.module / "images" / image).is_file(), image)
        for target in targets:
            page = target + ".adoc"
            self.assertIn(f"xref:{page}[", catalog)
            body = (self.pages / page).read_text()
            self.assertIn("xref:index.adoc[", body)
            self.assertNotIn("prepare.py", body)

    def test_public_inputs(self):
        """Bind each command and data link to the bytes used for its published run."""
        manifest = json.loads(
            Path(__file__).with_name("cfpdes-results.json").read_text()
        )
        viewers = {
            study: json.loads((self.data / folder / "datasets.json").read_text())
            for study, folder in (
                ("rotating-hill", "rotation"),
                ("prey-predator", "populations"),
                ("cahn-hilliard", "phase"),
                ("taylor-green-vortex", "transport"),
            )
        }
        studies = {
            **dict.fromkeys(self.hills, "rotating-hill"),
            **dict.fromkeys(self.skew, "skew-supg"),
            **dict.fromkeys(self.transport, "taylor-green-vortex"),
            "phase-2d": "cahn-hilliard",
            "spinodal-2d": "cahn-hilliard",
            "spinodal-3d": "cahn-hilliard",
            "bridge-iso": "heat/ISO_10211_2007",
            "reactive-diffusive": "reaction-diffusion",
            **dict.fromkeys(self.runs, "prey-predator"),
        }
        self.assertEqual(set(manifest), set(studies))
        for name, folder in studies.items():
            body = (self.pages / folder / "index.adoc").read_text()
            self.assertIn(f"fpp run cfpdes {name}", body)
            if "{dataset}" in body:
                base = "https://girder.math.unistra.fr/api/v1/file"
                self.assertIn(f":dataset: {base}", body.splitlines())
                body = body.replace("{dataset}", base)
            directory = ROOT / RELEASE / "cfpdes" / name
            files = {
                f.name: hashlib.sha256(f.read_bytes()).hexdigest()
                for f in directory.iterdir()
            }
            run = manifest[name]
            self.assertEqual(files, run["inputs"])
            self.assertIn(f"/{RELEASE}/", run["path"])
            temporal = folder in viewers
            roles = ["archive", "recipe", "fields" if temporal else "scene"]
            if name == "phase-2d":
                roles.append("scene")
            for role in roles:
                resource = run["files"][role]
                self.assertIn(f"/file/{resource['id']}/download", body)
                if role == "fields":
                    scene = viewers[folder][name]["scene"]
                    self.assertEqual(scene["file_id"], resource["id"])
                    self.assertEqual(scene["sha256"], resource["sha256"])
                    self.assertGreater(scene["size"], 0)
                    self.assertIn("role=study-view", body)
                    self.assertNotIn("<iframe", body)
                    if folder == "cahn-hilliard":
                        self.assertEqual(scene["format"], "phase-1")

    def test_skew_comparison(self):
        """Check matched meshes, method switches, front measurements and scene pins."""
        folder = self.data / "skew"
        page = (self.pages / "skew-supg/index.adoc").read_text()
        self.assertIn("xref:attachment$skew/datasets.json[", page)
        self.assertIn("role=study-view", page)
        self.assertNotIn("<iframe", page)
        with (folder / "comparison.csv").open(newline="") as stream:
            rows = {r["case"]: r for r in csv.DictReader(stream)}
        self.assertEqual(set(rows), set(self.skew))
        scenes = json.loads((folder / "datasets.json").read_text())
        manifest = json.loads(
            Path(__file__).with_name("cfpdes-results.json").read_text()
        )
        self.assertEqual(set(scenes), set(self.skew))
        models = {}
        for name, (method, h, count) in self.skew.items():
            with self.subTest(case=name):
                root = ROOT / RELEASE / "cfpdes" / name
                cfg = (root / "bench2d.cfg").read_text().splitlines()
                self.assertIn("stabilization.type=supg", cfg)
                self.assertIn(f"stabilization={int(method != 'galerkin')}", cfg)
                self.assertIn(
                    f"stabilization.gls.shock-capturing={int(method == 'shock')}", cfg
                )
                model = json.loads((root / "bench2d.json").read_text())
                self.assertEqual(model["Meshes"]["cfpdes"]["Import"]["hsize"], h)
                inputs = (model, (root / "bench2d.geo").read_bytes())
                self.assertEqual(inputs, models.setdefault(h, inputs))
                row = rows[name]
                self.assertEqual(float(row["h"]), h)
                self.assertEqual(int(row["triangles"]), count)
                self.assertTrue(0 <= float(row["residual"]) < 1e-8)
                self.assertLess(float(row["minimum"]), 0)
                self.assertGreater(float(row["maximum"]), 1)
                outside = int(row["below"]) + int(row["above"])
                percent = 100 * outside / int(row["interior"])
                self.assertIn(f"{percent:.2f}%", page)
                self.assertEqual(float(row["jump"]), 1)
                self.assertEqual(float(row["corner"]), 1)
                self.assertIn(f"skew/{name}.csv", page)
                with (folder / f"{name}.csv").open(newline="") as stream:
                    cut = [
                        (float(r["y"]), float(r["u"])) for r in csv.DictReader(stream)
                    ]
                self.assertEqual((cut[0], cut[-1]), ((0, 1), (1, 0)))
                edges = list(pairwise(cut))
                self.assertTrue(
                    all(y < z and math.isfinite(u) for (y, u), (z, _) in edges)
                )

                def down(level, edges=edges):
                    return [
                        y + (z - y) * (level - u) / (v - u)
                        for (y, u), (z, v) in edges
                        if u >= level > v
                    ]

                mid = down(0.5)
                self.assertEqual(len(mid), int(row["crossings"]))
                if method == "galerkin":
                    self.assertGreater(len(mid), 1)
                    self.assertEqual((row["width"], row["y50"]), ("", ""))
                else:
                    self.assertEqual(len(mid), 1)
                    self.assertAlmostEqual(float(row["y50"]), mid[0])
                    width = min(y for y in down(0.1) if y > mid[0]) - max(
                        y for y in down(0.9) if y < mid[0]
                    )
                    self.assertAlmostEqual(float(row["width"]), width)
                    self.assertIn(f"{width:.4f}", page)
                scene = manifest[name]["files"]["scene"]
                self.assertEqual(scenes[name]["scene"]["file_id"], scene["id"])
                self.assertEqual(scenes[name]["scene"]["sha256"], scene["sha256"])
                figure = manifest[name]["files"]["figure"]["id"]
                self.assertIn(f"/{figure}/download", page)

    def test_hill_inputs(self):
        """Check the five DG runs use the same flow, output cadence and element data."""
        for name, (h, step, *_) in self.hills.items():
            with self.subTest(case=name):
                root = ROOT / RELEASE / "cfpdes" / name
                cfg = (root / "case_dg.cfg").read_text().splitlines()
                self.assertIn(f"directory=toolboxes/coefficientformpdes/adr/{name}", cfg)
                self.assertIn("time-stepping=Theta", cfg)
                self.assertIn("time-stepping.theta.value=0.5", cfg)
                self.assertIn(f"time-step={step}", cfg)
                self.assertIn(f"freq={round(0.04 / step)}", cfg)
                model = json.loads((root / "case_dg.json").read_text())
                self.assertEqual(model["Meshes"]["cfpdes"]["Import"]["hsize"], h)
                setup = model["Models"]["equation1"]["setup"]
                self.assertEqual(setup["unknown"]["basis"], "Pdh1")
                self.assertEqual(setup["coefficients"], {"d": 1, "beta": "{y,-x}:x:y"})
                post = model["PostProcess"]["cfpdes"]
                self.assertEqual(post["Exports"]["fields"], ["equation1.solution"])
                for i, key in enumerate(("dx", "dy")):
                    slope = post["Exports"]["expr"][key]
                    self.assertEqual(slope["representation"], ["element"])
                    self.assertIn(f"equation1_grad_u_{i}", slope["expr"])
                self.assertEqual(post["Measures"]["Statistics"]["error2"]["quad"], 8)

    def test_hill_series(self):
        """Compare every peak with the clockwise orbit at its actual export time."""
        page = (self.pages / "rotating-hill/index.adoc").read_text()
        self.assertIn("xref:attachment$rotation/datasets.json[", page)
        self.assertIn("role=study-view", page)
        self.assertNotIn("<iframe", page)
        for name, (_, _, error, drift, distance) in self.hills.items():
            with self.subTest(case=name):
                path = f"rotation/{name}.csv"
                self.assertIn(f"xref:attachment${path}[", page)
                with (self.data / path).open(newline="") as stream:
                    rows = [
                        {k: float(v) for k, v in row.items()} for row in csv.DictReader(stream)
                    ]
                self.assertEqual(len(rows), 158)
                for i, r in enumerate(rows):
                    self.assertTrue(all(map(math.isfinite, r.values())))
                    t = i * 0.04
                    self.assertAlmostEqual(r["time"], t)
                    x = 0.3 * (math.cos(t) + math.sin(t))
                    y = 0.3 * (math.cos(t) - math.sin(t))
                    self.assertAlmostEqual(r["exact_x"], x)
                    self.assertAlmostEqual(r["exact_y"], y)
                    self.assertAlmostEqual(
                        r["peak_distance"], math.hypot(r["peak_x"] - x, r["peak_y"] - y)
                    )
                    change = 100 * (r["mass"] / rows[0]["mass"] - 1)
                    self.assertAlmostEqual(r["mass_drift_pct"], change)
                    self.assertGreater(r["l2_error"], 0)
                final = rows[-1]
                self.assertAlmostEqual(final["l2_error"], error, places=6)
                self.assertAlmostEqual(final["mass_drift_pct"], drift, places=4)
                self.assertAlmostEqual(final["peak_distance"], distance, places=5)
                self.assertIn(f"{error:.6f}", page)

    def test_transport_inputs(self):
        """Check the absorbing wall, prescribed flow and time grid in both domains."""
        velocities = {
            2: "{sin(pi*x)*cos(pi*y),-cos(pi*x)*sin(pi*y)}:x:y",
            3: ("{sin(pi*x)*cos(pi*y)*cos(pi*z),-0.5*cos(pi*x)*sin(pi*y)*cos(pi*z),"
                "-0.5*cos(pi*x)*cos(pi*y)*sin(pi*z)}:x:y:z"),
        }
        for name, (dim, pe, _) in self.transport.items():
            with self.subTest(case=name):
                root = ROOT / RELEASE / "cfpdes" / name
                cfg = (root / "tracer.cfg").read_text().splitlines()
                fine = name.endswith("-fine")
                for line in (
                    f"case.dimension={dim}", "time-stepping=BDF", "bdf.order=2",
                    "time-step=0.01", "freq=5",
                    "time-final=0.201" if fine else "time-final=2.51",
                ):
                    self.assertIn(line, cfg)
                model = json.loads((root / "tracer.json").read_text())
                self.assertEqual(model["Parameters"]["Pe"], pe)
                equation = model["Models"]["tracer"]["setup"]
                self.assertEqual(equation["unknown"]["basis"], "Pch2" if dim == 2 else "Pch1")
                self.assertEqual(
                    equation["coefficients"],
                    {"d": "1", "c": "1/Pe:Pe", "f": "0", "beta": velocities[dim]},
                )
                walls = model["BoundaryConditions"]["tracer"]
                for kind, key, marker in (
                    ("Dirichlet", "sink", "Gamma_D"), ("Neumann", "insulated", "Gamma_N")
                ):
                    self.assertEqual(walls[kind][key], {"expr": "0", "markers": marker})
                if dim == 3:
                    geo = (root / "cube.geo").read_text()
                    self.assertIn("n = 36;" if fine else "n = 24;", geo)
                    self.assertIn('Physical Surface("Gamma_D") = {1}', geo)
                else:
                    geo = (root / "square.geo").read_text()
                    self.assertIn('Physical Curve("Gamma_D") = {1}', geo)

    def test_transport_series(self):
        """Match every export, the reported retention and the early mesh comparison."""
        page = (self.pages / "taylor-green-vortex/index.adoc").read_text()
        self.assertIn("xref:attachment$transport/datasets.json[", page)
        self.assertIn("role=study-view", page)
        self.assertNotIn("<iframe", page)
        histories = {}
        for name, (dim, _, retained) in self.transport.items():
            with self.subTest(case=name):
                path = f"transport/{name}.csv"
                self.assertIn(f"xref:attachment${path}", page)
                with (self.data / path).open() as stream:
                    rows = [
                        {k: float(v) for k, v in row.items()} for row in csv.DictReader(stream)
                    ]
                histories[name] = rows
                fine = name.endswith("-fine")
                self.assertEqual(len(rows), 5 if fine else 51)
                initial = 3 * math.pi * (0.4**2 / 5 if dim == 2 else 16 * 0.4**3 / 105)
                # Interpolation of the compact profiles changes the initial mass slightly.
                self.assertTrue(math.isclose(rows[0]["mass"], initial, rel_tol=2e-4))
                for i, row in enumerate(rows):
                    self.assertTrue(all(map(math.isfinite, row.values())))
                    self.assertAlmostEqual(row["time"], i / 20, places=12)
                    self.assertAlmostEqual(row["retained_pct"], 100 * row["mass"] / rows[0]["mass"])
                    self.assertLessEqual(row["minimum"], row["maximum"])
                    self.assertGreater(row["l2"], 0)
                precision = 3 if fine else 2
                self.assertAlmostEqual(rows[-1]["retained_pct"], retained, places=precision)
                self.assertIn(f"{retained:.{precision}f}%", page)
        for name, minimum in (("taylor-3d-pe30", -0.003956), ("taylor-3d-pe30-fine", -0.000828)):
            self.assertAlmostEqual(histories[name][3]["minimum"], minimum, places=6)
        lowest = min(histories["taylor-3d-pe50"], key=lambda row: row["minimum"])
        self.assertAlmostEqual(lowest["minimum"], -0.00452, places=5)
        self.assertEqual(lowest["time"], 0.25)

    def test_phase_series(self):
        """Check each export time, the energy split and the measured mass drift bounds."""
        page = (self.pages / "cahn-hilliard/index.adoc").read_text()
        self.assertIn("xref:attachment$phase/datasets.json[", page)
        self.assertIn("role=study-view", page)
        self.assertNotIn("<iframe", page)
        index = json.loads((self.data / "phase/datasets.json").read_text())
        self.assertEqual(list(index), ["spinodal-2d", "spinodal-3d", "phase-2d"])
        cases = {
            "phase-2d": (100, 2.5e-6, 8.69e-9, 1.94669),
            "spinodal-2d": (100, 1.25e-6, 2.05e-9, 3.34283),
            "spinodal-3d": (61, 1e-4, 8.61e-10, 0.467033),
        }
        for name, (count, dt, drift, final) in cases.items():
            with self.subTest(case=name):
                path = f"phase/{name}/history.csv"
                self.assertIn(f"xref:attachment${path}", page)
                with (self.data / path).open() as stream:
                    rows = [
                        {k: float(v) for k, v in row.items()} for row in csv.DictReader(stream)
                    ]
                self.assertEqual(len(rows), count)
                for i, row in enumerate(rows):
                    self.assertTrue(all(map(math.isfinite, row.values())))
                    self.assertAlmostEqual(row["time"], i * dt, places=12)
                    self.assertLessEqual(abs(row["mass"] - rows[0]["mass"]), drift)
                    self.assertAlmostEqual(row["energy"], row["bulk"] + row["gradient"], places=12)
                    if i:
                        self.assertLess(row["energy"], rows[i - 1]["energy"])
                self.assertAlmostEqual(rows[-1]["energy"], final, places=5)
                if name.startswith("spinodal-"):
                    self.assertAlmostEqual(rows[0]["mass"], 0.5, places=6)
                    self.assertLess(rows[-1]["min_c"], 0.1)
                    self.assertGreater(rows[-1]["max_c"], 0.9)

    def test_population_series(self):
        """Compare every common output time and both columns of the published table."""
        page = (self.pages / "prey-predator/index.adoc").read_text()
        histories = {}
        for name, (h, step, end) in self.runs.items():
            source = ROOT / RELEASE / "cfpdes" / name
            cfg = (source / "predator-prey.cfg").read_text()
            for option in (f"time-step={step}", f"time-final={end}", "freq=2"):
                self.assertIn(option, cfg.splitlines())
            self.assertEqual(cfg.count("time-stepping=Theta"), 2)
            self.assertIn(f"h = {h};", (source / "square2d.geo").read_text())
            self.assertIn(f'"hsize":{h} ', (source / "predator-prey.json").read_text())
            with (self.data / "populations" / name / "samples.csv").open() as stream:
                rows = [
                    {key: float(value) for key, value in row.items()}
                    for row in csv.DictReader(stream)
                ]
            frames = round(end / (2 * step)) + 1
            self.assertEqual(
                [r["time"] for r in rows], [2 * step * i for i in range(frames)]
            )
            for row in rows:
                for species in ("prey", "predator"):
                    low, mean, high = (
                        row[species + key] for key in ("_min", "_mean", "_max")
                    )
                    self.assertTrue(0 < low <= mean <= high < math.inf, (name, row))
            common = [r for r in rows if r["time"].is_integer() and r["time"] <= 50]
            self.assertEqual(len(common), 51)
            histories[h, step] = common
            u, v = common[-1]["prey_mean"], common[-1]["predator_mean"]
            self.assertIn(f"|{h} |{step:.2f} |{frames} |{u:.6f} |{v:.6f}", page)
        for step in (0.25, 0.5):
            for a, b in zip(histories[5, step], histories[8, step]):
                self.assertEqual(a["time"], b["time"])
                self.assertLess(abs(a["predator_mean"] - b["predator_mean"]), 1.09e-5)
                self.assertLess(abs(a["prey_mean"] - b["prey_mean"]), 6.52e-6)
        for h in (5, 8):
            change = (
                histories[h, 0.25][-1]["predator_mean"]
                - histories[h, 0.5][-1]["predator_mean"]
            )
            self.assertAlmostEqual(change, 0.03147, places=5)

    def test_phase_and_bridge(self):
        """Use recorded times for the mass check and the nine distinct ISO probes."""
        with (self.data / "gallery/phase.csv").open() as stream:
            rows = list(csv.DictReader(stream))
        self.assertEqual(len(rows), 100)
        initial = float(rows[0]["integral_c"])
        for i, row in enumerate(rows):
            self.assertAlmostEqual(float(row["time"]), i * 2.5e-6, places=10)
            self.assertLess(abs(float(row["integral_c"]) - initial), 8.69e-9)
        with (self.data / "gallery/probes.csv").open() as stream:
            probes = list(csv.DictReader(stream))
        self.assertCountEqual([row["probe"] for row in probes], list("ABCDEFGHI"))
        for row in probes:
            delta = float(row["model_degC"]) - float(row["target_degC"])
            self.assertAlmostEqual(delta, float(row["delta_K"]))
            self.assertLess(abs(delta), 0.04)
