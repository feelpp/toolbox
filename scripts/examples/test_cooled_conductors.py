# SPDX-FileCopyrightText: 2026 University of Strasbourg
# SPDX-License-Identifier: GPL-3.0-only
"""Check the staged models and independent radial data without a solver or network."""

import configparser
import csv
import hashlib
import json
import math
import runpy
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from fpp_catalog import CONDUCTOR_RELEASE, ROOT, recipe
from test_hl31 import groups, model

STUDIES = ROOT / CONDUCTOR_RELEASE / "thermoelectric"
MODULE = ROOT.parents[2] / "thermoelectric"
RADIAL = MODULE / "attachments/quarterturn"


def inputs(name):
    return json.loads((STUDIES / name / "model.json").read_text())


class CooledConductors(unittest.TestCase):
    def test_release_and_solver_inputs(self):
        profile = (ROOT / "conductors-noble.json").read_bytes()
        launcher = json.loads(profile)
        instructions = (ROOT.parents[1] / "pages/fpp-studies.adoc").read_text()
        self.assertIn(hashlib.sha256(profile).hexdigest(), instructions)
        self.assertIn(launcher["commit"], instructions)
        self.assertEqual(launcher["release"], CONDUCTOR_RELEASE)
        noble = launcher["profiles"]["noble"]
        self.assertEqual(noble["sif"], f"feelpp-noble-{CONDUCTOR_RELEASE}.sif")
        self.assertEqual(noble["commit"], launcher["commit"])
        cases = {"electric hl-31-h1", "electric hl-31-h1h4"}
        cases.update(
            f"thermoelectric {part}-{law}"
            for part in ("quarterturn", "hl-31-h1")
            for law in ("constant", "temperature")
        )
        current = json.loads((STUDIES.parent / "catalog.json").read_text())
        previous = json.loads((ROOT / "v0.112.0/catalog.json").read_text())
        self.assertEqual(current["release"], CONDUCTOR_RELEASE)
        self.assertEqual(set(current["examples"]), cases)
        self.assertTrue(cases.isdisjoint(previous["examples"]))
        for key, spec in current["examples"].items():
            folder = STUDIES.parent.joinpath(*key.split())
            self.assertEqual(recipe(folder), spec)
            if "hl-31" in key:
                self.assertIn("ksp-rtol=1e-12", (folder / spec["config"]).read_text())

    def test_study_downloads_and_comparison_modes(self):
        files = set()
        for module, slug in (
            (MODULE.parent / "electric", "electromagnets"),
            (MODULE, "quarterturn"),
            (MODULE, "electromagnet"),
        ):
            folder = module / "attachments" / slug
            page = (module / "pages" / slug / "index.adoc").read_text()
            fields = json.loads((folder / "fields.json").read_text())
            self.assertEqual(len(fields), 2)
            self.assertIn(f"attachment${slug}/fields.json[", page)
            for view in fields.values():
                self.assertEqual(view["scene"]["format"], "surface-1")
                for kind in ("archive", "scene", "figure", "recipe"):
                    item = view[kind]
                    key = item["file_id"]
                    self.assertRegex(key, r"^[0-9a-f]{24}$")
                    self.assertRegex(item["sha256"], r"^[0-9a-f]{64}$")
                    self.assertGreater(item["size"], 0)
                    self.assertIn(f"/file/{key}/download", page)
                    files.add(key)
            if module == MODULE:
                fixed, variable = fields
                self.assertEqual(fields[fixed]["compare"], variable)
                self.assertEqual(fields[fixed]["group"], fields[variable]["group"])
                for view in fields.values():
                    self.assertTrue(view["steady"])
                    self.assertNotIn("samples", view)
            if slug == "electromagnet":
                continue
            if slug == "quarterturn":
                self.assertIn("attachment$quarterturn/profiles.json[", page)
                profiles = json.loads((folder / "profiles.json").read_text())
                self.assertEqual(profiles.keys(), fields.keys())
                for key, view in profiles.items():
                    for kind in ("archive", "scene", "figure", "recipe"):
                        self.assertEqual(view[kind], fields[key][kind])
            else:
                profiles = fields
            for view in profiles.values():
                self.assertNotIn("compare", view)
                samples = view["samples"]
                data = (folder / samples["href"]).read_bytes()
                self.assertEqual(len(data), samples["size"])
                self.assertEqual(hashlib.sha256(data).hexdigest(), samples["sha256"])
                rows = list(csv.DictReader(data.decode().splitlines()))
                self.assertEqual(len(rows), 200 if slug == "quarterturn" else 101)
                self.assertEqual(samples["axis"], "position")
                x = [float(row["position"]) for row in rows]
                self.assertEqual(x, sorted(set(x)))
                self.assertEqual((x[0], x[-1]), (0, 1))
                for curve in samples["curves"]:
                    for col in ("column", "reference"):
                        if col in curve:
                            self.assertTrue(all(math.isfinite(float(r[curve[col]])) for r in rows))
        self.assertEqual(len(files), 24)

    def test_radial_errors_use_matching_radii_and_millikelvins(self):
        with (RADIAL / "radial.csv").open() as fp:
            ref = list(csv.DictReader(fp))
        for law, col in (("constant", "constant_K"), ("temperature", "variable_K")):
            with (RADIAL / f"quarterturn-{law}-comparison.csv").open() as fp:
                rows = list(csv.DictReader(fp))
            # The last 3D sample is just inside the curved outer wall.
            self.assertEqual(len(rows), len(ref) - 1)
            for row, exact in zip(rows, ref):
                self.assertAlmostEqual(float(row["r_mm"]), float(exact["radius_mm"]))
                self.assertAlmostEqual(float(row["reference_K"]), float(exact[col]), delta=1e-9)
                error = float(row["temperature_K"]) - float(row["reference_K"])
                self.assertAlmostEqual(float(row["error_mK"]), 1000 * error, delta=1e-7)

    def test_laws_select_distinct_solvers_on_the_same_geometry(self):
        manifest = json.loads((ROOT / CONDUCTOR_RELEASE / "catalog.json").read_text())["examples"]
        for family, marker in (("quarterturn", "omega"), ("hl-31-h1", "Cu")):
            fixed = inputs(family + "-constant")
            variable = inputs(family + "-temperature")
            for key in ("Meshes", "BoundaryConditions"):
                self.assertEqual(fixed[key], variable[key])
            for law in ("constant", "temperature"):
                key = family + "-" + law
                folder = STUDIES / key
                with self.subTest(key=key):
                    self.assertEqual(recipe(folder), manifest["thermoelectric " + key])
                    text = (folder / "case.cfg").read_text()
                    self.assertNotIn("json-editions", text)
                    cfg = configparser.ConfigParser(interpolation=None)
                    cfg.read_string("[driver]\n" + text)
                    self.assertEqual(cfg["driver"]["case.dimension"], "3")
                    self.assertEqual(cfg["driver"]["case.discretization"], "P1")
                    self.assertTrue(cfg["ts"].getboolean("steady"))
                    solver = cfg["thermo-electric"]
                    self.assertEqual(solver["json.filename"], "$cfgdir/model.json")
                    self.assertEqual(solver["solver"], "automatic")
                    feedback = law == "temperature"
                    self.assertEqual(
                        solver.getboolean(
                            "solver-newton.initial-guess.use-linear-electric", False
                        ),
                        feedback,
                    )
                    material = inputs(key)["Materials"][marker]
                    for prop in ("sigma", "k"):
                        self.assertEqual(
                            "heat_T" in material[prop].split(":")[1:], feedback
                        )

    def test_cooling_integrals_match_wall_data(self):
        for family, region in (("quarterturn", "omega"), ("hl-31-h1", "Cu")):
            for law in ("constant", "temperature"):
                data = inputs(f"{family}-{law}")
                bc = data["BoundaryConditions"]["heat"]
                film = bc["convective_heat_flux"]
                heat = data["PostProcess"]["heat"]["Measures"]["Statistics"]
                electric = data["PostProcess"]["electric"]["Measures"]["Statistics"]
                for wall in ("Rint", "Rext"):
                    if "cooling" in film:
                        self.assertIn(wall, film["cooling"]["markers"])
                        h = data["Parameters"]["param_h"]
                        water = data["Parameters"]["Tw"]
                    else:
                        h = float(film[wall]["h"])
                        water = float(film[wall]["Text"])
                    measure = heat["Cooling" + wall]
                    self.assertEqual(measure["type"], "integrate")
                    self.assertEqual(measure["markers"], wall)
                    self.assertEqual(
                        measure["expr"], f"{h:g}*(heat_T-{water:g}):heat_T"
                    )
                self.assertEqual(electric["Power"]["markers"], region)
                self.assertIn(f"materials_{region}_sigma", electric["Power"]["expr"])
                for axis in range(3):
                    self.assertIn(
                        f"electric_grad_P_{axis}^2", electric["Power"]["expr"]
                    )
                for i in range(2):
                    self.assertEqual(electric[f"Intensity{i}"]["markers"], f"V{i}")

    def test_h1_conductivity_ratio_and_boundary_counts(self):
        standalone = model("hl-31-h1")
        coupled = inputs("hl-31-h1-constant")
        self.assertEqual(
            standalone["Meshes"]["electric"]["Import"],
            coupled["Meshes"]["thermoelectric"]["Import"],
        )
        self.assertEqual(
            float(coupled["Materials"]["Cu"]["sigma"])
            / float(standalone["Materials"]["Cu"]["sigma"]),
            53 / 58,
        )
        for data in (coupled, standalone):
            bc = data["BoundaryConditions"]["electric"]
            self.assertIn(bc["ground"]["markers"], ("V0", ["V0"]))
            self.assertEqual(float(bc["electric_potential"]["V1"]["expr"]), 9)
        faces = groups("hl-31-h1")
        self.assertEqual(int(faces["Cu"]["elements"]), 64099)
        self.assertEqual(
            sum(int(row["exterior"] or 0) for row in faces.values()), 26088
        )
        p = inputs("hl-31-h1-temperature")["Parameters"]
        self.assertAlmostEqual(p["sigma0"] * p["T0"] * p["Lorentz"], 0.379639)

    def test_radial_reference_follows_the_sector(self):
        data = inputs("quarterturn-temperature")
        ref = runpy.run_path(str(RADIAL / "radial.py"))
        p = data["Parameters"]
        for key, symbol in (
            ("sigma0", "SIGMA"),
            ("k0", "K"),
            ("alpha", "ALPHA"),
            ("dif", "VOLTAGE"),
            ("param_h", "H"),
            ("Tw", "WATER"),
            ("ri", "INNER"),
            ("re", "OUTER"),
        ):
            self.assertEqual(p[key], ref[symbol])
        self.assertEqual(p["T0"], p["Tw"])
        self.assertEqual(p["angle"], "Pi/2")
        bc = data["BoundaryConditions"]["electric"]
        self.assertEqual(bc["ground"]["markers"], "V1")
        self.assertEqual(bc["electric_potential"]["V0"]["expr"], "dif:dif")
        fixed = inputs("quarterturn-constant")["Materials"]["omega"]
        self.assertEqual(float(fixed["sigma"]), ref["SIGMA"])
        self.assertEqual(float(fixed["k"]), ref["K"])
        geo = (STUDIES / "quarterturn-temperature/quarterturn.geo").read_text()
        self.assertEqual(
            geo, (STUDIES / "quarterturn-constant/quarterturn.geo").read_text()
        )
        self.assertIn(f"Extrude{{0,0,{ref['DEPTH']:g}}}", geo)

    def test_profiles_and_independent_power_integral(self):
        with tempfile.TemporaryDirectory() as work:
            subprocess.run(
                [sys.executable, str(RADIAL / "radial.py")],
                cwd=work,
                check=True,
                capture_output=True,
            )
            with (Path(work) / "radial.csv").open() as fp:
                generated = list(csv.reader(fp))
        with (RADIAL / "radial.csv").open() as fp:
            rows = list(csv.reader(fp))
        self.assertEqual(generated[0], rows[0])
        self.assertEqual(len(generated), len(rows))
        self.assertEqual(len(rows), 202)
        for actual, expected in zip(generated[1:], rows[1:]):
            self.assertEqual(len(actual), 3)
            for x, y in zip(actual, expected):
                self.assertAlmostEqual(float(x), float(y), delta=2e-9)
        for col, peak in ((1, 474.74936), (2, 418.98886)):
            r = [float(row[0]) for row in rows[1:]]
            t = [float(row[col]) for row in rows[1:]]
            self.assertEqual(r, [i / 200 for i in range(200, 401)])
            self.assertAlmostEqual(max(t), peak, delta=0.001)
            # Integrate Q_J in physical radius, independently of the log-radius solver.
            alpha = 0 if col == 1 else 0.0036
            angle = math.pi / 2
            q = [
                58_000 / (1 + alpha * (temp - 293)) * (0.05 / angle) ** 2 / radius
                for radius, temp in zip(r, t)
            ]
            integral = (q[0] + q[-1] + 4 * sum(q[1::2]) + 2 * sum(q[2:-1:2])) / 600
            losses = 0.08 * ((t[0] - 293) + 2 * (t[-1] - 293))
            self.assertAlmostEqual(integral / losses, 1, delta=1e-9)
