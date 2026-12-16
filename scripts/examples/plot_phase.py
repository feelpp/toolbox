# SPDX-FileCopyrightText: 2026 University of Strasbourg
# SPDX-License-Identifier: GPL-3.0-only
"""Render the Cahn–Hilliard checks from the 100 saved samples, outside CI."""

import csv
from pathlib import Path

MODULE = Path(__file__).resolve().parents[2] / "toolboxes/modules/cfpdes"


def main() -> None:
    """Compare nodal extrema and signed mass drift on one model-time axis."""
    import matplotlib.pyplot as plt

    with (MODULE / "attachments/gallery/phase.csv").open() as stream:
        samples = list(csv.DictReader(stream))

    def column(name: str) -> list[float]:
        return [float(row[name]) for row in samples]

    times = column("time")
    mass = column("integral_c")
    drift = [(value - mass[0]) * 1e9 for value in mass]
    fig, (bounds, balance) = plt.subplots(
        2, 1, figsize=(7.8, 5.2), sharex=True, layout="constrained"
    )
    for ax in (bounds, balance):
        ax.spines[["top", "right", "left"]].set_visible(False)
        ax.tick_params(length=0, pad=6, colors="#27465c")
        ax.spines["bottom"].set_color("#acc1cf")
        ax.grid(axis="y", color="#deeaef")
        ax.set_xlim(0, times[-1])
    bounds.set_title("Order parameter at mesh nodes", loc="left")
    bounds.plot(times, column("max_c"), color="#bd4617", label="Maximum")
    bounds.plot(times, column("min_c"), color="#006c79", label="Minimum")
    bounds.legend(loc="center right", frameon=False, ncol=2)
    balance.set_title("Change in the integral since the initial state", loc="left")
    balance.axhline(0, lw=1, color="#8193a6")
    balance.plot(times, drift, color="#324c98")
    balance.set_ylabel(r"$10^9 [I(t)-I(0)]$")
    balance.set_xlabel("Model time")
    balance.ticklabel_format(axis="x", style="sci", scilimits=(-4, -4), useMathText=True)
    fig.savefig(MODULE / "images/gallery/phase-history.png", dpi=180)
    plt.close(fig)


if __name__ == "__main__":
    main()
