# SPDX-FileContributor: Christophe Prud'homme <christophe.prudhomme@feelpp.org>
# SPDX-FileCopyrightText: 2026 University of Strasbourg
# SPDX-License-Identifier: GPL-3.0-only

"""Rebuild one Electric verification table, profile, figure and scene from a local ZIP."""

from __future__ import annotations

import argparse
import csv
import json
import math
from pathlib import Path
from zipfile import ZipFile

import numpy as np
from feelpp.results import P1Domain, open_case, write_surface
from feelpp.results.measurements import sector_profiles
from matplotlib.figure import Figure


def _measures(archive: Path) -> dict[str, float]:
    with ZipFile(archive) as source:
        series = source.read("electric.measures/values.csv").decode().splitlines()
    (row,) = csv.DictReader(series)
    return {key: float(value) for key, value in row.items()}


def _line(mesh, voltage, electric, square: bool) -> list[dict]:
    """Sample the linear visualization mesh on the midline, with a single cell per point."""
    dim = 3 if mesh.element == "tetra4" else 2
    cells = np.array(mesh.cells)
    points = np.array(mesh.coordinates[:dim]).T[cells]
    inverse = np.linalg.inv((points[:, 1:] - points[:, :1]).transpose(0, 2, 1))
    rows = []
    for i in range(101):
        s = i / 100
        point = [0.5, 1 - 2 * s, 0] if dim == 3 else [s, 0.5 if square else 0]
        weights = np.einsum("ijk,ik->ij", inverse, point - points[:, 0])
        coords = np.column_stack((1 - weights.sum(axis=1), weights))
        inside = np.nonzero(np.min(coords, axis=1) >= -1e-10)[0]
        if not len(inside):
            raise ValueError(f"No element contains {point}")
        cell = int(inside[0])
        value = float(coords[cell] @ voltage[cells[cell]])
        ref = math.exp(s) * math.cos(0.5) if square else 0.25 * s
        rows.append(
            {
                "position": s,
                "potential_V": value,
                "exact_V": ref,
                "error_uV": 1e6 * (value - ref),
                "field_V_m": float(np.linalg.norm(electric[cell])),
                "exact_V_m": math.exp(s) if square else (0.25 if dim == 2 else 0.125),
            }
        )
    return rows


def _terminals(domain: P1Domain, electric, dim: int) -> dict:
    """Integrate signed outward electrode currents on the rectangle or extruded bar."""
    cells = np.array(domain.mesh.cells)
    points = np.array(domain.mesh.coordinates).T[cells]
    axis = 0 if dim == 2 else 1
    currents = []
    for coordinate, normal in ((0, -1), (1, 1)) if dim == 2 else ((1, 1), (-1, -1)):
        on = points[:, :, axis] == coordinate
        owners = on.sum(axis=1) == dim
        p = points[owners][on[owners]].reshape(-1, dim, 3)
        u = p[:, 1] - p[:, 0]
        area = (
            np.linalg.norm(u, axis=1)
            if dim == 2
            else np.linalg.norm(np.cross(u, p[:, 2] - p[:, 0]), axis=1) / 2
        )
        if not math.isclose(sum(area), 2 if dim == 2 else 0.5, abs_tol=1e-7):
            raise ValueError("Unexpected electrode area")
        currents.append(normal * 4.8e7 * float(area @ electric[owners, axis]))
    power = 4.8e7 * domain.cell_integral(np.sum(electric**2, axis=1))
    # For 2D, integrate across a 1 m depth so both rows carry amperes and watts.
    return {
        "depth_m": 1 if dim == 2 else 0.5,
        "V0_A": currents[0],
        "V1_A": currents[1],
        "balance_A": sum(currents),
        "power_W": power,
    }


def _table(archive: Path, key: str, domain: P1Domain, v, e) -> dict:
    mesh = domain.mesh
    if key.startswith("square-"):
        norms = _measures(archive)
        _, order, n = key.split("-")
        projected = domain.cell_integral(np.sum(e**2, axis=1))
        return {
            "p": int(order[1:]),
            "intervals": int(n),
            "triangles": len(mesh.cells),
            "h_m": math.sqrt(2) / int(n),
            "L2": norms["Norm_voltage_L2-error"],
            "semi_H1": norms["Norm_voltage_SemiH1-error"],
            "H1": norms["Norm_voltage_H1-error"],
            "native_W_m": norms["Norm_voltage_SemiH1"] ** 2,
            "exported_W_m": projected,
        }
    if key.startswith("quarter-turn"):
        from electric_bend import evaluate

        row = evaluate(archive)
        norms = _measures(archive)
        row["L2"] = norms["Norm_error-evaluated_L2-error"]
        row["H1"] = norms["Norm_error-evaluated_H1-error"]
        for axis in (0, 1):
            trace = domain.wall_trace(v, axis=axis, upper=False)
            row[f"V{axis}_A_m"] = -4.8e7 * math.fsum((b - a) * normal for a, b, _, normal in trace)
        row["balance_A_m"] = row["V0_A_m"] + row["V1_A_m"]
        return row
    if key not in ("busbar-2d", "busbar-3d"):
        raise ValueError(f"Unknown bar case {key}")
    dim = 2 if mesh.element == "tria3" else 3
    x, y, _ = np.array(mesh.coordinates)
    ref = 0.25 * x if dim == 2 else 0.125 * (1 - y)
    target = [-0.25, 0, 0] if dim == 2 else [0, 0.125, 0]
    return dict(
        dimension=dim,
        cells=len(mesh.cells),
        nodes=len(x),
        max_vertex_V=float(np.max(np.abs(v - ref))),
        max_cell_V_m=float(np.max(np.linalg.norm(e - target, axis=1))),
        **_terminals(domain, e, dim),
    )


def _save(path: Path, rows: list[dict]) -> None:
    with path.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=rows[0], lineterminator="\n")
        writer.writeheader()
        for row in rows:
            if not all(math.isfinite(value) for value in row.values()):
                raise ValueError("Only finite measurements can be exported")
            writer.writerow({name: format(value, ".14g") for name, value in row.items()})


def _panels(target: Path, title: str, profile: list[dict], xlabel: str) -> None:
    figure = Figure(figsize=(6, 5), layout="constrained")
    top, bottom = figure.subplots(2, 1, sharex=True)
    s = [row["position"] for row in profile]
    top.set_title(title, color="#13354b")
    top.plot(s, [row["exact_V"] for row in profile], color="#155b9e", label="Exact")
    top.plot(
        s,
        [row["potential_V"] for row in profile],
        lw=0,
        marker="o",
        markerfacecolor="white",
        markevery=4,
        color="#c5441a",
        label="Export",
    )
    top.set_ylabel("Potential (V)")
    top.legend(frameon=False)
    bottom.axhline(0, color="#48657a", lw=1)
    bottom.plot(s, [row["error_uV"] for row in profile], color="#007962")
    bottom.set_ylabel("Export − exact (µV)")
    bottom.set_xlabel(xlabel)
    for ax in (top, bottom):
        ax.grid(axis="y", color="#d9e5eb")
        ax.set_axisbelow(True)
        ax.spines[:].set_visible(False)
    figure.savefig(target, dpi=180)


def reproduce(archive: Path, recipe: dict, output: Path) -> None:
    """Create one static surface and compare its sampled data with the exact field.

    Parameters
    ----------
    archive : pathlib.Path
        A ZIP with the EnSight part and native norms when available.
    recipe : dict
        Case selector, scalar array definitions, profile and unit labels.
    output : pathlib.Path
        A new directory for the data, scene and PNG.
    """
    output.mkdir(parents=True)
    key = recipe["selector"]
    with open_case(archive) as case:
        (potential,) = case.read("electric.electric_potential")
        (field,) = case.read("electric.electric_field")
        if (
            potential.mesh != field.mesh
            or potential.association != "node"
            or field.association != "element"
        ):
            raise ValueError("Expected voltage at nodes and electric field in cells")
        scene = write_surface(case, recipe["view"], output / "fields.vtkjs")
    mesh = potential.mesh
    voltage = np.array(potential.components[0])
    electric = np.array(field.components).T
    table = _table(archive, key, P1Domain(mesh), voltage, electric)
    if key.startswith("quarter-turn"):
        profile = sector_profiles(scene, **recipe["sector"])
    else:
        profile = _line(mesh, voltage, electric, key.startswith("square-"))
    _save(output / "summary.csv", [table])
    _save(output / "profile.csv", profile)
    _panels(output / "profile.png", recipe["view"]["title"], profile, recipe["xlabel"])


def main() -> None:
    """Rebuild the four files named in a local study recipe."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("recipe", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    reproduce(args.archive, json.loads(args.recipe.read_bytes()), args.output)


if __name__ == "__main__":
    main()
