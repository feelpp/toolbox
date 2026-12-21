# SPDX-FileContributor: Christophe Prud'homme <christophe.prudhomme@feelpp.org>
#
# SPDX-FileCopyrightText: 2026 University of Strasbourg
#
# SPDX-License-Identifier: GPL-3.0-only

"""Keep each cantilever command, load and view paired with its own reference run."""

import hashlib
import json
import re
import unittest

from sources import MODULES, TAG

CSM = MODULES / "csm"
PAGE = (CSM / "pages/cantilever/index.adoc").read_text(encoding="utf-8")
QUICKSTART, _, SOLID = PAGE.partition("[[solid-3d]]")
GIRDER = "https://girder.math.unistra.fr/api/v1/file/"


class CantileverStudies(unittest.TestCase):
    """Check the published study against the two revision 01 recipes without downloading data."""

    def check_view(self, section: str, image: str, digest: str, scene: str) -> None:
        """Check the offline figure and require one interactive view of the same model."""
        self.assertIn(f"image::cantilever/{image}[", section)
        data = (CSM / "images/cantilever" / image).read_bytes()
        self.assertEqual(hashlib.sha256(data).hexdigest(), digest)
        links = [line for line in section.splitlines() if "role=study-view" in line]
        self.assertEqual(len(links), 1)
        index = links[0].split("xref:attachment$")[1].split("[")[0]
        (run,) = json.loads((CSM / "attachments" / index).read_text()).values()
        self.assertEqual(run["scene"]["file_id"], scene)
        self.assertIn(f"{GIRDER}{scene}/download[", section)

    def test_quickstart_body_force(self) -> None:
        """The distributed force belongs to the plane strain executable and its CFG."""
        self.assertIn(f"/{TAG}/feelpp/quickstart/elasticity", QUICKSTART)
        self.assertIn("feelpp_qs_elasticity_2d", QUICKSTART)
        self.assertIn("cantilever/cantilever.cfg", QUICKSTART)
        self.assertIn("f={0,-9.81}", QUICKSTART)
        self.assertIn("−133.109 mm", QUICKSTART.split("[[results-2d]]")[1])
        for file_id in ("6b20ea082db54981c18bba37", "6b20ea082db54981c18bba40"):
            self.assertIn(f"{GIRDER}{file_id}/download", QUICKSTART)
        self.assertNotIn("fpp run solid cantilever", QUICKSTART)
        self.check_view(
            QUICKSTART,
            "cantilever-2d.png",
            "020d63cde9cc4dfc4093b285c11a6f966a8e6c5360dc0fc2b87547e1385c0268",
            "6b20ea082db54981c18bba3d",
        )

    def test_solid_end_traction(self) -> None:
        """Match the 3D load, command, input paths and downloads to the Solid manual."""
        self.assertIn(f"/{TAG}/toolboxes", PAGE)
        self.assertIn("{0,-10000/0.02,0}", SOLID)
        self.assertIn("--solid.pc-type=lu", SOLID)
        self.assertIn("fpp run solid cantilever\n", SOLID)
        for suffix in ("geo", "cfg", "json"):
            self.assertIn("{case-src}/cantilever." + suffix, SOLID)
        manual = (CSM / "pages/manual.adoc").read_text(encoding="utf-8")
        reference = manual.split("[[solid-cantilever]]")[1].split("[[solid-le1]]")[0]
        downloads = re.findall(r"/file/([0-9a-f]{24})/download", reference)
        self.assertEqual(len(downloads), 3)
        for file_id in downloads:
            self.assertIn(f"{GIRDER}{file_id}/download", SOLID)
        self.check_view(
            SOLID,
            "cantilever.png",
            "d914b77af817df891bd225d89ff9dae6ef1cef884b90c8f8020744ec75ab19eb",
            "6b20c6952db54981c18bb9ba",
        )

    def test_load_scaling(self) -> None:
        """Scale unrounded results and distinguish predictions from the single measured load."""
        tip_mm = -0.9292606625337894
        peak_mpa = 31.75332792292774
        for load in (5, 10, 15):
            with self.subTest(load_kN=load):
                factor = load / 10
                label = "run" if load == 10 else "scaled"
                row = f"|{load} ({label}) |{tip_mm * factor:.4f} |{peak_mpa * factor:.2f}"
                self.assertIn(row.replace("-", "−"), SOLID.splitlines())
