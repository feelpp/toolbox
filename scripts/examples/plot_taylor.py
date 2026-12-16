# SPDX-FileCopyrightText: 2026 University of Strasbourg
# SPDX-License-Identifier: GPL-3.0-only
"""Plot matched-time tracer snapshots from one run or the three Péclet numbers."""

import argparse
import json
from pathlib import Path
from zipfile import ZipFile

import matplotlib as mpl
import matplotlib.pyplot as plt
import numpy as np
from matplotlib import tri


def section(points, cells, fields):
    """Cut the tetrahedra on x = y, through the centers of all three pulses."""
    from vtkmodules.util.numpy_support import (
        numpy_to_vtk,
        numpy_to_vtkIdTypeArray,
        vtk_to_numpy,
    )
    from vtkmodules.vtkCommonCore import vtkPoints
    from vtkmodules.vtkCommonDataModel import (
        VTK_TETRA,
        vtkCellArray,
        vtkPlane,
        vtkUnstructuredGrid,
    )
    from vtkmodules.vtkFiltersCore import vtkCutter

    coords = vtkPoints()
    coords.SetData(numpy_to_vtk(points, deep=True))
    tets = vtkCellArray()
    tets.SetData(4, numpy_to_vtkIdTypeArray(cells.ravel().astype(np.int64), deep=True))
    mesh = vtkUnstructuredGrid()
    mesh.SetPoints(coords)
    mesh.SetCells(VTK_TETRA, tets)
    mesh.GetPointData().SetScalars(numpy_to_vtk(fields.T.copy(), deep=True))
    plane = vtkPlane()
    plane.SetNormal(1, -1, 0)
    cutter = vtkCutter()
    cutter.SetInputData(mesh)
    cutter.SetCutFunction(plane)
    cutter.Update()
    cut = cutter.GetOutput()
    xyz = vtk_to_numpy(cut.GetPoints().GetData()).astype(float)
    uv = np.column_stack(((xyz[:, 0] + xyz[:, 1]) / np.sqrt(2), xyz[:, 2]))
    values = vtk_to_numpy(cut.GetPointData().GetScalars()).T.copy()
    faces = vtk_to_numpy(cut.GetPolys().GetConnectivityArray()).reshape(-1, 3).copy()
    # Ignore intersections that only touch an edge or a vertex of the plane.
    area = np.abs(np.linalg.det(uv[faces[:, 1:]] - uv[faces[:, :1]])) / 2
    np.testing.assert_allclose(area.sum(), 4 * np.sqrt(2))
    return tri.Triangulation(*uv.T, faces[area > 1e-12]), values


def load(path):
    """Select the four times shown in the original comparison, or a startup window."""
    with ZipFile(path) as archive:
        meta = json.loads(archive.read("meta.json"))
        points = np.frombuffer(archive.read("xyz.f32"), "<f4").reshape(-1, 3)
        width = meta["dimension"] + 1
        cells = np.frombuffer(archive.read("cells.u32"), "<u4").reshape(-1, width)
        series = np.frombuffer(archive.read("fields.f32"), "<f4").reshape(
            -1, len(points)
        )
    times = np.array(meta["history"])[:, 0]
    selected = [0.2, 0.8, 1.4, 2.0] if times[-1] >= 2 else [0.05, 0.1, 0.15, 0.2]
    ids = np.abs(times[:, None] - selected).argmin(axis=0)
    np.testing.assert_allclose(times[ids], selected)
    if width == 4:
        mesh, values = section(points, cells, series[ids])
    else:
        mesh, values = tri.Triangulation(*points[:, :2].T, cells), series[ids]
    return selected, mesh, values


def plot(inputs, output, dim):
    """Share one concentration scale per column across all rows in a figure."""
    rows = [load(path) for _, path in inputs]
    times = rows[0][0]
    if any(t != times for t, _, _ in rows):
        raise ValueError("Runs must cover the same requested times")
    nr = len(rows)
    fig, axes = plt.subplots(
        nr,
        4,
        figsize=(12, (2.7 if dim == 2 else 2) * nr + 1.35),
        squeeze=False,
        layout="constrained",
    )
    fig.set_constrained_layout_pads(w_pad=0.075, h_pad=0.07)
    plane = "square" if dim == 2 else "cube, vertical section at x = y"
    fig.suptitle(
        f"Tracer concentration  /  {plane}", fontsize=15, color="#18324a", weight="bold"
    )
    for j, t in enumerate(times):
        axes[0, j].set_title(f"t = {t:g}", color="#32536c")
        lower = min(0, min(v[j].min() for _, _, v in rows))
        upper = max(v[j].max() for _, _, v in rows)
        norm = mpl.colors.Normalize(0 if lower > -1e-8 else lower, upper)
        for i, ((pe, _), (_, mesh, values)) in enumerate(
            zip(inputs, rows, strict=True)
        ):
            ax = axes[i, j]
            art = ax.tripcolor(
                mesh, values[j], shading="gouraud", norm=norm, cmap="viridis"
            )
            levels = np.linspace(0, upper, 9)[1:-1]
            ax.tricontour(
                mesh,
                values[j],
                levels=levels,
                colors="white",
                linewidths=0.45,
                alpha=0.62,
            )
            ax.set_aspect("equal")
            ax.set_xticks([])
            ax.set_yticks([])
            if j == 0:
                ax.set_ylabel(f"Pe = {pe}", color="#18324a", weight="bold", labelpad=10)
        bar = fig.colorbar(
            art, ax=axes[:, j], orientation="horizontal", pad=0.025, aspect=32
        )
        bar.set_ticks([norm.vmin, (upper + norm.vmin) / 2, upper])
        bar.set_ticklabels([f"{v:.3g}" for v in bar.get_ticks()])
        bar.ax.tick_params(labelsize=9, length=0, colors="#32536c")
    fig.savefig(output, dpi=154, metadata={"Software": "Matplotlib"})
    plt.close(fig)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dimension", type=int, choices=[2, 3])
    parser.add_argument("output", type=Path)
    parser.add_argument(
        "--run", nargs=2, action="append", required=True, metavar=("PE", "ZIP")
    )
    args = parser.parse_args()
    plot(args.run, args.output, args.dimension)
