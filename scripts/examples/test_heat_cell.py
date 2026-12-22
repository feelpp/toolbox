# SPDX-FileCopyrightText: 2026 University of Strasbourg
# SPDX-License-Identifier: GPL-3.0-only
"""Check all archived cell measurements without numerical packages or network access."""

import csv
import json
import math
import unittest
from itertools import pairwise
from pathlib import Path

MODULES = Path(__file__).resolve().parents[2] / "toolboxes/modules"
ASSETS = MODULES / "heat/attachments/cell"
INPUTS = MODULES / "ROOT/attachments/fpp/v0.112.0/heat"
RUNS = {"cell-coarse": (16, 20, 50), "cell-fine": (32, 40, 50), "cell-fine-half-step": (32, 40, 25)}


def table(name):
    with (ASSETS / name).open(newline="", encoding="utf-8") as file:
        return [
            {k: float(v) if v else None for k, v in row.items()} for row in csv.DictReader(file)
        ]


def unbounded(d, t):
    """Use a Robin sphere far from any outer wall. Valid here through 1 ms."""
    if t == 0:
        return 100
    alpha = 10.02
    s = math.sqrt(50 * t)
    eta = d / (2 * s)
    correction = math.erfc(eta) - math.exp(alpha * d + (alpha * s) ** 2) * math.erfc(
        eta + alpha * s
    )
    return 100 * (1 - 50 / (50 + d) * 10 / alpha * correction)


class HeatCell(unittest.TestCase):
    def test_inputs(self):
        for key, (n, nr, dt) in RUNS.items():
            root = INPUTS / key
            with self.subTest(key=key):
                cfg = (root / "cell.cfg").read_text().splitlines()
                for line in [
                    "case.dimension=3",
                    "case.discretization=P1",
                    "[heat.bdf]",
                    "order=2",
                    "strategy-high-order-start=1",
                    "iterations-between-order-change=1",
                    f"time-step={dt / 1e6:.6f}".rstrip("0"),
                    "time-final=0.001000001",
                ]:
                    self.assertIn(line, cfg)
                geometry = (root / "cell.geo").read_text()
                self.assertIn(f"n = {n};", geometry)
                self.assertIn(f"nr = {nr};", geometry)
                data = json.loads((root / "cell.json").read_text())
                self.assertEqual(
                    data["Materials"]["medium"],
                    {"markers": "fluid", "rho": "1", "Cp": "1", "k": "50"},
                )
                self.assertEqual(
                    data["InitialConditions"]["heat"]["temperature"]["Expression"]["initial"][
                        "expr"
                    ],
                    "100",
                )
                bc = data["BoundaryConditions"]["heat"]
                self.assertEqual(
                    bc["convective_heat_flux"]["uptake"],
                    {"markers": "cell-membrane", "h": "500", "Text": "0"},
                )
                self.assertEqual(
                    bc["flux"]["closed"], {"markers": ["exterior-walls", "symmetry"], "expr": "0"}
                )
                for marker in ["cell-membrane", "exterior-walls", "symmetry", "fluid"]:
                    self.assertIn(f'("{marker}")', geometry)
                measures = data["PostProcess"]["heat"]["Measures"]
                self.assertEqual(measures["Points"]["pointA"]["coord"], "{50.5,0,0}")
                self.assertEqual(
                    measures["Statistics"]["uptakePmolPerS"]["expr"], "0.000006*500*heat_T:heat_T"
                )

    def test_radial_reference(self):
        ref = table("reference.csv")
        self.assertEqual(len(ref), 41)
        m0 = 4 * math.pi * (70**3 - 50**3) / 3 * 100 * 1e-6
        for i, row in enumerate(ref):
            self.assertAlmostEqual(row["time"], i / 40000, 15)
            self.assertAlmostEqual(m0, row["stock_pmol"] + row["absorbed_pmol"], 11)
            for name, d in [("membrane_mM", 0), ("probe_mM", 0.5)]:
                self.assertAlmostEqual(row[name], unbounded(d, row["time"]), 9)
            rate = 4 * math.pi * 50**2 * 500 * 1e-6 * row["membrane_mM"]
            self.assertAlmostEqual(rate, row["uptake_pmol_s"], 9)
        for row in table("reference-1ms.csv"):
            self.assertAlmostEqual(row["concentration_mM"], unbounded(row["distance_um"], 0.001), 9)
        self.assertAlmostEqual(ref[-1]["absorbed_pmol"], 0.5527844321, 9)

    def test_reports(self):
        references = table("reference.csv")
        final = {}
        for key, (_, nr, dt) in RUNS.items():
            rows = table(key + ".csv")
            line = table(key + "-profiles.csv")
            self.assertEqual(len(rows), 1 + 1000 // dt)
            self.assertEqual(len(line), len(rows) * (nr + 1))
            amount = [row["stock_pmol"] for row in rows]
            for i, row in enumerate(rows):
                ref = references[i * dt // 25]
                self.assertAlmostEqual(row["time_s"], ref["time"], 15)
                for col in ["probe_mM", "membrane_mM", "absorbed_pmol", "uptake_pmol_s"]:
                    self.assertAlmostEqual(row["exact_" + col], ref[col], 9)
                self.assertAlmostEqual(row["absorbed_pmol"], amount[0] - amount[i], 11)
                self.assertGreater(row["uptake_pmol_s"], 0)
                self.assertEqual(row["bdf_order"], min(i, 2))
                if i:
                    d = amount[i] - amount[i - 1]
                    if i >= 2:
                        d = (3 * amount[i] - 4 * amount[i - 1] + amount[i - 2]) / 2
                    residual = d / (dt * 1e-6) + row["uptake_pmol_s"]
                    self.assertAlmostEqual(residual, row["residual_pmol_s"], 8)
                    self.assertLess(abs(residual) / row["uptake_pmol_s"], 1e-8)
                else:
                    self.assertIsNone(row["residual_pmol_s"])
                profile = line[i * (nr + 1) : (i + 1) * (nr + 1)]
                for point in profile:
                    self.assertAlmostEqual(point["time_s"], row["time_s"], 15)
                    self.assertAlmostEqual(
                        point["concentration_mM"] - point["exact_mM"], point["node_error_mM"], 10
                    )
                left, right = next(
                    (x, y) for x, y in pairwise(profile) if x["radius_um"] <= 50.5 < y["radius_um"]
                )
                w = (50.5 - left["radius_um"]) / (right["radius_um"] - left["radius_um"])
                probe = (1 - w) * left["concentration_mM"] + w * right["concentration_mM"]
                self.assertLess(abs(probe - row["probe_mM"]), 4e-6)
                self.assertAlmostEqual(
                    probe - row["exact_probe_mM"],
                    row["probe_node_part_mM"] + row["probe_interpolation_part_mM"],
                    10,
                )
            final[key] = rows[-1]
            self.assertGreater(max(row["max_mM"] for row in rows), 100)
        self.assertAlmostEqual(final["cell-coarse"]["probe_mM"], 92.8766, 4)
        self.assertAlmostEqual(final["cell-fine"]["probe_mM"], 93.2511, 4)
        self.assertAlmostEqual(final["cell-fine-half-step"]["probe_mM"], 93.2399, 4)

    def test_view(self):
        index = json.loads((ASSETS / "history.json").read_text())
        self.assertEqual(set(index), set(RUNS))
        for key, (_, _, dt) in RUNS.items():
            run = index[key]
            self.assertEqual(
                (run["timeUnit"], run["states"], run["initial"]), ("ms", 1 + 1000 // dt, 1000 // dt)
            )
            self.assertEqual(run["scene"]["format"], "paired-p1-1")
            self.assertEqual([x["range"] for x in run["components"]], [[20, 101], [-6, 6]])
            for kind in ("archive", "scene"):
                self.assertRegex(run[kind]["sha256"], r"^[0-9a-f]{64}$")
        page = (MODULES / "heat/pages/cell/index.adoc").read_text()
        self.assertIn(":tags: case, diffusion\n", page)
        self.assertIn("xref:attachment$cell/history.json[", page)
        self.assertIn("role=study-view", page)
        self.assertIn("cite:dokos2017Diffusion[]", page)
        self.assertIn("cite:grebenkov2018Reaction[]", page)
        self.assertIn("references::[]", page)


if __name__ == "__main__":
    unittest.main()
