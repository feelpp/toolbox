# SPDX-FileCopyrightText: 2026 University of Strasbourg
# SPDX-License-Identifier: GPL-3.0-only
"""Cross-check Turek–Hron fields, signed loads and published tables offline."""

import csv
import hashlib
import importlib.util
import json
import math
import struct
import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile

from cfd_records import MODULES, fields

DATA = MODULES / "cfd/attachments/TurekHron"
PAGES = MODULES / "cfd/pages/TurekHron"
SPEC = importlib.util.spec_from_file_location("cycles", DATA / "cycles.py")
analysis = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(analysis)
SPEED_SPEC = importlib.util.spec_from_file_location("speedup", DATA / "speedup.py")
scaling = importlib.util.module_from_spec(SPEED_SPEC)
SPEED_SPEC.loader.exec_module(scaling)


def read_csv(name):
    with (DATA / name).open(newline="", encoding="utf-8") as stream:
        return list(csv.DictReader(stream))


def barycentric(points, triangles, px, py):
    """Find a containing triangle on the exported mesh, including boundary edges."""
    # Match the EnSight single-precision coordinates at the two solid surfaces.
    px, py = struct.unpack("<ff", struct.pack("<ff", px, py))
    for size, i, j, k in triangles:
        if size != 3:
            raise ValueError("Expected triangle connectivity")
        (x, y, _), (a, b, _), (c, d, _) = points[i], points[j], points[k]
        det = (a - x) * (d - y) - (b - y) * (c - x)
        u = ((px - x) * (d - y) - (py - y) * (c - x)) / det
        v = ((py - y) * (a - x) - (px - x) * (b - y)) / det
        if min(u, v, 1 - u - v) >= -1e-6:
            return [(i, 1 - u - v), (j, u), (k, v)]
    raise ValueError("Probe outside exported mesh")


class FixedObstacle(unittest.TestCase):
    def test_local_fields(self):
        manifest = json.loads((DATA / "datasets.json").read_bytes())
        for name in ("cfd1", "cfd1-fine", "cfd2", "cfd2-fine", "cfd3-start"):
            path = DATA / f"{name}.fields.zip"
            with self.subTest(case=name), ZipFile(path) as archive:
                if "turek-" + name in manifest:
                    scene = manifest["turek-" + name]["scene"]
                    self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), scene["sha256"])
                rows = read_csv(name + ".csv")
                info = fields(archive, "turek-hron", name, {"dim": 2, "states": len(rows)})
                self.assertEqual(info["frames"], 11 if name == "cfd3-start" else 1)
                points = list(struct.iter_unpack("<fff", archive.read("points")))
                triangles = list(struct.iter_unpack("<4I", archive.read("triangles")))
                n = len(points)
                probes = [barycentric(points, triangles, x, 0.2) for x in (0.15, 0.60)]
                meta = json.loads(archive.read("meta.json"))
                for i, row in enumerate(rows):
                    t, drag, lift, dp = meta["samples"][i]
                    self.assertAlmostEqual(t, float(row.get("time", 0)))
                    self.assertAlmostEqual(drag, -float(row["drag_wall2"]))
                    self.assertAlmostEqual(lift, -float(row["lift_wall2"]))
                    values = struct.unpack(f"<{3*n}f", archive.read(str(i)))
                    self.assertTrue(all(map(math.isfinite, values)))
                    pressure = [sum(w * values[2*n+j] for j, w in probe) for probe in probes]
                    self.assertAlmostEqual(dp, pressure[0] - pressure[1], delta=0.005)
                    mean = {"cfd1": 0.2, "cfd2": 1.0, "cfd3": 1 - math.cos(math.pi*t/2)}[name[:4]]
                    for j, (x, y, _) in enumerate(points):
                        if x == 0:
                            u = 6 * mean * (y / 0.41) * (1 - y / 0.41)
                            self.assertAlmostEqual(values[j], u, delta=2e-6)
                            self.assertAlmostEqual(values[n+j], 0, delta=1e-7)

    def test_force_targets_and_grid_profiles(self):
        for case, drag, lift in [("cfd1", 14.29, 1.119), ("cfd2", 136.7, 10.53)]:
            for suffix in ("", "-fine"):
                row, = read_csv(case + suffix + ".csv")
                for key, target in [("drag_wall2", drag), ("lift_wall2", lift)]:
                    self.assertLess(abs(-float(row[key]) / target - 1), 0.01)
            rows = read_csv(case + "-wake.csv")
            self.assertEqual(len(rows), 411)
            for i, row in enumerate(rows):
                self.assertAlmostEqual(float(row["y_m"]), i / 1000)
                self.assertTrue(all(math.isfinite(float(x)) for x in row.values()))
            self.assertLess(abs(float(rows[200]["u_fine_m_s"]) - float(rows[200]["u_base_m_s"])), 5e-4)

    def test_fixed_grid_scaling(self):
        baseline, = read_csv("cfd2-fine.csv")
        expected = {
            "drag_N_m": -float(baseline["drag_wall2"]),
            "lift_N_m": -float(baseline["lift_wall2"]),
            "delta_p_Pa": (float(baseline["Points_pointB_field_pressure"])
                           - float(baseline["Points_pointA_field_pressure"])),
        }
        times = {}
        for row in read_csv("scaling.csv"):
            n = int(row["ranks"])
            times.setdefault(n, []).append(float(row["seconds"]))
            self.assertEqual(int(row["newton_steps"]), 7)
            self.assertLess(float(row["residual"]), 1e-8)
            for name, value in expected.items():
                self.assertTrue(math.isclose(float(row[name]), value, rel_tol=1e-4))
        self.assertEqual(sorted(times), [1, 2, 4, 8, 16])
        report = list(scaling.summary(DATA / "scaling.csv"))
        self.assertEqual([r[0] for r in report], sorted(times))
        page = (PAGES / "cfd2.adoc").read_text(encoding="utf-8").split("[#scaling]")[1].split("[#scaling-method]")[0]
        for n, elapsed, low, high, gain, efficiency, minutes in report:
            self.assertEqual([low, elapsed, high], sorted(times[n]))
            self.assertAlmostEqual(elapsed * gain, sorted(times[1])[1])
            self.assertAlmostEqual(efficiency * n, 100 * gain)
            self.assertAlmostEqual(minutes * 60, n * elapsed)
            percent = f"{efficiency:.1f}".removesuffix(".0")
            self.assertIn(f"|{n} |{elapsed:.3f} |{gain:.2f}× |{percent}% |{minutes:.3f}", page.splitlines())
            if n in (8, 16):
                self.assertIn(f"{low:.2f}–{high:.2f} s", page)

    def test_every_published_series_has_a_citation(self):
        works = json.loads((MODULES / "ROOT/partials/references.csl.json").read_text())
        by_key = {work["id"]: work["DOI"] for work in works if "DOI" in work}
        self.assertEqual(by_key["turekHron2006"], "10.1007/3-540-34596-5_15")
        self.assertEqual(by_key["caccia2021"], "10.23967/coupled.2021.014")
        self.assertEqual(by_key["zhang2026"], "10.3390/aerospace13080691")
        for case, count in (("CFD1", 3), ("CFD2", 6), ("CFD3", 6)):
            page = (PAGES / (case.lower() + ".adoc")).read_text()
            rows = [r for r in read_csv("literature.csv") if r["case"] == case]
            self.assertEqual(len({(r["source"], r["mesh"]) for r in rows}), count)
            for row in rows:
                self.assertIn("cite:" + row["source"] + "[", page)
                self.assertIn(row["source"], by_key)
                self.assertEqual(bool(row["frequency_Hz"]), case == "CFD3")
                self.assertGreater(float(row["drag_N_per_m"]), 0)

    def test_cycle_reduction_excludes_ramp_and_partial_cycles(self):
        # Linear zero crossings fall halfway between samples, every second.
        data = [(i/8, 10 + math.cos(math.pi*i/4), math.sin(math.pi*(i-.5)/4), 0)
                for i in range(44)]
        rows = list(analysis.cycles(data))
        self.assertEqual(len(rows), 3)
        self.assertAlmostEqual(rows[0]["start_s"], 2.0625)
        self.assertAlmostEqual(rows[-1]["end_s"], 5.0625)
        self.assertAlmostEqual(rows[-1]["frequency_Hz"], 1)
        self.assertAlmostEqual(rows[-1]["lift_amplitude_N_per_m"], math.cos(math.pi / 8))
        self.assertAlmostEqual(rows[-1]["lift_N_per_m"], 0)
        self.assertFalse(list(analysis.cycles(analysis.history(DATA / "cfd3-start.csv"))))

    def test_manual_sample_counts_and_end_times(self):
        manual = (PAGES.parent / "manual.adoc").read_text(encoding="utf-8").split("[[fluid-cfd3-cycles]]")[1]
        for case in ("cfd3", "cfd3-dt005"):
            data = analysis.history(DATA / (case + ".csv"))
            step = data[1][0] - data[0][0]
            self.assertIn(f"{step:.3f} s run records {len(data):,} samples through {data[-1][0]:.3f} s", manual)

    def test_measured_cycles_from_both_time_grids(self):
        manifest = json.loads((DATA / "datasets.json").read_bytes())
        instructions = (PAGES / "cfd3.adoc").read_text(encoding="utf-8").split("[#run]")[1]
        startup = analysis.history(DATA / "cfd3-start.csv")
        for case, dt in [("cfd3", 0.01), ("cfd3-dt005", 0.005)]:
            with self.subTest(case=case):
                samples = analysis.history(DATA / (case + ".csv"))
                if case == "cfd3":
                    self.assertEqual(samples[:len(startup)], startup)
                end = 10.0 if case == "cfd3" else 9.995
                self.assertEqual(len(samples), round(end / dt) + 1)
                for i, sample in enumerate(samples):
                    self.assertAlmostEqual(sample[0], i * dt)
                record = manifest["turek-" + case]
                line, = (s for s in instructions.splitlines() if s.startswith(f"* *{dt} s*"))
                for role in ("archive", "recipe", "scene"):
                    self.assertIn(f"{{th-data}}/{record[role]['file_id']}/download", line)
                self.assertIn(f"{record['states']} VTK.js frames", line)
                self.assertEqual(record["states"], round((end - 9.5) / dt) + 1)
                self.assertAlmostEqual(samples[-record["states"]][0], 9.5)
                measured = list(analysis.cycles(samples))
                self.assertGreaterEqual(len(measured), 5)
                reported = read_csv(case + "-cycles.csv")
                self.assertEqual(len(measured), len(reported))
                for actual, expected in zip(measured, reported):
                    self.assertEqual(actual.keys(), expected.keys())
                    self.assertGreaterEqual(actual["start_s"], 2)
                    self.assertLessEqual(actual["end_s"], 10)
                    for column, value in actual.items():
                        self.assertAlmostEqual(value, float(expected[column]), delta=1e-8)

    def test_reject_broken_series(self):
        rows = (DATA / "cfd3-start.csv").read_text().splitlines()
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "incomplete.csv"
            path.write_text("\n".join(rows[:3] + rows[4:]))
            with self.assertRaisesRegex(ValueError, "irregular"):
                analysis.history(path)
