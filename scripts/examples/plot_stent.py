# SPDX-FileCopyrightText: 2026 University of Strasbourg
# SPDX-License-Identifier: GPL-3.0-only
"""Render the lumen map and compare two transient stent studies from their CSV files."""

from argparse import ArgumentParser
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory

from plot_conduction import COLD, FLOW, HOT, INK, MUTED, arrow, panel, text

HEAT = Path(__file__).resolve().parents[2] / "toolboxes/modules/heat"
ASSETS = HEAT / "attachments/stent"


def lumen():
    """Axial section with the true 9:2 length-to-diameter ratio."""
    from matplotlib.patches import Rectangle

    fig, ax = panel(
        "Heat   /   Prescribed flow",
        "Tracer enters through a 6 mm band",
        "The wall outside the band has zero diffusive flux.",
    )
    ax.add_patch(Rectangle((0.5, 1.35), 9, 2, facecolor="#F1F7FB", edgecolor="none"))
    ax.add_patch(Rectangle((0.5, 3.15), 9, 0.2, facecolor="#D2EAE2", edgecolor="none"))
    for y, sign in ((1.35, 1), (3.35, -1)):
        ax.plot([0.5, 9.5], [y, y], color=INK, lw=2, solid_capstyle="butt")
        ax.plot([2, 8], [y, y], color=HOT, lw=5, solid_capstyle="butt")
        for z in (2.35, 3.675, 5, 6.325, 7.65):
            arrow(ax, (z, y + 0.09 * sign), (z, y + 0.54 * sign), HOT, lw=1.6)
    for r in (-0.72, -0.36, 0, 0.36, 0.72):
        arrow(ax, (0.5, 2.35 + r), (0.5 + 1.35 * (1 - r * r), 2.35 + r), COLD, lw=1.4)
    text(ax, 5, 2.35, "Axial flow", COLD, size=11)
    arrow(ax, (6.15, 2.35), (8.75, 2.35), COLD, lw=1.8)
    text(ax, 5, 4.52, "Drug released into the fluid", HOT, size=12)
    text(ax, 0.5, 3.92, "Inflow", COLD, align="left", size=11)
    text(ax, 9.5, 3.92, "Outflow", COLD, align="right", size=11)
    text(ax, 5, 3.92, "Viewer strip  ·  200 µm", FLOW, size=11)
    for z, label in ((0.5, "0"), (2, "1.5"), (8, "7.5"), (9.5, "9")):
        ax.plot([z, z], [1.05, 1.25], lw=1, color=MUTED)
        text(ax, z, 0.77, label, MUTED, size=11)
    text(ax, 5, 0.77, "Position z (mm)", MUTED, size=11)
    return fig


def radial():
    from compare_stent import rows
    from matplotlib.figure import Figure

    data = rows(ASSETS / "radial.csv")
    x = [r["depth_um"] for r in data]
    reference = [r["plane_umol_m3"] for r in data]
    fig = Figure(figsize=(4.65, 5.6), layout="constrained")
    top, bottom = fig.subplots(2, 1, sharex=True)
    for ax in (top, bottom):
        ax.spines[["top", "right", "left"]].set_visible(False)
        ax.tick_params(pad=5, length=0, labelsize=11, colors=MUTED)
        ax.grid(axis="y", color="#dce6eb")
        ax.set_axisbelow(True)
        ax.margins(x=0.01)
        ax.set_xticks([0, 2, 4, 6, 8])
    top.set_title(
        "Concentration at 5 ms (µmol/m³)", loc="left", fontsize=12, weight="bold"
    )
    top.plot(
        x, reference, "o", color=INK, ms=3.5, markevery=8, zorder=5, label="Plane wall"
    )
    bottom.axhline(0, color=INK, lw=1)
    for key, label, tint, fmt in [
        ("c18_umol_m3", "18 layers", "#006e85", "-"),
        ("c22_umol_m3", "22 layers", "#b74716", "--"),
    ]:
        values = [r[key] for r in data]
        top.plot(x, values, fmt, color=tint, lw=2.2, label=label)
        bottom.plot(
            x,
            [a - b for a, b in zip(values, reference, strict=True)],
            fmt,
            color=tint,
            lw=2.2,
        )
    top.legend(frameon=False, loc="upper right", fontsize=11)
    bottom.set_title(
        "Difference from plane wall (µmol/m³)", loc="left", fontsize=12, weight="bold"
    )
    bottom.set_xlabel("Distance from the wall (µm)", fontsize=11)
    return fig


def render(folder, setup_only=False):
    import matplotlib as mpl

    folder.mkdir(parents=True, exist_ok=True)
    with mpl.rc_context(
        {
            "svg.fonttype": "none",
            "svg.hashsalt": "conduction",
            "font.family": ["DejaVu Sans", "sans-serif"],
            "font.sans-serif": ["DejaVu Sans", "Arial"],
            "text.color": INK,
        }
    ):
        draws = [lumen] if setup_only else [lumen, radial]
        for draw in draws:
            stream = BytesIO()
            draw().savefig(stream, format="svg", metadata={"Date": None})
            data = stream.getvalue().replace(b"'Arial';", b"'Arial', sans-serif;")
            (folder / f"stent-{draw.__name__}.svg").write_bytes(
                b"\n".join(line.rstrip() for line in data.splitlines()) + b"\n"
            )
    if setup_only:
        return
    import csv

    from feelpp.results.panels import plot_panels
    from plot_heat_history import panel as traces

    plot_panels(
        ASSETS,
        [
            traces(
                "stent-layer-fine",
                "Release and storage (pmol)",
                ("release_mesh_pmol", "Released"),
                ("inventory_pmol", "Stored"),
            ),
            traces(
                "sensitivity",
                "Advective outflow (pmol/s)",
                ("advection_18", "18 layers"),
                ("advection_22", "22 layers"),
            )
            | {"zero": True},
        ],
        folder / "stent-balance.svg",
    )
    plot_panels(
        ASSETS,
        [
            traces(
                "sensitivity",
                "Undershoot (% of peak)",
                ("undershoot_18", "18 layers"),
                ("undershoot_22", "22 layers"),
            ),
            traces(
                "sensitivity",
                "Negative fraction of stock (%)",
                ("negative_18", "18 layers"),
                ("negative_22", "22 layers"),
            ),
        ],
        folder / "stent-layers.svg",
    )
    # The full-scale outflow panel hides the early oscillation around zero.
    # Restrict the first panel only. Neither trace is smoothed or clipped.
    with TemporaryDirectory() as temp:
        data = Path(temp)
        source = ASSETS / "sensitivity.csv"
        (data / "all.csv").write_bytes(source.read_bytes())
        with (
            source.open(newline="") as stream,
            (data / "early.csv").open("w", newline="") as out,
        ):
            reader = csv.DictReader(stream)
            writer = csv.DictWriter(out, fieldnames=reader.fieldnames)
            writer.writeheader()
            writer.writerows(r for r in reader if float(r["time_s"]) <= 0.125)
        plot_panels(
            data,
            [
                traces(
                    "early",
                    "Early outflow (pmol/s)",
                    ("advection_18", "18 layers"),
                    ("advection_22", "22 layers"),
                )
                | {"zero": True},
                traces(
                    "all",
                    "Outlet at 5 µm depth (µmol/m³)",
                    ("near_wall_18", "18 layers"),
                    ("near_wall_22", "22 layers"),
                )
                | {"zero": True},
            ],
            folder / "stent-outlet.svg",
        )


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--setup-only", action="store_true")
    args = parser.parse_args()
    images = HEAT / "images"
    if not args.check:
        render(images, args.setup_only)
        return
    with TemporaryDirectory() as work:
        render(Path(work), args.setup_only)
        for plot in Path(work).glob("*.svg"):
            if plot.read_bytes() != (images / plot.name).read_bytes():
                raise SystemExit(f"Regenerate {plot.name}")


if __name__ == "__main__":
    main()
