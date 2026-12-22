# SPDX-FileCopyrightText: 2026 University of Strasbourg
# SPDX-License-Identifier: GPL-3.0-only

"""Recheck Heat tables, conventions and study controls without a solver or network."""

import csv
import json
import runpy
import unittest
from decimal import Decimal
from xml.etree import ElementTree

from sources import MODULES

HEAT = MODULES / "heat"
ASSETS = HEAT / "attachments"
BRIDGES = ASSETS / "ISO_10211_2007"
INPUTS = MODULES / "ROOT/attachments/fpp/v0.112.0/heat"


def rows(path):
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


class HeatStudies(unittest.TestCase):
    def test_bridges(self):
        checker = runpy.run_path(str(BRIDGES / "check_bridges.py"))
        failures = {
            "bridge-2": 1,
            "bridge-2-fine": 0,
            "bridge-3-coarse": 3,
            "bridge-3": 3,
            "bridge-4": 4,
            "bridge-4-fine": 0,
        }
        self.assertEqual(
            list(checker["reference"](3)[2].values()),
            list(map(Decimal, ("46.09", "13.89", "-59.98"))),
        )
        for case in (2, 3, 4):
            table = rows(BRIDGES / f"bridge-{case}.csv")
            for mesh in {r["mesh"] for r in table}:
                with self.subTest(mesh=mesh):
                    data = {r["quantity"]: r for r in table if r["mesh"] == mesh}
                    self.assertEqual(
                        sum(r["status"] == "outside" for r in data.values()),
                        failures[mesh],
                    )
                    self.assertEqual(
                        len([k for k in data if k.startswith("vertex_")]),
                        {2: 0, 3: 2, 4: 1}[case],
                    )
                    self.assertLess(abs(float(data["film_sum"]["value"])), 1e-6)
                    for name, row in data.items():
                        delta = Decimal(row["value"]) - Decimal(row["target"])
                        self.assertEqual(delta, Decimal(row["difference"]))
                        if name.endswith("_sum"):
                            self.assertEqual(row["status"], "balance")
                            continue
                        bound = Decimal(row["absolute_limit"])
                        if row["unit"] == "degC":
                            self.assertEqual(
                                bound, Decimal("0.005") if case == 4 else Decimal("0.1")
                            )
                        else:
                            self.assertEqual(row["unit"], "W/m" if case == 2 else "W")
                            self.assertEqual(
                                bound,
                                Decimal("0.1")
                                if case == 2
                                else abs(Decimal(row["target"])) / 100,
                            )
                        self.assertEqual(
                            row["status"],
                            "inside" if abs(delta) <= bound else "outside",
                        )
        for value in ("nan", "Infinity", "", "missing"):
            with self.assertRaises(ValueError):
                checker["measure"]({"x": value}, "x")
        with self.assertRaises(ValueError):
            checker["measure"]({}, "x")

    def test_bridge_indexes(self):
        page = (HEAT / "pages/ISO_10211_2007/index.adoc").read_text()
        self.assertIn("xref:attachment$ISO_10211_2007/heat-bridges.json[", page)
        self.assertEqual(page.count(",role=study-view]"), 1)
        records = json.loads((BRIDGES / "heat-bridges.json").read_bytes())
        self.assertEqual(set(records), {p.name for p in INPUTS.glob("bridge-*")})
        self.assertEqual(len(records), 6)
        for name, run in records.items():
            with self.subTest(run=name):
                self.assertIn("fpp run heat " + name, page)
                self.assertEqual(run["scene"]["format"], "surface-1")
                for key in ("scene", "archive"):
                    asset = run[key]
                    self.assertRegex(asset["sha256"], r"^[a-f0-9]{64}$")
                    self.assertRegex(asset["file_id"], r"^[a-f0-9]{24}$")
                    self.assertGreater(asset["size"], 0)
        for case in (2, 3, 4):
            path = HEAT / "images" / f"bridge-{case}-rates.svg"
            self.assertIn(f"image::{path.name}[", page)
            self.assertIn("viewBox", ElementTree.parse(path).getroot().attrib)


if __name__ == "__main__":
    unittest.main()
