# SPDX-FileContributor: Christophe Prud'homme <christophe.prudhomme@feelpp.org>
# SPDX-FileCopyrightText: 2026 University of Strasbourg
# SPDX-License-Identifier: GPL-3.0-only

"""Check signed fluxes and analytical illustrations without a solver or plot dependencies."""

import json
import re
import unittest
from xml.etree import ElementTree

from sources import MODULES, has_field_view


def listings(module, name="toolbox"):
    page = (MODULES / module / "pages" / f"{name}.adoc").read_text()
    return [json.loads(s) for s in re.findall(r"\[source,json\]\n----\n(.*?)\n----", page, re.DOTALL)]


def diagram(module, name):
    return ElementTree.parse(MODULES / module / "images" / f"theory-{name}.svg")


class ConductionGuide(unittest.TestCase):
    def test_inward_heat(self):
        blocks = listings("heat")
        measures = next(b["PostProcess"]["heat"]["Measures"] for b in blocks if "PostProcess" in b)
        film = next(
            b["BoundaryConditions"]["heat"]["convective_heat_flux"]
            for b in blocks
            if "BoundaryConditions" in b
        )
        wall = measures["Normal-Heat-Flux"]["inRobin"]
        self.assertEqual(wall, {"markers": "MarkerRobin", "direction": "inward"})
        gradient = measures["Statistics"]["inGradient"]
        law = measures["Statistics"]["inFilm"]
        self.assertEqual(gradient["markers"], wall["markers"])
        self.assertEqual(law["markers"], wall["markers"])
        self.assertEqual(gradient["expr"], "-heat_nflux:heat_nflux")
        data = film[wall["markers"]]
        self.assertEqual(law["expr"], f"{data['h']}*({data['Text']}-heat_T):heat_T")
        bridge = listings("heat", "ISO_10211_2007/index")
        bottom = bridge[1]["PostProcess"]["heat"]["Measures"]
        self.assertEqual(bottom["Normal-Heat-Flux"]["bottom"]["direction"], "inward")
        self.assertEqual(bottom["Statistics"]["Inward-Heat-Flux_V2_bottom"]["expr"], gradient["expr"])
        labels = diagram("heat", "bridge").iter("{http://www.w3.org/2000/svg}text")
        rates = [float(t.text[:-2].replace("−", "-")) for t in labels if t.text.endswith(" W")]
        self.assertEqual(rates, [46.09, 13.89, -59.98])
        self.assertAlmostEqual(sum(rates), 0)

    def test_outward_current(self):
        cases = [
            b["BoundaryConditions"]["electric"] for b in listings("electric") if "BoundaryConditions" in b
        ]
        voltage, current = cases
        self.assertEqual(voltage["electric_potential"]["V1"]["expr"], "0.25")
        self.assertEqual(current["ground"]["markers"], ["V0"])
        feed = current["surface_charge_density"]["feed"]
        self.assertEqual(feed["markers"], ["V1"])
        self.assertEqual(float(feed["expr"]), -1000)

    def test_wall_balance(self):
        # Re-evaluate the printed results independently of the plotting routine.
        text = (MODULES / "heat/pages/introduction.adoc").read_text()
        temperature = float(re.search(r"\*([\d.]+) K\*", text)[1])
        rate = float(re.search(r"\*([\d.]+) W/m²\*", text)[1])
        supply = 2 * (360 - temperature) / 0.20
        convection = 5 * (300 - temperature)
        radiation = 0.8 * 5.670374419e-8 * (300**4 - temperature**4)
        self.assertAlmostEqual(supply, rate, delta=0.06)
        self.assertAlmostEqual(supply + convection + radiation, 0, delta=0.12)
        labels = [node.text for node in diagram("heat", "normals").iter("{http://www.w3.org/2000/svg}text")]
        self.assertIn("+200 W/m²", labels)
        self.assertIn("−200 W/m²", labels)

    def test_illustrations_and_viewers(self):
        for module, command, names in [
            ("electric", "electric quarter-turn", ["bend", "crowding"]),
            (
                "heat",
                "heat thermo2d",
                ["conduction", "normals", "convection", "emission", "balance", "plate"],
            ),
        ]:
            root = MODULES / module / "pages"
            self.assertTrue(has_field_view(command, (root / "manual.adoc").read_text()))
            sources = (root / "theory.adoc").read_text()
            if module == "heat":
                sources += (root / "introduction.adoc").read_text()
            for name in names:
                with self.subTest(name=name):
                    self.assertIn(f"image::theory-{name}.svg[", sources)
                    self.assertIn("viewBox", diagram(module, name).getroot().attrib)
