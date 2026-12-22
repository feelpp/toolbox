# SPDX-FileCopyrightText: 2026 University of Strasbourg
# SPDX-License-Identifier: GPL-3.0-only

"""Recompute the signed rates and corresponding plots from one Heat archive."""

import argparse
import csv
from io import TextIOWrapper
from math import isclose, isfinite
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile


def plate(row):
    gradient = row["Normal_Heat_Flux_onRobin"]
    film = row["Statistics_film_integrate"]
    return {
        "probe_A_K": row["Points_ptA_field_temperature"],
        "gradient_W_m": gradient,
        "film_W_m": film,
        "film_minus_gradient_W_m": film - gradient,
    }


def rooms(row, history, dt):
    means = [row[f"Statistics_{k}_mean"] for k in ("left", "right", "partition")]
    capacity = (1.97 * 1004, 0.92 * 1004, 0.05 * 150 * 1000)
    energy = sum(c * (mean - 280) for c, mean in zip(capacity, means, strict=True))
    heater1 = row["Normal_Heat_Flux_heater1"]
    heater2 = row["Normal_Heat_Flux_heater2"]
    gradient = row["Normal_Heat_Flux_envelope"]
    film = row["Statistics_film_integrate"]
    result = {
        "left_K": means[0],
        "right_K": means[1],
        "partition_K": means[2],
        "heater1_W_m": heater1,
        "heater2_W_m": heater2,
        "heaters_W_m": heater1 + heater2,
        "film_W_m": film,
        "loss_W_m": -film,
        "gradient_W_m": gradient,
        "energy_J_m": energy,
        "storage_W_m": "",
        "residual_film_W_m": "",
        "residual_gradient_W_m": "",
    }
    # Use three measured states. Never supply an assumed prehistory at startup.
    if len(history) >= 2:
        rate = (
            3 * energy - 4 * history[-1]["energy_J_m"] + history[-2]["energy_J_m"]
        ) / (2 * dt)
        result["storage_W_m"] = rate
        result["residual_film_W_m"] = rate - heater1 - heater2 - film
        result["residual_gradient_W_m"] = rate - heater1 - heater2 - gradient
    return result


def history(model, rows):
    if len(rows) < 3 or rows[0]["time"] != 0 or rows[1]["time"] <= 0:
        raise ValueError(
            "Expected initial conditions and at least two subsequent states"
        )
    dt = rows[1]["time"]
    result = []
    for i, row in enumerate(rows):
        if not all(map(isfinite, row.values())) or not isclose(
            row["time"], i * dt, abs_tol=1e-8
        ):
            raise ValueError("Missing or non-finite measurement")
        metrics = plate(row) if model == "plate" else rooms(row, result, dt)
        result.append({"time_s": round(row["time"], 9), **metrics})
    return result


def panel(table, title, first, second, hours=False):
    return {
        "table": table,
        "title": title,
        "x": "time_s",
        "scale_x": 1 / 3600 if hours else 1,
        "xlabel": "Time (h)" if hours else "Time (s)",
        "lines": [
            {"y": first[0], "color": "blue", "label": first[1]},
            {"y": second[0], "color": "orange", "label": second[1], "dashed": True},
        ],
    }


def main():
    from feelpp.results import write_csv
    from feelpp.results.panels import plot_panels

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model", choices=("plate", "rooms"))
    parser.add_argument("archive", type=Path)
    parser.add_argument("table", type=Path)
    parser.add_argument("svg", type=Path)
    args = parser.parse_args()
    with (
        ZipFile(args.archive) as source,
        TextIOWrapper(source.open("heat.measures/values.csv")) as stream,
    ):
        raw = [{k: float(v) for k, v in row.items()} for row in csv.DictReader(stream)]
    rows = history(args.model, raw)
    write_csv(args.table, rows, lineterminator="\n")
    with TemporaryDirectory() as tmp:
        folder = Path(tmp)
        write_csv(folder / "all.csv", rows, lineterminator="\n")
        if args.model == "plate":
            write_csv(
                folder / "early.csv",
                [r for r in rows if r["time_s"] <= 0.8],
                lineterminator="\n",
            )
            pair = ("gradient_W_m", "Gradient"), ("film_W_m", "Robin film")
            panels = [
                panel("early", "Startup · outward rate (W/m)", *pair),
                panel("all", "Right edge · outward rate (W/m)", *pair),
            ]
        else:
            panels = [
                panel(
                    "all",
                    "Mean temperature (K)",
                    ("left_K", "Left"),
                    ("right_K", "Right"),
                    True,
                ),
                panel(
                    "all",
                    "Heating and losses (W/m)",
                    ("heaters_W_m", "Heaters"),
                    ("loss_W_m", "Film loss"),
                    True,
                ),
            ]
        plot_panels(folder, panels, args.svg)


if __name__ == "__main__":
    main()
