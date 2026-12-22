# SPDX-FileContributor: Christophe Prud'homme <christophe.prudhomme@feelpp.org>
#
# SPDX-FileCopyrightText: 2026 University of Strasbourg
#
# SPDX-License-Identifier: GPL-3.0-only

"""Exercise the offline catalog with the standard library and local Git objects."""

import re
import unittest
from pathlib import PurePosixPath
from unittest.mock import patch

from catalog import (
    TOPIC_GALLERIES,
    anchor,
    describe,
    location,
    pending_rigid_body,
    render,
    select,
    study_title,
)
from sources import MODULES, ROOT, STUDIES, Case, cases, parse, tree
from topics import NAMES, RUNS, TOPICS, Topic


class ConfigurationTests(unittest.TestCase):
    """Check inputs in source order without reading arbitrary files from disk."""

    def test_layers_and_comments(self):
        files, settings, issues = parse(
            """
            case.dimension = 2
            case.discretization=P2 # P1
            ; filename=$cfgdir/old.json
            [fluid]
            json.filename=$cfgdir/first.json
            json.filename=$cfgdir/second.json # filename=$cfgdir/ignored.json
            mesh.filename=$cfgdir/mesh.geo
            """,
            "test/model.cfg",
        )
        self.assertEqual(files, ["test/first.json", "test/second.json", "test/mesh.geo"])
        self.assertEqual(settings, ["2D", "P2"])
        self.assertFalse(issues)

    def test_missing_and_external_inputs(self):
        self.assertIn("Empty configuration", parse("  ", "empty.cfg")[2])
        self.assertTrue(parse("filename=/elsewhere/source.json", "external.cfg")[2])
        study, files = cases(ROOT, STUDIES, "Study", {})
        case = next(c for c in study if c.relative == "backwardstep/backwardstep2d.cfg")
        row = describe(case, files, False)
        self.assertIn("Missing cfd2d.json", row)
        self.assertNotIn("/cfd2d.json[", row)
        self.assertNotIn("backwardstep2d.json", row)

    def test_symlink_is_not_a_second_run(self):
        study, _ = cases(ROOT, STUDIES, "Study", {})
        aliases = {c.path: c for c in study if c.alias}
        self.assertTrue(aliases)
        for case in aliases.values():
            self.assertFalse(case.command)
            self.assertIn(case.alias, {c.path for c in study if not c.alias})

    def test_invalid_alias_rejected(self):
        path = "toolboxes/fluid/cases/flow/link.cfg"
        for target in ("../../outside", "link.cfg", "missing.cfg"):
            with (
                self.subTest(target=target),
                patch("sources.tree", return_value={path: ("120000", "")}),
                patch("sources.read_configs", return_value={path: target}),
                self.assertRaisesRegex(ValueError, "alias"),
            ):
                cases(ROOT, "tag", "Solver", {})

    def test_same_basename_is_not_a_match(self):
        solver = Case("cfd", "Solver", "solver", "flow/cfd3.cfg", (), (), (), "fluid cfd3-start")
        study = Case("cfd", "Study", "study", "flow/cfd3.cfg", (), (), ())
        self.assertNotEqual(anchor(solver), anchor(study))
        self.assertEqual(select(Topic("A", "B", "flow"), [solver, study]), [solver])
        self.assertNotIn("View result", describe(study, set(), False))

    def test_unassigned_configuration_is_an_error(self):
        case = Case("advection", "Solver", "other", "other/test.cfg", (), (), ())
        with self.assertRaises(ValueError):
            render("advection", [case], set())


class PublishedSourcesTests(unittest.TestCase):
    """Check the committed reader paths even without the separate solver checkout."""

    def test_topic_catalogs_cover_the_published_studies(self):
        for module in TOPIC_GALLERIES:
            with self.subTest(module=module):
                pages = MODULES / module / "pages"
                body = (pages / "case-catalog.adoc").read_text()
                studies = [s for topic in TOPICS[module] for s in topic.studies.split()]
                self.assertCountEqual(
                    [s for s in studies if s.endswith("/index")],
                    [
                        p.relative_to(pages).with_suffix("").as_posix()
                        for p in pages.glob("*/**/index.adoc")
                    ],
                )
                for study in studies:
                    link = f"xref:{study}.adoc[{study_title(module, study)}]"
                    self.assertEqual(body.count(link), 1, link)

    def test_study_inputs_covered_once(self):
        expected = {
            path
            for path in tree(ROOT, "HEAD", "toolboxes/modules")
            if "/examples/" in path and path.endswith(".cfg")
        }
        seen = []
        for module in NAMES:
            dest, page = location(module)
            body = (MODULES / dest / "pages" / page).read_text()
            seen.extend(
                re.findall(
                    r"^\* anchor:study-[^\n]*?\[\]link:\{study-src\}/([^\[]+\.cfg)\[", body, re.M
                )
            )
        pending = {p for p in expected if p.startswith("toolboxes/modules/cfd/examples/sedimentation/")}
        self.assertTrue(pending)
        self.assertCountEqual(seen, expected - pending)

    def test_only_fluid_rigid_body_dynamics_are_pending(self):
        examples = (
            ("cfd", "Solver", "moving_body/gravity/cfd.cfg", True),
            ("cfd", "Solver", "TurekHron/moving_body/cfd3.cfg", True),
            ("cfd", "Study", "sedimentation/falling_ellipse/falling_ellipse.cfg", True),
            ("cfd", "Solver", "TurekHron/cfd3.cfg", False),
            ("cfd", "Solver", "movingboundary/cfd.cfg", False),
            ("cfd", "Study", "flow_past_cylinder/cfd1.cfg", False),
            ("fsi", "Solver", "moving_body/gravity/cfd.cfg", False),
        )
        for module, origin, path, pending in examples:
            with self.subTest(path=path, module=module):
                case = Case(module, origin, path, path, (), (), ())
                self.assertEqual(pending_rigid_body(case), pending)
        pages = MODULES / "cfd/pages"
        body = (pages / "case-catalog.adoc").read_text()
        self.assertFalse((pages / "sedimentation/vertical_falling_ellipse.adoc").exists())
        self.assertNotRegex(body, r"/(sedimentation|moving_body)/")
        for path in ("TurekHron/cfd3.cfg", "movingboundary/cfd.cfg", "oscillating_cylinder/index.adoc"):
            self.assertIn(path, body)

    def test_runs_link_to_the_exact_manual_anchor(self):
        names = []
        for module in NAMES:
            dest, page = location(module)
            body = (MODULES / dest / "pages" / page).read_text()
            anchors = re.findall(r"anchor:([\w-]+)\[\]", body)
            self.assertEqual(len(anchors), len(set(anchors)))
            for key, command, target in re.findall(
                r"xref:manual.adoc#([\w-]+)\[.*?\] · `fpp run ([\w -]+)` · link:#([\w-]+)", body
            ):
                self.assertIn(target, anchors)
                self.assertTrue(target.startswith("solver-"))
                self.assertEqual(key, command.replace(" ", "-"))
                manual = (MODULES / dest / "pages/manual.adoc").read_text()
                self.assertIn(f"[[{key}]]", manual)
                self.assertIn(f"fpp run {command}\n", manual)
                names.append(command)
        self.assertCountEqual(names, RUNS.keys())

    def test_historical_copies_are_excluded(self):
        historical = tree(ROOT, STUDIES, "examples/modules")
        current = tree(ROOT, STUDIES, "toolboxes/modules")
        for path, obj in historical.items():
            if path.endswith(".cfg"):
                relative = PurePosixPath(path).relative_to("examples")
                self.assertEqual(current[str("toolboxes" / relative)], obj)
