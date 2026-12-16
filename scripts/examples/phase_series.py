# SPDX-FileCopyrightText: 2026 University of Strasbourg
# SPDX-License-Identifier: GPL-3.0-only
"""Extract Cahn–Hilliard fields and exact P1 integrals from a fixed EnSight mesh.

Run outside Antora with NumPy and VTK. No solver or network access is needed.
"""

import argparse
import csv
import json
from math import comb, factorial
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

import numpy as np

COLUMNS = (
    "time",
    "mass",
    "bulk",
    "gradient",
    "energy",
    "min_c",
    "max_c",
    "min_mu",
    "max_mu",
)
NAMES = ("cfpdes.equation1.c", "cfpdes.equation2.mu")


class Integrals:
    """Integrate both terms on affine triangles or tetrahedra of unit domains."""

    def __init__(self, points, cells):
        self.cells = cells
        self.dim = cells.shape[1] - 1
        vertices = points[cells, : self.dim].astype(float)
        edges = vertices[:, 1:] - vertices[:, :1]
        self.measure = np.abs(np.linalg.det(edges)) / factorial(self.dim)
        if not (self.measure > 0).all() or abs(self.measure.sum() - 1) > 1e-6:
            raise ValueError("Expected a non-degenerate mesh of unit area or volume")
        self.inverse = np.linalg.inv(edges)

    def evaluate(self, field, strength, penalty):
        """Return mass, bulk energy and gradient energy of the P1 interpolant."""
        c = field[self.cells].astype(float)
        grad = np.einsum("ijk,ik->ij", self.inverse, c[:, 1:] - c[:, :1])
        gradient = 0.5 * penalty * (grad * grad).sum(axis=1)
        # The simplex mean of c**k is h_k / binom(d+k, k), with h_k the
        # complete homogeneous polynomial of the nodal values. Accumulate
        # degrees in ascending order to include repeated powers at a vertex.
        h = np.zeros((5, len(c)))
        h[0] = 1
        for vertex in c.T:
            for k in range(1, 5):
                h[k] += vertex * h[k - 1]
        mean, square, cube, fourth = (h[k] / comb(self.dim + k, k) for k in range(1, 5))
        bulk = strength * (square - 2 * cube + fourth)
        return tuple(
            float(np.sum(self.measure * value)) for value in (mean, bulk, gradient)
        )


def read_ensight(case):
    """Read both nodal fields on a fixed, single-part simplicial mesh."""
    from vtkmodules.util.numpy_support import vtk_to_numpy
    from vtkmodules.vtkIOEnSight import vtkGenericEnSightReader

    reader = vtkGenericEnSightReader()
    reader.SetCaseFileName(str(case.resolve()))
    reader.ReadAllVariablesOn()
    reader.UpdateInformation()
    times = np.fromstring(case.read_text().split("time values:", 1)[1], sep=" ")
    vtk_times = vtk_to_numpy(reader.GetTimeSets().GetItem(0)).ravel()
    np.testing.assert_allclose(times, vtk_times, rtol=1e-7)
    if times[0] != 0 or not np.all(np.diff(times) > 0):
        raise ValueError("Expected ordered samples starting at zero")
    frames = []
    for index, value in enumerate(vtk_times):
        reader.SetTimeValue(float(value))
        reader.Update()
        if reader.GetOutput().GetNumberOfBlocks() != 1:
            raise ValueError("Expected one fluid or material region")
        block = reader.GetOutput().GetBlock(0)
        coords = vtk_to_numpy(block.GetPoints().GetData())
        links = vtk_to_numpy(block.GetCells().GetConnectivityArray())
        if index == 0:
            width = {5: 3, 10: 4}[block.GetCellType(0)]
            points = coords.astype("<f4")
            if not block.IsHomogeneous():
                raise ValueError("Expected a single cell type")
            cells = links.reshape(-1, width).astype("<u4")
        if not np.array_equal(points, coords) or not np.array_equal(
            cells.ravel(), links
        ):
            raise ValueError("The mesh changed during the run")
        frames.append(
            np.stack([vtk_to_numpy(block.GetPointData().GetArray(n)) for n in NAMES])
        )
    fields = np.asarray(frames, dtype="<f4")
    if fields.shape != (len(times), 2, len(points)) or not np.isfinite(fields).all():
        raise ValueError("Incomplete fields or non-finite values")
    return points, cells, times, fields


def extract(case, target, strength, penalty):
    """Produce a portable time series from the run, preserving every saved state."""
    points, cells, times, fields = read_ensight(case)
    domain = Integrals(points, cells)
    rows = []
    for t, (c, mu) in zip(times, fields, strict=True):
        mass, bulk, gradient = domain.evaluate(c, strength, penalty)
        rows.append(
            [
                t,
                mass,
                bulk,
                gradient,
                bulk + gradient,
                c.min(),
                c.max(),
                mu.min(),
                mu.max(),
            ]
        )
    values = np.asarray(rows, dtype=float)
    target.mkdir(exist_ok=True, parents=True)
    with (target / "history.csv").open("w", newline="") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(COLUMNS)
        writer.writerows(values.tolist())
    meta = {
        "dimension": domain.dim,
        "nodes": len(points),
        "cells": len(cells),
        "columns": COLUMNS,
        "history": values.tolist(),
    }
    with ZipFile(target / "fields.zip", "w") as archive:
        for name, data in (
            ("meta.json", json.dumps(meta, allow_nan=False).encode()),
            ("xyz.f32", points.tobytes()),
            ("cells.u32", cells.tobytes()),
            ("fields.f32", fields.tobytes()),
        ):
            archive.writestr(ZipInfo(name), data, compress_type=ZIP_DEFLATED)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case", type=Path)
    parser.add_argument("target", type=Path)
    parser.add_argument("--strength", required=True, type=float, help="A in A c²(1−c)²")
    parser.add_argument(
        "--penalty", required=True, type=float, help="Gradient coefficient λ"
    )
    args = parser.parse_args()
    extract(args.case, args.target, args.strength, args.penalty)
