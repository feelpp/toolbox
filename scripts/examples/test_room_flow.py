# SPDX-FileCopyrightText: 2026 University of Strasbourg
# SPDX-License-Identifier: GPL-3.0-only
"""Check the two-room study on a documentation runner without a solver or network."""

import csv
import json
import math
import unittest
from itertools import pairwise
from xml.etree import ElementTree

from compare_room_flow import CASE, DT, LONG, MODULE, RUNS, compare, statistics

ASSETS = MODULE / "attachments" / CASE
INPUTS = MODULE.parent / "ROOT/attachments/fpp/v0.112.0/heatfluid"
SIDES = ("left", "right")
REGIONS = {"left": 1.97 * 1004, "right": 0.92 * 1004, "wall": 0.05 * 150 * 1000}


class RoomFlow(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with (ASSETS / "start-up.csv").open(newline="", encoding="utf-8") as file:
            cls.rows = [
                {k: (float(v) if v else None) for k, v in row.items()}
                for row in csv.DictReader(file)
            ]
        cls.page = (MODULE / "pages" / CASE / "index.adoc").read_text(encoding="utf-8")
        cls.index = json.loads((ASSETS / "history.json").read_bytes())

    def test_support(self):
        for run in self.index:
            folder = INPUTS / run
            cfg = (folder / "case.cfg").read_text()
            for item in (
                "case.discretization=P1-P2P1",
                "use-natural-convection=true",
                "Boussinesq.ref-temperature=280",
                "gravity-force={0,-9.80665}",
                "define-pressure-cst.method=lagrange-multiplier",
                "define-pressure-cst.markers=air1,air2",
                "stabilization-gls.type=supg",
                "exporter.freq=1",
            ):
                self.assertIn(item, cfg.splitlines())
            self.assertEqual(cfg.count("order=2\nstrategy-high-order-start=1\n"), 2)
            self.assertEqual(
                (folder / "aero.json").read_bytes(),
                (INPUTS / RUNS[0] / "aero.json").read_bytes(),
            )

        model = json.loads((INPUTS / RUNS[0] / "aero.json").read_bytes())
        self.assertEqual(model["Models"]["fluid"]["materials"], ["air"])
        self.assertEqual(
            model["Models"]["heat"],
            [
                {"name": "airHeat", "materials": ["air"]},
                {"name": "wallHeat", "materials": ["partition"]},
            ],
        )
        self.assertEqual(
            model["Models"]["heatfluid"]["submodels"],
            {"heat": "airHeat", "fluid": "flow"},
        )
        air = model["Materials"]["air"]
        self.assertEqual(air["markers"], ["air1", "air2"])
        self.assertEqual(float(air["mu"]), 0.0265)
        self.assertEqual(model["Materials"]["partition"]["markers"], "internal-walls")
        self.assertEqual(model["Materials"]["partition"]["rho"], "150")
        bc = model["BoundaryConditions"]
        wall = bc["fluid"]["velocity"]["walls"]
        self.assertEqual(wall["expr"], "{0,0}")
        self.assertEqual(
            set(wall["markers"]),
            {"internal-surfaces", "exterior-walls", "heater1", "heater2"},
        )
        self.assertEqual(
            bc["heat"]["temperature"],
            {"heater1": {"expr": "310"}, "heater2": {"expr": "300"}},
        )
        film = bc["heat"]["convective_heat_flux"]["envelope"]
        self.assertEqual(film["Text"], "280")
        self.assertEqual(
            set(film["markers"]), {"exterior-walls", "exterior-walls-nofluid"}
        )
        stats = model["PostProcess"]["heatfluid"]["Measures"]["Statistics"]
        self.assertEqual(stats["loss"]["markers"], film["markers"])
        self.assertEqual(stats["loss"]["expr"], "hwall*(heat_T-280):heat_T:hwall")
        for n in (1, 2):
            self.assertEqual(stats[f"pressure{n}"]["markers"], f"air{n}")
            self.assertEqual(stats[f"heater{n}"]["expr"], "0.03*heat_dn_T:heat_dn_T")

    def test_refinements(self):
        for run, dt in zip(RUNS, DT, strict=True):
            path = INPUTS / run
            cfg = (path / "case.cfg").read_text()
            self.assertIn(f"time-step={dt:g}\n", cfg)
            self.assertIn(f"time-final={180 + dt / 2:g}\n", cfg)
            lines = (path / "aero.geo").read_text().splitlines()
            sizes = (0.05, 0.005, 0.025) if run == RUNS[1] else (0.075, 0.0075, 0.0375)
            self.assertEqual(
                lines[1:4],
                [
                    f"{k}={h:g};"
                    for k, h in zip(
                        ("hRoom", "hHeater", "hPartition"), sizes, strict=True
                    )
                ],
            )
            self.assertEqual(
                lines[4:], (INPUTS / RUNS[0] / "aero.geo").read_text().splitlines()[4:]
            )
        self.assertEqual([r["time_s"] for r in self.rows], list(range(181)))
        for row in self.rows:
            self.assertTrue(all(v is None or math.isfinite(v) for v in row.values()))
            for prefix in ("", "fine_", "half_"):
                energy = sum(
                    cv * (row[prefix + k + "_mean_K"] - 280)
                    for k, cv in REGIONS.items()
                )
                self.assertAlmostEqual(row[prefix + "energy_J_m"], energy)
                for side in SIDES:
                    for quantity in ("mean_K", "rms_mm_s"):
                        key = side + "_" + quantity
                        if prefix:
                            self.assertAlmostEqual(
                                row[prefix + "delta_" + key],
                                row[prefix + key] - row[key],
                            )
            self.assertGreaterEqual(row["cold_m2"], row["below_279p9_m2"])
            self.assertTrue(0 <= row["cold_m2"] <= 2.94)
        for incomplete in ({0: {}, 1: {}}, {0: {}, 0.5: {}, 2: {}}):
            with self.assertRaises(ValueError):
                compare({0: {}, 1: {}}, {0: {}, 1: {}}, incomplete)

    def test_energy(self):
        energy = [r["energy_J_m"] for r in self.rows]
        self.assertAlmostEqual(energy[0], 0)
        self.assertIsNone(self.rows[0]["storage_W_m"])
        self.assertIsNone(self.rows[0]["heater_weak_W_m"])
        for i, row in enumerate(self.rows[1:], 1):
            derivative = energy[i] - energy[i - 1]
            if i >= 2:
                derivative = (3 * energy[i] - 4 * energy[i - 1] + energy[i - 2]) / 2
            self.assertAlmostEqual(derivative, row["storage_W_m"])
            net = derivative + row["film_W_m"] + row["advection_W_m"]
            for method in ("gradient", "weak"):
                self.assertAlmostEqual(
                    row[method + "_defect_W_m"], net - row["heater_" + method + "_W_m"]
                )
            self.assertAlmostEqual(
                row["heater_weak_W_m"],
                row["left_reaction_W_m"] + row["right_reaction_W_m"],
            )
            self.assertLessEqual(
                abs(row["weak_defect_W_m"]), row["roundoff_ceiling_W_m"]
            )
            self.assertAlmostEqual(
                row["cold_pct_stored"], 100 * row["cold_J_m"] / energy[i]
            )
            for side in SIDES:
                self.assertAlmostEqual(row[side + "_pressure_Pa"], 0, places=10)
        last = self.rows[-1]
        self.assertGreater(last["right_mean_K"], last["left_mean_K"])
        self.assertLess(last["right_reaction_W_m"], last["left_reaction_W_m"])
        self.assertLess(last["left_angular_m2_s"], 0)
        self.assertGreater(last["right_angular_m2_s"], 0)
        for side in SIDES:
            self.assertIn(f"{last[side + '_mean_K'] - 280:.2f} K", self.page)
            self.assertIn(f"{last[side + '_reaction_W_m']:.3f}", self.page)
        self.assertIn(f"{abs(last['weak_defect_W_m']):.4f}", self.page)
        self.assertIn(f"{abs(last['gradient_defect_W_m']):.3f}", self.page)

    def test_full_windows(self):
        with (ASSETS / "statistics.csv").open(newline="", encoding="utf-8") as file:
            table = list(csv.DictReader(file))
        self.assertIn("xref:attachment$2Dbuilding_NS/statistics.csv[", self.page)
        for slug, dt, prefix, s in zip(
            RUNS, DT, ("", "fine_", "half_"), table, strict=True
        ):
            self.assertEqual(slug, s["selector"])
            self.assertEqual(self.index[slug]["archive"]["sha256"], s["archive_sha256"])
            self.assertEqual(float(s["dt_s"]), dt)
            self.assertEqual(float(s["last_s"]) - float(s["start_s"]), 180)
            self.assertEqual(int(s["samples"]), int(180 / dt + 1))
            for key in ("left_time_mean_K", "right_time_mean_K", "min_K"):
                self.assertIn(f"{float(s[key]):.3f}", self.page)
            if dt == 1:
                film = [r[prefix + "film_W_m"] for r in self.rows]
                self.assertAlmostEqual(
                    float(s["film_integral_J_m"]),
                    math.fsum(film) - 0.5 * (film[0] + film[-1]),
                )
                for side in SIDES:
                    y = [r[prefix + side + "_mean_K"] for r in self.rows]
                    self.assertAlmostEqual(
                        float(s[side + "_time_mean_K"]),
                        (math.fsum(y) - 0.5 * (y[0] + y[-1])) / 180,
                    )
                    probe = [r[prefix + side + "_probe_K"] for r in self.rows]
                    self.assertEqual(
                        float(s[side + "_peak_time_s"]), probe.index(max(probe))
                    )
                    self.assertEqual(float(s[side + "_max_probe_K"]), max(probe))
        with self.assertRaises(ValueError):
            statistics("invalid", "", {0: {}, 179: {}})

    def test_long_interval(self):
        with (ASSETS / "long.csv").open(newline="", encoding="utf-8") as file:
            table = [
                {k: float(v) if v else None for k, v in row.items()}
                for row in csv.DictReader(file)
            ]
        self.assertIn("xref:attachment$2Dbuilding_NS/long.csv[", self.page)
        self.assertEqual([r["time_s"] for r in table], list(range(0, 3001, 10)))
        self.assertEqual(self.index[LONG]["group"], "heatfluid-rooms-long")
        self.assertEqual(self.index[LONG]["states"], len(table))
        cfg = (INPUTS / LONG / "case.cfg").read_text()
        self.assertIn("time-step=10\n", cfg)
        self.assertIn("time-final=3005\n", cfg)
        self.assertEqual(
            (INPUTS / LONG / "aero.geo").read_bytes(),
            (INPUTS / RUNS[0] / "aero.geo").read_bytes(),
        )
        energy = []
        for i, row in enumerate(table):
            T = (1.97 * row["left_mean_K"] + 0.92 * row["right_mean_K"]) / 2.89
            self.assertAlmostEqual(row["air_mean_K"], T)
            energy.append(7500 * (row["wall_mean_K"] - 280))
            self.assertAlmostEqual(row["wall_energy_J_m"], energy[-1])
            self.assertAlmostEqual(
                row["energy_J_m"], energy[-1] + 1004 * 2.89 * (T - 280)
            )
            if i:
                rate = (energy[i] - energy[i - 1]) / 10
                if i >= 2:
                    rate = (3 * energy[i] - 4 * energy[i - 1] + energy[i - 2]) / 20
                self.assertAlmostEqual(row["wall_storage_W_m"], rate)
                residual = (
                    rate
                    + row["wall_film_W_m"]
                    - row["left_wall_weak_in_W_m"]
                    - row["right_wall_weak_in_W_m"]
                )
                self.assertAlmostEqual(row["weak_defect_W_m"], residual, places=4)
        self.assertAlmostEqual(
            table[3]["left_probe_K"] - self.rows[30]["left_probe_K"], -4.7255, places=4
        )
        self.assertIn("4.73 K", self.page)
        crossings = [
            (a["time_s"], b["time_s"])
            for a, b in pairwise(table)
            if a["left_mean_K"] < a["right_mean_K"]
            and b["left_mean_K"] > b["right_mean_K"]
        ]
        self.assertEqual(crossings, [(920, 930)])
        self.assertIn(f"{table[-1]['wall_mean_K']:.3f} K", self.page)

    def test_paired_view(self):
        self.assertEqual(self.page.count("role=study-view"), 1)
        for item in ("start-up.csv", "history.json"):
            self.assertIn(f"xref:attachment${CASE}/{item}[", self.page)
        self.assertEqual(
            tuple(k for k in self.index if self.index[k]["group"] == "heatfluid-rooms"),
            RUNS,
        )
        for slug, entry in self.index.items():
            self.assertIn(f"fpp --release 0.112.0 run heatfluid {slug}", self.page)
            self.assertEqual(entry["initial"], entry["states"] - 1)
            self.assertEqual(entry["timeUnit"], "s")
            if slug in RUNS:
                self.assertEqual(entry["states"], 1 + 180 / DT[RUNS.index(slug)])
                self.assertEqual(entry["components"], self.index[RUNS[0]]["components"])
            self.assertEqual(entry["scene"]["format"], "paired-p1-1")
            self.assertEqual(
                [a["name"] for a in entry["components"]],
                ["Temperature (K)", "Speed (mm/s)"],
            )
            self.assertEqual(
                entry["view"]["isolines"],
                {"field": "component-0", "value": 285, "visible": True},
            )
            self.assertLessEqual(entry["components"][0]["range"][0], 280)
            self.assertGreaterEqual(entry["components"][0]["range"][1], 310)
            self.assertEqual(entry["components"][1]["range"][0], 0)
            for key, suffix in (("archive", ""), ("scene", "-fields")):
                obj = entry[key]
                self.assertRegex(obj["sha256"], r"^[a-f0-9]{64}$")
                self.assertGreater(obj["size"], 0)
                if "file_id" in obj:
                    self.assertNotIn("href", obj)
                    self.assertRegex(obj["file_id"], r"^[a-f0-9]{24}$")
                else:
                    self.assertEqual(obj["href"], f"heatfluid-{slug}{suffix}.zip")
        for stem in ("layout", "temperature", "motion", "energy", "resolution", "wall"):
            asset = f"{CASE}/{stem}.svg"
            self.assertIn(f"image::{asset}[", self.page)
            self.assertIn(
                "viewBox", ElementTree.parse(MODULE / "images" / asset).getroot().attrib
            )
        self.assertIn(f"image::{CASE}/flow.png[", self.page)
        self.assertTrue(
            (MODULE / "images" / CASE / "flow.png")
            .read_bytes()
            .startswith(b"\x89PNG\r\n\x1a\n")
        )
        for ref in ("khatamifar2017", "khatamifar2021", "vanSchijndel2012"):
            self.assertIn(f"cite:{ref}[]", self.page)


if __name__ == "__main__":
    unittest.main()
