# SPDX-FileCopyrightText: 2026 University of Strasbourg
# SPDX-License-Identifier: GPL-3.0-only
"""Compare archived cabin runs at common times, regenerate the plots and viewer curves."""

import argparse
import csv
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

import numpy as np
from feelpp.results import write_csv
from feelpp.results.panels import plot_panels

SECTION = "cabin-2d-layer"
VOLUME = "cabin-3d-taylor"
TRIALS = {
    "cabin-2d-taylor": 3.9,
    "cabin-2d-fine": 3.9,
    "cabin-2d-half": 3.9,
    "cabin-2d-no-supg": 3.9,
    "cabin-2d-literal": 3.9,
    SECTION: 3.9,
    "cabin-2d-layer-half": 3.9,
    VOLUME: 0.5,
    "cabin-3d-fine": 0.5,
    "cabin-3d-half": 0.5,
}
SCALAR = (
    "Tmean_K",
    "Tmin_K",
    "Tmax_K",
    "body_mean_K",
    "cold_deficit",
    "percent_below_288_15",
    "xmin_m",
    "ymin_m",
    "zmin_m",
)
RATES = (
    "native_storage_bdf2",
    "native_adv_out",
    "inlet_conduction_out",
    "adv_out_pred",
    "div_power_pred",
    "apparent_defect",
    "required_inlet_reaction",
    "reaction_minus_gradient",
    "hat_storage",
    "hat_advection",
    "hat_diffusion",
    "hat_supg",
    "nodal_reaction",
    "free_rows",
)


def load(folder, name, ext=".csv"):
    path = folder / (name + ext)
    with path.open() as f:
        return [{k: float(v) for k, v in row.items()} for row in csv.DictReader(f)]


def check_run(folder, slug, stop):
    rows = load(folder, slug)
    info = json.loads((folder / (slug + "-summary.json")).read_bytes())
    common = [r for r in rows if 0 < r["time_s"] <= stop + 1e-8]
    require(abs(common[-1]["time_s"] - stop) < 1e-8, f"{slug} has no sample at {stop:g}")
    b = common[-1]
    result = dict(
        run=slug,
        time_s=stop,
        dt_s=info["dt_s"],
        cells=info["cells"],
        power_unit="W/m" if info["dimension"] == 2 else "W",
        volume_unit="m²" if info["dimension"] == 2 else "m³",
        body_area_unit="m" if info["dimension"] == 2 else "m²",
        volume=info["volume"],
        load_W_m2=info["load_W_m2"],
        body_area=info["body_area"],
        body_power=info["input_power"],
        wall_median_mm=info["wall_normal_median_m"] * 1000,
        **{k: b[k] for k in SCALAR + ("left", "right", "supply")},
    )
    result["Tmean_K"] = b["native_mean_K"]
    result.update({"mean_" + k: np.mean([r[k] for r in common]) for k in RATES})
    result["minimum_in_interval_K"] = min(r["Tmin_K"] for r in common)
    result["maximum_in_interval_K"] = max(r["Tmax_K"] for r in common)
    result["peak_rate_residual"] = max(abs(r["native_net_flow"]) for r in common)
    return result


def line(folder, name, time):
    data = [r for r in load(folder, name, "-line.csv") if abs(r["time_s"] - time) < 1e-8]
    require(len(data) == 121, "Expected 121 probes")
    return data


def comparison(plane, volume, directory, images, time):
    a = line(*plane, time)
    b = line(*volume, time)
    data = []
    for p, q in zip(a, b, strict=True):
        require(all(p[k] == q[k] for k in ("x_m", "y_m", "z_m")), "Inconsistent sampling")
        row = {k: p[k] for k in ("time_s", "x_m", "y_m", "z_m")}
        for source, label in ((p, "2d"), (q, "3d")):
            for field in ("temperature_K", "ux_m_s", "uy_m_s", "uz_m_s", "speed_m_s"):
                row[label + "_" + field] = source[field]
        data.append(row)
    table = "jet-profiles"
    write_csv(directory / f"{table}.csv", data, lineterminator="\n")
    panels = []
    for name, title in (
        ("uy_m_s", "Vertical velocity (m/s)"),
        ("temperature_K", "Temperature (K)"),
    ):
        panels.append(
            {
                "title": title + f" at {time:g} s",
                "table": table,
                "x": "x_m",
                "xlabel": "Horizontal position x (m)",
                "zero": name == "uy_m_s",
                "ticks": [-1.5, -1, -0.5, 0, 0.5, 1, 1.5],
                "lines": [
                    {"y": "2d_" + name, "label": "2D section"},
                    {"y": "3d_" + name, "label": "3D midplane", "color": "orange", "dashed": True},
                ],
            }
        )
    plot_panels(directory, panels, images / f"{table}.svg")


def transient(plane, directory, images):
    history = load(*plane)
    values = []
    for p in history[1:]:
        values.append(
            {
                "time_s": p["time_s"],
                "T_air_K": p["native_mean_K"],
                "T_six_K": p["body_mean_K"],
                "T_min_K": p["Tmin_K"],
                "T_max_K": p["Tmax_K"],
                "x_min_m": p["xmin_m"],
                "y_min_m": p["ymin_m"],
                "inlet_K": p["supply_temperature_K"],
                "cold_limit_K": 288.15,
                "left_L_s_m": 1000 * p["left"],
                "right_L_s_m": 1000 * p["right"],
                "supply_L_s_m": 1000 * p["supply"],
                "stored_J_m": p["native_stored"],
                "storage_W_m": p["native_storage_bdf2"],
                "advected_W_m": p["native_adv_out"],
                "gradient_W_m": p["inlet_conduction_out"],
                "reaction_W_m": p["required_inlet_reaction"],
                "nodal_reaction_W_m": p["nodal_reaction"],
                "supg_reaction_W_m": -p["hat_supg"],
                "free_rows_W_m": p["free_rows"],
                "defect_W_m": p["apparent_defect"],
                "heating_W_m": p["body_input"],
                "fraction_pct": p["percent_below_288_15"],
                "fraction_limit_pct": 0.5,
                "cold_deficit_J_m": p["cold_deficit"],
            }
        )
    table = "planar-budget"
    write_csv(directory / f"{table}.csv", values, lineterminator="\n")
    panels = [
        {
            "title": "Air through the returns (L/s per m)",
            "lines": [
                {"y": "left_L_s_m", "label": "Left"},
                {"y": "right_L_s_m", "label": "Right", "color": "orange", "dashed": True},
            ],
        },
        {
            "title": "Energy rates (W/m)",
            "lines": [
                {"y": "storage_W_m", "label": "Storage"},
                {"y": "advected_W_m", "label": "Transport", "color": "orange", "dashed": True},
            ],
        },
    ]
    for view in panels:
        view.update(table=table, x="time_s", xlabel="Time (s)")
    plot_panels(directory, panels, images / f"{table}.svg")

    cold = [
        {
            "title": "Coldest vertex (K)",
            "lines": [
                {"y": "T_min_K", "label": "Minimum"},
                {"y": "cold_limit_K", "label": "288.15 K", "color": "orange", "dashed": True},
            ],
        },
        {
            "title": "Area below 288.15 K (%)",
            "lines": [
                {"y": "fraction_pct", "label": "Affected area"},
                {
                    "y": "fraction_limit_pct",
                    "label": "0.5% level",
                    "color": "orange",
                    "dashed": True,
                },
            ],
        },
    ]
    for view in cold:
        view.update(table=table, x="time_s", xlabel="Time (s)")
    plot_panels(directory, cold, images / "cold-area.svg")


def require(condition, detail):
    if not condition:
        raise ValueError(detail)


def read_tables(source, name, directory, digest):
    """Read only the named CSV and summary files, never extract or run archived code."""
    with source.open("rb") as stream:
        require(
            hashlib.file_digest(stream, "sha256").hexdigest() == digest, f"Changed archive {name}"
        )
    with ZipFile(source) as archive:
        for ext in (".csv", "-line.csv", "-summary.json"):
            file = name + ext
            member = "checks/" + file
            require(archive.namelist().count(member) == 1, "Missing or ambiguous table")
            require(archive.getinfo(member).file_size <= 16 * 1024**2, "Unexpected table size")
            (directory / file).write_bytes(archive.read(member))


def sensors(volume, directory):
    fields = ("native_mean_K", "body_mean_K", "native_stored", "native_adv_out", "left", "right")
    rows = [{"time": row["time_s"], **{k: row[k] for k in fields}} for row in load(*volume)]
    write_csv(directory / "volume-history.csv", rows, lineterminator="\n")


def generate(index, archives, destination):
    refs = json.loads(index.read_text(encoding="utf-8"))
    by_name = {path.stem: path for path in archives}
    required = set(TRIALS)
    require(
        set(by_name) == required and len(required) == len(archives), "Supply one archive per study"
    )
    require(set(refs) == required | {VOLUME + "-surface"}, "Unexpected set of field views")
    directory = destination / "attachments/cabin"
    images = destination / "images/cabin"
    directory.mkdir(parents=True, exist_ok=True)
    images.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory() as root:
        work = Path(root)
        for key in TRIALS:
            read_tables(by_name[key], key, work, refs[key]["archive"]["sha256"])
        data = [check_run(work, key, time) for key, time in TRIALS.items()]
        write_csv(directory / "mesh-and-step.csv", data, lineterminator="\n")
        comparison((work, SECTION), (work, VOLUME), directory, images, 10.0)
        transient((work, SECTION), directory, images)
        sensors((work, VOLUME), directory)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("index", type=Path, help="Local copy of the cabin history index")
    parser.add_argument("output", type=Path, help="Directory to receive attachments and images")
    parser.add_argument(
        "archives", type=Path, nargs="+", help="Reproduction ZIPs with original names"
    )
    opts = parser.parse_args()
    generate(opts.index, opts.archives, opts.output)
