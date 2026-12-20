# SPDX-FileCopyrightText: 2026 University of Strasbourg
# SPDX-License-Identifier: GPL-3.0-only
"""Check CFD dataset records without downloading data or running a solver."""

import io
import json
import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile

from cfd_records import MODULES, fields, inspect_scene, inventory, normalize, unique


class RecordTests(unittest.TestCase):
    def test_existing_manifests(self):
        rows = inventory()
        index = {row["selector"]: row for row in rows}
        for key in (
            "step-elman-2d-a",
            "step-389-1-profile",
            "cavity-100",
            "stokes-layer",
        ):
            self.assertIn("scene", index[f"fluid {key}"]["assets"])
        self.assertNotIn("scene", index["fluid stokes-coarse"]["assets"])
        if (MODULES / "cfd/attachments/cyclone/datasets.json").exists():
            self.assertEqual(index["fluid cyclone-100-long"]["key"], "100-long")

    def test_record_errors(self):
        path = MODULES / "cfd/attachments/lid-driven-cavity/datasets.json"
        data = json.loads(path.read_bytes())["cavity-100"]
        catalog = {"fluid cavity-100": {"config": "cavity.cfg"}}
        cases = [
            {"folder": "cfd/../test/v0.112.0/r01"},
            {"path": "cfd/other/run/v0.112.0/r01"},
            {"states": 0},
            {"scene": dict(data["scene"], file_id="../invalid")},
            {"scene": dict(data["scene"], size=True)},
            {"scene": dict(data["scene"], sha256="123")},
        ]
        for change in cases:
            with self.subTest(change=change), self.assertRaises(ValueError):
                normalize("cavity-100", data | change, catalog)
        with self.assertRaisesRegex(ValueError, "no unique fpp"):
            normalize("cavity-100", data, {})
        with self.assertRaisesRegex(ValueError, "duplicate key"):
            json.loads('{"a":1,"a":2}', object_pairs_hook=unique)

    def test_corruption_stops_before_decoding(self):
        scene = {"file_id": "a" * 24, "size": 3, "sha256": "b" * 64}
        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp)
            (cache / scene["file_id"]).write_bytes(b"bad")
            with self.assertRaisesRegex(ValueError, "SHA-256"):
                inspect_scene(cache, {"assets": {"scene": scene}}, {})

    def test_unavailable_study(self):
        with self.assertRaisesRegex(ValueError, "no datasets"):
            inventory(studies=["missing-study"])

    def test_recorded_times_and_shape(self):
        """Keep irregular saved times independent of the requested final time."""

        def read(times, nbytes=4):
            buffer = io.BytesIO()
            meta = {
                "dim": 2,
                "states": 3,
                "times": times,
                "trace": [[t] for t in times],
                "selector": "trial",
                "section_points": 1,
                "final": 1.0,
            }
            with ZipFile(buffer, "w") as archive:
                archive.writestr("run.json", json.dumps(meta))
                archive.writestr("xyz", bytes(12))
                for i in range(3):
                    archive.writestr(f"velocity{i}", bytes(12))
                    archive.writestr(f"pressure{i}", bytes(nbytes))
            with ZipFile(buffer) as archive:
                return fields(archive, "lid-driven-cavity", "trial", {"states": 3})

        self.assertEqual(read([0, 0.1, 0.3]), {"frames": 3, "first": 0, "last": 0.3})
        for times in ([0, 0.1], [0, 0.1, 0.1], [0, 0.2, 0.1], [0, 0.1, float("nan")]):
            with (
                self.subTest(times=times),
                self.assertRaisesRegex(ValueError, "frame times"),
            ):
                read(times)
        with self.assertRaisesRegex(ValueError, "pressure0"):
            read([0, 0.1, 0.2], 8)
