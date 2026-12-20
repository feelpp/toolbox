# SPDX-FileCopyrightText: 2026 University of Strasbourg
# SPDX-License-Identifier: GPL-3.0-only
"""Compare raw Fluid CSV exports to the pinned Girder archive, without extraction."""

import argparse
import csv
import hashlib
import json
import math
from io import BytesIO, StringIO
from pathlib import Path
from zipfile import BadZipFile, ZipFile

from cfd_plan import CATALOG, plan, read


def numeric_table(data):
    """Reject missing cells, duplicate headers, non-finite numbers and time resets."""
    records = csv.reader(StringIO(data.decode("utf-8-sig")), strict=True)
    names = next(records, [])
    if not names or not all(names) or len(names) != len(set(names)):
        raise ValueError("Invalid column names")
    rows = []
    for i, rec in enumerate(records, 2):
        values = list(map(float, rec))
        if len(values) != len(names) or not all(map(math.isfinite, values)):
            raise ValueError(f"Invalid record on line {i}")
        row = dict(zip(names, values))
        if "time" in row and rows and row["time"] <= rows[-1]["time"]:
            raise ValueError(f"Non-increasing time on line {i}")
        rows.append(row)
    if not rows:
        raise ValueError("Empty profile")
    return rows


def compare(reference, observed, tolerances):
    """Use abs(error) <= absolute + relative * abs(reference), for each observable."""
    base = numeric_table(reference)
    sample = numeric_table(observed)
    if len(base) != len(sample) or base[0].keys() != sample[0].keys():
        raise ValueError("Different row count or quantities")
    report = {"rows": len(base), "byte_identical": observed == reference, "columns": {}}
    for key in base[0]:
        axis = key == "time" or "_coordinates_" in key
        atol, rtol = tolerances.get(key, (0, 0))
        if axis and (atol or rtol):
            raise ValueError(f"Cannot change the sampling grid for {key}")
        errors = [abs(a[key] - b[key]) for a, b in zip(base, sample)]
        for i, (row, err) in enumerate(zip(base, errors), 2):
            limit = atol + rtol * abs(row[key])
            if not math.isfinite(limit) or err > limit:
                raise ValueError(
                    f"Line {i}, {key}: |difference|={err:g}, limit={limit:g}"
                )
        report["columns"][key] = {
            "max_abs_error": max(errors),
            "atol": atol,
            "rtol": rtol,
        }
    return report


def raw_tables(data):
    """Select archived solver measurements. Exclude derived and literature tables."""
    tables = {}
    with ZipFile(BytesIO(data)) as archive:
        for info in archive.infolist():
            name = Path(info.filename).name
            if name != "values.csv" and not (
                name.startswith("table.") and name.endswith(".csv")
            ):
                continue
            if name in tables or info.file_size > 64 * 1024 * 1024:
                raise ValueError(f"Duplicate or oversized table {name}")
            tables[name] = archive.read(info)
    if not tables:
        raise ValueError("No direct solver measurement")
    return tables


def validate_tolerances(tolerances):
    if not isinstance(tolerances, dict):
        raise TypeError("Expected a mapping from column names to [absolute, relative]")
    for key, pair in tolerances.items():
        if (
            not isinstance(pair, (list, tuple))
            or len(pair) != 2
            or not all(
                type(x) in (float, int) and math.isfinite(x) and x >= 0 for x in pair
            )
        ):
            raise ValueError(f"Invalid tolerances for {key}")


def verify(job, cache, case, tolerances, installed_inputs=None):
    """Check a single-rank run, its staged inputs and all archived sample rows."""
    validate_tolerances(tolerances)
    ref = job["reference"]
    if not ref:
        raise ValueError("Supply the book registry for packaged cases")
    data = (cache / ref["file_id"]).read_bytes()
    if hashlib.sha256(data).hexdigest() != ref["sha256"]:
        raise ValueError("Girder archive checksum mismatch")
    if job["source"] == "external":
        if installed_inputs is not None:
            raise ValueError("Check external cases against their own staged inputs")
        files = read(CATALOG)["examples"][job["selector"]]["files"]
    else:
        with ZipFile(BytesIO(data)) as archive:
            files = {
                Path(p).name: hashlib.sha256(archive.read(p)).hexdigest()
                for p in archive.namelist()
                if p.startswith("inputs/") and p.endswith((".cfg", ".geo", ".json"))
            }
    if not files:
        raise ValueError("No inputs identified")
    inputs = installed_inputs or case / "inputs"
    for filename, digest in files.items():
        if hashlib.sha256((inputs / filename).read_bytes()).hexdigest() != digest:
            raise ValueError(f"Changed input {filename}")
    rows = {}
    tables = raw_tables(data)
    folder = case / "np_1/fluid.measures"
    for filename, table in tables.items():
        try:
            rows[filename] = compare(
                table, (folder / filename).read_bytes(), tolerances
            )
        except ValueError as err:
            raise ValueError(f"{filename}: {err}") from err
    unknown = set(tolerances).difference(*(r["columns"] for r in rows.values()))
    if unknown:
        raise ValueError(f"Unknown quantities {sorted(unknown)}")
    return {
        "selector": job["selector"],
        "reference": ref,
        "inputs": files,
        "tables": rows,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case", help="the case part of fpp run fluid CASE")
    parser.add_argument("cache", type=Path, help="checked files keyed by Girder ID")
    parser.add_argument(
        "output", type=Path, help="case folder containing inputs/ and np_1/"
    )
    parser.add_argument("--book-results", type=Path)
    parser.add_argument(
        "--installed-inputs", type=Path, help="directory used by a packaged driver"
    )
    parser.add_argument(
        "--tolerances",
        type=Path,
        help="per-column JSON pairs [absolute,relative]. Default zero",
    )
    args = parser.parse_args()
    try:
        index = {row["selector"]: row for row in plan(args.book_results)["jobs"]}
        job = index["fluid " + args.case]
        result = verify(
            job,
            args.cache,
            args.output,
            read(args.tolerances) if args.tolerances else {},
            args.installed_inputs,
        )
    except (OSError, ValueError, TypeError, KeyError, BadZipFile, csv.Error) as err:
        parser.error(str(err))
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
