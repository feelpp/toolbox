# SPDX-FileCopyrightText: 2026 University of Strasbourg
# SPDX-License-Identifier: GPL-3.0-only
"""Check manual inputs and the commands readers can copy, without a solver."""

import json
import tempfile
import unittest
from pathlib import Path

from fpp_catalog import RELEASE, ROOT, render


class CatalogTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name) / RELEASE
        self.case = self.root / "fluid" / "example"
        self.case.mkdir(parents=True)
        self.cfg = self.case / "case.cfg"
        self.cfg.write_text("directory=fluid/case\n[fluid]\nfilename=$cfgdir/model.json\n")
        (self.case / "model.json").write_text('{"filename":"$cfgdir/mesh.geo"}\n')
        (self.case / "mesh.geo").write_text("// geometry\n")

    def test_published_catalog(self):
        """Detect changed input bytes and missing or extra variants in the manifest."""
        root = ROOT / RELEASE
        actual = (root / "catalog.json").read_text()
        self.assertEqual(render(root), actual)
        entries = json.loads(actual)["examples"]
        for key in ("fluid stokes-layer", "cfpdes predator-waves", "fluid step-389-1-profile"):
            self.assertIn(key, entries)
        pages = ROOT.parents[1] / "pages"
        guide = (pages / "fpp-studies.adoc").read_text()
        for key in entries:
            self.assertIn(f"fpp run {key}", guide, key)

    def test_changed_input(self):
        before = render(self.root)
        (self.case / "mesh.geo").write_text("// updated geometry\n")
        self.assertNotEqual(before, render(self.root))

    def test_missing_geometry(self):
        (self.case / "mesh.geo").unlink()
        with self.assertRaisesRegex(ValueError, "Missing sibling"):
            render(self.root)

    def test_unsafe_directory(self):
        self.cfg.write_text(self.cfg.read_text().replace("fluid/case", "../other"))
        with self.assertRaisesRegex(ValueError, "global CFG"):
            render(self.root)

    def test_unrelated_file(self):
        (self.case / "other.json").write_text("{}")
        with self.assertRaisesRegex(ValueError, "Unreferenced"):
            render(self.root)

    def test_symlink(self):
        (self.case / "redirect.geo").symlink_to(self.cfg)
        with self.assertRaisesRegex(ValueError, "symbolic link"):
            render(self.root)
