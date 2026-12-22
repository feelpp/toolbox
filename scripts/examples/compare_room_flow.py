# SPDX-FileCopyrightText: 2026 University of Strasbourg
# SPDX-License-Identifier: GPL-3.0-only
"""Compare the two-room runs at identical instants and draw the recorded histories."""

import argparse
import csv
import hashlib
import json
import math
from io import TextIOWrapper
from itertools import pairwise
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

CASE = "2Dbuilding_NS"
MODULE = Path(__file__).resolve().parents[2] / "toolboxes/modules/heatfluid"
RUNS = ("rooms-convection", "rooms-convection-fine", "rooms-convection-half-step")
DT = (1.0, 1.0, 0.5)
LONG = "rooms-convection-long"
COLUMNS = (
    "left_mean_K",
    "right_mean_K",
    "wall_mean_K",
    "left_probe_K",
    "right_probe_K",
    "left_rms_mm_s",
    "right_rms_mm_s",
    "left_angular_m2_s",
    "right_angular_m2_s",
    "left_plume_mm_s",
    "right_plume_mm_s",
    "left_energy_J_m",
    "right_energy_J_m",
    "wall_energy_J_m",
    "energy_J_m",
    "storage_W_m",
    "advection_W_m",
    "film_W_m",
    "heater_gradient_W_m",
    "left_reaction_W_m",
    "right_reaction_W_m",
    "heater_weak_W_m",
    "gradient_defect_W_m",
    "weak_defect_W_m",
    "roundoff_ceiling_W_m",
    "left_pressure_Pa",
    "right_pressure_Pa",
    "min_K",
    "max_K",
    "cold_J_m",
    "hot_J_m",
    "cold_pct_stored",
    "cold_m2",
    "below_279p9_m2",
)


def history(archive, slug, dt, columns=COLUMNS):
    with ZipFile(archive) as z:
        run = json.loads(z.read("run.json"))
        if (
            run["variant"] != slug
            or run["case"] != "heatfluid/2Dbuilding-NS"
            or run["solver"]["dt_s"] != dt
        ):
            raise ValueError(f"Unexpected run in {archive.name}")
        with TextIOWrapper(z.open("checks/balance.csv"), encoding="utf-8") as file:
            table = list(csv.DictReader(file))
    if len(table) != run["archived_frames"] or len(table) < 2:
        raise ValueError("Missing or repeated frames")
    result = {}
    for i, source in enumerate(table):
        t = float(source["time_s"])
        if t != i * dt:
            raise ValueError("Nonuniform or missing time")
        row = {}
        for field in columns:
            value = source[field]
            if i == 0 and not value:
                row[field] = None
            else:
                row[field] = float(value)
                if not math.isfinite(row[field]):
                    raise ValueError("Nonfinite measurement")
        result[t] = row
    return result


def statistics(name, source_sha256, rows):
    """Use every export in the closed interval. Keep the first occurrence of a tied extremum."""
    times = list(rows)
    if times[0] != 0 or times[-1] != 180 or any(b <= a for a, b in pairwise(times)):
        raise ValueError("Incomplete or unordered start-up")

    def integral(key):
        return math.fsum(
            (b - a) * (rows[a][key] + rows[b][key]) / 2 for a, b in pairwise(times)
        )

    duration = times[-1] - times[0]
    result = {
        "selector": name,
        "archive_sha256": source_sha256,
        "samples": len(rows),
        "start_s": times[0],
        "last_s": times[-1],
        "dt_s": times[1] - times[0],
        "film_integral_J_m": integral("film_W_m"),
    }
    for side in ("left", "right"):
        peak = max(times, key=lambda t: rows[t][side + "_probe_K"])
        result[side + "_time_mean_K"] = integral(side + "_mean_K") / duration
        result[side + "_max_probe_K"] = rows[peak][side + "_probe_K"]
        result[side + "_peak_time_s"] = peak
    for field, mode in (
        ("min_K", min),
        ("max_K", max),
        ("cold_pct_stored", max),
        ("below_279p9_m2", max),
    ):
        valid = [t for t in times if rows[t][field] is not None]
        at = mode(valid, key=lambda t: rows[t][field])
        result[field] = rows[at][field]
        result[field + "_time_s"] = at
    return result


def compare(base, fine, half):
    times = sorted(base)
    if (
        times != sorted(fine)
        or times != sorted(half)[::2]
        or len(half) != 2 * len(base) - 1
    ):
        raise ValueError("The histories must include all common instants")
    rows = []
    for t in times:
        a, b, c = base[t], fine[t], half[t]
        row = {"time_s": t, **a}
        for prefix, variant in (("fine_", b), ("half_", c)):
            for field in (
                "left_mean_K",
                "right_mean_K",
                "wall_mean_K",
                "left_rms_mm_s",
                "right_rms_mm_s",
                "left_probe_K",
                "right_probe_K",
                "left_angular_m2_s",
                "right_angular_m2_s",
                "heater_weak_W_m",
                "heater_gradient_W_m",
                "weak_defect_W_m",
                "film_W_m",
                "energy_J_m",
                "cold_pct_stored",
                "min_K",
                "max_K",
            ):
                row[prefix + field] = variant[field]
            for field in (
                "left_mean_K",
                "right_mean_K",
                "left_rms_mm_s",
                "right_rms_mm_s",
            ):
                row[prefix + "delta_" + field] = variant[field] - a[field]
        rows.append(row)
    return rows


def layout(path):
    import matplotlib as mpl
    from matplotlib.patches import Rectangle
    from plot_conduction import COLD, FLOW, HOT, MUTED, panel, text

    with mpl.rc_context({"svg.fonttype": "none", "svg.hashsalt": "two-room-flow"}):
        fig, ax = panel(
            "Heat & Fluid   /   Two-room building",
            "Two heaters, two sealed air regions",
            "Dots mark the probes 0.15 m above the heaters.",
        )
        ax.set(xlim=(-0.12, 3.12), ylim=(-0.31, 1.31))
        ax.add_patch(Rectangle((0, 0), 3, 1, fc="#EEF4F6", ec=COLD, lw=2))
        ax.add_patch(Rectangle((2, 0), 0.05, 1, fc=MUTED))
        text(ax, 2.025, 1.18, "Partition · 5 cm", MUTED)
        for x, centre, label, T, width in [
            (0.15, 1, "Left", 310, "2 m"),
            (2.85, 2.42, "Right", 300, "0.95 m"),
        ]:
            ax.add_patch(Rectangle((x - 0.05, 0.2), 0.1, 0.3, fc=HOT))
            ax.scatter([x], [0.65], c=FLOW, s=44, zorder=3)
            text(ax, centre, 0.65, label)
            text(ax, centre, 0.34, f"{T} K", HOT)
            text(ax, centre, -0.16, width)
        fig.savefig(path, format="svg", metadata={"Date": None, "Creator": "Feel++"})


def graphics(table, target):
    from feelpp.results import write_csv
    from feelpp.results.panels import plot_panels
    from plot_heat_history import panel

    layout(target / "layout.svg")

    def pair(name, title, key, factor=1):
        p = panel(name, title, ("left_" + key, "Left"), ("right_" + key, "Right"))
        for line in p["lines"]:
            line["scale"] = factor
        return p

    with TemporaryDirectory() as work:
        source = Path(work)
        write_csv(source / "run.csv", table, lineterminator="\n")
        write_csv(source / "rates.csv", table[1:], lineterminator="\n")
        plot_panels(
            source,
            [
                pair("run", "Mean air temperature (K)", "mean_K"),
                pair("run", "Temperature above each heater (K)", "probe_K"),
            ],
            target / "temperature.svg",
        )
        plot_panels(
            source,
            [
                pair("run", "Root mean square speed (mm/s)", "rms_mm_s"),
                {
                    **pair("run", "Angular moment (10⁻³ m²/s)", "angular_m2_s", 1000),
                    "zero": True,
                },
            ],
            target / "motion.svg",
        )
        plot_panels(
            source,
            [
                pair("run", "Energy stored in air (kJ/m)", "energy_J_m", 0.001),
                panel(
                    "rates",
                    "Total heater input (W/m)",
                    ("heater_weak_W_m", "Reaction"),
                    ("heater_gradient_W_m", "Gradient"),
                ),
            ],
            target / "energy.svg",
        )
        plot_panels(
            source,
            [
                {
                    **panel(
                        "run",
                        "Change in right mean (K)",
                        ("fine_delta_right_mean_K", "Finer mesh"),
                        ("half_delta_right_mean_K", "Half step"),
                    ),
                    "zero": True,
                },
                panel(
                    "rates",
                    "Cold deficit (% of stored energy)",
                    ("cold_pct_stored", "Base"),
                    ("fine_cold_pct_stored", "Finer mesh"),
                ),
            ],
            target / "resolution.svg",
        )


def generate(archives, out):
    from feelpp.results import write_csv

    index = json.loads((MODULE / "attachments" / CASE / "history.json").read_bytes())

    def verified_archive(name):
        filename = f"heatfluid-{name}.zip"
        path = archives / filename
        if not path.is_file():
            path = archives / name / filename
        pin = index[name]["archive"]
        with path.open("rb") as file:
            if (
                path.stat().st_size != pin["size"]
                or hashlib.file_digest(file, "sha256").hexdigest() != pin["sha256"]
            ):
                raise ValueError(f"{filename} does not match the study index")
        return path

    data = [
        history(verified_archive(name), name, dt)
        for name, dt in zip(RUNS, DT, strict=True)
    ]

    from feelpp.results.timeseries import match_times

    for variant in data[1:]:
        match_times(tuple(variant), tuple(data[0]), tolerance=0)
    write_csv(out / "start-up.csv", compare(*data), lineterminator="\n")
    full = [
        statistics(k, index[k]["archive"]["sha256"], v)
        for k, v in zip(RUNS, data, strict=True)
    ]
    write_csv(out / "statistics.csv", full, lineterminator="\n")
    series = history(
        verified_archive(LONG),
        LONG,
        10.0,
        (
            "left_mean_K",
            "right_mean_K",
            "wall_mean_K",
            "left_probe_K",
            "right_probe_K",
            "left_wall_weak_in_W_m",
            "right_wall_weak_in_W_m",
            "wall_film_W_m",
            "wall_storage_W_m",
            "wall_energy_J_m",
            "energy_J_m",
            "film_W_m",
            "heater_weak_W_m",
            "storage_W_m",
            "weak_defect_W_m",
            "roundoff_ceiling_W_m",
            "min_K",
            "max_K",
            "cold_pct_stored",
        ),
    )
    if list(series) != list(range(0, 3001, 10)):
        raise ValueError("Incomplete 0–3,000 s history")
    match_times(tuple(series), tuple(range(0, 181, 10)), tolerance=0)
    table = [
        {
            "time_s": t,
            "air_mean_K": (1.97 * r["left_mean_K"] + 0.92 * r["right_mean_K"]) / 2.89,
            **r,
        }
        for t, r in series.items()
    ]
    write_csv(out / "long.csv", table, lineterminator="\n")


def plot_wall(source, output):
    from feelpp.results import write_csv
    from feelpp.results.panels import plot_panels
    from plot_heat_history import panel

    with (source / "long.csv").open(newline="", encoding="utf-8") as file:
        data = list(csv.DictReader(file))
    if [float(r["time_s"]) for r in data] != list(range(0, 3001, 10)):
        raise ValueError("Incomplete 0–3,000 s history")
    with TemporaryDirectory() as work:
        directory = Path(work)
        write_csv(directory / "temperatures.csv", data, lineterminator="\n")
        write_csv(directory / "rates.csv", data[1:], lineterminator="\n")
        plot_panels(
            directory,
            [
                panel(
                    "temperatures",
                    "Mean air temperature (K)",
                    ("left_mean_K", "Left"),
                    ("right_mean_K", "Right"),
                ),
                panel(
                    "temperatures",
                    "Air and partition means (K)",
                    ("air_mean_K", "Air"),
                    ("wall_mean_K", "Partition"),
                ),
                {
                    **panel(
                        "rates",
                        "Heat entering the partition (W/m)",
                        ("left_wall_weak_in_W_m", "Left face"),
                        ("right_wall_weak_in_W_m", "Right face"),
                    ),
                    "zero": True,
                },
            ],
            output / "wall.svg",
        )


def rebuild(source, output):
    with source.open(newline="", encoding="utf-8") as file:
        data = list(csv.DictReader(file))
    if [float(row["time_s"]) for row in data] != list(range(181)):
        raise ValueError("Expected complete 0–180 s series")
    graphics(data, output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--archives",
        type=Path,
        help="Directory containing all four original ZIP archives",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Compare the generated files without writing to the manual",
    )
    args = parser.parse_args()
    assets = MODULE / "attachments" / CASE
    images = MODULE / "images" / CASE
    with TemporaryDirectory() as tmp:
        target = Path(tmp)
        if args.archives:
            generate(args.archives, target)
        rebuild((target if args.archives else assets) / "start-up.csv", target)
        plot_wall(target if args.archives else assets, target)
        for path in target.iterdir():
            destination = (images if path.suffix == ".svg" else assets) / path.name
            data = path.read_bytes()
            if path.suffix == ".svg":
                data = b"\n".join(line.rstrip() for line in data.splitlines()) + b"\n"
            if args.check:
                if destination.read_bytes() != data:
                    raise SystemExit(f"Regenerate {path.name}")
            else:
                destination.parent.mkdir(exist_ok=True, parents=True)
                destination.write_bytes(data)


if __name__ == "__main__":
    main()
