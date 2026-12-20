# SPDX-FileCopyrightText: 2026 University of Strasbourg
# SPDX-License-Identifier: GPL-3.0-only
"""Test the falling ellipse against its rigid motion and fluid interface in cm.

Run on the unremeshed np_N directory with EnSight Gold exports at every step.
Reject incomplete series, unsupported layouts and inconsistent displacements.
"""

import argparse
import csv
import math
import struct
import sys
from pathlib import Path

BODY = "EllipseVolume"
FLUID = "Fluid"
PREFIX = "Quantities_body_EllipseSurface."
# Four float32 rounding units at the scale of the 2.8 cm channel.
LIMIT = 4 * 2**-23 * 2.8


def geometry(path):
    """Read little-endian 2D C Binary parts with assigned IDs and tria3 cells."""
    data = path.read_bytes()

    def label(offset):
        return data[offset : offset + 80].split(b"\0", 1)[0].strip().decode("ascii")

    if (label(0), label(240), label(320)) != (
        "C Binary",
        "node id assign",
        "element id assign",
    ):
        raise ValueError(f"{path.name}: unsupported EnSight header")
    parts = {}
    pos = 400
    while pos < len(data):
        name = label(pos + 84)
        if label(pos) != "part" or label(pos + 164) != "coordinates" or name in parts:
            raise ValueError("Invalid EnSight part")
        n = struct.unpack_from("<I", data, pos + 244)[0]
        pos += 248
        if n < 3 or pos + 12 * n > len(data):
            raise ValueError("Invalid coordinate count")
        points = list(
            zip(
                struct.unpack_from(f"<{n}f", data, pos),
                struct.unpack_from(f"<{n}f", data, pos + 4 * n),
            )
        )
        if any(not math.isfinite(x + y) for x, y in points) or any(
            struct.unpack_from(f"<{n}f", data, pos + 8 * n)
        ):
            raise ValueError("Expected finite planar nodes")
        pos += 12 * n
        if label(pos) != "tria3":
            raise ValueError("Expected triangles")
        m = struct.unpack_from("<I", data, pos + 80)[0]
        pos += 84
        if not m or pos + 12 * m > len(data):
            raise ValueError("Invalid triangle count")
        cells = list(struct.iter_unpack("<III", data[pos : pos + 12 * m]))
        if any(min(t) < 1 or max(t) > n for t in cells):
            raise ValueError("Node index out of bounds")
        parts[name] = (points, cells)
        pos += 12 * m
    if set(parts) != {FLUID, BODY}:
        raise ValueError("Expected Fluid and EllipseVolume")
    return parts


def signed_areas(points, cells):
    for i, j, k in cells:
        x, y = points[i - 1]
        a, b = points[j - 1]
        c, d = points[k - 1]
        yield ((a - x) * (d - y) - (b - y) * (c - x)) / 2


def check_step(initial, current, pose0, pose):
    """Compare all solid nodes and shared fluid nodes to a single planar rigid map."""
    x0, y0, theta0 = pose0
    x, y, theta = pose
    c, s = math.cos(theta - theta0), math.sin(theta - theta0)

    def moved(point):
        a, b = point[0] - x0, point[1] - y0
        return x + c * a - s * b, y + s * a + c * b

    area_ratio = math.inf
    for part in (BODY, FLUID):
        p0, t0 = initial[part]
        p, t = current[part]
        if t0 != t or len(p0) != len(p):
            raise ValueError("Connectivity changed. Supply a fixed-topology series.")
        before = list(signed_areas(p0, t0))
        after = list(signed_areas(p, t))
        if not before or 0 in before:
            raise ValueError("Degenerate initial mesh")
        area_ratio = min(area_ratio, min(b / a for a, b in zip(before, after)))
        if part == BODY:
            body_area_change = abs(sum(map(abs, after)) / sum(map(abs, before)) - 1)

    body = initial[BODY][0]
    now = current[BODY][0]
    fluid = set(initial[FLUID][0])
    ring = {pt: idx for idx, pt in enumerate(body) if pt in fluid}
    if len(ring) < 3:
        raise ValueError("No matching closed interface")
    contact = [
        (current[FLUID][0][i], now[ring[pt]])
        for i, pt in enumerate(initial[FLUID][0])
        if pt in ring
    ]
    gap = max(math.dist(a, b) for a, b in contact)
    shift = max(math.dist(pt, now[i]) for pt, i in ring.items())
    err = max(math.dist(moved(a), b) for a, b in zip(body, now))
    span = max(math.dist(a, b) for a, b in zip(body, now))
    # A displacement of LIMIT on the contour changes area by at most
    # approximately perimeter * LIMIT. Use the circumscribed circle as a bound.
    area_limit = (
        2 * math.pi * 0.05 * LIMIT / sum(map(abs, signed_areas(*initial[BODY])))
    )
    return {
        "interface_nodes": len(ring),
        "interface_shift_cm": shift,
        "max_body_shift_cm": span,
        "gap_cm": gap,
        "rigid_error_cm": err,
        "min_area_ratio": area_ratio,
        "relative_body_area_change": body_area_change,
        "passed": gap <= LIMIT
        and err <= LIMIT
        and area_ratio > 0
        and body_area_change <= area_limit,
    }


def series(root, steps, dt):
    """Return all diagnostics including the initial state, on the declared time grid."""
    files = sorted((root / "fluid.exports").glob("Export.geo.*"))
    with (root / "fluid.measures/values.csv").open(newline="") as stream:
        samples = list(csv.DictReader(stream))
    if (
        steps < 1
        or not 0 < dt < math.inf
        or len(files) != len(samples)
        or len(files) != steps + 1
    ):
        raise ValueError(
            "Expected one geometry and one measurement per time including zero"
        )
    for i, (path, row) in enumerate(zip(files, samples)):
        time = float(row["time"])
        if path.name != f"Export.geo.{i + 1:04d}" or not math.isclose(
            time, i * dt, rel_tol=1e-10
        ):
            raise ValueError("Missing or shifted time")
        pose = tuple(
            float(row[PREFIX + k])
            for k in ("mass_center_0", "mass_center_1", "rigid_rotation_angles")
        )
        if not all(map(math.isfinite, pose)):
            raise ValueError("Non-finite pose")
        parts = geometry(path)
        if i == 0:
            initial, pose0 = parts, pose
        yield dict(time_s=time, **check_step(initial, parts, pose0, pose))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("--steps", type=int, required=True)
    parser.add_argument("--dt", type=float, required=True)
    args = parser.parse_args()
    try:
        rows = list(series(args.run, args.steps, args.dt))
    except (OSError, ValueError, KeyError, struct.error) as error:
        parser.error(str(error))
    writer = csv.DictWriter(sys.stdout, fieldnames=list(rows[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return 0 if all(row["passed"] for row in rows) else 1


if __name__ == "__main__":
    raise SystemExit(main())
