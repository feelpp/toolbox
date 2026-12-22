# SPDX-FileCopyrightText: 2026 University of Strasbourg
# SPDX-License-Identifier: GPL-3.0-only

"""Recheck both lumen histories and their presentation with the standard library."""

import json
import math
import unittest
from pathlib import Path
from xml.etree import ElementTree

from compare_stent import NAMES, plane, rows, table

MODULES = Path(__file__).resolve().parents[2] / "toolboxes/modules"
HEAT = MODULES / "heat"
ASSETS = HEAT / "attachments/stent"
INPUTS = MODULES / "ROOT/attachments/fpp/v0.112.0/heat"
AREA_RATIO = math.sin(math.pi / 64) / (math.pi / 64)


class Stent(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.series = [rows(ASSETS / f"{slug}.csv") for slug in NAMES]

    def test_comparable_inputs(self):
        models = []
        decks = []
        for slug, layers in zip(NAMES, (18, 22), strict=True):
            folder = INPUTS / slug
            cfg = (folder / "case.cfg").read_text()
            decks.append(cfg.replace(slug, "run"))
            self.assertIn("case.discretization=P1\n", cfg)
            self.assertIn("exporter.freq=1\n", cfg)
            self.assertIn("stabilization-gls.type=supg\n", cfg)
            self.assertIn("time-step=0.001\n", cfg)
            self.assertIn("time-final=0.2505\n", cfg)
            self.assertIn("[heat.bdf]\norder=2\nstrategy-high-order-start=1\n", cfg)
            geo = (folder / "arterial_3d.geo").read_text()
            self.assertIn(f"wallIntervals = {layers};", geo)
            self.assertIn("Transfinite Curve{1:8} = 17;", geo)
            self.assertIn('Physical Volume("Fluid")', geo)
            model = json.loads((folder / "arterial_3d.json").read_bytes())
            models.append(model)
            self.assertEqual(model["Materials"]["Fluid"]["k"], "D:D")
            self.assertEqual(
                model["Models"]["heat"]["setup"]["convection"],
                "{0,0,umax*(1-(x^2+y^2)/R^2)}:umax:R:x:y",
            )
            bc = model["BoundaryConditions"]["heat"]
            self.assertEqual(bc["temperature"], {"inflow": {"expr": "0"}})
            self.assertEqual(set(bc["flux"]), {"stent", "artery", "outflow"})
            measures = model["PostProcess"]["heat"]["Measures"]
            source = bc["flux"]["stent"]["expr"]
            self.assertEqual(
                source, "kr*Mo*exp(-kr*t)/(2*Pi*R*lStent):kr:Mo:t:R:lStent"
            )
            self.assertEqual(measures["Statistics"]["input"]["expr"], source)
            for tag in ("stent", "artery", "outflow", "inflow"):
                self.assertIn(f'Physical Surface("{tag}")', geo)
                self.assertEqual(
                    measures["Normal-Heat-Flux"][tag],
                    {"markers": tag, "direction": "outward"},
                )
        self.assertEqual(*models)
        self.assertEqual(*decks)

    def test_integrated_release_and_discrete_budget(self):
        """Independent arithmetic using the mesh area and signed boundary rates."""
        dt = 0.001
        for trace in self.series:
            self.assertEqual(len(trace), 251)
            self.assertEqual(trace[0]["inventory_pmol"], 0)
            cumulative = 0
            previous = 0
            for i, sample in enumerate(trace):
                t = i * dt
                self.assertAlmostEqual(sample["time_s"], t, places=12)
                self.assertTrue(
                    all(v is None or math.isfinite(v) for v in sample.values())
                )
                smooth = 49200 * -math.expm1(-5.555e-5 * t)
                released = AREA_RATIO * smooth
                source = AREA_RATIO * 5.555e-5 * (49200 - smooth)
                self.assertAlmostEqual(sample["release_ideal_pmol"], smooth)
                self.assertAlmostEqual(sample["release_mesh_pmol"], released)
                self.assertAlmostEqual(sample["input_pmol_s"], source)
                if i == 0:
                    self.assertIsNone(sample["storage_pmol_s"])
                    continue
                stock = sample["inventory_pmol"]
                past = trace[i - 1]["inventory_pmol"]
                derivative = (stock - past) / dt
                if i >= 2:
                    prev2 = trace[i - 2]["inventory_pmol"]
                    derivative = (3 * stock - 4 * past + prev2) / (2 * dt)
                self.assertGreater(stock, 0)
                self.assertLess(sample["gradient_stent_pmol_s"], 0)
                outgoing = (
                    sample["outlet_advection_pmol_s"] + sample["gradient_inflow_pmol_s"]
                )
                cumulative += dt * (outgoing + previous) / 2
                previous = outgoing
                self.assertAlmostEqual(sample["export_trapezoid_pmol"], cumulative)
                self.assertAlmostEqual(sample["storage_pmol_s"], derivative)
                self.assertAlmostEqual(
                    sample["defect_pmol_s"], derivative + outgoing - source
                )
                self.assertAlmostEqual(
                    sample["defect_pmol"], stock + cumulative - released
                )
                self.assertLessEqual(
                    sample["min_mol_m3"], sample["quadrature_min_mol_m3"]
                )
                self.assertGreaterEqual(
                    sample["max_mol_m3"], sample["quadrature_max_mol_m3"]
                )
                self.assertGreaterEqual(sample["negative_pmol"], 0)
                self.assertLessEqual(
                    sample["negative_pmol"], sample["negative_nodal_weight_pmol"]
                )
            self.assertLess(min(r["outlet_advection_pmol_s"] for r in trace), 0)

    def test_reported_signs(self):
        page = (HEAT / "pages/stent/index.adoc").read_text()
        outlet = []
        negative = []
        for series in self.series:
            field = series[1:]
            minimum = min(field, key=lambda x: x["outlet_advection_pmol_s"])
            outlet.append(
                f"−{abs(minimum['outlet_advection_pmol_s']):.6f} at {1000 * minimum['time_s']:.0f} ms"
            )
            negative.append(str(sum(r["outlet_advection_pmol_s"] < 0 for r in field)))
            self.assertIn(f"{series[-1]['inventory_pmol']:.6f}", page)
            self.assertIn(f"{series[-1]['outlet_advection_pmol_s']:.6f}", page)
            self.assertIn(f"{series[-1]['release_mesh_pmol']:.6f}", page)
        self.assertIn("|Minimum outflow (pmol/s) |" + " |".join(outlet), page)
        self.assertIn("|Steps with negative outflow |" + " |".join(negative), page)

    def test_synchronization(self):
        trends = rows(ASSETS / "sensitivity.csv")
        self.assertEqual(trends, table(*self.series))
        self.assertEqual(len(trends), 250)
        with self.assertRaises(ValueError):
            table(self.series[0], self.series[1][:-1])
        with self.assertRaises(ValueError):
            table(self.series[0], self.series[1][1:])

    def test_plane_wall(self):
        data = rows(ASSETS / "radial.csv")
        self.assertEqual(len(data), 161)
        for i, row in enumerate(data):
            self.assertEqual(row["depth_um"], i / 20)
            self.assertAlmostEqual(row["plane_umol_m3"], plane(i / 20))
        # Recover the wall flux from the depth derivative in SI.
        h = 1e-4
        recovered = 4.266e-10 * (3 * plane(0) - 4 * plane(h) + plane(2 * h)) / (2 * h)
        applied = 5.555e-5 * 49.2e-9 / (2 * math.pi * 0.001 * 0.006)
        self.assertAlmostEqual(recovered / applied, 1, places=7)
        with self.assertRaises(ValueError):
            plane(-1)
        with self.assertRaises(ValueError):
            plane(1, 0)

    def test_view_and_resources(self):
        page = (HEAT / "pages/stent/index.adoc").read_text()
        self.assertEqual(page.count("role=study-view"), 1)
        self.assertIn("xref:attachment$stent/history.json[", page)
        for key in ("dokos2017Diffusion", "stent2010Transport"):
            self.assertIn(f"cite:{key}[]", page)
        for name in ("balance", "layers", "lumen", "outlet", "radial"):
            asset = f"stent-{name}.svg"
            self.assertIn(f"image::{asset}[", page)
            self.assertIn(
                "viewBox", ElementTree.parse(HEAT / "images" / asset).getroot().attrib
            )
        for source in (*NAMES, "radial", "sensitivity"):
            self.assertIn(f"xref:attachment$stent/{source}.csv[", page)
        index = json.loads((ASSETS / "history.json").read_bytes())
        self.assertEqual(tuple(index), NAMES)
        self.assertEqual(*(v["components"] for v in index.values()))
        for slug, entry in index.items():
            self.assertIn("fpp --release 0.112.0 run heat " + slug, page)
            self.assertEqual(entry["states"], 251)
            self.assertEqual(entry["timeUnit"], "s")
            self.assertEqual(entry["group"], "heat-stent")
            self.assertEqual(entry["initial"], 250)
            self.assertEqual(
                [c["name"] for c in entry["components"]],
                ["Concentration (µmol/m³)", "Axial advection (µmol/m²/s)"],
            )
            for component in entry["components"]:
                low, high = component["range"]
                self.assertLess(low, 0)
                self.assertGreater(high, 0)
            self.assertEqual(entry["scene"]["format"], "paired-p1-1")
            self.assertLess(entry["scene"]["size"], 32 * 1024**2)
            for kind, suffix in (("archive", ""), ("scene", "-fields")):
                resource = entry[kind]
                self.assertRegex(resource["sha256"], r"^[a-f0-9]{64}$")
                self.assertGreater(resource["size"], 0)
                if "file_id" in resource:
                    self.assertNotIn("href", resource)
                    self.assertRegex(resource["file_id"], r"^[a-f0-9]{24}$")
                    self.assertIn(f"{resource['file_id']}/download", page)
                else:
                    self.assertEqual(resource["href"], f"heat-{slug}{suffix}.zip")


if __name__ == "__main__":
    unittest.main()
