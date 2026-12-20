# SPDX-FileCopyrightText: 2026 University of Strasbourg
# SPDX-License-Identifier: GPL-3.0-only
"""Match CFD viewer datasets to fpp inputs and inspect cached fields offline."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
from collections import Counter
from itertools import pairwise
from pathlib import Path
from zipfile import BadZipFile, ZipFile

from fpp_catalog import NAME, RELEASE, ROOT, render

MODULES = ROOT.parents[2]


def unique(pairs):
    """Reject duplicate JSON keys before a variant can silently hide another."""
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate key {key}")
        result[key] = value
    return result


def positive(number):
    return type(number) is int and number > 0


def normalize(key, data, catalog):
    """Resolve the viewer key to one catalog entry, retaining the original key."""
    if not NAME.fullmatch(key) or not isinstance(data, dict):
        raise ValueError(f"invalid dataset {key}")
    path = data.get("path", data.get("folder", ""))
    parts = path.split("/") if isinstance(path, str) else []
    if (
        len(parts) != 5
        or path != data.get("folder", path)
        or parts[0] != "cfd"
        or not all(NAME.fullmatch(part) for part in parts[1:3])
        or parts[3] != RELEASE
        or not re.fullmatch(r"r\d{2,}", parts[4])
        or not re.fullmatch("[0-9a-f]{24}", data["folder_id"])
    ):
        raise ValueError(f"invalid Girder location {path}")
    study = parts[1]
    # The cyclone viewer uses short IDs, e.g. "100-long" for "cyclone-100-long".
    matches = {f"fluid {key}", f"fluid {study}-{key}"}.intersection(catalog)
    if len(matches) != 1 or data.get("selector", key) != key:
        raise ValueError(f"no unique fpp match for {key}")
    selector = matches.pop()
    if data.get("dim", 2) not in (2, 3) or not all(
        positive(data.get(name, 1)) for name in ("cells", "states")
    ):
        raise ValueError("invalid dimension, cells or state count")
    assets = {}
    for role in ("figure", "recipe", "archive", "scene"):
        if role == "scene" and role not in data:
            continue
        file = data[role]
        if (
            not re.fullmatch("[0-9a-f]{24}", file["file_id"])
            or not re.fullmatch("[0-9a-f]{64}", file["sha256"])
            or not positive(file["size"])
        ):
            raise ValueError(f"invalid {role} descriptor")
        assets[role] = {field: file[field] for field in ("file_id", "size", "sha256")}
    return {
        "study": study,
        "key": key,
        "selector": selector,
        "config": catalog[selector]["config"],
        "folder_id": data["folder_id"],
        "path": path,
        "assets": assets,
    }


def fields(archive, study, key, data):
    """Inspect array sizes without extracting files. Keep each format's time convention."""
    sizes = {f.filename: f.file_size for f in archive.infolist()}
    headers = {"run.json", "info.json", "meta.json"}.intersection(sizes)
    if len(headers) != 1 or len(sizes) != len(archive.infolist()):
        raise ValueError("ambiguous field archive")
    header = headers.pop()
    if sizes[header] > 2 * 1024**2:
        raise ValueError("oversized field metadata")
    meta = json.loads(archive.read(header), object_pairs_hook=unique)

    def array(name, count):
        if not positive(count) or sizes.get(name) != count * 4:
            raise ValueError(f"unexpected length for {name}")

    def vertices(name):
        count = sizes[name] // 12
        array(name, 3 * count)
        return count

    frames = meta.get("states", meta.get("frames", 1))
    if not positive(frames):
        raise ValueError("invalid frame count")
    # Only Elman–Tuminaro includes the reattachment measures in its field ZIP.
    props = ["states", "cells", "Re", "dim"]
    if study == "elman-tuminaro-step":
        props.extend(["xr", "wall"])
    for prop in props:
        name = "triangle_count" if study == "nafems-step" and prop == "cells" else prop
        if prop in data and meta[name] != data[prop]:
            raise ValueError(f"inconsistent {prop}")
    times = [0]
    if study == "turek-hron":
        array("points", 3 * meta["nodes"])
        array("triangles", 4 * meta["cells"])
        times = []
        for i, sample in enumerate(meta["samples"]):
            if len(sample) != 4 or not all(math.isfinite(x) for x in sample):
                raise ValueError("invalid force or pressure sample")
            times.append(sample[0])
            array(str(i), 3 * meta["nodes"])
    elif study == "stokes-boundary-layer":
        array("points", 3 * meta["nodes"])
        array("velocity", meta["nodes"] * meta["frames"])
        for name in ("finite", "probes"):
            array(name, len(meta["probes"]) * frames)
        times = [i * meta["dt"] for i in range(frames)]
    elif study == "nafems-step":
        if meta["format"] != "step-1" or meta["Re_D"] != data["rd"]:
            raise ValueError("wrong step format or Reynolds number")
        array("triangles.u32", meta["triangle_count"] * 3)
        array("xyz.f32", meta["vertices"] * 3)
        array("velocity.f32", meta["vertices"] * 3)
        array("pressure.f32", meta["vertices"])
    elif study == "cyclone":
        times = [row[0] for row in meta["trace"]]
        array("nodes", 3 * meta["nodes"])
        array("tets", 4 * meta["tetrahedra"])
        array("speed", frames * meta["nodes"])
        for plane in [*meta["planes"], ""]:
            array(f"pressure{plane}", frames * vertices(f"xyz{plane}"))
    elif study in ("elman-tuminaro-step", "lid-driven-cavity"):
        if meta["selector"] != key:
            raise ValueError("wrong run selector")
        points = vertices("xyz")
        if study == "lid-driven-cavity":
            times = meta["times"]
            if (
                times != [row[0] for row in meta["trace"]]
                or points != meta["section_points"]
            ):
                raise ValueError("mismatched trace or slice")
            if meta["dim"] == 3:
                # The cavity stores the cell size before each tetrahedron.
                array("tets", 5 * meta["cells"])
                array("xyz3d", 3 * meta["points"])
        for i in range(frames):
            suffix = str(i) if study == "lid-driven-cavity" else ""
            array(f"velocity{suffix}", points * 3)
            array(f"pressure{suffix}", points)
            if study == "lid-driven-cavity" and meta["dim"] == 3:
                array(f"velocity3d{i}", meta["points"] * 3)
                array(f"pressure3d{i}", meta["points"])
    else:
        raise ValueError(f"unknown field layout for {study}")
    if (
        len(times) != frames
        or not all(math.isfinite(t) for t in times)
        or any(b <= a for a, b in pairwise(times))
    ):
        raise ValueError("invalid frame times")
    info = {"frames": frames}
    if frames > 1:
        info.update(first=times[0], last=times[-1])
    return info


def inspect_scene(cache, row, data):
    """Bind the metadata to the bytes verified against the Girder descriptor."""
    scene = row["assets"]["scene"]
    path = cache / scene["file_id"]
    with path.open("rb") as stream:
        if (
            path.stat().st_size != scene["size"]
            or hashlib.sha256(stream.read()).hexdigest() != scene["sha256"]
        ):
            raise ValueError("scene size or SHA-256 mismatch")
        with ZipFile(stream) as archive:
            return fields(archive, row["study"], row["key"], data)


def inventory(modules=MODULES, studies=(), cache=None):
    """Read reviewed inputs and study manifests without any network access."""
    release = modules / "ROOT/attachments/fpp" / RELEASE
    source = (release / "catalog.json").read_text(encoding="utf-8")
    if render(release) != source:
        raise ValueError("stale fpp catalog")
    catalog = json.loads(source)["examples"]
    results = []
    paths = set()
    for path in sorted((modules / "cfd/attachments").glob("*/datasets.json")):
        records = json.loads(path.read_bytes(), object_pairs_hook=unique)
        if not isinstance(records, dict) or not records:
            raise ValueError(f"empty or invalid manifest {path}")
        for key, data in records.items():
            try:
                row = normalize(key, data, catalog)
                if studies and row["study"] not in studies:
                    continue
                if row["path"] in paths:
                    raise ValueError("duplicate dataset path")
                paths.add(row["path"])
                if cache is not None and "scene" in row["assets"]:
                    row["checked_scene"] = inspect_scene(cache, row, data)
                results.append(row)
            except (BadZipFile, KeyError, OSError, TypeError, ValueError) as error:
                raise ValueError(f"{path.parent.name}/{key} — {error}") from error
    missing = set(studies).difference(row["study"] for row in results)
    if not results or missing:
        raise ValueError(f"no datasets for {sorted(missing) or modules}")
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--modules", type=Path, default=MODULES, help="Antora modules directory"
    )
    parser.add_argument(
        "--study", action="append", default=[], help="Girder study slug, repeatable"
    )
    parser.add_argument(
        "--scenes", type=Path, help="check scene ZIPs cached by Girder file ID"
    )
    parser.add_argument("--json", action="store_true", help="print normalized records")
    args = parser.parse_args()
    try:
        results = inventory(args.modules, args.study, args.scenes)
    except (OSError, ValueError) as error:
        parser.error(str(error))
    if args.json:
        print(json.dumps(results, indent=2))
        return
    for study, count in Counter(row["study"] for row in results).items():
        rows = [row for row in results if row["study"] == study]
        scenes = sum("scene" in row["assets"] for row in rows)
        status = "manifest only"
        if args.scenes:
            frames = sum(row.get("checked_scene", {}).get("frames", 0) for row in rows)
            status = f"{frames} frames checked"
        noun = "scene" if scenes == 1 else "scenes"
        print(f"{study}  {count} datasets  {scenes} {noun}  {status}")


if __name__ == "__main__":
    main()
