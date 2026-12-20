# SPDX-FileCopyrightText: 2026 University of Strasbourg
# SPDX-License-Identifier: GPL-3.0-only
"""Plan independent CFD checks. Never submit jobs or run code from a reference."""

import argparse
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

from cfd_records import inventory, unique
from fpp_catalog import RELEASE, ROOT
from topics import RUNS

CATALOG = ROOT / RELEASE / "catalog.json"
SCRIPTS = Path(__file__).parent


def read(path):
    return json.loads(path.read_bytes(), object_pairs_hook=unique)


def properties(path, file_id, checksum):
    """Pin a public archive by revision, immutable ID and expected SHA-256."""
    if (
        not re.fullmatch(r"[a-z0-9._/-]+/" + re.escape(RELEASE) + r"/r[0-9]+", path)
        or ".." in path.split("/")
        or not re.fullmatch("[a-f0-9]{24}", file_id)
        or not re.fullmatch("[a-f0-9]{64}", checksum)
    ):
        raise ValueError(f"Bad reference for {path}")
    return {"path": path, "file_id": file_id, "sha256": checksum}


def plan(book_results=None):
    """Return one row per CFD launcher, even when the book registry is unavailable."""
    catalog = {
        k: v for k, v in read(CATALOG)["examples"].items() if k.startswith("fluid ")
    }
    runs = {k for k in RUNS if k.startswith("fluid ")}
    refs = {}

    def add(name, ref):
        if name in refs or not re.fullmatch(r"[a-z0-9-]+ [a-z0-9.-]+", name):
            raise ValueError(f"Duplicate or invalid selector {name}")
        refs[name] = ref

    for dataset in inventory():
        archive = dataset["assets"]["archive"]
        add(
            dataset["selector"],
            properties(dataset["path"], archive["file_id"], archive["sha256"]),
        )
    if set(refs) != set(catalog):
        raise ValueError(f"Unmatched catalog selectors {set(refs) ^ set(catalog)}")
    book = read(book_results) if book_results else {}
    first = {
        k: v for k, v in book.get("examples", {}).items() if k.startswith("fluid-")
    }
    if book_results and {k.replace("-", " ", 1) for k in first} != runs:
        raise ValueError("Check packaged commands against the book")
    for key, row in first.items():
        add(
            key.replace("-", " ", 1),
            properties(row["folder"], row["archive_id"], row["archive_sha256"]),
        )
    if not book_results:
        for name in runs:
            add(name, None)
    jobs = []
    for name, ref in sorted(refs.items()):
        module, case = name.split()
        command = ["fpp", "run", module, case]
        if name in catalog:
            command += ["--catalog", str(CATALOG.relative_to(SCRIPTS.parents[1]))]
        command += [
            "--profile",
            "noble",
            "--runtime",
            "native",
            "--slurm",
            "srun",
            "--dry-run",
        ]
        jobs.append(
            {
                "selector": name,
                "source": "external" if name in catalog else "packaged",
                "reference": ref,
                "checks": ("fluid.measures" if name in catalog else "case-specific"),
                "preview": command,
            }
        )
    return {
        "release": RELEASE,
        "book_launcher": book.get("launcher"),
        "solver": book.get("solver"),
        "catalog_sha256": hashlib.sha256(CATALOG.read_bytes()).hexdigest(),
        "jobs": jobs,
    }


def check_launchers(jobs, listing):
    """Compare fpp list fluid --catalog FILE with the complete plan, including built-ins."""
    supplied = [
        line.strip()
        for line in listing.splitlines()
        if line.startswith("fpp run fluid ")
    ]
    wanted = {"fpp run " + row["selector"] for row in jobs}
    if set(supplied) != wanted or len(supplied) != len(wanted):
        raise ValueError(
            f"Check duplicate or missing launchers {sorted(wanted ^ set(supplied))}"
        )


def preview(jobs):
    """Run only the built-in fpp previews, without a shell or Slurm submission."""
    for row in jobs:
        command = row["preview"]
        if command[0:2] != ["fpp", "run"] or command[-1] != "--dry-run":
            raise ValueError("Expected fpp preview")
        try:
            run = subprocess.run(
                command,
                cwd=SCRIPTS.parents[1],
                text=True,
                capture_output=True,
                timeout=45,
                check=False,
            )
            row["preflight"] = (
                "ok"
                if run.returncode == 0
                and any(
                    s.startswith("srun --nodes=1 --ntasks=1 ")
                    for s in run.stdout.splitlines()
                )
                else "check driver, profile and inputs"
            )
        except subprocess.TimeoutExpired:
            row["preflight"] = "timeout"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--book-results", type=Path, help="book scripts/figures/results.json"
    )
    parser.add_argument("--listing", type=Path, help="captured fpp list --catalog FILE")
    parser.add_argument(
        "--preflight", action="store_true", help="run fpp --dry-run for each CFD case"
    )
    args = parser.parse_args()
    try:
        data = plan(args.book_results)
        if args.listing:
            check_launchers(data["jobs"], args.listing.read_text())
        if args.preflight:
            preview(data["jobs"])
    except (ValueError, TypeError, KeyError, OSError) as exc:
        parser.error(str(exc))
    json.dump(data, sys.stdout, indent=2)
    print()
    if args.preflight and any(j["preflight"] != "ok" for j in data["jobs"]):
        sys.exit(1)


if __name__ == "__main__":
    main()
