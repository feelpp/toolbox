# SPDX-FileCopyrightText: 2026 University of Strasbourg
# SPDX-License-Identifier: GPL-3.0-only
"""Measure a steady Pch1 solution of the oblique transport problem on the unit square."""

import argparse
import csv
from pathlib import Path

import numpy as np

TOL = 1e-6
FIELD = "cfpdes.equation1.solution"


def read_case(path):
    """Read the single stationary triangular EnSight part without resampling."""
    from vtkmodules.util.numpy_support import vtk_to_numpy
    from vtkmodules.vtkIOEnSight import vtkGenericEnSightReader

    reader = vtkGenericEnSightReader()
    reader.SetCaseFileName(str(path.resolve(strict=True)))
    reader.ReadAllVariablesOn()
    reader.Update()
    blocks = reader.GetOutput()
    if blocks.GetNumberOfBlocks() != 1:
        raise ValueError("Expected one unit square")
    grid = blocks.GetBlock(0)
    if not np.all(vtk_to_numpy(grid.GetCellTypesArray()) == 5):
        raise ValueError("Only linear triangles are supported")
    xyz = vtk_to_numpy(grid.GetPoints().GetData())
    cells = vtk_to_numpy(grid.GetCells().GetConnectivityArray()).reshape(-1, 3)
    values = vtk_to_numpy(grid.GetPointData().GetArray(FIELD))
    if not np.all(xyz[:, 2] == 0) or not np.isfinite(values).all():
        raise ValueError("Expected a finite scalar on the xy plane")
    return xyz[:, :2].astype(float), cells.copy(), values.astype(float)


def section(xy, cells, values, x_cut=0.5):
    """Return all P1 breakpoints where a vertical cut meets the triangle edges."""
    edges = np.vstack([cells[:, [i, (i + 1) % 3]] for i in range(3)])
    x, y = xy.T
    i, j = np.unique(np.sort(edges, axis=1), axis=0).T
    # Treat a node on the cut only once, including edges aligned with the cut.
    crosses = (x[i] - x_cut) * (x[j] - x_cut) < 0
    i, j = i[crosses], j[crosses]
    frac = (x_cut - x[i]) / (x[j] - x[i])

    def sample(data):
        return np.r_[data[x == x_cut], data[i] + frac * (data[j] - data[i])]

    profile = np.unique(np.column_stack((sample(y), sample(values))), axis=0)
    if (
        len(profile) < 2
        or not np.all(np.diff(profile[:, 0]) > 0)
        or not np.allclose(profile[[0, -1], 0], [0, 1])
    ):
        raise ValueError("The cut must cover the vertical side of the square")
    return profile


def front(profile):
    """Count downward half crossings and bracket a single transition with 90% and 10%."""
    y, u = profile.T

    def down(level):
        (i,) = np.nonzero((u[:-1] >= level) & (u[1:] < level))
        return y[i] + (level - u[i]) * (y[i + 1] - y[i]) / (u[i + 1] - u[i])

    half = down(0.5)
    if len(half) != 1:
        return {"crossings": len(half), "y50": None, "width": None}
    centre = half.item()
    high, low = down(0.9), down(0.1)
    left, right = high[high < centre], low[low > centre]
    if not left.size or not right.size:
        raise ValueError("Transition does not span the 10–90% range")
    return {"crossings": 1, "y50": centre, "width": float(right[0] - left[-1])}


def check_edges(xy, values):
    """Check all unambiguous edge nodes and report the two conflicting traces."""
    x, y = xy.T
    inside = (x > 0) & (x < 1) & (y > 0) & (y < 1)
    jump = (x == 0) & (np.abs(y - 0.2) < TOL)
    corner = (x == 1) & (y == 0)
    expected = ((y == 0) | ((x == 0) & (y < 0.2))).astype(float)
    check = ~(inside | jump | corner)
    if not np.allclose(values[check], expected[check], atol=TOL, rtol=0):
        raise ValueError("Unexpected Dirichlet value")
    return inside, values[jump].item(), values[corner].item()


def moments(xy, cells, values):
    """Integrate u and u² exactly for the exported affine field on each triangle."""
    vertices = xy[cells]
    area = abs(np.linalg.det(vertices[:, 1:] - vertices[:, :1])) / 2
    if np.any(area <= 0) or abs(area.sum() - 1) > TOL:
        raise ValueError("Invalid unit-square triangulation")
    u = values[cells]
    total = u.sum(axis=1)
    return np.array([area @ total / 3, area @ (total**2 + (u * u).sum(axis=1)) / 12])


def measure(folder):
    """Check solver integrals and residuals before reporting nodal and cut diagnostics."""
    xy, tri, u = read_case(folder / "export/Export.case")
    profile = section(xy, tri, u)
    inside, jump, corner = check_edges(xy, u)
    integrals = moments(xy, tri, u)
    raw = np.genfromtxt(folder / "values.csv", delimiter=",", names=True)
    reference = [
        raw[f"Statistics_{key}_integrate"].item() for key in ("mass", "squared")
    ]
    if not np.allclose(integrals, reference, atol=2e-6, rtol=2e-6):
        raise ValueError("Export and solver integrals disagree")
    residuals = np.loadtxt(folder / "residual.csv", delimiter=",", skiprows=1, ndmin=2)
    if not (
        len(residuals) > 1
        and np.array_equal(residuals[:, 0], np.arange(len(residuals)))
        and np.isfinite(residuals).all()
        and 0 <= residuals[-1, 1] < 1e-8
    ):
        raise ValueError("Missing or unconverged SNES history")
    stats = dict(
        nodes=len(u),
        triangles=len(tri),
        interior=int(inside.sum()),
        below=int((u[inside] < -TOL).sum()),
        above=int((u[inside] > 1 + TOL).sum()),
        minimum=float(u.min()),
        maximum=float(u.max()),
        min_x=float(xy[u.argmin(), 0]),
        min_y=float(xy[u.argmin(), 1]),
        max_x=float(xy[u.argmax(), 0]),
        max_y=float(xy[u.argmax(), 1]),
        jump=jump,
        corner=corner,
        integral=float(integrals[0]),
        squared=float(integrals[1]),
        iterations=len(residuals) - 1,
        residual=float(residuals[-1, 1]),
        **front(profile),
    )
    return stats, profile


def write_report(folder, output):
    """Write the measured profile and a one-row summary for a replay directory."""
    stats, profile = measure(folder)
    output.mkdir(exist_ok=True, parents=True)
    np.savetxt(
        output / "profile.csv", profile, delimiter=",", header="y,u", comments=""
    )
    with (output / "metrics.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(stats), lineterminator="\n")
        writer.writeheader()
        writer.writerow(stats)
    return stats


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    print(write_report(args.folder, args.output))
