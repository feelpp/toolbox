# SPDX-FileContributor: Christophe Prud'homme <christophe.prudhomme@feelpp.org>
# SPDX-FileCopyrightText: 2026 University of Strasbourg
# SPDX-License-Identifier: GPL-3.0-only

"""Recompute the coupled manual checks from the published inputs and tables."""

import csv
import json
import math
import re
import unittest
from xml.etree import ElementTree

from sources import MODULES, has_field_view


def page(module, name):
    return (MODULES / module / "pages" / f"{name}.adoc").read_text()


def models(module, index=0):
    raw = re.findall(r"\[source,json\]\n----\n(.*?)\n----", page(module, "toolbox"), re.DOTALL)
    values = [json.loads(block) for block in raw]
    return values[index]


def rows(module, file):
    with (MODULES / module / "attachments" / file).open(newline="") as stream:
        return list(csv.DictReader(stream))


class CoupledStudies(unittest.TestCase):
    def test_joule_power(self):
        data = models("thermoelectric")
        pairs = [p["submodels"] for p in data["Models"]["thermoelectric"]]
        self.assertEqual(
            pairs, [{"heat": ["heat1"], "electric": "elec1"}, {"heat": ["heat4"], "electric": "elec2"}]
        )
        heat = models("thermoelectric", 1)["BoundaryConditions"]["heat"]
        self.assertEqual(heat["temperature"]["outerHT"]["markers"], ["outerHT", "rightTE2"])
        self.assertEqual(float(heat["flux"]["insulation"]["expr"]), 0)
        table = rows("thermoelectric", "joule-heating/materials.csv")
        strip = next(r for r in table if r["region"] == "OmegaTE2")
        drop = float(strip["V_max_V"]) - float(strip["V_min_V"])
        power = 89e6 * (drop / 2.8) ** 2 * float(strip["area_m2"])
        # The table uses single-precision voltages and mesh coordinates.
        self.assertAlmostEqual(power / float(strip["power_W_m"]), 1, delta=1e-7)
        total = sum(float(r["power_W_m"]) for r in table)
        self.assertIn(f"{total:,.2f} W/m", page("thermoelectric", "manual"))

    def test_material_feedback(self):
        constant = models("thermoelectric", 2)
        nonlinear = models("thermoelectric", 3)
        self.assertEqual(constant, {"k": "0.380", "sigma": "58e3"})
        for prop in ("sigma", "k"):
            self.assertIn("heat_T", nonlinear[prop].split(":")[1:])
        channel = models("heatfluid", 2)["BoundaryConditions"]
        self.assertEqual(channel["fluid"]["normal_stress"]["outlet"]["expr"], "0")
        film = channel["heat"]["convective_heat_flux"]["wall2"]
        self.assertEqual(film, {"h": 4000, "Text": 293.15})

    def test_cavity_signs_and_scales(self):
        data = models("heatfluid")
        bc = models("heatfluid", 1)["BoundaryConditions"]
        self.assertCountEqual(
            bc["fluid"]["velocity"]["wall"]["markers"], ["hot_wall", "cold_wall", "insulated"]
        )
        thermal = bc["heat"]["temperature"]
        self.assertEqual(float(thermal["hot_wall"]["expr"]) - float(thermal["cold_wall"]["expr"]), 1)
        wall = models("heatfluid", 3)["PostProcess"]["heatfluid"]["Measures"]["Statistics"]["Nusselt_number"]
        self.assertEqual((wall["markers"], wall["expr"]), ("hot_wall", "heat_dn_T:heat_dn_T"))
        totals = {"hot": 0.0, "cold": 0.0}
        for row in rows("heatfluid", "naturalconvection/walls.csv"):
            totals[row["wall"]] += (float(row["y1"]) - float(row["y0"])) * float(row["normal_gradient"])
        self.assertGreater(totals["hot"], 0)
        self.assertLess(abs(sum(totals.values())) / totals["hot"], 5e-4)
        self.assertIn(f'{totals["hot"]:.5f}', page("heatfluid", "manual"))
        study = page("heatfluid", "naturalconvection/index")
        factor = math.sqrt(data["Parameters"]["Ra"] * data["Parameters"]["Pr"])
        # Use the extrema on the two marked lines, not the coarser 100-point profiles.
        for value in (0.13071698968196210, 0.25776908720911812):
            self.assertIn(f"|{value * factor:.2f} |", study)

    def test_viscous_channel(self):
        text = page("heatfluid", "channel_flow_with_viscous_heating/index")
        points = re.findall(r"^\|−(\d+) \|([\d.]+) \|(\d+) \|([\d.]+)$", text, re.MULTILINE)
        self.assertEqual(len(points), 4)
        for gradient, speed, pe, br in points:
            u = float(gradient) * 1000 * 0.01**2 / (2 * 10)
            self.assertAlmostEqual(float(speed), u)
            self.assertAlmostEqual(float(pe), 500 * 1000 * u * 0.01)
            self.assertAlmostEqual(float(br), 10 * u**2 / (30 - 20))

    def test_manual_views(self):
        for module, case, table in [
            ("thermoelectric", "test", "joule-heating/materials.csv"),
            ("heatfluid", "cavity", "naturalconvection/heatfluid-cavity.csv"),
        ]:
            section = page(module, "manual").split(f"[[{module}-{case}]]")[1]
            self.assertIn(f"\nfpp run {module} {case}\n", section)
            self.assertTrue(has_field_view(f"{module} {case}", section))
            self.assertIn(f"xref:attachment${table}[", section)
            self.assertNotIn("role=vtk-scene", section)
            self.assertNotIn("include::theory.adoc", section)

    def test_diagrams(self):
        for module, source, name in [
            ("thermoelectric", "theory", "conductors"),
            ("thermoelectric", "theory", "coefficients"),
            ("heatfluid", "theory", "circulation"),
            ("heatfluid", "channel_flow_with_viscous_heating/index", "dissipation"),
        ]:
            filename = f"theory-{name}.svg"
            self.assertIn(f"image::{filename}[", page(module, source))
            svg = ElementTree.parse(MODULES / module / "images" / filename)
            self.assertIn("viewBox", svg.getroot().attrib)
