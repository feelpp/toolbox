# SPDX-FileCopyrightText: 2026 University of Strasbourg
# SPDX-License-Identifier: GPL-3.0-only
"""Draw the unmodified P1 field and its vertical section for a skew transport run."""

import argparse
from pathlib import Path

import matplotlib.pyplot as plt
from skew_profile import measure, read_case


def plot(folder, title, output):
    """Use a fixed map scale for comparisons and an unrestricted profile scale."""
    xy, cells, u = read_case(folder / "export/Export.case")
    metrics, profile = measure(folder)
    fig, (field, cut) = plt.subplots(1, 2, figsize=(9.4, 4.7), layout="constrained")
    fig.suptitle(title, fontweight="bold", color="#163552")
    image = field.tripcolor(
        *xy.T, cells, u, shading="gouraud", vmin=0, vmax=1, cmap="viridis"
    )
    field.set(aspect="equal", xlabel="x", ylabel="y", title="Transported scalar u")
    field.axvline(0.5, color="white", ls="--", lw=1.5)
    field.plot([0, 0.8], [0.2, 1], color="#cc4938", ls=":", lw=1.5)
    field.set(xlim=(0, 1), ylim=(0, 1))
    fig.colorbar(image, ax=field, extend="both", shrink=0.8)
    cut.axhspan(0, 1, color="#e7f2ef")
    cut.axvline(0.7, color="#cc4938", ls=":", label="Pure transport")
    cut.plot(*profile.T, lw=1.8, color="#104880", label="P1 solution")
    cut.set(xlabel="y", ylabel="u", title="Vertical cut at x = 0.5", xlim=(0, 1))
    cut.grid(alpha=0.2)
    cut.legend(loc="lower center", bbox_to_anchor=(0.5, -0.3), ncol=2, frameon=False)
    cut.set_box_aspect(0.95)
    field.text(
        0.5,
        -0.23,
        f"Full field range   {metrics['minimum']:.4g} to {metrics['maximum']:.5g}",
        ha="center",
        transform=field.transAxes,
    )
    fig.savefig(output, dpi=160, bbox_inches="tight", pad_inches=0.15)
    plt.close(fig)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--title", default="Oblique advection")
    args = parser.parse_args()
    plot(args.folder, args.title, args.output)
