# SPDX-FileCopyrightText: 2026 University of Strasbourg
# SPDX-License-Identifier: GPL-3.0-only
"""Offline checks for the aircraft cabin inputs, budgets and paired field views."""

import configparser
import csv
import hashlib
import json
import math
import unittest

from sources import MODULES

MODULE = MODULES / "heatfluid"
DATA = MODULE / "attachments/cabin"
INPUTS = MODULES / "ROOT/attachments/fpp/v0.112.0/heatfluid"
SECTION = "cabin-2d-layer"
VOLUME = "cabin-3d-taylor"
FRAMES = {
    SECTION: 101,
    "cabin-2d-layer-half": 201,
    "cabin-2d-taylor": 40,
    "cabin-2d-fine": 40,
    "cabin-2d-no-supg": 40,
    "cabin-2d-half": 42,
    "cabin-2d-literal": 40,
    VOLUME: 101,
    "cabin-3d-fine": 6,
    "cabin-3d-half": 11,
}


def table(name):
    with (DATA / name).open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


class Cabin(unittest.TestCase):
    def test_inputs(self):
        for key in FRAMES:
            with self.subTest(key=key):
                volume = key.startswith("cabin-3d")
                folder = INPUTS / key
                settings = configparser.ConfigParser()
                settings.read_string("[case]\n" + (folder / "case.cfg").read_text())
                self.assertEqual(settings["case"]["case.discretization"], "P1-P2P1")
                self.assertEqual(settings.getint("case", "case.dimension"), 3 if volume else 2)
                self.assertEqual(
                    settings["heat-fluid"]["gravity-force"],
                    "{0,-9.80665,0}" if volume else "{0,-9.80665}",
                )
                self.assertTrue(settings.getboolean("heat-fluid", "use-natural-convection"))
                self.assertEqual(
                    settings.getfloat("ts", "time-step"), 0.05 if key.endswith("half") else 0.1
                )
                for section in ("heat-fluid.fluid", "heat-fluid.heat"):
                    self.assertEqual(settings.getint(section, "bdf.order"), 2)
                    if volume:
                        self.assertEqual(settings[section]["pc-type"], "jacobi")
                self.assertEqual(
                    settings.getboolean("heat-fluid.heat", "stabilization-gls"),
                    not key.endswith("no-supg"),
                )
                model = json.loads((folder / "model.json").read_text())
                self.assertEqual(
                    model["Parameters"]["qbody"], 0.0371 if key.endswith("literal") else 37.1
                )
                self.assertEqual(model["Materials"]["Fluid"]["Cp"], 1000)
                data = model["BoundaryConditions"]
                self.assertEqual(data["heat"]["heat_flux"]["passengers"]["expr"], "qbody:qbody")
                self.assertEqual(data["heat"]["temperature"]["inlet"]["expr"], "288.15+5*exp(-t):t")
                self.assertEqual("z/0.4" in data["fluid"]["velocity"]["inlet"]["expr"], volume)
                exports = model["PostProcess"]["heatfluid"]["Exports"]["expr"]
                self.assertTrue(
                    {"atCentroid", "gradientX", "gradientY", "p2Audit"} <= exports.keys()
                )
                self.assertEqual("gradientZ" in exports, volume)
                geometry = (folder / "cabin.geo").read_text()
                self.assertEqual("BoundaryLayer Field" in geometry, key.startswith(SECTION))
                for marker in ("Fluid", "passengers", "inlet", "outlet1", "outlet2", "walls"):
                    self.assertIn(f'"{marker}"', geometry)

    def test_measures(self):
        rows = table("mesh-and-step.csv")
        runs = {r["run"]: r for r in rows}
        self.assertEqual(len(rows), len(runs))
        self.assertEqual(set(runs), FRAMES.keys())
        for key, row in runs.items():
            with self.subTest(key=key):
                volume = key.startswith("cabin-3d")
                self.assertEqual(float(row["time_s"]), 0.5 if volume else 3.9)
                self.assertEqual(row["power_unit"], "W" if volume else "W/m")
                self.assertAlmostEqual(
                    float(row["body_area"]) * float(row["load_W_m2"]),
                    float(row["body_power"]),
                    places=7,
                )
                self.assertGreater(float(row["body_power"]), 0)
                constrained = sum(
                    float(row["mean_hat_" + term])
                    for term in ("storage", "advection", "diffusion", "supg")
                )
                self.assertAlmostEqual(-constrained, float(row["mean_nodal_reaction"]))
                self.assertAlmostEqual(
                    -constrained, float(row["mean_required_inlet_reaction"]), delta=0.01
                )
                if key.endswith("no-supg"):
                    self.assertEqual(float(row["mean_hat_supg"]), 0.0)
                self.assertLess(float(row["peak_rate_residual"]), 1e-6)
                defect = sum(
                    float(row["mean_" + name])
                    for name in ("native_storage_bdf2", "native_adv_out", "inlet_conduction_out")
                ) - float(row["body_power"])
                self.assertAlmostEqual(defect, float(row["mean_apparent_defect"]), delta=5e-5)
                for name in ("left", "right"):
                    self.assertGreater(float(row[name]), 0)
                self.assertLess(float(row["supply"]), 0)
        base = runs["cabin-2d-taylor"]
        self.assertAlmostEqual(float(base["body_power"]), 430.904, places=3)
        self.assertAlmostEqual(float(runs[VOLUME]["body_power"]), 181.197, places=3)
        self.assertLess(float(runs["cabin-2d-no-supg"]["minimum_in_interval_K"]), 282)
        self.assertGreater(float(base["minimum_in_interval_K"]), 287)
        self.assertAlmostEqual(float(runs[SECTION]["wall_median_mm"]), 5, places=3)

    def test_histories(self):
        series = table("planar-budget.csv")
        self.assertEqual(len(series), 100)
        for i, row in enumerate(series, 1):
            values = {k: float(v) for k, v in row.items()}
            self.assertTrue(all(map(math.isfinite, values.values())))
            self.assertAlmostEqual(values["time_s"], i / 10)
            defect = (
                values["storage_W_m"]
                + values["advected_W_m"]
                + values["gradient_W_m"]
                - values["heating_W_m"]
            )
            self.assertAlmostEqual(defect, values["defect_W_m"], delta=5e-5)
            self.assertAlmostEqual(
                values["nodal_reaction_W_m"] - values["reaction_W_m"], values["free_rows_W_m"]
            )
            self.assertLess(abs(values["free_rows_W_m"]), 0.01)
            self.assertAlmostEqual(
                values["left_L_s_m"] + values["right_L_s_m"] + values["supply_L_s_m"],
                0,
                delta=0.0001,
            )
            self.assertGreaterEqual(values["fraction_pct"], 0)
            self.assertLessEqual(values["fraction_pct"], 100)
        volume = table("volume-history.csv")
        self.assertEqual(len(volume), 101)
        for i, row in enumerate(volume):
            self.assertTrue(all(math.isfinite(float(x)) for x in row.values()))
            self.assertAlmostEqual(float(row["time"]), i / 10)
        profiles = table("jet-profiles.csv")
        self.assertEqual(len(profiles), 121)
        for i, row in enumerate(profiles):
            self.assertAlmostEqual(float(row["time_s"]), 10)
            self.assertAlmostEqual(float(row["x_m"]), -1.5 + i * 0.025)
            self.assertEqual(float(row["y_m"]), 1)
            self.assertEqual(float(row["z_m"]), 0)
            for d in ("2d", "3d"):
                speed = math.hypot(*(float(row[f"{d}_u{k}_m_s"]) for k in "xyz"))
                self.assertAlmostEqual(speed, float(row[d + "_speed_m_s"]))

    def asset(self, resource):
        self.assertGreater(resource["size"], 0)
        self.assertRegex(resource["sha256"], r"^[a-f0-9]{64}$")
        if "href" not in resource:
            self.assertRegex(resource["file_id"], r"^[a-f0-9]{24}$")
            return
        path = DATA / resource["href"]
        self.assertEqual(path.parent, DATA)
        self.assertEqual(path.stat().st_size, resource["size"])
        with path.open("rb") as stream:
            self.assertEqual(hashlib.file_digest(stream, "sha256").hexdigest(), resource["sha256"])

    def test_views(self):
        index = json.loads((DATA / "history.json").read_text())
        self.assertEqual(set(index), set(FRAMES) | {VOLUME + "-surface"})
        scales = {}
        for key, run in index.items():
            with self.subTest(key=key):
                for kind in ("scene", "archive"):
                    self.asset(run[kind])
                self.assertLessEqual(run["scene"]["size"], 32 * 1024**2)
                if key.endswith("-surface"):
                    self.assertEqual(run["scene"]["format"], "surface-1")
                    self.assertEqual(run.get("states", 1), 1)
                    self.assertEqual(run["archive"], index[VOLUME]["archive"])
                    self.asset(run["samples"])
                    self.assertEqual(run["samples"]["axis"], "time")
                    self.assertEqual(run["samples"]["href"], "volume-history.csv")
                    columns = [c["column"] for c in run["samples"]["curves"]]
                    self.assertEqual(set(columns) | {"time"}, table("volume-history.csv")[0].keys())
                    continue
                self.assertEqual(run["group"], key[:8])
                self.assertEqual(run["scene"]["format"], "paired-p1-1")
                self.assertEqual(run["timeUnit"], "s")
                self.assertEqual(run["states"], FRAMES[key])
                self.assertEqual(run["initial"], FRAMES[key] - 1)
                self.assertEqual(
                    [x["name"] for x in run["components"]], ["Temperature (K)", "Speed (m/s)"]
                )
                self.assertEqual(
                    scales.setdefault(run["group"], run["components"]), run["components"]
                )
                for component in run["components"]:
                    lo, hi = component["range"]
                    self.assertLess(lo, hi)
                if "view" in run:
                    self.assertEqual(run["view"]["isolines"]["value"], 292.5)


if __name__ == "__main__":
    unittest.main()
