# SPDX-FileCopyrightText: 2026 University of Strasbourg
# SPDX-License-Identifier: GPL-3.0-only

"""Compare physical rates and absolute errors on two meshes of each bridge."""

import csv
from pathlib import Path

import matplotlib as mpl
from matplotlib.figure import Figure
from matplotlib.lines import Line2D
from matplotlib.patches import Patch
from matplotlib.ticker import MaxNLocator

HEAT = Path(__file__).resolve().parents[2] / "toolboxes/modules/heat"
INK, COOL, HOT, BAND = "#13354B", "#155B9E", "#C5441A", "#DBF1EB"


def plot(case, data, target):
    """Match both flux measurements to each reference by physical surface."""
    with data.open(newline="") as stream:
        rates = [r for r in csv.DictReader(stream) if r["unit"].startswith("W") and r["absolute_limit"]]
    walls = {
        2: {"bottom": "Bottom"},
        3: {"alpha": "Alpha", "beta": "Beta", "gamma": "Gamma"},
        4: {"Exterior_wall": "Exterior"},
    }[case]
    fig = Figure(figsize=(5.5, 0.6 + 2.45 * len(walls)))
    axes = fig.subplots(len(walls), 2, squeeze=False)
    fig.subplots_adjust(left=0.135, right=0.98, bottom=0.43 / fig.get_figheight(),
                        top=1 - 0.91 / fig.get_figheight(), wspace=0.47, hspace=0.68)
    handles = [
        Line2D([], [], color=COOL, marker="o", label="Gradient"),
        Line2D([], [], color=HOT, marker="s", label="Film"),
        Patch(facecolor=BAND, label="ISO interval"),
    ]
    fig.legend(handles=handles, loc="upper center", ncols=3, frameon=False, handlelength=1.5)
    for (marker, title), pair in zip(walls.items(), axes, strict=True):
        direct = [r for r in rates if r["quantity"] == f"Normal_Heat_Flux_{marker}"]
        film = [r for r in rates if r["quantity"].endswith(f"_{marker}_integrate")]
        ticks = [r["spacing"] for r in direct]
        if len(ticks) != 2 or [r["spacing"] for r in film] != ticks:
            raise ValueError(f"Missing measurements on {marker}")
        magnitude = float(direct[0]["target"])
        limit = float(direct[0]["absolute_limit"])
        unit = direct[0]["unit"]
        if any(float(r["target"]) != magnitude or float(r["absolute_limit"]) != limit for r in direct + film):
            raise ValueError("Reference values differ between the measurements")
        for ax, error in zip(pair, (False, True), strict=True):
            lower, upper = (0, limit) if error else (magnitude - limit, magnitude + limit)
            ax.axhspan(lower, upper, color=BAND, zorder=-1)
            ax.axhline(limit if error else magnitude, color=INK, ls="--", lw=1.2)
            ax.set_title(f"Abs. error ({unit})" if error else f"{title} ({unit})", loc="left", weight="bold")
            for rows, dx, color, shape in ((direct, -0.035, COOL, "o"), (film, 0.035, HOT, "s")):
                values = [abs(float(r["difference"])) if error else float(r["value"]) for r in rows]
                ax.plot([dx, 1 + dx], values, color=color, marker=shape, lw=2, ms=6)
            ax.set_xticks([0, 1], ticks)
            ax.yaxis.set_major_locator(MaxNLocator(4))
            ax.spines[:].set_visible(False)
            ax.margins(x=0.23, y=0.08)
            if error:
                ax.set_ylim(bottom=0)
            ax.tick_params(pad=4, length=0)
    fig.savefig(target, format="svg", metadata={"Date": None, "Creator": "Feel++"})
    lines = target.read_text().splitlines()
    target.write_text("".join(line.rstrip() + "\n" for line in lines))


if __name__ == "__main__":
    with mpl.rc_context({
        "svg.fonttype": "none",
        "svg.hashsalt": "heat-bridges",
        "font.size": 11,
        "text.color": INK,
        "xtick.color": INK,
        "ytick.color": INK,
    }):
        for number in (2, 3, 4):
            plot(
                number,
                HEAT / f"attachments/ISO_10211_2007/bridge-{number}.csv",
                HEAT / f"images/bridge-{number}-rates.svg",
            )
