# SPDX-FileCopyrightText: 2026 University of Strasbourg
# SPDX-License-Identifier: GPL-3.0-only
"""Check both catalogue entries and the current path using only the compiled marker table."""

import csv
import json
import re
import unittest

from fpp_catalog import CONDUCTOR_RELEASE, ROOT, recipe

MODULE = ROOT.parents[2] / "electric"
DATA = MODULE / "attachments/electromagnets"
CASES = ROOT / CONDUCTOR_RELEASE / "electric"
CASES_BY_KEY = {
    "hl-31-h1": ("HL-31_H1", "5af862d6b0e9574027047fc8", {"V0": 0, "V1": 9}),
    "hl-31-h1h4": ("HL-31-H1H4", "5e37ea0db0e95704757e24b0", {"H1_V0": 0, "H4_V0": -35}),
}


def model(key):
    name, _, _ = CASES_BY_KEY[key]
    source = (CASES / key / (name + ".json")).read_text()
    return json.loads(re.sub(r"//[^\n]*", "", source))


def groups(key):
    name, _, _ = CASES_BY_KEY[key]
    with (DATA / "markers.csv").open(newline="") as stream:
        return {r["marker"]: r for r in csv.DictReader(stream) if r["mesh"] == name}


class ElectricalMagnets(unittest.TestCase):
    def test_supply_terms_and_mesh_sources(self):
        page = (MODULE / "pages/electromagnets/index.adoc").read_text()
        self.assertIn("xref:index.adoc[Electric gallery]", page)
        for anchor in ("_available_cases", "_running_the_cases", "_notes"):
            self.assertIn(f"anchor:{anchor}[]", page)
        for key, (name, mesh, terminals) in CASES_BY_KEY.items():
            entry = recipe(CASES / key)
            self.assertEqual(set(entry["files"]), {name + ".cfg", name + ".json"})
            self.assertIn("fpp --release 0.112.1 run electric " + key + "\n", page)
            self.assertIn(mesh + "/download", page)
            cfg = (CASES / key / entry["config"]).read_text()
            self.assertRegex(cfg, r"(?m)^case\.discretization=P1(?:\s|$)")
            self.assertIn("pc-type=gamg", cfg)
            data = model(key)
            self.assertEqual(
                data["Meshes"]["electric"]["Import"],
                {"filename": f"girder:{{file:{mesh}}}", "partition": 1},
            )
            self.assertEqual(float(data["Materials"]["Cu"]["sigma"]), 58000)
            bc = data["BoundaryConditions"]["electric"]
            volts = {k: float(v["expr"]) for k, v in bc["electric_potential"].items()}
            volts.update({k: 0 for k in bc.get("ground", {}).get("markers", [])})
            self.assertEqual(volts, terminals)
            tags = groups(key)
            for tag in terminals:
                self.assertEqual(int(tags[tag]["exterior"]), int(tags[tag]["elements"]))
                self.assertEqual(int(tags[tag]["shared"]), 0)
            output = data["PostProcess"]["electric"]
            self.assertCountEqual(
                output["Exports"]["fields"],
                ["electric-potential", "electric-field", "current-density"],
            )
            name, marker = ("mystatA", "V1") if key == "hl-31-h1" else ("meanH2V0", "H2_V0")
            self.assertEqual(
                output["Measures"]["Statistics"][name],
                {"type": "mean", "field": "electric-potential", "markers": marker},
            )

    def test_six_internal_contacts_and_conductor_count(self):
        h1 = groups("hl-31-h1")
        self.assertEqual(float(h1["V1"]["z_min_mm"]), -226)
        self.assertEqual(int(h1["Cu"]["elements"]), 64099)
        key = "hl-31-h1h4"
        tags = groups(key)
        self.assertEqual(float(tags["H1_V0"]["z_min_mm"]), -226)
        pattern = model(key)["Materials"]["Cu"]["markers"]
        regions = set()
        for i, template in enumerate(pattern["name"], 1):
            lo, hi = map(int, pattern[f"index{i}"].split(":"))
            regions.update(template.replace(f"%{i}%", str(n)) for n in range(lo, hi))
        self.assertEqual(len(regions), 7)
        self.assertEqual(sum(int(tags[m]["elements"]) for m in regions), 185024)
        self.assertEqual(sum(int(t["elements"]) for t in tags.values() if t["volume_mm3"]), 232692)
        count = 0
        for ring, (first, last) in enumerate(((1, 2), (2, 3), (3, 4)), 1):
            for helix in (first, last):
                face = tags[f"H{helix}_V{ring % 2}"]
                self.assertEqual(
                    set(face["terminal_neighbors"].split()), {f"H{helix}_Cu", f"R{ring}"}
                )
                self.assertEqual(int(face["exterior"]), 0)
                self.assertEqual(int(face["shared"]), int(face["elements"]))
                count += int(face["shared"])
        self.assertEqual(count, 851)
