# SPDX-FileCopyrightText: 2026 University of Strasbourg
# SPDX-License-Identifier: GPL-3.0-only

"""Reintegrate a plate or room archive and export two synchronous P1 fields."""

import argparse
import csv
import hashlib
import json
from io import TextIOWrapper
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

import numpy as np
from feelpp.results import open_case, write_csv

CAPACITY = {
    "Omega1": 1.205 * 1000.005,
    "Omega2": 2 * 3500,
    "air": 1004,
    "air2": 1004,
    "internal-walls": 150 * 1000,
}
ROOMS = {"air": "left", "air2": "right", "internal-walls": "partition"}
FILM = 1 / (0.06 + 0.01 / 0.5 + 0.3 / 0.8 + 0.2 / 0.032 + 0.016 / 0.313 + 0.14)


def geometry(blocks):
    """Retain separate traces of heat capacity on both sides of each material contact."""
    points, cells, capacity, weights, regions = [], [], [], [], {}
    offset = 0
    for block in blocks:
        mesh = block.mesh
        if mesh.element != "tria3" or block.association != "node":
            raise ValueError("Expected triangle meshes with nodal temperatures")
        xyz = np.asarray(mesh.coordinates).T
        ids = np.asarray(mesh.cells)
        p, q, r = xyz[ids].transpose(1, 0, 2)
        areas = np.linalg.norm(np.cross(q - p, r - p), axis=1) / 2
        if np.any(areas <= 0):
            raise ValueError("Degenerate triangle")
        points.append(xyz)
        cells.append(ids + offset)
        capacity.append(np.full(len(xyz), CAPACITY[mesh.name]))
        weights.append(
            np.bincount(
                ids.ravel(), weights=np.repeat(areas / 3, 3), minlength=len(xyz)
            )
        )
        regions[mesh.name] = slice(offset, offset + len(xyz))
        offset += len(xyz)
    return (
        np.vstack(points),
        np.vstack(cells),
        np.concatenate(capacity),
        np.concatenate(weights),
        regions,
    )


def exterior(xyz, cells, plate):
    """Find the exterior film by geometry and compute integration weights."""
    x, y = xyz.T[:2]
    selected = (
        np.isclose(x, 1.4) if plate else (x == 0) | (x == 3) | (y == 0) | (y == 1)
    )
    edges = []
    for i, j, k in [(0, 1, 2), (1, 2, 0), (2, 0, 1)]:
        a, b = cells[:, i], cells[:, j]
        use = selected[a] & selected[b] & ((x[a] == x[b]) | (y[a] == y[b]))
        edges.append(cells[use][:, [i, j, k]])
    a, b, c = np.vstack(edges).T
    length = np.linalg.norm(xyz[b] - xyz[a], axis=1)
    if not np.isclose(length.sum(), 2 if plate else 8):
        raise ValueError("Incomplete film")
    return a, b, c, length


def inspect(case, rows, plate, selected):
    blocks = case.read("heat.temperature", 0)
    points, cells, capacity, weights, regions = geometry(blocks)
    if set(regions) != ({"Omega1", "Omega2"} if plate else set(ROOMS)):
        raise ValueError("Wrong materials")
    a, b, c, length = exterior(points, cells, plate)
    x, y = points.T[:2]
    times, means, frames, checks = [], [], [], []
    minimum, maximum = np.inf, -np.inf
    for i, (row, t) in enumerate(zip(rows, case.times, strict=True)):
        if abs(row["time"] - t) > 1e-8:
            raise ValueError("Temperature and measurement times differ")
        blocks = case.read("heat.temperature", i)
        temp = np.concatenate([b.components[0] for b in blocks])
        if not np.isfinite(temp).all():
            raise ValueError("Nonfinite temperature")
        minimum = min(minimum, temp.min())
        maximum = max(maximum, temp.max())
        energy = capacity * (temp - (293 if plate else 280)) / 1000
        average = (temp[a] + temp[b]) / 2
        film = (16.667 * (average - 287) if plate else FILM * (280 - average)) @ length
        record = {
            "time_s": t,
            "min_K": temp.min(),
            "max_K": temp.max(),
            "film_W_m": film,
            "film_gap_W_m": film - row["Statistics_film_integrate"],
        }
        if plate:
            dx = x[c] - x[a]
            dy = (y[c] - y[a]) / (y[b] - y[a])
            gradient = -100 * ((temp[c] - temp[a]) - (temp[b] - temp[a]) * dy) / dx
            record["gradient_W_m"] = gradient @ length
            record["gradient_gap_W_m"] = (
                record["gradient_W_m"] - row["Normal_Heat_Flux_onRobin"]
            )
        else:
            for region, name in ROOMS.items():
                section = regions[region]
                w = weights[section]
                mean = np.sum(temp[section] * w) / w.sum()
                record[name + "_K"] = mean
                record[name + "_gap_K"] = mean - row[f"Statistics_{name}_mean"]
        record["energy_kJ_m"] = np.sum(energy * weights)
        checks.append(record)
        if i in selected:
            times.append(t)
            frames.append((temp.astype("<f4"), energy.astype("<f4")))
            means.append(
                [
                    np.sum(temp * weights) / weights.sum(),
                    record["energy_kJ_m"] / weights.sum(),
                ]
            )
    print("extrema", minimum, maximum, "times", len(checks), "displayed", len(times))
    metadata = {
        "nodes": len(points),
        "triangles": len(cells),
        "frames": len(times),
        "times": times,
        "means": means,
    }
    return checks, {
        "meta.json": json.dumps(metadata, allow_nan=False).encode(),
        "xyz.f32": points.astype("<f4").tobytes(),
        "triangles.u32": cells.astype("<u4").tobytes(),
        "fields.f32": np.asarray(frames, dtype="<f4").tobytes(),
    }


def export(path, data):
    """Use the shared viewer's paired-p1-1 schema and check all packed members."""
    if sum(map(len, data.values())) > 64 * 1024**2:
        raise ValueError("Select fewer frames for the viewer")
    with ZipFile(path, "w") as archive:
        for name, value in data.items():
            archive.writestr(
                ZipInfo(name), value, compress_type=ZIP_DEFLATED, compresslevel=6
            )
    if path.stat().st_size > 32 * 1024**2:
        raise ValueError("Compressed scene exceeds the viewer limit")
    with ZipFile(path) as archive:
        if any(archive.read(k) != v for k, v in data.items()):
            raise ValueError("Incomplete paired field archive")
    print("scene", path.stat().st_size, hashlib.sha256(path.read_bytes()).hexdigest())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model", choices=("plate", "rooms"))
    parser.add_argument("archive", type=Path)
    parser.add_argument("checks", type=Path)
    parser.add_argument("scene", type=Path)
    parser.add_argument("--stride", type=int, default=1)
    args = parser.parse_args()
    if args.stride < 1:
        parser.error("Use a positive stride")
    with (
        ZipFile(args.archive) as source,
        TextIOWrapper(source.open("heat.measures/values.csv")) as stream,
    ):
        rows = [{k: float(v) for k, v in row.items()} for row in csv.DictReader(stream)]
    selected = set(range(0, len(rows), args.stride)) | {1, len(rows) - 1}
    with open_case(args.archive) as case:
        checks, data = inspect(case, rows, args.model == "plate", selected)
    write_csv(args.checks, checks, lineterminator="\n")
    export(args.scene, data)


if __name__ == "__main__":
    main()
