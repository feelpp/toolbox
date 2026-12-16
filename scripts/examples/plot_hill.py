# SPDX-FileCopyrightText: 2026 University of Strasbourg
# SPDX-License-Identifier: GPL-3.0-only
"""Plot a rotation at four recorded times, retaining all three traces per triangle."""

import argparse
import json
from pathlib import Path
from zipfile import ZipFile

import matplotlib as mpl
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.tri import Triangulation

from hill_series import gaussian


def plot(path, output):
    """Show the DG hill, signed corner errors, mass change and L2 error."""
    with ZipFile(path) as archive:
        meta = json.loads(archive.read("meta.json"))
        xy = np.frombuffer(archive.read("xy.f32"), "<f4").reshape(-1, 2)
        cells = np.frombuffer(archive.read("cells.u32"), "<u4")
        states = np.frombuffer(archive.read("fields.f32"), "<f4")
    history = np.asarray(meta["history"])
    fields = states.reshape(len(history), len(cells))
    points = xy[cells].astype(float)
    tris = np.arange(len(points)).reshape(-1, 3)
    mesh = Triangulation(*points.T, triangles=tris)
    indices = [0, 39, 79, len(history) - 1]
    if len(history) != 158 or abs(history[-1, 0] - 6.28) > 1e-10:
        raise ValueError("Expected 158 frames through t = 6.28")

    fig = plt.figure(figsize=(12, 8.1), layout="constrained")
    grid = fig.add_gridspec(3, 4, height_ratios=(1, 1, 0.68), hspace=0.07)
    dark, teal = "#142e51", "#007570"
    fig.suptitle(
        f"Rotating Gaussian hill   /   {meta['cells']:,} triangles",
        color=dark,
        weight="bold",
        fontsize=16,
    )
    for row in (0, 1):
        radius = meta["corner_error"]
        norm = (
            mpl.colors.Normalize(-radius, radius)
            if row
            else mpl.colors.Normalize(
                min(0, history[:, 8].min()), max(1, history[:, 3].max())
            )
        )
        group = []
        for j, i in enumerate(indices):
            t = history[i, 0]
            ax = fig.add_subplot(grid[row, j])
            group.append(ax)
            ax.set_aspect("equal")
            ax.set_axis_off()
            ax.set(xlim=(-1.025, 1.025), ylim=(-1.025, 1.025))
            if not row:
                ax.set_title(f"t = {t:g}", color=dark, weight="bold", fontsize=12)
            field = fields[i] - gaussian(points, t) if row else fields[i]
            ax.tripcolor(
                mesh,
                field,
                shading="gouraud",
                cmap="RdBu_r" if row else "viridis",
                norm=norm,
            )
            ax.add_patch(plt.Circle((0, 0), 1, fill=False, lw=0.6, color="#bccddd"))
            if not row:
                ax.add_patch(
                    plt.Circle(
                        (0, 0), 0.3 * np.sqrt(2), fill=False, ls="--", lw=1, color="w"
                    )
                )
                ax.scatter(
                    *history[i, 9:11], s=34, facecolors=dark, edgecolors="w", zorder=3
                )
        scale = fig.colorbar(
            mpl.cm.ScalarMappable(norm=norm, cmap="RdBu_r" if row else "viridis"),
            ax=group,
            shrink=0.84,
            pad=0.01,
        )
        scale.outline.set_visible(False)
        scale.set_label("Computed − exact" if row else "Computed value", color=dark)
        scale.ax.tick_params(labelsize=9)

    for j, (column, title) in enumerate([(7, "L² error"), (2, "Mass change (%)")]):
        ax = fig.add_subplot(grid[2, 2 * j : 2 * j + 2])
        ax.set_title(title, loc="left", fontsize=12, color=dark, weight="bold")
        ax.spines[["top", "right", "left"]].set_visible(False)
        ax.spines["bottom"].set_color("#cddbe7")
        ax.grid(axis="y", color="#deebf2", lw=0.9)
        ax.set_axisbelow(True)
        ax.set(xlim=(0, 6.28), xlabel="Time")
        ax.tick_params(length=0, pad=6, labelsize=9, colors=dark)
        ax.set_xticks([0, 1.56, 3.16, 4.72, 6.28])
        ax.plot(history[:, 0], history[:, column], color=teal, lw=2)
        ax.scatter(
            history[indices, 0],
            history[indices, column],
            color=dark,
            s=22,
            clip_on=False,
            zorder=3,
        )
    fig.savefig(output, dpi=150, metadata={"Software": "Matplotlib"})
    plt.close(fig)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("fields", type=Path)
    parser.add_argument("figure", type=Path)
    args = parser.parse_args()
    plot(args.fields, args.figure)
