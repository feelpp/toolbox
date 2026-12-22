# SPDX-FileContributor: Christophe Prud'homme <christophe.prudhomme@feelpp.org>
# SPDX-FileCopyrightText: 2026 University of Strasbourg
# SPDX-License-Identifier: GPL-3.0-only

"""Draw analytical examples, boundary maps and measured conduction comparisons offline."""

import argparse
import csv
from io import BytesIO
from pathlib import Path

import matplotlib as mpl
import numpy as np
from matplotlib.figure import Figure
from matplotlib.patches import Circle, Rectangle, Wedge

MODULES = Path(__file__).resolve().parents[2] / "toolboxes/modules"
INK, MUTED = "#13354B", "#48657A"
HOT, COLD, FLOW, RAD = "#C5441A", "#155B9E", "#007962", "#744597"
STEFAN = 5.670374419e-8


def radiation(t):
    """Net radiation to large surroundings at 300 K, per square metre."""
    return 0.8 * STEFAN * (t**4 - 300.0**4)


def loss(t):
    return 5 * (t - 300) + radiation(t)


def surface_temperature():
    left, right = 300.0, 360.0
    for _ in range(50):
        mid = (left + right) / 2
        if 10 * (360 - mid) > loss(mid):
            left = mid
        else:
            right = mid
    return mid


def panel(label, heading, note, chart=False):
    fig = Figure(figsize=(5.5, 3.8))
    fig.text(0.045, 0.925, label.upper(), color=FLOW, size=10, weight="bold")
    fig.text(0.045, 0.842, heading, color=INK, size=16, weight="bold")
    fig.text(0.045, 0.043, note, color=MUTED, size=11)
    if chart:
        ax = fig.add_axes((0.145, 0.218, 0.79, 0.52))
        ax.grid(axis="y", color="#D9E5EB")
        ax.set_axisbelow(True)
        ax.tick_params(length=0, pad=5, labelsize=10, colors=MUTED)
        ax.spines[:].set_visible(False)
    else:
        ax = fig.add_axes((0.03, 0.105, 0.94, 0.71), xlim=(0, 10), ylim=(0, 5))
        ax.set_aspect("equal")
        ax.set_axis_off()
    return fig, ax


def text(ax, x, y, s, color=INK, align="center", size=12):
    ax.text(x, y, s, color=color, size=size, ha=align, va="center", weight="normal")


def arrow(ax, start, end, color=FLOW, lw=2):
    ax.annotate(
        "",
        xy=end,
        xytext=start,
        arrowprops={
            "arrowstyle": "-|>",
            "color": color,
            "lw": lw,
            "mutation_scale": 14,
            "shrinkA": 0,
            "shrinkB": 0,
        },
    )


def bend():
    fig, ax = panel(
        "Electric   /   Boundary map",
        "Current follows the bend",
        "Current flows from V1 to V0. Both arcs are insulated.",
    )
    x, y = 3.25, 0.64
    for i in range(45):
        color = mpl.colormaps["RdBu"](0.26 + 0.48 * i / 44)
        ax.add_patch(Wedge((x, y), 3.85, 2 * i, 2 * i + 2, width=1.925, fc=color, ec=color, lw=0.65))
    ax.add_patch(Wedge((x, y), 3.85, 0, 90, width=1.925, fc="none", ec=INK, lw=1.25))
    for r in (2.24, 2.85, 3.46):
        t = np.linspace(0.04, 1.52, 70)
        ax.plot(x + r * np.cos(t), y + r * np.sin(t), color=INK, lw=1.45)
        arrow(ax, (x + r * 0.095, y + r * 0.995), (x - 0.42, y + r), INK, 1.5)
    text(ax, 2.52, 3.85, "V0  ·  0 V", COLD, "right")
    text(ax, 2.52, 3.16, "Outflow", COLD, "right", 11)
    text(ax, 6.14, 0.19, "V1  ·  0.25 V", HOT)
    text(ax, 7.42, 0.92, "Inflow", HOT, "left", 11)
    text(ax, 4.12, 1.39, "1 m")
    text(ax, 7.11, 3.09, "2 m", INK, "left")
    return fig


def crowding():
    fig, ax = panel(
        "Electric   /   Exact profile",
        "Heating falls faster than current",
        "Each curve is divided by its own value at the inner arc.",
        True,
    )
    r = np.linspace(1, 2, 101)
    ax.set(xlim=(1, 2), ylim=(0, 1.05), yticks=[0, 0.25, 0.5, 0.75, 1], xticks=[1, 1.25, 1.5, 1.75, 2])
    ax.plot(r, 1 / r, color=FLOW, lw=2.5)
    ax.plot(r, 1 / r**2, "--", color=HOT, lw=2.5)
    text(ax, 1.66, 0.84, "Current density", FLOW)
    text(ax, 1.41, 0.18, "Joule heating", HOT)
    text(ax, 1.5, -0.219, "Radius (m)", MUTED, size=10)
    return fig


def busbar() -> Figure:
    """Compare the terminal markers in the two busbar meshes."""
    fig, ax = panel(
        "Electric   /   Boundary map",
        "The electrodes change sides",
        "Current enters at V1 (0.25 V) and leaves at V0 (0 V).",
    )
    for x, label in [(2.6, "2D"), (7.4, "3D, midplane")]:
        ax.add_patch(Rectangle((x - 0.9, 0.65), 1.8, 3.6, fc="#E4F1F8", ec=INK))
        text(ax, x, 4.72, label, size=11)
    for i, (name, color) in enumerate([("V0", COLD), ("V1", HOT)]):
        x, y = 1.7 + 1.8 * i, 4.25 - 3.6 * i
        ax.plot([x, x], [0.65, 4.25], lw=3, color=color)
        text(ax, x + 1.22 * (2 * i - 1), 2.45, name, color)
        ax.plot([6.5, 8.3], [y, y], lw=3, color=color)
        text(ax, 8.99, y, name, color)
    for offset in (-0.55, 0, 0.55):
        arrow(ax, (3.3, 2.45 + offset), (1.9, 2.45 + offset))
        arrow(ax, (7.4 + offset, 0.89), (7.4 + offset, 4.01))
    text(ax, 2.6, 0.19, "−x direction", size=11)
    text(ax, 7.4, 0.19, "+y direction", size=11)
    return fig


def square() -> Figure:
    """Plot analytical voltage contours and the local field direction."""
    fig, ax = panel(
        "Electric   /   Exact solution",
        "Voltage bends across the square",
        "The electric field crosses each voltage contour at 90°.",
    )
    ax.set(xlim=(-1.0, 2.0), ylim=(-0.16, 1.12))
    x, y = np.meshgrid(np.linspace(0, 1, 120), np.linspace(0, 1, 120))
    ax.add_patch(Rectangle((0, 0), 1, 1, fc="#EDF4F7", ec=INK))
    levels = (0.75, 1.0, 1.25, 1.5, 1.75, 2.0, 2.25, 2.5)
    ax.contour(x, y, np.exp(x) * np.cos(y), levels, colors=COLD, linewidths=1.1)
    for x in (0.24, 0.56, 0.88):
        for y in (0.11, 0.42, 0.73):
            arrow(ax, (x, y), (x - 0.19 * np.cos(y), y + 0.19 * np.sin(y)), FLOW, 1.6)
    text(ax, -0.07, 0.99, "0.54 V", COLD, "right")
    text(ax, 1.07, 0.01, "2.72 V", COLD, "left")
    text(ax, 0.5, -0.10, "x (m)", MUTED, size=10)
    text(ax, -0.07, 0.5, "y (m)", MUTED, "right", size=10)
    text(ax, 1.07, 0.7, "Potential", COLD, "left")
    text(ax, 1.07, 0.5, "Field direction", FLOW, "left")
    return fig


def conduction():
    fig, ax = panel(
        "Heat   /   Conduction",
        "A steady drop through a wall",
        "At 2 W/(m K), a drop of 20 K over 0.2 m gives 200 W/m².",
    )
    ax.add_patch(Rectangle((1.7, 0.78), 6.6, 3.65, fc="#F3F6F8", ec="none"))
    for x, color, label in [(1.7, HOT, "360 K"), (8.3, COLD, "340 K")]:
        ax.plot([x, x], [0.78, 4.43], color=color, lw=3)
        text(ax, x, 4.78, label, color)
    ax.plot([1.7, 8.3], [3.95, 1.5], color=INK, lw=2.3)
    text(ax, 5.81, 3.58, "Temperature", INK)
    arrow(ax, (3.15, 1.23), (6.85, 1.23))
    text(ax, 5, 1.8, "Heat flux", FLOW)
    text(ax, 5, 0.34, "Wall thickness  ·  0.20 m", MUTED, size=11)
    return fig


def normals():
    fig, ax = panel(
        "Heat   /   Sign convention",
        "Heat entering the wall is positive",
        "For 0.5 m² on each side, the rates are +100 W and −100 W.",
    )
    ax.add_patch(Rectangle((2.7, 0.85), 4.6, 3.35, fc="#F3F6F8", ec="none"))
    for sign, color, side in [(-1, HOT, "Hot face"), (1, COLD, "Cold face")]:
        x = 5 + sign * 2.3
        ax.plot([x, x], [0.85, 4.2], color=color, lw=3)
        text(ax, x, 4.68, side, color)
        arrow(ax, (x, 3.18), (x + 1.99 * sign, 3.18), INK)
        text(ax, x + 1.22 * sign, 3.69, "Normal", size=11)
        text(ax, x + 1.04 * sign, 0.38, f"{-sign * 200:+d} W/m²".replace("-", "−"), color)
    arrow(ax, (0.53, 1.65), (9.47, 1.65))
    text(ax, 5, 2.22, "Heat flow", FLOW)
    return fig


def convection():
    fig, ax = panel(
        "Heat   /   Convection",
        "Cooling at an exposed surface",
        "With h = 5 W/(m² K), the inward flux is −200 W/m².",
    )
    ax.add_patch(Rectangle((0.45, 0.35), 2.4, 4.3, fc="#FCE4D7"))
    ax.add_patch(Rectangle((2.85, 0.35), 6.7, 4.3, fc="#E5F3FA"))
    ax.plot([2.85, 2.85], [0.35, 4.65], color=HOT, lw=3)
    text(ax, 1.63, 2.89, "Wall", HOT)
    text(ax, 1.63, 2.22, "340 K", HOT)
    for y in (1.3, 2.5, 3.7):
        arrow(ax, (2.85, y), (4.72, y))
    text(ax, 6.13, 2.89, "Fluid", COLD)
    text(ax, 6.13, 2.22, "300 K", COLD)
    for x in (7.72, 8.65):
        arrow(ax, (x, 1.05), (x, 3.94), COLD, 1.6)
    return fig


def emission():
    flux = radiation(340)
    fig, ax = panel(
        "Heat   /   Radiation",
        "Net exchange across a gap",
        f"Emissivity 0.8 gives a net inward flux of −{flux:.1f} W/m².",
    )
    for x, color in [(1.1, HOT), (8.9, COLD)]:
        ax.plot([x, x], [0.7, 3.97], lw=4, color=color)
    text(ax, 0.6, 4.48, "Wall at 340 K", HOT, "left")
    text(ax, 9.4, 4.48, "Surroundings at 300 K", COLD, "right")
    for start, end, y, color in [(1.45, 8.54, 3.4, HOT), (8.54, 1.45, 2.25, COLD)]:
        x = np.linspace(start, end, 181)
        ax.plot(x, y + 0.17 * np.sin(np.linspace(0, 18 * np.pi, x.size)), lw=1.5, color=color)
        arrow(ax, (end, y), (end + 0.28 * np.sign(end - start), y), color, 1.25)
    arrow(ax, (3.35, 1.05), (6.65, 1.05), RAD)
    text(ax, 5, 0.48, "Net radiation", RAD, size=11)
    return fig


def balance():
    fig, ax = panel(
        "Heat   /   Surface balance",
        "Where heat supply equals loss",
        "The intersection gives the steady surface temperature.",
        True,
    )
    t = np.linspace(300, 360, 121)
    tw = surface_temperature()
    ax.set(xlim=(300, 360), ylim=(0, 720), yticks=[0, 200, 400, 600], xticks=[300, 320, 340, 360])
    ax.plot(t, 10 * (360 - t), color=HOT, lw=2.5)
    ax.plot(t, loss(t), color=RAD, lw=2.5, ls="--")
    ax.plot([tw, tw], [0, loss(tw)], ls=":", lw=1.5, color=INK)
    ax.plot(tw, loss(tw), "o", ms=8, color=INK)
    text(ax, 306, 675, "Supply", HOT)
    text(ax, 347, 675, "Total loss", RAD)
    text(ax, tw, 478, f"{tw:.1f} K")
    text(ax, 330, -148, "Wall temperature (K)", MUTED, size=10)
    ax.set_ylabel("Flux (W/m²)", size=10, color=MUTED)
    return fig


def bridge():
    fig, ax = panel(
        "Heat   /   Case 3 targets",
        "Heat balance at a thermal bridge",
        "Inward rates are positive. The three targets sum to zero.",
    )
    ax.add_patch(Rectangle((4.08, 0.39), 1.84, 4.22, fc="#E5EEF4"))
    text(ax, 5, 2.5, "Wall", size=11)
    for y, label, rate in [(3.68, "Alpha", 46.09), (1.35, "Beta", 13.89)]:
        text(ax, 1.32, y + 0.37, label)
        text(ax, 1.32, y - 0.34, f"+{rate:.2f} W", HOT)
        arrow(ax, (2.47, y), (4.38, y), HOT)
    arrow(ax, (5.62, 2.5), (7.5, 2.5), COLD)
    text(ax, 8.67, 2.87, "Gamma")
    text(ax, 8.67, 2.16, "−59.98 W", COLD)
    return fig


def rooms():
    fig, ax = panel(
        "Heat   /   Two-room building",
        "Two heaters and one partition",
        "All four sides exchange heat with the 280 K exterior.",
    )
    ax.set(xlim=(-0.18, 3.18), ylim=(-0.34, 1.34))
    ax.add_patch(Rectangle((0, 0), 3, 1, fc="#EEF4F6", ec=COLD, lw=2))
    ax.add_patch(Rectangle((2, 0), 0.05, 1, fc=MUTED))
    text(ax, 2.025, 1.18, "Plaster  ·  5 cm", MUTED)
    for x, label, center, width in [(0.1, "Left", 1, "2 m"), (2.8, "Right", 2.47, "0.95 m")]:
        ax.add_patch(Rectangle((x, 0.2), 0.1, 0.3, fc=HOT))
        text(ax, center, 0.67, label)
        text(ax, center, 0.35, "310 K", HOT)
        if x < center:
            arrow(ax, (center - 0.21, 0.35), (x + 0.1, 0.35), HOT, 1)
        else:
            arrow(ax, (center + 0.19, 0.35), (x, 0.35), HOT, 1)
        text(ax, center, -0.17, width, INK)
    return fig


def plate():
    fig, ax = panel(
        "Heat   /   Thermo2D",
        "Where to measure heat transfer",
        "The strip starts at x = 1 m. Probe A is in the moving band.",
    )
    ax.set_aspect("equal", adjustable="box")
    ax.set(xlim=(-2.33, 2.73), ylim=(-1.27, 1.27))
    for x, width, face in [(-1, 2, "#EEF4F6"), (1, 0.4, "#D2E5EC")]:
        ax.add_patch(Rectangle((x, -1), width, 2, fc=face, ec=INK))
    ax.add_patch(Rectangle((-1, 0.5), 2.4, 0.2, fc="#BEEADE"))
    for x in (-0.88, -0.42, 0.12, 0.66, 1.09):
        arrow(ax, (x, 0.6), (x + 0.23, 0.6), FLOW, 1.25)
    ax.plot(-0.6, 0.6, "o", ms=6, color=INK)
    text(ax, -0.6, 0.34, "A")
    ax.add_patch(Circle((0, 0), 0.2, fc="white", ec=HOT, lw=2))
    text(ax, 0, -0.38, "Hole wall", HOT, size=11)
    text(ax, 0, -0.76, "Omega1", INK)
    text(ax, 0.2, 1.14, "Insulated", MUTED, size=11)
    text(ax, 0.2, -1.14, "Insulated", MUTED, size=11)
    ax.text(1.2, -0.15, "Omega2", rotation=90, ha="center", va="center", size=11)
    ax.plot([-1, -1], [-1, 1], color=HOT, lw=2.6)
    ax.plot([1.4, 1.4], [-1, 1], color=COLD, lw=2.6)
    text(ax, -1.12, 0, "Fixed T", HOT, "right")
    arrow(ax, (1.4, 0), (1.84, 0), COLD, 1.6)
    text(ax, 1.94, 0, "Robin", COLD, "left")
    return fig


def conductors():
    fig, ax = panel(
        "Thermo-Electric   /   Boundary map",
        "Two current paths, one heat equation",
        "Green arrows show current. Blue edges fix T at zero.",
    )
    ax.set(xlim=(-2.1, 4.1), ylim=(-1.85, 1.85))
    for x, y, width, height, color in [
        (-1, -1.4, 2, 2.8, "#E4F1F8"),
        (-1, -1, 2, 2, "#FFE6D8"),
        (1, -1.4, 0.5, 2.8, "#F3F6F8"),
        (1.5, -1.4, 0.5, 2.8, "#E4F1F8"),
        (2, -1.4, 1, 2.8, "#FFE6D8"),
    ]:
        ax.add_patch(Rectangle((x, y), width, height, fc=color, ec=INK))
    ax.add_patch(Circle((0, 0), 0.2, fc="white", ec=INK))
    for sign in (-1, 1):
        ax.plot([-1, 1], [1.4 * sign] * 2, color=COLD, lw=3)
        text(ax, 0, sign * 1.2, "HT", size=10)
        arrow(ax, (0.82, sign * 0.43), (-0.82, sign * 0.43))
    ax.plot([3, 3], [-1.4, 1.4], color=COLD, lw=3)
    text(ax, -1.1, 0, "0.1 V", FLOW, "right")
    text(ax, 0.91, 0, "0.3 V", FLOW, "right", size=10)
    text(ax, 0, 0.78, "TE", HOT, size=11)
    text(ax, 2.5, 1.65, "0.2 V", FLOW)
    text(ax, 2.5, -1.65, "0.5 V", FLOW)
    arrow(ax, (2.5, -1.18), (2.5, 0.64))
    text(ax, 2.5, 0.98, "TE2", HOT, size=11)
    for x, name in [(1.25, "HT2"), (1.75, "HT3")]:
        ax.text(x, 0, name, rotation=90, ha="center", va="center", color=INK)
    return fig


def coefficients():
    fig, ax = panel(
        "Thermo-Electric   /   Quarter turn",
        "How the material responds to heat",
        "Both ratios equal one at 293 K. These are input laws.",
        True,
    )
    t = np.linspace(293, 493, 201)
    sigma = 1 / (1 + 0.0036 * (t - 293))
    ax.set(xlim=(293, 493), ylim=(0.5, 1.05), xticks=[293, 343, 393, 443, 493])
    ax.plot(t, sigma, color=FLOW, lw=2.5)
    ax.plot(t, sigma * t / 293, color=HOT, ls="--", lw=2.5)
    text(ax, 438, 0.91, "Thermal", HOT)
    text(ax, 368, 0.60, "Electrical", FLOW)
    text(ax, 393, 0.39, "Temperature (K)", MUTED, size=10)
    ax.set_ylabel("Ratio to value at 293 K", size=10, color=MUTED)
    return fig


def circulation():
    fig, ax = panel(
        "Heat & Fluid   /   Natural convection",
        "Buoyancy drives a clockwise flow",
        "No slip on all four walls. Heat enters on the left.",
    )
    ax.add_patch(Rectangle((3, 0.5), 4, 4, fc="#F3F6F8", ec=INK))
    for y in (0.23, 4.77):
        text(ax, 5, y, "Insulated", size=10)
    for x, color, side, temp, sign in [
        (3, HOT, "Hot wall", "+0.5", "+"),
        (7, COLD, "Cold wall", "−0.5", "−"),
    ]:
        ax.plot([x, x], [0.5, 4.5], color=color, lw=3)
        cx = x + (x - 5) * 0.72
        text(ax, cx, 3.78, side, color)
        text(ax, cx, 3.1, "T = " + temp, color)
        text(ax, cx, 1.4, sign + " inward flux", color, size=10)
        arrow(ax, (min(cx, x) - 0.38, 2.25), (max(cx, x) + 0.38, 2.25), color)
    arrow(ax, (3.53, 1.32), (3.53, 3.68), HOT)
    arrow(ax, (6.47, 3.68), (6.47, 1.32), COLD)
    arrow(ax, (3.8, 3.94), (6.2, 3.94))
    arrow(ax, (6.2, 1.06), (3.8, 1.06))
    arrow(ax, (5, 3.1), (5, 2.28), INK, 1.3)
    text(ax, 5, 1.91, "Gravity", size=10)
    return fig


def dissipation():
    fig, ax = panel(
        "Heat & Fluid   /   Plane channel",
        "Fast core, heating near the walls",
        "Velocity and dissipation each use their own maximum.",
        True,
    )
    eta = np.linspace(-1, 1, 201)
    ax.set(xlim=(-1, 1), ylim=(0, 1.07), xticks=[-1, -0.5, 0, 0.5, 1])
    ax.plot(eta, 1 - eta**2, lw=2.5, color=FLOW)
    ax.plot(eta, eta**2, lw=2.5, color=HOT, ls="--")
    text(ax, 0, 0.8, "Velocity", FLOW)
    text(ax, 0, 0.32, "Viscous heating", HOT)
    text(ax, 0, -0.22, "Transverse position y/b", MUTED, size=10)
    ax.set_ylabel("Fraction of peak", size=10, color=MUTED)
    return fig


def electric_rows(topic, file="verification"):
    """Read the same rounded, downloadable samples a reader sees on the study page."""
    path = MODULES / "electric/attachments" / topic / f"{file}.csv"
    with path.open(newline="", encoding="utf-8") as data:
        return [{key: float(value) for key, value in row.items()} for row in csv.DictReader(data)]


def convergence():
    rows = electric_rows("convergence-square")
    fig, ax = panel(
        "Electric   /   Square",
        "Voltage error under refinement",
        "Solver L² error (1 V, 1 m). Both axes are logarithmic.",
        chart=True,
    )
    for order, color in ((1, COLD), (2, FLOW)):
        data = [row for row in rows if row["p"] == order]
        x = [row["intervals"] for row in data]
        y = [row["L2"] for row in data]
        ax.loglog(x, y, marker="o", color=color, lw=2)
        text(ax, 39, y[-1], f"P{order}", color, size=11)
    ax.set_xlim(7, 45)
    ax.set_ylim(2e-7, 5e-3)
    ax.set_xticks([8, 16, 32], ["N = 8", "16", "32"])
    ax.set_yticks([1e-3, 1e-4, 1e-5, 1e-6], ["10⁻³", "10⁻⁴", "10⁻⁵", "10⁻⁶"])
    ax.minorticks_off()
    return fig


def terminals():
    fig, ax = panel(
        "Electric   /   Busbar",
        "Potential from the grounded end",
        "From V0 (m). Exact lines and exported samples.",
        chart=True,
    )
    for dim, length, color in ((2, 1, COLD), (3, 2, FLOW)):
        data = electric_rows("busbar", f"electric-busbar-{dim}d")
        x = [length * row["position"] for row in data]
        ax.plot(x, [row["exact_V"] for row in data], color=color, lw=2)
        ax.scatter(x[::10], [row["potential_V"] for row in data[::10]], s=22, color=color)
        text(ax, length, 0.289, f"{dim}D", color, size=11)
    ax.set_ylim(-0.02, 0.315)
    ax.set_xlim(-0.045, 2.1)
    ax.set_yticks([0, 0.125, 0.25], ["0 V", "0.125", "0.25"])
    ax.set_xticks([0, 0.5, 1, 1.5, 2])
    return fig


def imbalance():
    data = electric_rows("quarterturn")
    fig, ax = panel(
        "Electric   /   Quarter turn",
        "Net outward current per metre",
        "Triangle count below. The exact net current is zero.",
        chart=True,
    )
    y = [r["balance_A_m"] / 1000 for r in data]
    ax.bar(range(3), y, width=0.46, color=[FLOW if i > 0 else COLD for i in y])
    ax.axhline(0, color=INK)
    for i, value in enumerate(y):
        text(ax, i, value + np.sign(value) * 0.43, f"{value:+.2f}", size=11)
    ax.set_ylabel("kA/m", size=10, color=MUTED)
    ax.set_ylim(-4, 2.3)
    ax.set_yticks([-3, -2, -1, 0, 1])
    ax.set_xticks(range(3), [f"{row['triangles']:,.0f}" for row in data])
    return fig


def radial():
    """Compare the two independent temperature references at the same radius."""
    data = MODULES / "thermoelectric/attachments/quarterturn/radial.csv"
    values = np.genfromtxt(data, delimiter=",", names=True)
    fig, ax = panel(
        "Water-cooled sector  /  radial reference",
        "Temperature across the bend",
        "Water at 293 K on both walls  ·  Applied voltage 0.05 V",
        chart=True,
    )
    radii = values["radius_mm"]
    for key, label, colour, style in (
        ("constant_K", "Constant properties", HOT, "-"),
        ("variable_K", "Temperature-dependent", COLD, "--"),
    ):
        temp = values[key]
        ax.plot(radii, temp, color=colour, lw=2.5, ls=style)
        i = temp.argmax()
        ax.plot(radii[i], temp[i], marker="o", color=colour, ms=6)
        text(ax, 1.025, temp[i] + 8, f"{label}    {temp[i]:.2f} K", colour, "left", 11)
    ax.set(xlim=(1, 2), ylim=(400, 490), yticks=[400, 420, 440, 460, 480])
    ax.set_ylabel("Temperature (K)", color=MUTED, size=10)
    ax.set_xlabel("Radius (mm)", color=MUTED, size=10)
    return fig


def winding():
    """Evaluate the variable copper laws relative to the constant H1 model."""
    fig, ax = panel(
        "HL-31 H1  /  copper properties",
        "What changes with temperature?",
        "Ratios use the two fixed properties of the H1 model.",
        chart=True,
    )
    t = np.linspace(290, 400, 111)
    ratio = 1 / (1 + 0.0036 * (t - 290))
    k = 53000 * ratio * 2.47e-8 * t
    ax.axhline(1, color=MUTED, lw=1.2, ls=":")
    ax.plot(t, k / 0.370, color=HOT, lw=2.5)
    ax.plot(t, ratio, color=COLD, lw=2.5, ls="--")
    text(ax, 345, 1.069, "Thermal conductivity", HOT, size=11)
    text(ax, 325, 0.76, "Electrical conductivity", COLD, size=11)
    ax.set(xlim=(290, 400), ylim=(0.68, 1.11), xticks=[290, 320, 350, 380, 400])
    ax.set_yticks([0.7, 0.8, 0.9, 1.0, 1.1])
    ax.set_ylabel("Ratio to fixed value", color=MUTED, size=10)
    ax.set_xlabel("Temperature (K)", color=MUTED, size=10)
    return fig


PANELS = {
    "thermoelectric": (conductors, coefficients, radial, winding),
    "heatfluid": (circulation, dissipation),
    "electric": (bend, crowding, busbar, square, convergence, terminals, imbalance),
    "heat": (conduction, normals, convection, emission, balance, plate, bridge, rooms),
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Compare the SVG files without writing")
    args = parser.parse_args()
    with mpl.rc_context(
        {
            "svg.fonttype": "none",
            "svg.hashsalt": "conduction",
            "font.family": ["DejaVu Sans", "sans-serif"],
            "font.sans-serif": ["DejaVu Sans", "Arial"],
            "text.color": INK,
        }
    ):
        for module, plots in PANELS.items():
            for draw in plots:
                name = MODULES / module / "images" / f"theory-{draw.__name__}.svg"
                stream = BytesIO()
                draw().savefig(stream, format="svg", metadata={"Date": None})
                data = stream.getvalue().replace(b"'Arial';", b"'Arial', sans-serif;")
                data = b"\n".join(line.rstrip() for line in data.splitlines()) + b"\n"
                if args.check:
                    if data != name.read_bytes():
                        raise SystemExit(f"Regenerate {name.name}")
                else:
                    name.write_bytes(data)


if __name__ == "__main__":
    main()
