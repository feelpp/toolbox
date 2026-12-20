# SPDX-FileCopyrightText: 2026 University of Strasbourg
# SPDX-License-Identifier: GPL-3.0-only
"""Offline checks for fields, boundary measurements and time reductions."""
import csv
import hashlib
import importlib.util
import json
import math
import struct
import tempfile
import unittest
from itertools import pairwise
from pathlib import Path
from zipfile import ZipFile

from cfd_records import MODULES

CFD = MODULES / "cfd"
DATA = CFD / "attachments"
HISTORY = DATA / "TurekHron"
SPEC = importlib.util.spec_from_file_location("flow_history", HISTORY / "flow_history.py")
history = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(history)


def read_csv(path):
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


class Measurements(unittest.TestCase):
    def test_local_catalogs(self):
        for package, count in (("pipestokes/straight-channel.zip", 3), ("spring/helical-tube.zip", 1)):
            with ZipFile(DATA / package) as archive:
                self.assertIsNone(archive.testzip())
                cases = json.loads(archive.read("v0.112.0/catalog.json"))["examples"]
                self.assertEqual(len(cases), count)
                for key, case in cases.items():
                    prefix = "v0.112.0/" + key.replace(" ", "/") + "/"
                    for name, digest in case["files"].items():
                        self.assertEqual(hashlib.sha256(archive.read(prefix + name)).hexdigest(), digest)
                sub = "run" if count == 1 else "records/toolboxes/fluid/channel-pressure/np_1"
                for name in ("values.csv",) if count == 1 else ("values.csv", "table.midline.0.csv"):
                    self.assertEqual(archive.read(f"{sub}/fluid.measures/{name}"),
                                     (DATA / Path(package).parent / name).read_bytes())

    def test_channel(self):
        data = DATA / "pipestokes"
        row, = read_csv(data / "values.csv")
        self.assertAlmostEqual(float(row["flowrate_in"]), -2/3, places=12)
        self.assertAlmostEqual(float(row["flowrate_out"]), 2/3, places=12)
        self.assertLess(abs(float(row["Statistics_div_integrate"])), 6e-16)
        self.assertAlmostEqual(float(row["Statistics_pin_mean"])-float(row["Statistics_pout_mean"]), 40)
        probes = read_csv(data / "table.midline.0.csv")
        self.assertEqual(len(probes), 101)
        for i, sample in enumerate(probes):
            y = float(sample["Points_midline_coordinates_1"])
            self.assertAlmostEqual(float(sample["Points_midline_coordinates_0"]), 2.5)
            self.assertAlmostEqual(y, i/100)
            self.assertAlmostEqual(float(sample["Points_midline_field_velocity_0"]), 4*y*(1-y))
        rows = [r for r in read_csv(data / "channel-cut.csv") if r["mesh_crossing"] == "1"]
        self.assertEqual(len(rows), 20)
        for key in ("traction_m_s", "velocity_m_s", "pressure_m_s"):
            integral = math.fsum((float(b["y_m"])-float(a["y_m"])) * (float(b[key])+float(a[key])) / 2
                                 for a, b in pairwise(rows))
            self.assertAlmostEqual(integral, 0.661654938, places=8)

    def test_coil(self):
        row, = read_csv(DATA / "spring/values.csv")
        flows = [float(row["flowrate_" + cap]) for cap in ("markerBottom", "markerTop", "wall")]
        for actual, expected in zip(flows, [-1e-9, 1e-9, 0], strict=True):
            self.assertAlmostEqual(actual, expected, delta=1e-20)
        self.assertLess(abs(math.fsum(flows))/1e-9, 4e-14)
        drop = float(row["Statistics_p_markerBottom_mean"]) - float(row["Statistics_p_markerTop_mean"])
        self.assertAlmostEqual(drop, 3.545461, places=6)
        with ZipFile(DATA / "spring/helical-tube.vtkjs") as archive:
            recipe = json.loads(archive.read("index.json"))["feelpp"]
            info = json.loads(archive.read("surface/index.json"))
            arrays = {a["data"]["name"]: a["data"] for a in info["pointData"]["arrays"]}
            fields = [(f["name"], f["unit"]) for f in recipe["fields"]]
            self.assertEqual(fields, [("Pressure", "Pa"), ("Speed", "mm/s")])
            for key, span in (("Pressure", 3.5), ("Speed", 0.7)):
                field = arrays[key]
                self.assertEqual(field["size"]*3, info["points"]["size"])
                ref = field["ref"]
                raw = archive.read(f"surface/{ref['basepath']}/{ref['id']}")
                values = struct.unpack(f"<{field['size']}f", raw)
                self.assertTrue(all(map(math.isfinite, values)))
                self.assertGreater(max(values)-min(values), span)
        page = (CFD / "pages/spring/index.adoc").read_text()
        self.assertIn("spring/helical-tube.vtkjs", page)
        self.assertIn("role=vtk-scene", page)
        self.assertIn("image::spring/helical-tube.png", page)
        self.assertNotIn("[vtkjs,", page)

    def test_start_up(self):
        times, rows = history.window(HISTORY / "cfd3-start.csv", 0, 0.1, 0.01)
        self.assertEqual(len(times), 11)
        pressure, drag, lift, load = history.quantities(rows, []).values()
        self.assertAlmostEqual(history.stats(times, pressure)[1], 69.880711, places=6)
        self.assertAlmostEqual(history.stats(times, pressure)[2], 45.525779, places=6)
        self.assertAlmostEqual(history.stats(times, drag)[1], -3.8006323)
        self.assertAlmostEqual(history.stats(times, lift)[1], 0.031205138)
        self.assertAlmostEqual(history.stats(times, load)[0], 0.38006323)

    def test_malformed_and_nonuniform_histories(self):
        self.assertEqual(history.stats([0, 1, 4], [0, 1, 4])[:2], (8, 2))
        with self.assertRaises(ValueError):
            history.stats([0, 1], [float("nan"), 1])
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "samples.csv"
            for samples in ("0\n0.02", "0\n0.01\n0.01\n0.02", "0\n0.01", "0\n0.02\n0.01"):
                path.write_text("time\n" + samples)
                with self.subTest(samples=samples), self.assertRaises(ValueError):
                    history.window(path, 0, 0.02, 0.01)
