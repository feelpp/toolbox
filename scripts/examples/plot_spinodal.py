# SPDX-FileCopyrightText: 2026 University of Strasbourg
# SPDX-License-Identifier: GPL-3.0-only
"""Plot the order parameter on a square or a nodal plane of the layered cube."""

import argparse
import json
from itertools import combinations
from pathlib import Path
from zipfile import ZipFile

import matplotlib.pyplot as plt
import numpy as np
from matplotlib.colors import LinearSegmentedColormap

COLORS = [
    "#112960",
    "#2967aa",
    "#6caacb",
    "#e2f1e8",
    "#ffe193",
    "#ed844e",
    "#ad243b",
    "#630e36",
]


def middle_section(points, cells):
    """Use only the actual tetrahedral faces on the middle plane, counted once."""
    faces = np.vstack([cells[:, ids] for ids in combinations(range(4), 3)])
    plane = faces[(points[faces, 2] == 0.5).all(axis=1)]
    triangles, count = np.unique(np.sort(plane, axis=1), return_counts=True, axis=0)
    if not len(triangles) or not np.all(count == 2):
        raise ValueError("Expected a complete interior plane at z = 0.5")
    return triangles


def plot(source, output):
    """Compare recorded states without changing the color interval over time."""
    with ZipFile(source) as archive:
        meta = json.loads(archive.read("meta.json"))
        dim, n = meta["dimension"], meta["nodes"]
        xyz = np.frombuffer(archive.read("xyz.f32"), "<f4").reshape(n, 3)
        cells = np.frombuffer(archive.read("cells.u32"), "<u4").reshape(-1, dim + 1)
        fields = np.frombuffer(archive.read("fields.f32"), "<f4").reshape(-1, 2, n)
    if dim == 3:
        cells = middle_section(xyz, cells)
    used, remap = np.unique(cells.ravel(), return_inverse=True)
    triangles = remap.reshape(-1, 3)
    frame_ids = (10, 30, len(fields) - 1) if dim == 2 else (15, 30, len(fields) - 1)
    fig, axes = plt.subplots(1, 3, figsize=(11.5, 4.65))
    fig.subplots_adjust(left=0.024, right=0.976, bottom=0.2, top=0.88, wspace=0.075)
    cmap = LinearSegmentedColormap.from_list("mixture", COLORS)
    for ax, i in zip(axes, frame_ids, strict=True):
        image = ax.tricontourf(
            xyz[used, 0],
            xyz[used, 1],
            triangles,
            fields[i, 0, used],
            levels=np.linspace(-0.1, 1.1, 121),
            cmap=cmap,
        )
        ax.set(aspect="equal", xlim=(0, 1), ylim=(0, 1))
        ax.axis("off")
        t = meta["history"][i][0]
        ax.set_title(f"t = {t:.8f}".rstrip("0"), color="#15344d", weight="bold", pad=10)
    legend = fig.colorbar(
        image,
        cax=fig.add_axes([0.17, 0.105, 0.66, 0.028]),
        orientation="horizontal",
        ticks=[-0.1, 0, 0.25, 0.5, 0.75, 1, 1.1],
    )
    legend.outline.set_visible(False)
    legend.ax.tick_params(length=0, colors="#274760")
    title = "Unit square" if dim == 2 else "Unit cube at z = 0.5"
    legend.set_label(f"{title}     ·     Order parameter c", color="#15344d")
    fig.savefig(output, dpi=154)
    plt.close(fig)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("fields", type=Path)
    parser.add_argument("png", type=Path)
    args = parser.parse_args()
    plot(args.fields, args.png)
