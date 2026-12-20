# SPDX-FileCopyrightText: 2026 University of Strasbourg
# SPDX-License-Identifier: GPL-3.0-only
"""Check CFD replay failures offline without submitting a job."""

import math
import unittest
from unittest.mock import patch

from cfd_archives import checked, digest
from cfd_compare import compare, numeric_table, validate_tolerances
from cfd_plan import check_launchers, plan, preview

PROFILE = b"time,probe_coordinates_0,u\n0,0.5,0\n1,0.5,1\n"


class ReplayTests(unittest.TestCase):
    def test_digest_rejects_same_length_corruption(self):
        item = {"file_id": "file", "size": len(PROFILE), "sha256": digest(PROFILE)}
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            checked(PROFILE.replace(b"0.5", b"0.6"), item)

    def test_rejects_truncated_profile(self):
        with self.assertRaisesRegex(ValueError, "row count"):
            compare(PROFILE, PROFILE.split(b"\n1,")[0], {})

    def test_never_compares_mismatched_times_or_locations(self):
        for changed in [
            PROFILE.replace(b"\n1,", b"\n2,"),
            PROFILE.replace(b"0.5", b"0.4"),
        ]:
            with (
                self.subTest(sample=changed),
                self.assertRaisesRegex(ValueError, "difference"),
            ):
                compare(PROFILE, changed, {"u": [1, 1]})

    def test_rejects_time_reset(self):
        with self.assertRaisesRegex(ValueError, "time"):
            numeric_table(PROFILE.replace(b"\n1,", b"\n0,"))

    def test_rejects_nan(self):
        with self.assertRaisesRegex(ValueError, "record"):
            numeric_table(PROFILE.replace(b",1\n", b",nan\n"))

    def test_tolerance_is_per_observable(self):
        candidate = PROFILE.replace(b",1\n", b",1.002\n")
        with self.assertRaisesRegex(ValueError, "u:"):
            compare(PROFILE, candidate, {"u": [0.0001, 0.001]})
        report = compare(PROFILE, candidate, {"u": [0.001, 0.0011]})
        self.assertAlmostEqual(report["columns"]["u"]["max_abs_error"], 0.002)
        self.assertFalse(report["byte_identical"])

    def test_rejects_unbounded_tolerances(self):
        for value in (math.inf, math.nan, -1, True):
            with self.subTest(value=value), self.assertRaises(ValueError):
                validate_tolerances({"u": [value, 0]})

    def test_command_list_is_complete_and_excludes_mobile_cases(self):
        jobs = plan()["jobs"]
        selectors = [j["selector"] for j in jobs]
        self.assertIn("fluid cfd3-start", selectors)
        self.assertIn("fluid cavity-100", selectors)
        self.assertTrue(all(x.startswith("fluid ") for x in selectors))
        self.assertNotRegex(
            " ".join(selectors), r"ellipse|sedimentation|falling-|moving[-_]body"
        )
        commands = "\n".join("fpp run " + name for name in selectors)
        check_launchers(jobs, commands)
        with self.assertRaisesRegex(ValueError, "launchers"):
            check_launchers(jobs, commands.split("\n", 1)[1])

    @patch("cfd_plan.subprocess.run")
    def test_preview_uses_no_shell_or_batch_submission(self, run):
        run.return_value.returncode = 0
        run.return_value.stdout = "srun --nodes=1 --ntasks=1 --chdir=/example"
        jobs = plan()["jobs"]
        preview(jobs)
        self.assertEqual(len(jobs), run.call_count)
        for call in run.call_args_list:
            self.assertFalse(call.kwargs.get("shell", False))
            self.assertEqual(call.args[0][-1], "--dry-run")
            self.assertNotIn("sbatch", call.args[0])
