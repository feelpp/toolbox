# SPDX-FileCopyrightText: 2026 University of Strasbourg
# SPDX-License-Identifier: GPL-3.0-only
"""Synchronize Taylor–Green EnSight snapshots with solver integrals for VTK.js."""

import argparse
import csv
import json
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

import numpy as np

COLUMNS = ("time", "mass", "retained_pct", "l2", "outflux", "minimum", "maximum")
FIELD = "cfpdes.tracer.concentration"


def pulses(points):
    """Evaluate the three compact radial profiles at physical coordinates."""
    result = np.zeros(len(points))
    for center in (-0.6, 0.0, 0.6):
        radius = np.linalg.norm(points - center, axis=1) / 0.4
        result += np.maximum(1 - radius, 0) ** 3 * (1 + 3 * radius)
    return result


def read_fields(case):
    """Read each time once and reject missing fields or a changing mesh."""
    from vtkmodules.util.numpy_support import vtk_to_numpy
    from vtkmodules.vtkIOEnSight import vtkGenericEnSightReader

    reader = vtkGenericEnSightReader()
    reader.SetCaseFileName(str(case.resolve()))
    reader.ReadAllVariablesOn()
    reader.UpdateInformation()
    times = np.fromstring(case.read_text().split("time values:", 1)[1], sep=" ")
    vtk_times = vtk_to_numpy(reader.GetTimeSets().GetItem(0)).ravel()
    np.testing.assert_allclose(times, vtk_times, rtol=1e-7)
    np.testing.assert_allclose(times, np.arange(len(times)) / 20, atol=1e-10)
    frames = []
    for i, t in enumerate(vtk_times):
        reader.SetTimeValue(float(t))
        reader.Update()
        if reader.GetOutput().GetNumberOfBlocks() != 1:
            raise ValueError("Expected one mesh block")
        mesh = reader.GetOutput().GetBlock(0)
        coords = vtk_to_numpy(mesh.GetPoints().GetData())
        links = vtk_to_numpy(mesh.GetCells().GetConnectivityArray())
        if i == 0:
            if not mesh.IsHomogeneous():
                raise ValueError("Expected a single simplex type")
            width = {5: 3, 10: 4}[mesh.GetCellType(0)]
            points = coords.astype("<f4")
            cells = links.reshape(-1, width).astype("<u4")
        if not np.array_equal(points, coords) or not np.array_equal(
            cells.ravel(), links
        ):
            raise ValueError("Unexpected change in the mesh")
        frames.append(vtk_to_numpy(mesh.GetPointData().GetArray(FIELD)).copy())
    values = np.asarray(frames, dtype="<f4")
    if values.shape != (len(times), len(points)) or not np.isfinite(values).all():
        raise ValueError("Invalid vertex array")
    return points, cells, times, values


def history(times, values, measures):
    """Match exports by time. The solver integrates P2 fields before vertex sampling."""
    data = np.genfromtxt(measures, names=True, delimiter=",")
    stamps = data["time"]
    if not np.isfinite(stamps).all() or not np.all(np.diff(stamps) > 0):
        raise ValueError("Solver times must be finite and increasing")
    # The next statistics row can follow the last exported field.
    np.testing.assert_allclose(times, stamps[::5], rtol=0, atol=1e-10)
    selected = data[::5]
    mass = selected["Statistics_mass_integrate"]
    squared = selected["Statistics_squared_integrate"]
    flux = selected["Statistics_outflux_integrate"]
    if np.min(mass) <= 0 or np.min(squared) < 0:
        raise ValueError("Invalid tracer integral or squared norm")
    table = np.column_stack(
        (
            times,
            mass,
            100 * (mass / mass[0]),
            np.sqrt(squared),
            flux,
            values.min(axis=1),
            values.max(axis=1),
        )
    )
    if not np.isfinite(table).all():
        raise ValueError("Non-finite measurement")
    return table


def extract(folder, output):
    """Validate the initial pulses, absorbing wall and measures, then pack the fields."""
    points, cells, times, values = read_fields(folder / "export/Export.case")
    dim = cells.shape[1] - 1
    xyz = points[:, :dim].astype(float)
    np.testing.assert_allclose(xyz.min(axis=0), -1)
    np.testing.assert_allclose(xyz.max(axis=0), 1)
    np.testing.assert_allclose(values[0], pulses(xyz), rtol=0, atol=2e-6)
    wall = xyz[:, -1] == -1
    np.testing.assert_allclose(values[:, wall], 0, atol=1e-8)
    rows = history(times, values, folder / "values.csv")
    meta = {
        "dimension": dim,
        "nodes": len(points),
        "cells": len(cells),
        "columns": COLUMNS,
        "history": rows.tolist(),
    }
    output.mkdir(exist_ok=True, parents=True)
    with (output / "history.csv").open("w", newline="") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(COLUMNS)
        writer.writerows(rows.tolist())
    with ZipFile(output / "fields.zip", "w") as archive:
        for name, raw in (
            ("meta.json", json.dumps(meta, allow_nan=False).encode()),
            ("xyz.f32", points.tobytes()),
            ("cells.u32", cells.tobytes()),
            ("fields.f32", values.tobytes()),
        ):
            archive.writestr(ZipInfo(name), raw, ZIP_DEFLATED)
    print(dim, "dimensions,", len(times), "frames,", len(points), "vertices")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "folder", type=Path, help="directory with export/ and values.csv"
    )
    parser.add_argument(
        "output", type=Path, help="directory for the CSV and fields ZIP"
    )
    args = parser.parse_args()
    extract(args.folder, args.output)
