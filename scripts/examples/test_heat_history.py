# SPDX-FileCopyrightText: 2026 University of Strasbourg
# SPDX-License-Identifier: GPL-3.0-only

"""Recheck heat histories, flux conventions and study controls without a solver or network."""

import csv
import json
import unittest
from xml.etree import ElementTree

from plot_heat_history import history
from sources import MODULES

HEAT = MODULES / "heat"
ASSETS = HEAT / "attachments"
INPUTS = MODULES / "ROOT/attachments/fpp/v0.112.0/heat"


def rows(path):
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def model(slug):
    return json.loads(next((INPUTS / slug).glob("*.json")).read_text())


class HeatHistory(unittest.TestCase):
    def test_robin(self):
        folder = ASSETS / "thermo2d"
        trace = rows(folder / "thermo2d-robin.csv")
        self.assertEqual(len(trace), 50)
        start = -1
        gradient, film, band = 0, 0, 0
        for row in trace:
            self.assertEqual(float(row["y0_m"]), start)
            end = float(row["y1_m"])
            self.assertGreater(end, start)
            g = float(row["gradient_W_m2"])
            f = float(row["film_W_m2"])
            self.assertAlmostEqual(f, 16.667 * (float(row["temperature_K"]) - 287))
            gradient += (end - start) * g
            film += (end - start) * f
            if 0.4 < (start + end) / 2 < 0.8:
                band += (end - start) * (f - g)
            start = end
        self.assertEqual(start, 1)
        self.assertAlmostEqual(gradient, 426.674874, places=5)
        self.assertAlmostEqual(film - gradient, 59.509, places=3)
        self.assertAlmostEqual(band, 30.305, places=3)

    def test_plate_traces(self):
        folder = ASSETS / "thermo2d"
        original = rows(folder / "heat-thermo2d.csv")
        self.assertEqual(len(original), 400)
        for slug, peak, gap in (
            ("plate-film", 0.65, 59.512),
            ("plate-film-fine", 0.025, 32.040),
        ):
            table = rows(folder / f"{slug}.csv")
            self.assertEqual(
                [float(r["time_s"]) for r in table], [i / 40 for i in range(400)]
            )
            self.assertAlmostEqual(
                float(table[0]["film_W_m"]), 2 * 16.667 * (305 - 287)
            )
            self.assertAlmostEqual(
                float(table[-1]["film_minus_gradient_W_m"]), gap, places=3
            )
            self.assertEqual(
                float(max(table, key=lambda r: float(r["gradient_W_m"]))["time_s"]),
                peak,
            )
            for reference, r in zip(original, table, strict=True):
                self.assertAlmostEqual(
                    float(r["film_W_m"]) - float(r["gradient_W_m"]),
                    float(r["film_minus_gradient_W_m"]),
                )
                if slug == "plate-film":
                    # The older table is rounded to twelve significant digits.
                    self.assertEqual(float(r["time_s"]), float(reference["time"]))
                    self.assertAlmostEqual(
                        float(r["probe_A_K"]), float(reference["probe_K"]), delta=1e-9
                    )
                    self.assertAlmostEqual(
                        float(r["gradient_W_m"]),
                        float(reference["robin_W_m"]),
                        delta=1e-9,
                    )

    def test_room_budget(self):
        for slug, final in (("two-room", 0.2941), ("two-room-coarse", 0.4794)):
            table = rows(ASSETS / "2Dbuilding" / f"{slug}.csv")
            self.assertEqual(
                [float(r["time_s"]) for r in table], list(range(0, 50000, 300))
            )
            self.assertAlmostEqual(
                float(table[-1]["residual_film_W_m"]), final, places=4
            )
            energies = []
            for i, row in enumerate(table):
                e = 1004 * (
                    1.97 * (float(row["left_K"]) - 280)
                    + 0.92 * (float(row["right_K"]) - 280)
                )
                e += 7500 * (float(row["partition_K"]) - 280)
                self.assertAlmostEqual(e, float(row["energy_J_m"]))
                energies.append(e)
                if i < 2:
                    self.assertFalse(row["storage_W_m"])
                    continue
                q = (3 * e - 4 * energies[i - 1] + energies[i - 2]) / 600
                self.assertAlmostEqual(q, float(row["storage_W_m"]))
                heaters = float(row["heater1_W_m"]) + float(row["heater2_W_m"])
                for side in ("film", "gradient"):
                    self.assertAlmostEqual(
                        q - heaters - float(row[f"{side}_W_m"]),
                        float(row[f"residual_{side}_W_m"]),
                    )

    def test_control_inputs(self):
        for name in ("two-room", "two-room-coarse", "plate-film"):
            half = name + "-half-step"
            self.assertEqual(model(name), model(half))
            self.assertEqual(
                next((INPUTS / name).glob("*.geo")).read_bytes(),
                next((INPUTS / half).glob("*.geo")).read_bytes(),
            )
            dt = []
            for slug in (name, half):
                cfg = next((INPUTS / slug).glob("*.cfg")).read_text()
                dt.append(float(cfg.split("time-step=")[1].splitlines()[0]))
                self.assertIn("exporter.freq=1", cfg)
            self.assertEqual(dt[0], 2 * dt[1])
        with self.assertRaises(ValueError):
            history("plate", [{"time": 0}, {"time": 1}])

    def test_missing_measurements(self):
        def sample(t, rate):
            return {
                "time": t,
                "Normal_Heat_Flux_onRobin": rate,
                "Statistics_film_integrate": 5,
                "Points_ptA_field_temperature": 300,
            }

        initial = [sample(0, -3), sample(0.025, 4)]
        series = history("plate", [*initial, sample(0.05, 2)])
        self.assertEqual(series[-1]["film_minus_gradient_W_m"], 3)
        for invalid in (sample(0.075, 2), sample(0.025, 2), sample(0.05, float("nan"))):
            with self.assertRaises(ValueError):
                history("plate", [*initial, invalid])

    def test_assets_and_views(self):
        for slug, group, strides, ranges, start, shared, missing in (
            (
                "thermo2d",
                "heat-plate",
                {"plate-film": 1, "plate-film-fine": 2},
                [[290, 310], [-2, 120]],
                0.65,
                202,
                0.075,
            ),
            (
                "2Dbuilding",
                "heat-rooms",
                {"two-room": 3, "two-room-coarse": 1},
                [[280, 310], [0, 1200]],
                1800,
                58,
                600,
            ),
        ):
            page = (HEAT / "pages" / slug / "index.adoc").read_text()
            links = [line for line in page.splitlines() if ",role=study-view]" in line]
            self.assertEqual(len(links), 1)
            self.assertTrue(
                links[0].startswith(f"xref:attachment${slug}/history.json[")
            )
            if slug == "thermo2d":
                self.assertIn("xref:attachment$thermo2d/heat-thermo2d.json[", page)
            records = json.loads((ASSETS / slug / "history.json").read_bytes())
            self.assertEqual(list(records), list(strides))
            available = []
            for name, record in records.items():
                self.assertIn("fpp run heat " + name, page)
                self.assertEqual(record["scene"]["format"], "paired-p1-1")
                self.assertEqual(record["timeUnit"], "s")
                self.assertEqual(record["group"], group)
                components = record["components"]
                self.assertEqual([c["range"] for c in components], ranges)
                self.assertEqual(
                    [c["name"] for c in components],
                    ["Temperature (K)", "Energy density (kJ/m³)"],
                )
                table = rows(ASSETS / slug / f"{name}.csv")
                times = [
                    float(row["time_s"])
                    for i, row in enumerate(table)
                    if i % strides[name] == 0 or i in (1, len(table) - 1)
                ]
                self.assertEqual(record["states"], len(times))
                self.assertEqual(times[record["initial"]], start)
                available.append(set(times))
                self.assertLessEqual(record["scene"]["size"], 32 * 1024**2)
                for key in ("scene", "archive"):
                    asset = record[key]
                    self.assertRegex(asset["sha256"], r"^[a-f0-9]{64}$")
                    self.assertGreater(asset["size"], 0)
                    self.assertRegex(asset["file_id"], r"^[a-f0-9]{24}$")
                    self.assertNotIn("href", asset)
                    self.assertIn(f"{asset['file_id']}/download", page)
            self.assertEqual(len(set.intersection(*available)), shared)
            self.assertIn(missing, set.symmetric_difference(*available))
            for line in page.splitlines():
                if line.startswith("image::"):
                    path = HEAT / "images" / line.split("[", 1)[0].split("::")[1]
                    self.assertIn("viewBox", ElementTree.parse(path).getroot().attrib)
