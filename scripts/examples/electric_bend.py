# SPDX-FileContributor: Christophe Prud'homme <christophe.prudhomme@feelpp.org>
# SPDX-FileCopyrightText: 2026 University of Strasbourg
# SPDX-License-Identifier: GPL-3.0-only
"""Separate the integration-domain change from the field change in the Electric bend."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
from collections import Counter
from itertools import combinations
from pathlib import Path

HERE = Path(__file__).resolve().parent
DATA = HERE.parents[1] / "toolboxes/modules/electric/attachments/quarterturn"
SIGMA = 4.8e7
C = 0.25 / (math.pi / 2)


def _chord_metrics(
    edges: list[tuple[int, int]], x: tuple[float, ...], y: tuple[float, ...], radius: int
) -> tuple[int, float, float]:
    # The EnSight coordinates are single precision. A 1 µm band identifies a circle.
    lengths = [
        math.hypot(x[i] - x[j], y[i] - y[j])
        for i, j in edges
        if all(abs(math.hypot(x[k], y[k]) - radius) < 1e-6 for k in (i, j))
    ]
    angles = [2 * math.asin(length / (2 * radius)) for length in lengths]
    if not math.isclose(math.fsum(angles), math.pi / 2, abs_tol=1e-5):
        raise ValueError(f"Incomplete quarter circle at radius {radius} m")
    segment = radius**2 / 2 * math.fsum(t - math.sin(t) for t in angles)
    gap = radius - math.sqrt(radius**2 - (max(lengths) / 2) ** 2)
    return len(lengths), gap, segment


def _density(x: tuple[float, ...], y: tuple[float, ...], cell: tuple[int, ...]) -> float:
    # Degree-five symmetric quadrature. The weights sum to one on each triangle.
    def value(weights: tuple[float, float, float]) -> float:
        xx = sum(x[i] * w for i, w in zip(cell, weights, strict=True))
        yy = sum(y[i] * w for i, w in zip(cell, weights, strict=True))
        return SIGMA * C**2 / (xx**2 + yy**2)

    mean = 0.225 * value((1 / 3, 1 / 3, 1 / 3))
    for a, w in ((0.470142064105115, 0.132394152788506), (0.101286507323456, 0.125939180544827)):
        b = 1 - 2 * a
        mean += w * (value((a, a, b)) + value((a, b, a)) + value((b, a, a)))
    return mean


def evaluate(archive: Path) -> dict[str, float]:
    """Integrate the analytical and exported electric fields over the same polygon.

    Parameters
    ----------
    archive : pathlib.Path
        A single steady EnSight ZIP with the quarter-turn input and P1 field.

    Returns
    -------
    dict
        Chord gaps in metres, segment areas in square metres and powers per metre.
    """
    from feelpp.results import P1Domain, open_case

    with open_case(archive) as case:
        (field,) = case.read("electric.electric_field")
    mesh = field.mesh
    if mesh.element != "tria3" or field.association != "element":
        raise ValueError("Expected the electric field on triangles")
    domain = P1Domain(mesh)
    x, y, _ = mesh.coordinates
    counts = Counter(pair for cell in mesh.cells for pair in combinations(sorted(cell), 2))
    boundary = [edge for edge, count in counts.items() if count == 1]
    result = {"triangles": len(mesh.cells), "area_m2": domain.measure}
    for radius, label in ((1, "inner"), (2, "outer")):
        chords, gap, area = _chord_metrics(boundary, x, y, radius)
        result[f"{label}_chords"] = chords
        result[f"{label}_gap_m"] = gap
        result[f"{label}_segment_m2"] = area
    result["exact_W_m"] = SIGMA * C**2 * math.pi / 2 * math.log(2)
    result["polygon_W_m"] = domain.cell_integral([_density(x, y, cell) for cell in mesh.cells])
    result["computed_W_m"] = SIGMA * domain.cell_integral(
        [math.fsum(t * t for t in vec) for vec in zip(*field.components, strict=True)]
    )
    return result


def main() -> None:
    """Verify the referenced archive and write one row for the public comparison table."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    args = parser.parse_args()
    key = "electric-quarter-turn"
    spec = json.loads((HERE / "physics.json").read_text())[key]
    if hashlib.sha256(args.archive.read_bytes()).hexdigest() != spec["archive"]["sha256"]:
        parser.error("Input differs from the quarter-turn archive in physics.json")
    row = evaluate(args.archive)
    with (DATA / "power.csv").open("w", newline="", encoding="utf-8") as output:
        writer = csv.DictWriter(output, fieldnames=row, lineterminator="\n")
        writer.writeheader()
        writer.writerow({name: format(value, ".12g") for name, value in row.items()})


if __name__ == "__main__":
    main()
