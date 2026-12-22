# SPDX-FileCopyrightText: 2026 University of Strasbourg
# SPDX-License-Identifier: GPL-3.0-only

"""Guard the Heat OPUS inputs, synchronized controls and the distinction between outlet means."""

import csv
import hashlib
import json
import math
import unittest
from xml.etree import ElementTree

from opus_history import CASES, validate
from sources import MODULES

HEAT = MODULES / "heat"
ASSETS = HEAT / "attachments/opus"
INPUTS = MODULES / "ROOT/attachments/fpp/v0.112.0/heat"


def rows(name):
    with (ASSETS / name).open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


class Opus(unittest.TestCase):
    def test_histories(self):
        records = rows("cooling.csv")
        samples = {int(r["time_s"]): r for r in records}
        self.assertEqual(
            list(samples),
            sorted(
                set(range(0, 1501, 10))
                | set(range(11))
                | {179, 180, 181, 192, 193, 194, 735, 736, 737, 738}
            ),
        )
        self.assertEqual(len(samples), len(records))
        for run in ("1a", "3"):
            self.assertEqual(samples[0][f"{run}_bulk_K"], "")
            self.assertEqual(float(samples[0][f"{run}_IC2_K"]), 300)
        for column, t in (
            ("1a_IC2_nodal_max_K", 736),
            ("1a_IC2_quadrature_max_K", 737),
            ("3_IC2_nodal_max_K", 180),
            ("3_IC2_quadrature_max_K", 180),
            ("3_IC2_K", 193),
        ):
            self.assertLessEqual(float(samples[t - 1][column]), 340)
            self.assertGreater(float(samples[t][column]), 340)
        end = samples[1500]
        self.assertLess(float(end["1a_IC2_K"]), 340)
        self.assertLess(float(end["1a_bulk_K"]), float(end["1a_outlet_K"]))
        self.assertGreater(float(end["3_bulk_K"]), float(end["3_outlet_K"]))
        self.assertAlmostEqual(float(end["1a_ref_s1_K"]), 322.75250)
        self.assertAlmostEqual(float(end["3_ref_s1_K"]), 375.88620)
        for key in ("1a", "3"):
            row = next(r for r in rows("balance.csv") if r["case"] == key)
            for label, field in (
                ("peak", "IC2_nodal_max_K"),
                ("quadrature", "IC2_quadrature_max_K"),
                ("mean", "IC2_K"),
            ):
                first = next(
                    (t for t, r in samples.items() if float(r[f"{key}_{field}"]) > 340),
                    "",
                )
                self.assertEqual(row[f"first_{label}_over_340_s"], str(first))
            for column in (
                "IC2_K",
                "IC2_nodal_max_K",
                "IC2_quadrature_max_K",
                "outlet_K",
                "bulk_K",
                "ref_s1_K",
                "ref_s2_K",
            ):
                self.assertAlmostEqual(
                    float(row[column]), float(end[f"{key}_{column}"]), delta=5.1e-7
                )

    def test_balance(self):
        records = rows("balance.csv")
        self.assertEqual([r["case"] for r in records], list(CASES))
        for r in records:
            with self.subTest(case=r["case"]):
                self.assertEqual(r["time_s"], "" if r["case"] == "1g" else "1500")
                peak = r["first_peak_over_340_s"]
                mean = r["first_mean_over_340_s"]
                if r["case"] in ("1g", "1b"):
                    self.assertEqual((peak, mean), ("", ""))
                else:
                    self.assertTrue(0 < int(peak) <= 1500)
                    if mean:
                        self.assertLessEqual(int(peak), int(mean))
                self.assertTrue(290 <= float(r["minimum_K"]) <= 300)
                adv = 1100 * float(r["flow_m2_s"]) * (float(r["bulk_K"]) - 300)
                self.assertAlmostEqual(adv, float(r["advected_W_m"]))
                error = (
                    adv
                    + float(r["storage_W_m"])
                    + float(r["inlet_out_W_m"])
                    - float(r["source_W_m"])
                )
                self.assertAlmostEqual(error, float(r["defect_W_m"]))
                self.assertLess(float(r["max_abs_defect_W_m"]), 0.003)
        base = next(r for r in records if r["case"] == "1a")
        self.assertAlmostEqual(float(base["minimum_K"]), 298.98, places=2)
        prescribed = 80 * (1500 - 1)
        self.assertAlmostEqual(float(base["sampled_source_J_m"]) - prescribed, -6.55814, places=4)
        self.assertAlmostEqual(
            float(base["stored_plus_losses_J_m"]) - prescribed, -6.65325, places=4
        )
        initial = dict.fromkeys(base, "0")
        initial["bulk_K"] = ""
        validate([initial], "1a")
        for field in ("flow_m2_s", "bulk_K", "source_W_m", "defect_W_m", "advected_W_m"):
            with self.subTest(field=field), self.assertRaises(ValueError):
                validate([dict(initial, **{field: "1"})], "1a")
        with self.assertRaises(ValueError):
            validate([dict(initial, source_W_m="nan")], "1a")

    def test_cuts(self):
        cuts = rows("cuts.csv")
        self.assertEqual(len(cuts), 803)
        for y, n in [(30, 301), (80, 301), (130, 201)]:
            selected = [r for r in cuts if int(r["y_mm"]) == y]
            self.assertEqual(
                [float(r["x_mm"]) for r in selected], [i / 50 for i in range(301 - n, 301)]
            )
            self.assertTrue(
                all(math.isfinite(float(r[k])) for r in selected for k in ("1a_K", "3_K"))
            )
        self.assertGreater(float(cuts[-201]["1a_K"]), float(cuts[-1]["1a_K"]))
        self.assertLess(float(cuts[-201]["3_K"]), float(cuts[-1]["3_K"]))
        for name in ("comparison", "outlet", "cuts"):
            element = ElementTree.parse(HEAT / f"images/opus/{name}.svg")
            labels = "".join(element.getroot().itertext())
            self.assertIn("Test 3", labels)
            self.assertIn("Test 1a", labels)
            if name != "cuts":
                self.assertEqual(labels.count("Reference"), 2)

    def test_mesh_table(self):
        body = (HEAT / "pages/opus/index.adoc").read_text().splitlines()
        runs = {r["case"]: r for r in rows("balance.csv")}
        for key, row in runs.items():
            with self.subTest(case=key):
                marker = f"opus-test{key}/case.cfg[opus-test{key}]"
                printed = [s for s in body if marker in s]
                self.assertEqual(len(printed), 1)
                self.assertEqual(
                    [s.strip() for s in printed[0].split("|")[-3:]],
                    [f"{float(row[k]):.3f}" for k in ("IC2_K", "IC2_nodal_max_K", "outlet_K")],
                )
        order = ["1b", "1a", "1c", "1d"]
        self.assertEqual([int(runs[k]["triangles"]) for k in order], [1602, 7994, 46836, 180652])
        self.assertEqual(
            [runs[k]["first_peak_over_340_s"] for k in order], ["", "736", "578", "565"]
        )

    def test_inputs(self):
        for key in CASES:
            case = INPUTS / ("opus-test" + key)
            config = (case / "case.cfg").read_text()
            data = json.loads((case / "model.json").read_text())
            h = float((case / "eads.geo").read_text().split(";")[0].split("=")[1])
            self.assertEqual(h, {"1b": 0.001, "1c": 0.0002, "1d": 0.0001}.get(key, 0.0005))
            self.assertEqual(h, data["Meshes"]["heat"]["Import"]["hsize"])
            self.assertEqual(data["Parameters"]["flow"], 0.001 if key in ("3", "4") else 0.007)
            self.assertEqual(
                data["BoundaryConditions"]["heat"]["temperature"]["inlet"],
                {"markers": ["Air/Input", "Pcb/Input"], "expr": "300"},
            )
            parts = {r["name"]: r for r in data["Models"]["heat"]}
            self.assertEqual(set(parts), {"chips", "board", "duct"})
            self.assertEqual(parts["chips"]["materials"], ["IC1", "IC2"])
            self.assertEqual(parts["duct"]["materials"], ["Air"])
            self.assertEqual(parts["board"]["materials"], ["Pcb"])
            self.assertEqual(len(data["Models"]["heat"]), 3)
            self.assertEqual(parts["board"]["setup"], {})
            source = parts["chips"]["setup"]["heat-sources"]["expr"]
            velocity = parts["duct"]["setup"]["convection"]
            stats = data["PostProcess"]["heat"]["Measures"]["Statistics"]
            self.assertEqual(source, stats["source"]["expr"])
            self.assertEqual("-exp(-t)" in source, key != "1g")
            self.assertEqual("-exp(-t/3)" in velocity, key != "1g")
            self.assertIn(stats["flowOut"]["expr"].split(":")[0], velocity)
            self.assertEqual(stats["outlet"]["markers"], "Air/Output")
            self.assertEqual(stats["outlet"]["type"], "mean")
            self.assertEqual(stats["inletLoss"]["expr"], "heat_nflux:heat_nflux")
            self.assertIn("1100*(heat_T-300)", stats["advected"]["expr"])
            self.assertIn("case.discretization=" + ("P2" if key == "1e" else "P1"), config)
            self.assertIn("stabilization-gls=" + ("false" if key == "4" else "true"), config)
            if key != "1g":
                self.assertIn("order=" + ("2" if key == "1f" else "1"), config)
                self.assertIn("time-final=1500", config)
            else:
                self.assertIn("steady=true", config)

    def test_view(self):
        body = (HEAT / "pages/opus/index.adoc").read_text()
        self.assertIn("xref:attachment$opus/history.json[", body)
        self.assertIn("role=study-view", body)
        self.assertIn("xref:index.adoc[Return to the Heat Transfer gallery]", body)
        index = json.loads((ASSETS / "history.json").read_text())
        cases = {"opus-test" + r["case"] for r in rows("balance.csv")}
        self.assertEqual(set(index), cases)
        self.assertEqual(index["opus-test1a"]["compare"], "opus-test3")
        for key, run in index.items():
            with self.subTest(case=key):
                for kind in ("scene", "archive"):
                    resource = run[kind]
                    self.assertGreater(resource["size"], 0)
                    self.assertRegex(resource["sha256"], r"^[a-f0-9]{64}$")
                    if "href" in resource:
                        asset = ASSETS / resource["href"]
                        self.assertEqual(asset.parent, ASSETS)
                        self.assertEqual(asset.stat().st_size, resource["size"])
                        with asset.open("rb") as stream:
                            self.assertEqual(
                                hashlib.file_digest(stream, "sha256").hexdigest(),
                                resource["sha256"],
                            )
                    else:
                        self.assertRegex(resource["file_id"], r"^[a-f0-9]{24}$")
                self.assertLessEqual(run["scene"]["size"], 32 * 1024**2)
                if key == "opus-test1g":
                    self.assertEqual(run["scene"]["format"], "surface-1")
                    self.assertNotIn("states", run)
                    continue
                self.assertEqual(run["scene"]["format"], "paired-p1-1")
                self.assertEqual(run["group"], "heat-opus")
                self.assertEqual(run["timeUnit"], "s")
                self.assertEqual((run["states"], run["initial"]), (160, 159))
                self.assertEqual([x["range"] for x in run["components"]], [[290, 410], [0, 5.25]])
