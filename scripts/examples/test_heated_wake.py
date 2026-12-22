# SPDX-FileCopyrightText: 2026 University of Strasbourg
# SPDX-License-Identifier: GPL-3.0-only
"""Check the channel inputs and signed comparison records without running Feel++."""

import csv
import json
import math
import unittest
from itertools import pairwise
from pathlib import Path

MODULES = Path(__file__).resolve().parents[2] / "toolboxes/modules"
TOPIC = MODULES / "heatfluid/attachments/TurekHron"
SETTINGS = MODULES / "ROOT/attachments/fpp/v0.112.0/heatfluid"
RUNS = {
    "coarse": (0.052, 0.01, 1, 3),
    "fine": (0.0375, 0.01, 1, 3),
    "half-step": (0.052, 0.005, 2, 3),
    "pe2": (0.052, 0.01, 1, 10),
    "pe2-be": (0.052, 0.01, 1, 0.1),
}


def table(name):
    with (TOPIC / name).open(encoding="utf-8", newline="") as stream:
        return [{k: float(v) for k, v in row.items()} for row in csv.DictReader(stream)]


class HeatedWake(unittest.TestCase):
    def test_controls(self):
        index = json.loads((TOPIC / "history.json").read_text())
        self.assertEqual(set(index), {"heated-cylinder-" + tag for tag in RUNS})
        for tag, (h, dt, stride, stop) in RUNS.items():
            key = "heated-cylinder-" + tag
            folder = SETTINGS / key
            cfg = (folder / "heated.cfg").read_text()
            inp = json.loads((folder / "heated.json").read_text())
            geo = (folder / "cfd.geo").read_text()
            self.assertIn(f"h={h};", geo)
            self.assertIn("use-natural-convection=false", cfg)
            self.assertEqual(
                cfg.count("time-stepping.theta.value=0.5"), 1 if tag == "pe2-be" else 2
            )
            if tag == "pe2-be":
                self.assertIn("time-stepping.theta.value=1\n", cfg.split("[heat-fluid.heat]")[1])
            self.assertIn("stabilization-gls.type=gls", cfg)
            self.assertIn(f"time-step={dt}\n", cfg)
            self.assertIn(f"time-final={stop + 1e-9:.9f}\n", cfg)
            self.assertIn(f"exporter.freq={stride}\n", cfg)
            conductivity = "418500" if tag.startswith("pe2") else "2.9e-5"
            self.assertEqual(
                inp["Materials"]["Fluid"],
                {"rho": "1.0e3", "Cp": "4185", "mu": "1.0", "k": conductivity, "beta": "0"},
            )
            self.assertEqual(
                inp["BoundaryConditions"]["heat"]["convective_heat_flux"]["wall2"],
                {"h": 4000, "Text": 293.15},
            )
            self.assertIn(
                "(t>0.02)", inp["BoundaryConditions"]["fluid"]["velocity"]["inlet"]["expr"]
            )
            self.assertEqual(inp["Parameters"]["sigma"], 0.02)
            self.assertEqual(inp["Parameters"]["inlet_y_center"], 0.2)
            self.assertEqual(inp["Parameters"]["ubar"], "2")
            hot = "293.15+inlet_temperature_added:inlet_temperature_added"
            initial = inp["InitialConditions"]["heat"]["temperature"]["Expression"]
            self.assertEqual(initial["myic"], {"markers": "Fluid", "expr": 293.15})
            self.assertEqual(initial["myic2"], {"markers": "inlet", "expr": hot})
            self.assertEqual(
                inp["BoundaryConditions"]["heat"]["temperature"]["inlet"], {"expr": hot}
            )
            for k in ("wallGradient", "inletGradient"):
                expr = inp["PostProcess"]["heatfluid"]["Measures"]["Statistics"][k]["expr"]
                self.assertEqual(expr, f"-{conductivity}*heat_dn_T:heat_dn_T")
            run = index[key]
            self.assertEqual(run["states"], round(stop / (dt * stride)) + 1)
            self.assertEqual(run["timeUnit"], "s")
            self.assertEqual(run["scene"]["format"], "paired-p1-1")
            group = "diffusivity-control" if tag.startswith("pe2") else "heated-wake"
            self.assertEqual(run["group"], group)
            self.assertEqual(run["initial"], run["states"] - 1)
            self.assertEqual(
                [x["name"] for x in run["components"]],
                ["Temperature rise (K)", "Nodal speed (m/s)"],
            )
            self.assertTrue(run["components"][0]["range"][0] < 0)
            for kind in ("archive", "scene"):
                self.assertRegex(run[kind]["sha256"], r"^[a-f0-9]{64}$")
                self.assertGreater(run[kind]["size"], 10000)
            if tag == "coarse":
                baseline = geo
                physics = inp["BoundaryConditions"]
            else:
                self.assertEqual(inp["BoundaryConditions"], physics)
                if tag != "fine":
                    self.assertEqual(geo, baseline)

    def test_matched_histories(self):
        a = table("matched.csv")
        self.assertEqual([row["time_s"] for row in a], [i / 100 for i in range(301)])
        index = json.loads((TOPIC / "history.json").read_text())
        for family, tag in (("coarse", "coarse"), ("fine", "fine"), ("half", "half-step")):
            lo, hi = index["heated-cylinder-" + tag]["components"][0]["range"]
            for row in a:
                self.assertTrue(all(map(math.isfinite, row.values())))
                self.assertTrue(
                    lo <= row[family + "_rise_min_K"] <= row[family + "_rise_max_K"] <= hi
                )
                cold = row[family + "_cold_area_fraction"]
                hot = row[family + "_hot_area_fraction"]
                self.assertTrue(0 <= cold <= 1 - hot <= 1)
        # Preserve evidence of overshoot. These runs are not physical regression targets.
        self.assertGreater(a[293]["half_rise_max_K"], 1.0)
        self.assertLess(a[293]["half_rise_min_K"], 0.0)

    def test_profiles(self):
        cuts = table("cuts.csv")
        self.assertEqual(len(cuts), 165)
        for i, row in enumerate(cuts):
            self.assertAlmostEqual(row["y_m"], 0.41 * i / 164)
            gaussian = (
                0.05
                / (0.02 * math.sqrt(2 * math.pi))
                * math.exp(-0.5 * ((row["y_m"] - 0.2) / 0.02) ** 2)
            )
            self.assertAlmostEqual(row["exact_K"], gaussian, places=10)
            for key in ("half", "pe2"):
                self.assertAlmostEqual(
                    row[key + "_inlet_rise_K"], row["coarse_inlet_rise_K"], places=5
                )
        for key in ("fine", "coarse", "half"):
            self.assertAlmostEqual(
                cuts[80][key + "_wake_rise_K"],
                table("matched.csv")[-1][key + "_rise_wake_K"],
                delta=1.6e-5,
            )

    def test_initial_state(self):
        samples = table("onset.csv")
        self.assertEqual([x["time_s"] for x in samples], [i / 100 for i in range(11)])
        self.assertAlmostEqual(samples[0]["pe2_stored_J_m"], samples[0]["be_stored_J_m"], places=7)
        self.assertAlmostEqual(samples[0]["pe2_rise_max_K"], samples[0]["be_rise_max_K"], places=7)
        self.assertAlmostEqual(samples[0]["inlet_peak_K"], 0.05 / (0.02 * math.sqrt(2 * math.pi)))
        self.assertTrue(all(math.isfinite(v) for row in samples for v in row.values()))
        runs = json.loads((TOPIC / "history.json").read_text())
        for key in ("pe2", "be"):
            slug = "heated-cylinder-pe2" + ("-be" if key == "be" else "")
            lo, hi = runs[slug]["components"][0]["range"]
            for sample in samples:
                self.assertTrue(
                    lo <= sample[key + "_rise_min_K"] <= sample[key + "_rise_max_K"] <= hi
                )
            self.assertAlmostEqual(samples[0][key + "_rise_min_K"], 0.0, delta=1.526e-5)
            self.assertLess(samples[0][key + "_rise_max_K"], samples[0]["inlet_peak_K"])

    def test_reaction(self):
        samples = table("reaction.csv")
        self.assertEqual([x["time_s"] for x in samples], [0, 0.01, 0.02])
        for key in ("pe2", "be"):
            for row in samples:
                total = row[key + "_inlet_rows_J_m"]
                integrated = (
                    row[key + "_stored_weighted_J_m"] + row[key + "_diffusion_weighted_J_m"]
                )
                self.assertAlmostEqual(total, integrated, places=7)
                self.assertLessEqual(
                    abs(total - row[key + "_global_J_m"]), row[key + "_rounding_bound_J_m"] + 1e-4
                )

    def test_cycles(self):
        cycles = table("cycles.csv")
        self.assertGreaterEqual(len(cycles), 2)
        for row in cycles:
            self.assertTrue(2 <= row["start_s"] < row["end_s"] <= 10)
            self.assertAlmostEqual(
                row["frequency_Hz"] * (row["end_s"] - row["start_s"]), 1, places=8
            )
        for left, right in pairwise(cycles):
            self.assertEqual(left["end_s"], right["start_s"])
        phase = table("phase.csv")
        self.assertEqual((phase[0]["phase"], phase[-1]["phase"]), (0.0, 1.0))
        for load in ("drag", "lift"):
            y = [row[load + "_N_m"] for row in phase]
            self.assertAlmostEqual(cycles[-1][load + "_N_per_m"], (min(y) + max(y)) / 2, places=7)
            self.assertAlmostEqual(
                cycles[-1][load + "_amplitude_N_per_m"], (max(y) - min(y)) / 2, places=7
            )


if __name__ == "__main__":
    unittest.main()
