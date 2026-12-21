# SPDX-FileContributor: Christophe Prud'homme <christophe.prudhomme@feelpp.org>
# SPDX-FileCopyrightText: 2026 University of Strasbourg
# SPDX-License-Identifier: GPL-3.0-only

"""Redraw the four study figures from the public CSV tables with Matplotlib."""

import csv
from pathlib import Path

import matplotlib as mpl
import matplotlib.pyplot as plt
from matplotlib.ticker import MaxNLocator

MODULES = Path(__file__).resolve().parents[2] / "toolboxes/modules"
INK, BLUE, ORANGE = "#15374d", "#006e85", "#b74716"


def rows(module, study, name):
    with (MODULES / module / "attachments" / study / name).open(encoding="utf-8") as stream:
        return list(csv.DictReader(stream))


def column(data, name):
    return [float(r[name]) for r in data]


def panels():
    fig, axes = plt.subplots(2, 1, figsize=(4.65, 5.95), layout="constrained")
    for ax in axes:
        ax.grid(axis="y", color="#dce6eb")
        ax.set_axisbelow(True)
        ax.margins(x=0.025, y=0.1)
        ax.yaxis.set_major_locator(MaxNLocator(4))
        ax.tick_params(length=0, pad=5)
    return fig, axes


def captions(ax, title, xlabel):
    ax.set_title(title, loc="left", fontsize=12, fontweight="bold", pad=9)
    ax.set_xlabel(xlabel, labelpad=5)
    if ax.get_legend_handles_labels()[1]:
        ax.legend(frameon=False, loc="upper right", ncols=2, fontsize=10.5, handlelength=1.6,
                  columnspacing=1.1, borderaxespad=0)
        bottom, top = ax.get_ylim()
        ax.set_ylim(bottom, top + 0.2 * (top - bottom))


def save(fig, module, study):
    path = MODULES / module / "images" / (study + "-profiles.svg")
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, metadata={"Date": None, "Creator": "Feel++"})
    # Matplotlib leaves a space before each line break in SVG path commands.
    lines = path.read_text(encoding="utf-8").splitlines()
    path.write_text("".join(line.rstrip() + "\n" for line in lines), encoding="utf-8")
    plt.close(fig)


def electric():
    data = rows("electric", "quarterturn", "electric-quarter-turn.csv")
    fig, (a, b) = panels()
    angle = [90 * q for q in column(data, "position")]
    a.axhline(0, color=INK, linewidth=1)
    a.plot(angle, column(data, "error_uV"), color=BLUE)
    a.set_xticks(range(0, 91, 15))
    captions(a, "Potential error at r = 1.5 m  (µV)", "Angle from the vertical (degrees)")
    radius = column(data, "radius_m")
    b.plot(radius, column(data, "field_V_m"), color=BLUE, label="Cell samples")
    b.plot(radius, column(data, "exact_V_m"), "--", color=ORANGE, label="Exact")
    captions(b, "Field magnitude at 45° (V/m)", "Radius (m)")
    save(fig, "electric", "quarterturn")


def plate():
    data = rows("heat", "thermo2d", "heat-thermo2d.csv")
    fig, (a, b) = panels()
    times = column(data, "time")
    for ax, col, title, color in [
        (a, "probe_K", "Probe A  (K)", BLUE),
        (b, "robin_W_m", "Outward heat rate (W/m)", ORANGE),
    ]:
        values = column(data, col)
        ax.plot(times, values, color=color)
        i = values.index(max(values))
        ax.scatter(times[i], values[i], color=color, s=42, zorder=3)
        ax.text(0.42, 0.13, f"Peak at {times[i]:g} s", transform=ax.transAxes, color=color)
        captions(ax, title, "Time (s)")
        ax.set_xticks([0, 2, 4, 6, 8, 9.975], ["0", "2", "4", "6", "8", "9.975"])
    save(fig, "heat", "thermo2d")


def heating():
    data = rows("thermoelectric", "joule-heating", "materials.csv")
    fig, (a, b) = panels()
    names = [r["region"] for r in data]
    for ax in [a, b]:
        ax.margins(y=0.08)
        ax.grid(False)
        ax.grid(axis="x", color="#dce6eb")
        ax.xaxis.set_major_locator(MaxNLocator(4))
    loss = [x / 1e6 for x in column(data, "power_W_m")]
    bars = a.barh(names, loss, color=BLUE, height=0.54)
    a.bar_label(bars, labels=[f"{v:.3f}" if v else "0" for v in loss], padding=3)
    a.set_yticks(range(len(names)), names)
    a.invert_yaxis()
    a.set_xlim(0, 3.9)
    captions(a, "Integrated Joule loss  (MW/m)", "")
    low = column(data, "T_min_K")
    high = column(data, "T_max_K")
    b.hlines(names, low, high, color=ORANGE, linewidth=6)
    b.scatter(high, names, color=ORANGE, s=36)
    b.scatter(low, names, facecolor="white", edgecolor=ORANGE, s=36)
    b.set_yticks(range(len(names)), names)
    b.invert_yaxis()
    b.set_xlim(-50, 1510)
    captions(b, "Nodal temperature range (K)", "")
    save(fig, "thermoelectric", "joule-heating")


def cavity():
    data = rows("heatfluid", "naturalconvection", "heatfluid-cavity.csv")
    walls = rows("heatfluid", "naturalconvection", "walls.csv")
    fig, (a, b) = panels()
    a.axhline(0, color=INK, linewidth=1)
    x = column(data, "position")
    a.plot(x, column(data, "ux"), color=BLUE, label="Horizontal vs y")
    a.plot(x, column(data, "uy"), "--", color=ORANGE, label="Vertical vs x")
    captions(a, "Centreline velocities (dimensionless)", "Height y or position x")
    for wall, sign, color, label in [
        ("hot", 1, BLUE, "Hot"),
        ("cold", -1, ORANGE, "Cold"),
    ]:
        edges = [r for r in walls if r["wall"] == wall]
        rates = [sign * v for v in column(edges, "normal_gradient")]
        y = column(edges, "y0") + [float(edges[-1]["y1"])]
        b.stairs(rates, y, baseline=None, color=color, label=label)
    captions(b, "Wall heat transfer (left to right)", "Height y")
    save(fig, "heatfluid", "naturalconvection")


if __name__ == "__main__":
    mpl.rcParams.update({
        "svg.fonttype": "none", "svg.hashsalt": "physics", "font.family": ["DejaVu Sans", "sans-serif"],
        "font.size": 11.5, "axes.spines.top": False, "axes.spines.right": False,
        "axes.spines.left": False, "axes.edgecolor": "#a7bdc8", "text.color": INK,
        "axes.labelcolor": INK, "xtick.color": INK, "ytick.color": INK, "lines.linewidth": 2,
    })
    for draw in [electric, plate, heating, cavity]:
        draw()
