# SPDX-FileCopyrightText: 2026 University of Strasbourg
# SPDX-License-Identifier: GPL-3.0-only

"""Rebuild the right-edge comparison from the published Thermo2D scene."""

import argparse
import hashlib
import json
from pathlib import Path

from feelpp.results import P1Domain, read_surface, write_csv
from feelpp.results.panels import plot_panels

HEAT = Path(__file__).resolve().parents[2] / "toolboxes/modules/heat"
TABLE = "thermo2d-robin"
PANEL = {
    "table": TABLE,
    "title": "Outward flux density at 9.975 s (W/m²)",
    "xlabel": "Height along the right edge (m)",
    "x": "y0_m",
    "end": "y1_m",
    "ticks": [-1, -0.5, 0, 0.5, 1],
    "lines": [
        {"y": "gradient_W_m2", "color": "blue", "label": "Gradient"},
        {"y": "film_W_m2", "color": "orange", "label": "Film"},
    ],
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scene", type=Path)
    args = parser.parse_args()
    folder = HEAT / "attachments/thermo2d"
    spec = json.loads((folder / "heat-thermo2d.json").read_text())["heat-thermo2d"]
    if hashlib.sha256(args.scene.read_bytes()).hexdigest() != spec["scene"]["sha256"]:
        parser.error("Use the Thermo2D surface in the published index")
    surface = read_surface(args.scene)
    wall = P1Domain(surface.mesh).wall_trace(
        surface.fields["Temperature"].components[0], axis=0, upper=True
    )
    if surface.time != 9.975 or len(wall) != 50 or wall[0][0] != -1 or wall[-1][1] != 1:
        parser.error("Unexpected time or incomplete right edge")
    # Omega2 has K = 100 I. The Robin film sees a 287 K exterior.
    rows = [
        {
            "y0_m": a,
            "y1_m": b,
            "temperature_K": temperature,
            "gradient_W_m2": -100 * gradient,
            "film_W_m2": 16.667 * (temperature - 287),
        }
        for a, b, temperature, gradient in wall
    ]
    write_csv(folder / f"{TABLE}.csv", rows, lineterminator="\n")
    plot_panels(folder, [PANEL], HEAT / f"images/{TABLE}.svg")


if __name__ == "__main__":
    main()
