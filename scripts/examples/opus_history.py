# SPDX-FileCopyrightText: 2026 University of Strasbourg
# SPDX-License-Identifier: GPL-3.0-only

"""Rebuild OPUS comparison tables and figures from local, verified archives."""

import argparse
import csv
import hashlib
import json
from io import TextIOWrapper
from itertools import pairwise
from math import expm1, isclose, isfinite
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

REFERENCE = "d3236167e9a87052e983467edcb4c62850095efeef19e9291051bdde291d5dae"
CASES = ("1a", "1b", "1c", "1d", "1e", "1f", "1g", "3", "4")


def rows(zipfile, member):
    with TextIOWrapper(zipfile.open(member), encoding="utf-8") as stream:
        return list(csv.DictReader(stream))


def validate(series, case):
    """Check time, units and heat balance with the requested BDF start convention."""
    steady = case == "1g"
    order = 2 if case == "1f" else 1
    energy = previous = 0.0
    for i, r in enumerate(series):

        def read(key, row=r):
            value = float(row[key])
            if not isfinite(value):
                raise ValueError(f"Bad {key}")
            return value

        time = read("time_s")
        current = read("energy_J_m")
        if time != i:
            raise ValueError("Nonconsecutive times")
        storage = current - energy if order == 1 else (3 * current - 4 * energy + previous) / 2
        if steady:
            storage = 0.0
        previous, energy = energy, current
        advected = read("advected_W_m")
        flow = read("flow_m2_s")
        rate = 0.001 if case in ("3", "4") else 0.007
        expected = rate if steady else -rate * expm1(-time / 3)
        if abs(flow - expected) > 1e-10:
            raise ValueError("Mismatched air flow")
        heat = 80 if steady else -80 * expm1(-time)
        if abs(read("source_W_m") - heat) > 1e-8:
            raise ValueError("Mismatched source power")
        if flow > 0:
            if abs(1100 * flow * (read("bulk_K") - 300) - advected) > 1e-8:
                raise ValueError("Inconsistent enthalpy flux")
        elif i or steady or r["bulk_K"] or advected:
            raise ValueError("Use a blank bulk temperature at zero flow")
        defect = storage + advected + read("inlet_out_W_m") - read("source_W_m")
        if abs(read("storage_W_m") - storage) > 1e-7 or abs(defect - read("defect_W_m")) > 1e-7:
            raise ValueError("Mismatched heat budget")


def load(path):
    with ZipFile(path) as source:
        record = json.loads(source.read("run.json"))
        case = record["study"].removeprefix("opus-test")
        if case not in CASES or record["steady"] != (case == "1g"):
            raise ValueError("Unknown study or incompatible time scheme")
        series = rows(source, f"checks/test{case}.csv")
        # Native maxima sample the quadrature rule. Exported extrema sample vertices.
        measures = rows(source, "heat.measures/values.csv")
        for r, solver in zip(series, measures, strict=True):
            if case != "1g" and float(r["time_s"]) != float(solver["time"]):
                raise ValueError("Unmatched extrema")
            value = float(solver["Statistics_IC2_max"])
            if not isfinite(value):
                raise ValueError("Non-finite sampled peak")
            if case != "1e" and value > float(r["IC2_nodal_max_K"]) + 2e-5:
                raise ValueError("Sampled maximum exceeds the P1 vertex bound")
            r["IC2_quadrature_max_K"] = value
        cuts = rows(source, f"checks/test{case}-cuts.csv")
    count = 1 if case == "1g" else 1501
    if len(series) != count or len(series) != record["validation"]["steps"]:
        raise ValueError("Incomplete history")
    validate(series, case)
    return case, record, series, cuts


def compare(series, reference):
    result = []
    for a, b, target in zip(series["1a"], series["3"], reference, strict=True):
        t = float(target["T"])
        if any(float(r["time_s"]) != t for r in (a, b)):
            raise ValueError("Comparison at different times")
        row = {"time_s": int(t)}
        for key, r in (("1a", a), ("3", b)):
            for name in (
                "IC1_K",
                "IC2_K",
                "IC2_nodal_max_K",
                "IC2_quadrature_max_K",
                "outlet_K",
                "bulk_K",
            ):
                row[f"{key}_{name}"] = round(float(r[name]), 6) if r[name] else ""
            for name in ("s1", "s2"):
                ref = float(target[f"Ref-test{key}-{name}"])
                if not isfinite(ref):
                    raise ValueError("Bad comparison data")
                row[f"{key}_ref_{name}_K"] = ref
        result.append(row)
    return result


def snapshot(case, record, series, reference):
    state = series[-1]
    result = {
        "case": case,
        "time_s": "" if record["steady"] else int(float(state["time_s"])),
        "triangles": record["validation"]["triangles"],
    }
    for key in (
        "flow_m2_s",
        "IC1_K",
        "IC2_K",
        "IC2_nodal_max_K",
        "IC2_quadrature_max_K",
        "outlet_K",
        "bulk_K",
        "source_W_m",
        "energy_J_m",
        "storage_W_m",
        "advected_W_m",
        "inlet_out_W_m",
        "defect_W_m",
    ):
        result[key] = float(state[key])
    for key in ("s1", "s2"):
        result[f"ref_{key}_K"] = (
            "" if record["steady"] else float(reference[result["time_s"]][f"Ref-test{case}-{key}"])
        )
    result["max_abs_defect_W_m"] = max(abs(float(row["defect_W_m"])) for row in series)
    result["minimum_K"] = min(float(row["minimum_K"]) for row in series)
    for label, field in (
        ("peak", "IC2_nodal_max_K"),
        ("quadrature", "IC2_quadrature_max_K"),
        ("mean", "IC2_K"),
    ):
        crossing = next(
            (int(float(r["time_s"])) for r in series if float(r[field]) > 340),
            "",
        )
        result[f"first_{label}_over_340_s"] = "" if record["steady"] else crossing
    if record["steady"]:
        for key in ("sampled_source_J_m", "stored_plus_losses_J_m"):
            result[key] = ""
    else:

        def trapezoid(key):
            return sum((float(a[key]) + float(b[key])) / 2 for a, b in pairwise(series))

        result["sampled_source_J_m"] = trapezoid("source_W_m")
        result["stored_plus_losses_J_m"] = (
            result["energy_J_m"] + trapezoid("advected_W_m") + trapezoid("inlet_out_W_m")
        )
    if not isclose(
        result["max_abs_defect_W_m"], record["validation"]["defect_abs_max_W_m"], abs_tol=1e-10
    ):
        raise ValueError("Balance check differs")
    return result


def transverse(a, b):
    for p, q in zip(a, b, strict=True):
        if (p["x_mm"], p["y_mm"]) != (q["x_mm"], q["y_mm"]):
            raise ValueError("Unmatched cross-sections")
        yield {
            "y_mm": int(p["y_mm"]),
            "x_mm": float(p["x_mm"]),
            "1a_K": float(p["T_K"]),
            "3_K": float(q["T_K"]),
        }


def maps(paths, target):
    """Keep the two full fields on the same Kelvin scale at the same physical time."""
    import matplotlib as mpl
    import numpy as np
    from feelpp.results import open_case
    from matplotlib.figure import Figure
    from matplotlib.patches import Rectangle
    from matplotlib.tri import LinearTriInterpolator, Triangulation

    width, height = 5.1, 4.55
    dy = 0.735
    dx = dy * height / width * 9 * 6 / 130
    # Sample the P1 scalar before applying the colour map. Keep space labels in mm.
    x, y = np.meshgrid(np.linspace(0, 6, 181), np.linspace(0, 130, 1301))
    with mpl.rc_context(
        {
            "font.family": "DejaVu Sans",
            "font.size": 12,
            "text.color": "#17394c",
            "xtick.color": "#17394c",
            "ytick.color": "#17394c",
            "axes.edgecolor": "#9eb3bd",
        }
    ):
        fig = Figure(figsize=(width, height))
        for i, key in enumerate(("1a", "3")):
            ax = fig.add_axes((0.11 + i * 0.32, 0.15, dx, dy))
            with open_case(paths[key]) as case:
                if case.times[-1] != 1500:
                    raise ValueError("Missing comparison frame")
                field = np.full(x.shape, np.nan)
                for block in case.read("heat.temperature", len(case.times) - 1):
                    points = 1000 * np.asarray(block.mesh.coordinates[:2])
                    for edge in (2, 4, 6, 20, 40, 70, 90, 130):
                        points[np.abs(points - edge) < 1e-5] = edge
                    mesh = Triangulation(*points, triangles=block.mesh.cells)
                    values = LinearTriInterpolator(mesh, block.components[0])(x, y)
                    use = ~np.ma.getmaskarray(values)
                    field[use] = values[use]
                if not np.isfinite(field).all():
                    raise ValueError("Incomplete map")
            image = ax.imshow(
                field,
                extent=(0, 6, 0, 130),
                origin="lower",
                aspect="auto",
                cmap="inferno",
                interpolation="nearest",
                vmin=290,
                vmax=410,
            )
            for h in (20, 70):
                ax.add_patch(Rectangle((2, h), 2, 20, fc="none", ec="white", lw=1))
                ax.axhline(h + 10, color="white", lw=0.8, ls="--")
            ax.axvline(2, color="white", lw=0.75)
            ax.set_title(f"Test {key}", weight="bold", fontsize=13, pad=10)
            ax.set(xticks=[0, 2, 4, 6], yticks=[0, 20, 40, 70, 90, 110, 130])
            ax.tick_params(pad=4, length=0, left=not i, labelleft=not i)
        fig.text(0.02, 0.91, "mm", fontsize=10)
        fig.text(0.41, 0.026, "Width in mm  ·  9× display", ha="center", fontsize=11)
        bar = fig.colorbar(
            image,
            cax=fig.add_axes((0.78, 0.15, 0.046, dy)),
            ticks=[290, 310, 330, 350, 370, 390, 410],
        )
        bar.ax.set_title("K", weight="bold", fontsize=13, pad=10)
        bar.outline.set_visible(False)
        target.parent.mkdir(parents=True, exist_ok=True)
        fig.savefig(target, dpi=210, metadata={"Software": "Feel++"})


def main():
    from feelpp.results import write_csv
    from feelpp.results.panels import plot_panels
    from plot_heat_history import panel

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reference", type=Path, help="Local OPUS comparison CSV")
    parser.add_argument("output", type=Path, help="Heat module or new destination")
    parser.add_argument("archives", type=Path, nargs="+", help="All simulation ZIPs")
    args = parser.parse_args()
    raw = args.reference.read_bytes()
    if hashlib.sha256(raw).hexdigest() != REFERENCE:
        raise ValueError("Unknown OPUS reference")
    reference = list(csv.DictReader(raw.decode().splitlines()))
    if [float(r["T"]) for r in reference] != list(range(1501)):
        raise ValueError("Incomplete reference")
    tables = args.output / "attachments/opus"
    images = args.output / "images/opus"
    tables.mkdir(parents=True, exist_ok=True)
    records, series, cuts = {}, {}, {}
    paths = {}
    for archive in args.archives:
        case, record, history, profiles = load(archive)
        paths[case] = archive
        if case in series:
            raise ValueError("Duplicate run")
        records[case] = record
        series[case] = history
        cuts[case] = profiles
    if set(series) != set(CASES):
        raise ValueError("Expected the nine complete OPUS archives")
    comparison = compare(series, reference)
    profiles = list(transverse(cuts["1a"], cuts["3"]))
    last = [snapshot(case, records[case], series[case], reference) for case in sorted(records)]
    # Keep one-second measurements at startup and on both sides of each 340 K crossing.
    selected = set()
    for r in last:
        if r["case"] in ("1a", "3"):
            for label in ("peak", "quadrature", "mean"):
                time = r[f"first_{label}_over_340_s"]
                if time:
                    selected.update((time - 1, time, time + 1))
    subset = [
        r
        for r in comparison
        if r["time_s"] <= 10 or r["time_s"] % 10 == 0 or r["time_s"] in selected
    ]
    write_csv(tables / "cooling.csv", subset, lineterminator="\n")
    write_csv(tables / "cuts.csv", profiles, lineterminator="\n")
    write_csv(tables / "balance.csv", last, lineterminator="\n")
    with TemporaryDirectory() as tmp:
        folder = Path(tmp)
        write_csv(folder / "times.csv", comparison, lineterminator="\n")
        rates = []
        outlets = []
        planes = []
        for key, rate, y in (("1a", "7", 80), ("3", "1", 130)):
            rates.append(
                panel(
                    "times",
                    f"IC2 mean at {rate} L/s per metre (K)",
                    (f"{key}_IC2_K", f"Test {key}"),
                    (f"{key}_ref_s1_K", "Reference"),
                )
            )
            outlets.append(
                panel(
                    "times",
                    f"Outlet mean at {rate} L/s per metre (K)",
                    (f"{key}_outlet_K", f"Test {key}"),
                    (f"{key}_ref_s2_K", "Reference"),
                )
            )
            rows_at_y = [r for r in profiles if r["y_mm"] == y]
            write_csv(folder / f"cut{y}.csv", rows_at_y, lineterminator="\n")
            title = "Upper chip" if y == 80 else "Air outlet"
            spec = panel(
                f"cut{y}", f"{title} at {y} mm (K)", ("1a_K", "Test 1a"), ("3_K", "Test 3")
            )
            spec.update(x="x_mm", xlabel="Distance from left edge (mm)")
            planes.append(spec)
        plot_panels(folder, rates, images / "comparison.svg")
        plot_panels(folder, outlets, images / "outlet.svg")
        plot_panels(folder, planes, images / "cuts.svg")
    maps(paths, images / "overview.png")


if __name__ == "__main__":
    main()
