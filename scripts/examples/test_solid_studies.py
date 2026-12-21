# SPDX-FileContributor: Christophe Prud'homme <christophe.prudhomme@feelpp.org>
#
# SPDX-FileCopyrightText: 2026 University of Strasbourg
#
# SPDX-License-Identifier: GPL-3.0-only

"""Check Solid commands, measurements and archived files without a solver or network."""

import hashlib
import json
import re
import shlex
import unittest
from pathlib import Path
from xml.etree import ElementTree

from sources import LAUNCHER, MODULES, SOLID_STUDIES, TAG

CSM = MODULES / "csm"
PAGES = CSM / "pages"
RESULTS = json.loads(Path(__file__).with_name("solid-results.json").read_text(encoding="utf-8"))
GIRDER = "https://girder.math.unistra.fr/api/v1/file/"


def study(name: str) -> str:
    """Read one study from the current manual, independent of archived copies."""
    return (PAGES / name / "index.adoc").read_text(encoding="utf-8")


def commands(page: str) -> list[list[str]]:
    """Extract native arguments as text. Never execute documentation snippets."""
    blocks = re.findall(r"\[source,bash[^\]]*\]\n----\n(.*?)\n----", page, re.DOTALL)
    return [
        shlex.split(line)
        for block in blocks
        for line in block.replace("\\\n", " ").splitlines()
        if line.startswith("feelpp_toolbox_solid ")
    ]


class SolidStudiesTests(unittest.TestCase):
    """Cover both packaged examples and cases in the current manual."""

    def test_find_solid_inputs(self) -> None:
        """Use a launcher with discovery and keep saved paths distinct from run commands."""
        catalog = (PAGES / "case-catalog.adoc").read_text(encoding="utf-8")
        self.assertIn(f"/archive/{LAUNCHER}.zip#subdirectory=ops/cli", catalog)
        section = catalog.split("[[find-solid]]")[1].split("\n====\n", 2)[1]
        self.assertIn("fpp solid scan --online\n", section)
        self.assertIn("fpp solid scan --online --add pendulum2D\n", section)
        self.assertIn("fpp list solid --all\n", section)
        self.assertIn("fpp scan solid --feelpp ./feelpp --toolbox ./toolbox\n", section)
        self.assertNotIn("fpp run ", section)

    def test_all_configurations_are_accounted_for(self) -> None:
        """Both T9 geometries use one CFG. The diagnostic has no reference result."""
        catalog = (PAGES / "case-catalog.adoc").read_text(encoding="utf-8")
        paths = re.findall(r"\[\]link:\{(?:solver|study)-src\}/([^\[]+\.cfg)\[", catalog)
        native = {case["cfg"] for case in RESULTS.values()}
        separate = {
            "toolboxes/solid/cases/cantilever/cantilever.cfg",
            "toolboxes/solid/cases/NAFEMS-LE1/le1.cfg",
            "toolboxes/solid/cases/point-force/point_force.cfg",
        }
        self.assertCountEqual(paths, native | separate)
        self.assertTrue(native.isdisjoint(separate))
        self.assertEqual(len(native), 16)
        self.assertEqual(len(RESULTS), 17)
        self.assertEqual(RESULTS["solid-sheet-sharp"]["cfg"], RESULTS["solid-sheet-rounded"]["cfg"])
        others = {"cantilever", "NAFEMS-le1", "point-force"}
        for name in {case["study"] for case in RESULTS.values()} | others:
            self.assertIn(f"xref:{name}/index.adoc[", catalog)
            self.assertNotRegex(study(name), r"(?m)^=+ .*0\.112")

    def test_bookmarks_use_the_exact_scan_keys(self) -> None:
        """Require one unambiguous source and path per CFG, even for the shared T9 input."""
        for name in {result["study"] for result in RESULTS.values()}:
            with self.subTest(study=name):
                paths = {r["cfg"] for r in RESULTS.values() if r["study"] == name}
                keys = {
                    cfg.replace("toolboxes/modules/csm/examples/", "toolbox:").replace(
                        "toolboxes/solid/", "feelpp:"
                    )
                    for cfg in paths
                }
                page = study(name)
                self.assertCountEqual(
                    re.findall(r"^fpp solid scan --online --add (.+)$", page, re.MULTILINE),
                    keys,
                )
                self.assertEqual(page.count("\nfpp list solid --all\n"), 1)
                self.assertIn("xref:case-catalog.adoc#find-solid[", page)

    def test_catalog_figures_open_their_own_results(self) -> None:
        """Match every preview to its study, measured variant and descriptive alternative."""
        expected = {f"results/{key}.png": case["study"] for key, case in RESULTS.items()}
        expected.update(
            {
                "cantilever/cantilever.png": "cantilever",
                "cantilever/cantilever-2d.png": "cantilever",
                "results/solid-le1.png": "NAFEMS-le1",
            }
        )
        catalog = (PAGES / "case-catalog.adoc").read_text(encoding="utf-8")
        rows = re.findall(r"(?ms)^\[\.grid\.grid-2[^\n]*\]\n--\n(.*?)\n--$", catalog)
        seen = []
        targets = set()
        for row in rows:
            (image,) = re.findall(
                r'image::(.+?)\[alt="([^"]+)",xref=([^/]+)/index\.adoc#([\w-]+),', row
            )
            figure, alt, name, fragment = image
            with self.subTest(figure=figure):
                seen.append(figure)
                self.assertEqual(expected[figure], name)
                self.assertIn(f"xref:{name}/index.adoc[", row)
                self.assertNotIn((name, fragment), targets)
                targets.add((name, fragment))
                page = study(name).split(f"[[{fragment}]]", 1)[1]
                first = re.search(r'^image::(.+?)\[alt="([^"]+)"', page, re.MULTILINE)
                self.assertIsNotNone(first)
                self.assertEqual(first.groups(), (figure, alt))
        self.assertCountEqual(seen, expected.keys())
        self.assertNotIn("xref=point-force/", catalog)

    def test_catalog_inputs_belong_to_the_displayed_variant(self) -> None:
        """Keep shared inputs unique and direct readers to each alternate command."""
        catalog = (PAGES / "case-catalog.adoc").read_text(encoding="utf-8")
        for key, case in RESULTS.items():
            with self.subTest(result=key):
                text = catalog.split(f"image::results/{key}.png[")[0].rsplit("\n--\n", 1)[1]
                if key == "solid-sheet-sharp":
                    self.assertIn("xref:sheet-rounding/index.adoc#command-line-sharp[", text)
                else:
                    self.assertIn(f"/{case['cfg']}[", text)
        quickstart = catalog.split("image::cantilever/cantilever-2d.png[")[0].rsplit("\n--\n", 1)[1]
        self.assertIn("xref:cantilever/index.adoc#run-2d[", quickstart)
        self.assertNotIn("toolboxes/solid/cases", quickstart)

    def test_launcher_commands(self) -> None:
        """Put the command for each measured variant on its card and above the native details."""
        catalog = (PAGES / "case-catalog.adoc").read_text(encoding="utf-8")
        expected = {"solid-cantilever": "cantilever", "solid-le1": "NAFEMS-le1"}
        expected.update({key: record["study"] for key, record in RESULTS.items()})
        pattern = r"^fpp run solid [a-z0-9-]+$"
        self.assertCountEqual(
            re.findall(pattern, catalog, re.MULTILINE),
            ["fpp run " + key.replace("-", " ", 1) for key in expected],
        )
        for key, name in expected.items():
            with self.subTest(result=key):
                command = "fpp run " + key.replace("-", " ", 1)
                image = "cantilever/cantilever" if key == "solid-cantilever" else f"results/{key}"
                card = catalog.split(f"image::{image}.png[")[0].rsplit("\n--\n", 1)[1]
                self.assertEqual(re.findall(pattern, card, re.MULTILINE), [command])
                page = study(name)
                self.assertEqual(page.count(f"\n{command}\n"), 1)
                if key in RESULTS:
                    self.assertIn("xref:case-catalog.adoc#install-solid[", page)
                    self.assertLess(page.index(command), page.index(".Equivalent native command"))
                    self.assertRegex(page, r"\.Equivalent native commands?\n\[%collapsible\]")
                    self.assertEqual(
                        "--inputs ./inputs" in page, "/modules/" in RESULTS[key]["cfg"]
                    )

    def test_native_commands(self) -> None:
        """Match every command to its model and overrides, including P1 and startup runs."""
        for key, case in RESULTS.items():
            with self.subTest(result=key):
                page = study(case["study"])
                cfg = Path(case["cfg"])
                if cfg.parts[1] == "modules":
                    self.assertIn(SOLID_STUDIES, page)
                    self.assertTrue((CSM / "examples" / cfg.parent.name / cfg.name).is_file())
                else:
                    self.assertIn(f"/{TAG}/toolboxes", page)
                expected = sorted(opt.replace("$cfgdir", "$PWD") for opt in case["options"])
                matched = []
                for args in commands(page):
                    filename = args[args.index("--config-file") + 1]
                    options = sorted(a for a in args if a.startswith("--") and "=" in a)
                    if Path(filename).name == cfg.name and options == expected:
                        self.assertIn("--directory", args)
                        matched.append(args)
                self.assertEqual(len(matched), 1)

    def test_figures_and_downloads(self) -> None:
        """Keep each field viewer and its data together, even on multi-case pages."""
        seen = set()
        for key, case in RESULTS.items():
            with self.subTest(result=key):
                page = study(case["study"])
                figure = f"results/{key}.png"
                marker = f"image::{figure}["
                self.assertEqual(page.count(marker), 1)
                result = page.split(marker)[1].split("\n===")[0]
                is_step = "as the last load increment" in result
                shared = key in {"solid-le10", "solid-pendulum-2d", "solid-pendulum-3d-start"}
                self.assertEqual(result.count("role=vtk-scene"), 0 if shared or is_step else 1)
                self.assertEqual(result.count("role=study-view"), int(shared))
                self.assertIn(f"/{TAG}/r", case["folder"])
                image = (CSM / "images" / figure).read_bytes()
                self.assertEqual(hashlib.sha256(image).hexdigest(), case["figure_sha256"])
                for kind in ("archive", "figure", "scene", "recipe"):
                    file_id = case[kind + "_id"]
                    self.assertRegex(file_id, r"^[a-f0-9]{24}$")
                    self.assertNotIn(file_id, seen)
                    seen.add(file_id)
                    self.assertRegex(case[kind + "_sha256"], r"^[a-f0-9]{64}$")
                    self.assertIn(f"{GIRDER}{file_id}/download[", result)
                scene = f"{GIRDER}{case['scene_id']}/download"
                if is_step:
                    self.assertIn(scene + "[Download the fields", result)
                elif shared:
                    index = f"{case['study']}/{key}.json"
                    self.assertIn("xref:attachment$" + index + "[", result)
                    run = json.loads((CSM / "attachments" / index).read_text())[key]
                    for kind in ("archive", "scene"):
                        self.assertEqual(run[kind]["file_id"], case[kind + "_id"])
                        self.assertEqual(run[kind]["sha256"], case[kind + "_sha256"])
                else:
                    self.assertRegex(result, re.escape(scene) + r"\[[^\n]*,role=vtk-scene\]")

    def test_load_steps_and_time_histories(self) -> None:
        """Use physical times for transient scenes and the actual measurement windows."""
        for key, case in RESULTS.items():
            with self.subTest(result=key):
                page = study(case["study"])
                link = page.split(f"{GIRDER}{case['scene_id']}/download[")[1].split("]")[0]
                if "history" in case:
                    history = case["history"]
                    self.assertIn(f"{history['samples']:,} samples", page)
                    self.assertIn(f"{history['end_s']:g} s", link)
                    peak = f"{history['maximum_mm']:.5g} mm at {history['t_max_s']:g} s"
                    self.assertIn(peak, page)
                    self.assertIn("Time average", page)
                else:
                    self.assertNotRegex(link, r"\d s\b")

    def test_point_force_is_a_diagnostic(self) -> None:
        """The tagged reader ignores this key even when the process exits normally."""
        page = study("point-force")
        self.assertIn("point_force.cfg", page)
        self.assertIn("no handler", page)
        self.assertIn("exactly zero", page)
        self.assertNotIn("role=vtk-scene", page)
        self.assertNotIn("fpp run solid", page)

    def test_theory_and_configuration(self) -> None:
        """Preserve the theory links, readable data examples and explanatory figures."""
        theory = (PAGES / "theory.adoc").read_text(encoding="utf-8")
        guide = (PAGES / "toolbox.adoc").read_text(encoding="utf-8")
        topics = (
            "boundary-data",
            "elastic-constants",
            "spatial-discretization",
            "time-integration",
        )
        for anchor in topics:
            self.assertIn(f"[[{anchor}]]", theory)
        for name in ("material-line", "boundary-data", "element-nodes"):
            filename = f"theory/{name}.svg"
            self.assertIn("image::" + filename, theory)
            svg = (CSM / "images" / filename).read_text(encoding="utf-8")
            self.assertTrue(ElementTree.fromstring(svg).tag.endswith("svg"))
        fragments = re.findall(r"\[source,json\]\n----\n(.*?)\n----", guide, re.DOTALL)
        self.assertGreaterEqual(len(fragments), 7)
        for fragment in fragments:
            self.assertIsInstance(json.loads(fragment), dict)
