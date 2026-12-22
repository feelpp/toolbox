# SPDX-FileContributor: Christophe Prud'homme <christophe.prudhomme@feelpp.org>
# SPDX-FileCopyrightText: 2026 University of Strasbourg
# SPDX-License-Identifier: GPL-3.0-only
"""Check analytical targets and signed currents independently of the Electric solver."""

import csv
import hashlib
import json
import math
import re
import unittest
from itertools import pairwise

from fpp_catalog import RELEASE, ROOT

MODULE = ROOT.parents[2] / "electric"
CASES = ROOT / RELEASE / "electric"


class ElectricStudies(unittest.TestCase):
    def test_solver_rates_and_power(self) -> None:
        """Check each refinement interval and keep P2 solver and scene values separate."""
        folder = MODULE / "attachments/convergence-square"
        with (folder / "verification.csv").open(newline="") as stream:
            data = [{k: float(v) for k, v in row.items()} for row in csv.DictReader(stream)]
        page = (MODULE / "pages/convergence-square/index.adoc").read_text()
        self.assertEqual(len(data), 6)
        reference = math.expm1(2) / 2
        for degree in (1, 2):
            meshes = [q for q in data if q["p"] == degree]
            self.assertEqual([q["intervals"] for q in meshes], [8, 16, 32])
            for q in meshes:
                self.assertEqual(q["triangles"], 2 * q["intervals"] ** 2)
                self.assertAlmostEqual(q["intervals"] * q["h_m"], math.sqrt(2))
                self.assertAlmostEqual(q["H1"], math.hypot(q["L2"], q["semi_H1"]), places=12)
                if degree == 1:
                    self.assertAlmostEqual(q["native_W_m"], q["exported_W_m"], delta=2e-8)
                else:
                    self.assertLess(q["exported_W_m"], reference)
                    self.assertGreater(q["native_W_m"], reference)
            for coarse, fine in pairwise(meshes):
                for norm in ("L2", "semi_H1", "H1"):
                    order = math.log2(coarse[norm] / fine[norm])
                    self.assertAlmostEqual(order, degree + int(norm == "L2"), delta=0.005)
                    self.assertIn(f"{order:.4f}", page)
                for source in ("native_W_m", "exported_W_m"):
                    self.assertLess(abs(fine[source] - reference), abs(coarse[source] - reference))

    def test_projected_currents(self) -> None:
        """Check terminal orientations, the volume totals and non-monotone trace defect."""
        with (MODULE / "attachments/busbar/verification.csv").open(newline="") as stream:
            bars = [{k: float(v) for k, v in row.items()} for row in csv.DictReader(stream)]
        self.assertEqual([q["dimension"] for q in bars], [2, 3])
        for q in bars:
            dim = q["dimension"]
            length = dim - 1
            current = 4.8e7 * q["depth_m"] * (2 if dim == 2 else 1) * 0.25 / length
            self.assertAlmostEqual(q["V0_A"], current, delta=0.2)
            self.assertAlmostEqual(q["V1_A"], -current, delta=0.2)
            self.assertAlmostEqual(q["balance_A"], q["V0_A"] + q["V1_A"], delta=1e-6)
            self.assertAlmostEqual(q["power_W"], current * 0.25, delta=0.01)
            self.assertLess(q["max_vertex_V"], 2e-8)
            self.assertLess(q["max_cell_V_m"], 2e-8)
        with (MODULE / "attachments/quarterturn/verification.csv").open(newline="") as stream:
            bends = [{k: float(v) for k, v in row.items()} for row in csv.DictReader(stream)]
        self.assertEqual([q["triangles"] for q in bends], [596, 2257, 8845])
        for q in bends:
            self.assertAlmostEqual(q["balance_A_m"], q["V0_A_m"] + q["V1_A_m"], delta=1e-6)
            self.assertLess(q["V1_A_m"], 0)
            self.assertGreater(q["V0_A_m"], 0)
            self.assertAlmostEqual(q["exact_W_m"], 6e6 * math.log(2) / math.pi, delta=1e-6)
            self.assertLess(q["exact_W_m"], q["polygon_W_m"])
            self.assertLess(q["polygon_W_m"], q["computed_W_m"])
        for older, newer in pairwise(bends):
            for key in ("L2", "H1", "inner_gap_m", "outer_gap_m", "computed_W_m", "polygon_W_m"):
                self.assertLess(newer[key], older[key])
        self.assertEqual([round(q["balance_A_m"]) for q in bends], [-3123, 1287, -2491])

    def test_profiles_and_fields(self) -> None:
        """Bind each field selector to its checksummed profile and analytical reference."""
        for slug, count in (("convergence-square", 6), ("busbar", 2), ("quarterturn", 3)):
            folder = MODULE / "attachments" / slug
            file = "electric-quarter-turn.json" if slug == "quarterturn" else "fields.json"
            items = json.loads((folder / file).read_bytes())
            self.assertEqual(len(items), count)
            page = (MODULE / "pages" / slug / "index.adoc").read_text()
            self.assertEqual(page.count("role=study-view"), 1)
            self.assertIn(f"xref:attachment${slug}/{file}[", page)
            self.assertEqual(page.count("/download[Recipe (JSON)]"), count - int(slug == "quarterturn"))
            for key, study in items.items():
                self.assertEqual(study["scene"]["format"], "surface-1")
                for kind in ("archive", "samples", "scene"):
                    data = study[kind]
                    self.assertRegex(data["sha256"], "^[0-9a-f]{64}$")
                    self.assertGreater(data["size"], 0)
                    if kind != "samples":
                        self.assertRegex(data["file_id"], "^[0-9a-f]{24}$")
                        self.assertNotIn("href", data)
                        if kind == "archive":
                            self.assertIn(f'{data["file_id"]}/download[', page)
                    else:
                        payload = (folder / data["href"]).read_bytes()
                        self.assertEqual(len(payload), data["size"])
                        self.assertEqual(hashlib.sha256(payload).hexdigest(), data["sha256"])
                self.assertEqual(study["samples"]["href"], key + ".csv")
                with (folder / (key + ".csv")).open(newline="") as stream:
                    rows = list(csv.DictReader(stream))
                self.assertEqual(len(rows), 101)
                for curve in study["samples"]["curves"]:
                    self.assertTrue(curve["coordinate"])
                    self.assertIn(curve["column"], rows[0])
                    if "reference" in curve:
                        self.assertIn(curve["reference"], rows[0])
                for i, row in enumerate(rows):
                    self.assertEqual(float(row["position"]), i / 100)
                    expected = (
                        math.exp(i / 100) * math.cos(0.5)
                        if slug == "convergence-square"
                        else i / 400
                    )
                    self.assertAlmostEqual(float(row["exact_V"]), expected, delta=1e-12)
                    deviation = 1e6 * (float(row["potential_V"]) - expected)
                    self.assertAlmostEqual(float(row["error_uV"]), deviation, delta=1e-6)

    def test_square_grids(self) -> None:
        """P1 and P2 use identical geometry, boundary values and gradient at each level."""
        page = (MODULE / "pages/convergence-square/index.adoc").read_text()
        for n in (8, 16, 32):
            pair = [CASES / f"square-p{order}-{n}" for order in (1, 2)]
            for name in ("square.json", "square.geo"):
                self.assertEqual((pair[0] / name).read_bytes(), (pair[1] / name).read_bytes())
            for degree, folder in enumerate(pair, 1):
                self.assertIn(f"fpp run electric {folder.name}\n", page)
                cfg = (folder / "square.cfg").read_text().splitlines()
                self.assertIn("case.dimension=2", cfg)
                self.assertIn(f"case.discretization=P{degree}", cfg)
                self.assertIn(f"directory=toolboxes/electric/{folder.name}", cfg)
            geo = (pair[0] / "square.geo").read_text()
            self.assertIn(f"n = {n};", geo)
            self.assertIn("Transfinite Curve {1, 2, 3, 4} = n+1;", geo)
            self.assertIn('Physical Line("boundary") = {1, 2, 3, 4};', geo)
            data = json.loads((pair[0] / "square.json").read_text())
            self.assertEqual(data["Meshes"]["electric"]["Import"]["hsize"], 1 / n)
            self.assertEqual(float(data["Materials"]["omega"]["sigma"]), 1.0)
            bc = data["BoundaryConditions"]["electric"]["electric_potential"]
            self.assertEqual(bc["boundary"]["expr"], "exp(x)*cos(y):x:y")
            norm = data["PostProcess"]["electric"]["Measures"]["Norm"]["voltage"]
            self.assertEqual(norm["solution"], bc["boundary"]["expr"])
            self.assertEqual(norm["grad_solution"], "{exp(x)*cos(y),-exp(x)*sin(y)}:x:y")
            self.assertCountEqual(norm["type"], ("L2-error", "SemiH1-error", "H1-error", "SemiH1"))
            self.assertEqual((norm["quad"], norm["quad1"]), (8, 8))
        self.assertIn(f"{math.expm1(2) / 2:.5f}", page)

    def test_busbar_terminals(self) -> None:
        """Compute the 2D current per depth and 3D total from the two electrode layouts."""
        page = (MODULE / "pages/busbar/index.adoc").read_text()
        currents, powers = [], []
        for dim in (2, 3):
            folder = CASES / f"busbar-{dim}d"
            self.assertIn(f"fpp run electric {folder.name}\n", page)
            geo = (folder / f"{dim}d.geo").read_text()
            model = json.loads(re.sub(r"//.*", "", (folder / f"{dim}d.json").read_text()))
            bc = model["BoundaryConditions"]["electric"]["electric_potential"]
            drop = float(bc["V1"]["expr"]) - float(bc["V0"]["expr"])
            dimensions = dict(re.findall(r"(L[xyz])=([.0-9]+);", geo))
            x, y = float(dimensions["Lx"]), float(dimensions["Ly"])
            if dim == 2:
                self.assertIn('Physical Line("V0") = {1};', geo)
                self.assertIn('Physical Line("V1") = {3};', geo)
                length, cross_section = x, y
            else:
                self.assertIn('Physical Surface("V0") = {out[3]};', geo)
                self.assertIn('Physical Surface("V1") = {out[5]};', geo)
                length, cross_section = y, x * float(dimensions["Lz"])
            current = float(model["Materials"]["omega"]["sigma"]) * drop * cross_section / length
            currents.append(current / 1e6)
            powers.append(current * drop / 1e6)
        for marker, sign in (("V0", "+"), ("V1", "−")):
            row = f"|Current at `{marker}` |{sign}{currents[0]:g} MA/m |{sign}{currents[1]:g} MA"
            self.assertIn(row, page)
        self.assertIn(f"|Power |{powers[0]:g} MW/m |{powers[1]:g} MW", page)

    def test_bend_power(self) -> None:
        """The area of both circular segments nearly cancels, but the power change persists."""
        with (MODULE / "attachments/quarterturn/power.csv").open(newline="") as stream:
            (row,) = csv.DictReader(stream)
        data = {k: float(v) for k, v in row.items()}
        for name, radius in (("inner", 1), ("outer", 2)):
            count = data[name + "_chords"]
            angle = math.pi / 2 / count
            gap = radius * (1 - math.cos(angle / 2))
            # The geometry is exported using single-precision coordinates in metres.
            self.assertAlmostEqual(gap, data[name + "_gap_m"], delta=1e-7)
        expected = 3 * math.pi / 4 + data["inner_segment_m2"] - data["outer_segment_m2"]
        self.assertAlmostEqual(expected, data["area_m2"], delta=5e-7)
        reference = 4.8e7 * 0.25**2 * 2 * math.log(2) / math.pi
        self.assertAlmostEqual(reference, data["exact_W_m"], delta=1e-5)
        self.assertLess(data["exact_W_m"], data["polygon_W_m"])
        self.assertLess(data["polygon_W_m"], data["computed_W_m"])
        page = (MODULE / "pages/quarterturn/index.adoc").read_text()
        for name in ("exact_W_m", "polygon_W_m", "computed_W_m"):
            self.assertIn(f"{data[name]:,.2f} W/m", page)

    def test_refined_bend(self) -> None:
        """The refinements agree on voltage and conductivity and change both mesh settings."""
        entry = json.loads((CASES.parent / "catalog.json").read_text())["examples"]
        self.assertNotIn("electric quarter-turn", entry)
        for name, h in (("quarter-turn-fine", 0.05), ("quarter-turn-finer", 0.025)):
            folder = CASES / name
            model = json.loads(re.sub(r"//.*", "", (folder / "2d.json").read_text()))
            self.assertIn(f"h={h};", (folder / "2d.geo").read_text())
            self.assertEqual(model["Meshes"]["electric"]["Import"]["hsize"], h)
            self.assertEqual(float(model["Materials"]["omega"]["sigma"]), 4.8e7)
            bc = model["BoundaryConditions"]["electric"]["electric_potential"]
            self.assertEqual([float(bc[name]["expr"]) for name in ("V0", "V1")], [0, 0.25])
