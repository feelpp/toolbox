# SPDX-FileCopyrightText: 2026 University of Strasbourg
# SPDX-License-Identifier: GPL-3.0-only

"""Compare two replays of stent release and a short-time, plane-wall limit."""

import argparse
import csv
import math
from bisect import bisect_right
from pathlib import Path

DT = 1e-3
SAMPLE = 0.005
NAMES = ("stent-layer", "stent-layer-fine")


def plane(depth_um, time=SAMPLE):
    """Constant flux, zero initial concentration, half-line, in micromoles per m³."""
    if depth_um < 0 or time <= 0:
        raise ValueError("Expected distance into the fluid and positive time")
    diffusion = 4.266e-10
    flux = 5.555e-5 * 49.2e-9 / (2 * math.pi * 1e-3 * 6e-3)
    eta = depth_um * 1e-6 / (2 * math.sqrt(diffusion * time))
    solution = math.exp(-(eta**2)) / math.sqrt(math.pi) - eta * math.erfc(eta)
    return 2e6 * flux * math.sqrt(time / diffusion) * solution


def profile(records):
    """P1 interpolation along the original radial edges at the centre of the band."""
    samples = sorted(
        (r["depth_um"], r["concentration_umol_m3"])
        for r in records
        if math.isclose(r["time_s"], SAMPLE) and abs(r["z_mm"] - 4.5) < 1e-5
    )
    depths = [x for x, _ in samples]
    if (
        len(set(depths)) != len(samples)
        or not depths
        or depths[0] > 1e-6
        or depths[-1] < 8
    ):
        raise ValueError("Incomplete radial section")

    def value(x):
        if x < 0 or x > depths[-1]:
            raise ValueError("No extrapolation")
        if x <= depths[0]:
            return samples[0][1]
        j = min(bisect_right(depths, x), len(depths) - 1)
        x0, y0 = samples[j - 1]
        x1, y1 = samples[j]
        return y0 + (y1 - y0) * (x - x0) / (x1 - x0)

    return value


def table(left, right):
    """Retain differences across meshes only at matching, positive times."""
    data = []
    for i, (a, b) in enumerate(zip(left, right, strict=True)):
        t = a["time_s"]
        if t != b["time_s"] or abs(i * DT - t) > 1e-10:
            raise ValueError("The histories must include the same times")
        if not i:
            if a["inventory_pmol"] or b["inventory_pmol"]:
                raise ValueError("Expected no tracer initially")
            continue
        row = {"time_s": t}
        for level, sample in ((18, a), (22, b)):
            if sample["inventory_pmol"] <= 0 or sample["max_mol_m3"] <= 0:
                raise ValueError(
                    "Cannot normalize by a nonpositive inventory or maximum"
                )
            row[f"band_{level}"] = sample["onBand_mol_m3"] * 1e6
            row[f"near_wall_{level}"] = sample["nearWall_mol_m3"] * 1e6
            row[f"negative_{level}"] = (
                100 * sample["negative_pmol"] / sample["inventory_pmol"]
            )
            row[f"undershoot_{level}"] = (
                100 * max(0, -sample["min_mol_m3"]) / sample["max_mol_m3"]
            )
            row[f"recovery_{level}"] = (
                -100 * sample["gradient_stent_pmol_s"] / sample["input_pmol_s"]
            )
            row[f"defect_{level}"] = (
                100 * sample["defect_pmol"] / sample["release_mesh_pmol"]
            )
            row[f"advection_{level}"] = sample["outlet_advection_pmol_s"]
        row["inventory_gap_pmol"] = b["inventory_pmol"] - a["inventory_pmol"]
        data.append(row)
    return data


def rows(path):
    with path.open(encoding="utf-8", newline="") as file:
        return [
            {k: float(v) if v else None for k, v in r.items()}
            for r in csv.DictReader(file)
        ]


def compare(left, right):
    radial = [profile(rows(folder / "profiles.csv")) for folder in (left, right)]
    depths = [i / 20 for i in range(161)]
    curves = [
        {
            "depth_um": x,
            "c18_umol_m3": radial[0](x),
            "c22_umol_m3": radial[1](x),
            "plane_umol_m3": plane(x),
        }
        for x in depths
    ]
    balances = [rows(folder / "balance.csv") for folder in (left, right)]
    trends = table(*balances)
    return curves, trends


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("left", type=Path, help="18-layer replay folder")
    parser.add_argument("right", type=Path, help="22-layer replay folder")
    parser.add_argument("target", type=Path)
    args = parser.parse_args()
    args.target.mkdir(parents=True, exist_ok=True)
    curves, trends = compare(args.left, args.right)
    for name, data in (("radial", curves), ("sensitivity", trends)):
        with (args.target / (name + ".csv")).open(
            "w", encoding="utf-8", newline=""
        ) as stream:
            writer = csv.DictWriter(stream, fieldnames=data[0], lineterminator="\n")
            writer.writeheader()
            writer.writerows(data)
    for name, folder in zip(NAMES, (args.left, args.right), strict=True):
        (args.target / (name + ".csv")).write_bytes(
            (folder / "balance.csv").read_bytes()
        )


if __name__ == "__main__":
    main()
