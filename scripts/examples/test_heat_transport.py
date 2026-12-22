# SPDX-FileCopyrightText: 2026 University of Strasbourg
# SPDX-License-Identifier: GPL-3.0-only

"""Check the Heat field links and the five-heater power budget without a solver."""

import csv
import json
import re
import unittest

from sources import MODULES

HEAT = MODULES / "heat"
ASSETS = HEAT / "attachments"
FPP = MODULES / "ROOT/attachments/fpp/v0.112.0"
BUILDING = ASSETS / "3Dbuilding"
HEATERS = {
    "kitchen": 320,
    "livingroom": 325,
    "bedroom1": 315,
    "bedroom2": 312,
    "bathroom": 298,
}
CASES = {
    "3Dbuilding": {"five-heaters", "five-heaters-coarse"},
    "cell": {"cell-coarse", "cell-fine", "cell-fine-half-step"},
    "stent": {"stent-layer", "stent-layer-fine"},
    "opus": {
        "opus-test" + tag
        for tag in ("1a", "1b", "1c", "1d", "1e", "1f", "1g", "3", "4")
    },
}


def read(path):
    return json.loads(path.read_bytes())


class HeatStudies(unittest.TestCase):
    def test_selectors_and_downloads(self):
        catalog = read(FPP / "catalog.json")["examples"]
        ids = set()
        for slug, selectors in CASES.items():
            with self.subTest(slug=slug):
                page = (HEAT / "pages" / slug / "index.adoc").read_text()
                views = re.findall(
                    r"xref:attachment\$([^[]+)\[[^\n]*role=study-view\]", page
                )
                self.assertEqual(len(views), 1)
                runs = read(ASSETS / views[0])
                self.assertEqual(set(runs), selectors)
                # Direct downloads must still work when the viewer cannot open.
                self.assertIn(":files: https://girder.math.unistra.fr/api/v1/file", page)
                downloads = [
                    re.findall(r"\{files\}/([a-f0-9]{24})/download\[", line)
                    for line in page.splitlines()
                    if "/download[EnSight ZIP" in line
                ]
                self.assertEqual(len(downloads), len(runs))
                self.assertTrue(all(len(row) == 4 for row in downloads))
                self.assertEqual(
                    len({file_id for row in downloads for file_id in row}),
                    4 * len(runs),
                )
                for key, run in runs.items():
                    self.assertIn("heat " + key, catalog)
                    self.assertTrue(
                        any(
                            run["archive"]["file_id"] in row
                            and run["scene"]["file_id"] in row
                            for row in downloads
                        ),
                        key,
                    )
                    for kind in ("archive", "scene"):
                        data = run[kind]
                        self.assertRegex(data["file_id"], r"^[0-9a-f]{24}$")
                        self.assertRegex(data["sha256"], r"^[0-9a-f]{64}$")
                        self.assertGreater(data["size"], 0)
                        self.assertNotIn(data["file_id"], ids)
                        ids.add(data["file_id"])
                    if slug == "3Dbuilding" or key == "opus-test1g":
                        self.assertEqual(run["scene"]["format"], "surface-1")
                    else:
                        self.assertEqual(run["scene"]["format"], "paired-p1-1")
                        self.assertLess(run["initial"], run["states"])
                        self.assertGreaterEqual(run["initial"], 0)

    def test_separate_building_facades(self):
        for key in CASES["3Dbuilding"]:
            folder = FPP / "heat" / key
            geo = (folder / "building.geo").read_text()
            model = read(folder / "building.json")
            surfaces = {
                name: set(map(int, ids.split(",")))
                for name, ids in re.findall(
                    r'Physical Surface\("([^"]+)"\) = \{([^}]+)\}', geo
                )
            }
            self.assertEqual(surfaces["front-door"], {170})
            self.assertEqual(len(surfaces["exterior-walls"]), 17)
            self.assertTrue(
                surfaces["front-door"].isdisjoint(surfaces["exterior-walls"])
            )
            size = 0.2 if key.endswith("coarse") else 0.1
            self.assertIn(f"h={size};", geo)
            self.assertEqual(model["Meshes"]["heat"]["Import"]["hsize"], size)
            self.assertEqual(model["Parameters"]["Tout"], 275)
            bc = model["BoundaryConditions"]["heat"]
            self.assertEqual(set(bc["temperature"]), set(HEATERS))
            for room, temp in HEATERS.items():
                marker = "heater-" + room
                self.assertIn(marker, surfaces)
                self.assertEqual(
                    bc["temperature"][room], {"expr": str(temp), "markers": marker}
                )
            measures = model["PostProcess"]["heat"]["Measures"]
            for name, marker in (("wall", "exterior-walls"), ("door", "front-door")):
                film = bc["convective_heat_flux"][name]
                self.assertEqual(film["markers"], marker)
                self.assertEqual(film["Text"], "Tout:Tout")
                self.assertEqual(film["h"], f"h{name}:h{name}")
                self.assertEqual(
                    measures["Normal-Heat-Flux"][name]["direction"], "inward"
                )
                self.assertEqual(measures["Statistics"][name]["markers"], marker)
                self.assertEqual(
                    measures["Statistics"][name]["expr"],
                    f"h{name}*(heat_T-Tout):h{name}:Tout:heat_T",
                )

    def test_building_power(self):
        losses = {}
        for key, cells, power in (
            ("five-heaters", 891653, 256.66961),
            ("five-heaters-coarse", 140798, 264.002805),
        ):
            with self.subTest(key=key):
                report = read(BUILDING / (key + "-balance.json"))
                self.assertEqual(report["tetrahedra"], cells)
                self.assertAlmostEqual(sum(report["volume_m3"].values()), 191.82)
                with (BUILDING / (key + ".csv")).open(newline="") as stream:
                    rows = list(csv.DictReader(stream))
                self.assertEqual(len(rows), 10)
                heaters = {
                    r["boundary"]: float(r["power_W"])
                    for r in rows
                    if r["role"] == "heater"
                }
                walls = {
                    r["boundary"]: float(r["power_W"])
                    for r in rows
                    if r["role"] == "loss"
                }
                area = {
                    r["boundary"]: float(r["area_m2"])
                    for r in rows
                    if r["role"] == "loss"
                }
                self.assertEqual(set(heaters), set(HEATERS))
                self.assertEqual(heaters, report["heaters_W"])
                self.assertEqual(walls, report["facades_W"])
                self.assertEqual(area, report["area_m2"])
                self.assertAlmostEqual(area["door"], 2.4)
                self.assertAlmostEqual(sum(area.values()) - area["door"], 84)
                self.assertTrue(
                    all(v > 0 for v in [*heaters.values(), *walls.values()])
                )
                losses[key] = sum(walls.values())
                self.assertAlmostEqual(losses[key], power, places=5)
                residual = sum(heaters.values()) - losses[key]
                self.assertAlmostEqual(residual, report["residual_W"])
                self.assertLess(abs(residual), 1.1e-5)
                self.assertLess(abs(report["weighted_residual_W_K"]), 0.00032)
                # The gradient integral would spuriously suggest that heat is lost.
                self.assertLess(report["heater_gradient_W"], 0.53 * power)
        self.assertAlmostEqual(
            100 * (1 - losses["five-heaters"] / losses["five-heaters-coarse"]),
            2.78,
            places=2,
        )


if __name__ == "__main__":
    unittest.main()
