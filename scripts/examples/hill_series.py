# SPDX-FileCopyrightText: 2026 University of Strasbourg
# SPDX-License-Identifier: GPL-3.0-only
"""Replay a rotating Pdh1 hill from EnSight cell averages, slopes and solver integrals."""

import argparse
import csv
import json
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

import numpy as np

COLUMNS = (
    "time",
    "mass",
    "mass_drift_pct",
    "peak",
    "peak_x",
    "peak_y",
    "peak_distance",
    "l2_error",
    "minimum",
    "exact_x",
    "exact_y",
    "norm",
)
FIELDS = ("cfpdes.equation1.solution", "cfpdes.expr.dx", "cfpdes.expr.dy")


def centre(t):
    """Clockwise rotation of (0.3, 0.3) at unit angular speed."""
    c, s = np.cos(t), np.sin(t)
    return 0.3 * np.array([c + s, c - s])


def gaussian(xy, t):
    """Evaluate the exact solution on the unit disk, including at the mesh vertices."""
    return np.exp(-10 * np.square(xy - centre(t)).sum(axis=-1))


def reconstruct(vertices, averages, gradients):
    """Evaluate each affine polynomial at its own corners, keeping separate traces."""
    offsets = vertices - vertices.mean(axis=1, keepdims=True)
    return averages[:, None] + np.einsum("ijk,ik->ij", offsets, gradients)


def quadrature(order=5):
    """Map a tensor Gauss rule from [0,1]² to barycentric coordinates, weights sum to 1."""
    nodes, weights = np.polynomial.legendre.leggauss(order)
    r, s = np.meshgrid((nodes + 1) / 2, (nodes + 1) / 2)
    bary = np.stack([r, s * (1 - r), (1 - s) * (1 - r)], axis=-1)
    return bary.reshape(-1, 3), (np.outer(weights, weights) * (1 - r) / 2).ravel()


class TriangleChecks:
    """Integrate the discontinuous field on the actual polygonal mesh."""

    def __init__(self, vertices):
        edges = vertices[:, 1:] - vertices[:, :1]
        self.area = np.abs(np.linalg.det(edges)) / 2
        if not np.all(self.area > 0):
            raise ValueError("Degenerate triangle")
        self.bary, self.weights = quadrature()
        self.xy = np.einsum("qk,tkd->tqd", self.bary, vertices)

    def integrals(self, u, t):
        """Return mass, squared L2 norm and squared error against the smooth Gaussian."""
        total = u.sum(axis=1)
        mass = self.area @ total / 3
        squared = self.area @ (total**2 + (u * u).sum(axis=1)) / 12
        diff = np.einsum("qk,tk->tq", self.bary, u) - gaussian(self.xy, t)
        error2 = self.area @ ((diff * diff) @ self.weights)
        return np.array([mass, squared, error2])


def measurements(path, times):
    """Join statistics by physical time, allowing extra solver rows between exports."""
    data = np.genfromtxt(path, names=True, delimiter=",")
    stamps = data["time"]
    if not np.all(np.isfinite(stamps)) or not np.all(np.diff(stamps) > 0):
        raise ValueError("Solver times must be finite and increasing")
    indices = np.searchsorted(stamps, times - 1e-9)
    if np.any(indices >= len(stamps)) or not np.allclose(
        stamps[indices], times, atol=1e-9, rtol=0
    ):
        raise ValueError("Missing solver measurement at a field time")
    rows = np.column_stack(
        [
            data[f"Statistics_{key}_integrate"][indices]
            for key in ("mass", "squared", "error2")
        ]
    )
    if not np.all(np.isfinite(rows)) or np.any(rows < 0) or not rows[0, 0] > 0:
        raise ValueError("Unexpected solver integrals")
    return rows


def extract(folder, output):
    """Verify all exported states before writing CSV and a little-endian VTK.js archive."""
    from vtkmodules.util.numpy_support import vtk_to_numpy
    from vtkmodules.vtkIOEnSight import vtkGenericEnSightReader

    case = folder / "export/Export.case"
    reader = vtkGenericEnSightReader()
    reader.SetCaseFileName(str(case.resolve()))
    reader.ReadAllVariablesOn()
    reader.UpdateInformation()
    times = np.fromstring(case.read_text().split("time values:", 1)[1], sep=" ")
    vtk_times = vtk_to_numpy(reader.GetTimeSets().GetItem(0)).ravel()
    np.testing.assert_allclose(times, vtk_times, rtol=1e-7)
    np.testing.assert_allclose(times, np.arange(len(times)) * 0.04, atol=1e-10)
    measures = measurements(folder / "values.csv", times)
    rows, values, discrepancies = [], [], []
    corner_error = 0.0
    for i, t in enumerate(times):
        reader.SetTimeValue(float(vtk_times[i]))
        reader.Update()
        if reader.GetOutput().GetNumberOfBlocks() != 1:
            raise ValueError("Expected one disk")
        mesh = reader.GetOutput().GetBlock(0)
        coords = vtk_to_numpy(mesh.GetPoints().GetData())[:, :2]
        links = vtk_to_numpy(mesh.GetCells().GetConnectivityArray())
        if i == 0:
            if not mesh.IsHomogeneous() or mesh.GetCellType(0) != 5:
                raise ValueError("Expected a triangular mesh")
            points = coords.astype("<f4")
            cells = links.reshape(-1, 3).astype("<u4")
            vertices = points[cells].astype(float)
            checks = TriangleChecks(vertices)
        if not np.array_equal(points, coords) or not np.array_equal(
            cells.ravel(), links
        ):
            raise ValueError("Unexpected mesh change")
        fields = [mesh.GetCellData().GetArray(name) for name in FIELDS]
        if any(f is None for f in fields):
            raise ValueError("Missing cell average or slope")
        mean, dx, dy = [vtk_to_numpy(f).astype(float) for f in fields]
        u = reconstruct(vertices, mean, np.column_stack([dx, dy]))
        if not np.all(np.isfinite(u)):
            raise ValueError("Non-finite value")
        computed = checks.integrals(u, t)
        discrepancies.append(np.abs(computed - measures[i]))
        mass, squared, error2 = measures[i]
        peak = int(u.argmax())
        xy = vertices.reshape(-1, 2)[peak]
        distance = np.linalg.norm(xy - centre(t))
        rows.append(
            [
                t,
                mass,
                100 * (mass / measures[0, 0] - 1),
                u.max(),
                *xy,
                distance,
                np.sqrt(error2),
                u.min(),
                *centre(t),
                np.sqrt(squared),
            ]
        )
        corner_error = max(
            corner_error, float(np.max(np.abs(u - gaussian(vertices, t))))
        )
        values.append(u.astype("<f4"))

    delta = np.max(discrepancies, axis=0)
    print("Maximum discrepancies in mass, squared norm and squared error", delta)
    if np.any(delta > [2e-7, 2e-7, 2e-8]):
        raise ValueError("Reconstructed integrals disagree with the solver")
    info = {
        "dimension": 2,
        "corner_error": corner_error,
        "nodes": len(points),
        "cells": len(cells),
        "columns": COLUMNS,
        "history": rows,
    }
    output.mkdir(exist_ok=True, parents=True)
    with (output / "history.csv").open("w", newline="") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(COLUMNS)
        writer.writerows(rows)
    with ZipFile(output / "fields.zip", "w") as archive:
        for name, data in (
            ("meta.json", json.dumps(info, allow_nan=False).encode()),
            ("xy.f32", points.tobytes()),
            ("cells.u32", cells.tobytes()),
            ("fields.f32", np.stack(values).tobytes()),
        ):
            archive.writestr(ZipInfo(name), data, ZIP_DEFLATED)
    print(len(times), "states,", len(cells), "triangles,", checks.area.sum(), "area")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "folder", type=Path, help="directory with export/ and values.csv"
    )
    parser.add_argument(
        "output", type=Path, help="destination for history.csv and fields.zip"
    )
    args = parser.parse_args()
    extract(args.folder, args.output)
