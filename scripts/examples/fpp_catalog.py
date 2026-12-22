# SPDX-FileCopyrightText: 2026 University of Strasbourg
# SPDX-License-Identifier: GPL-3.0-only
"""Build a release-specific manifest from reviewed Toolbox inputs, offline."""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import re
import zipfile
from pathlib import Path

RELEASE = "v0.112.0"
CONDUCTOR_RELEASE = "v0.112.1"
ROOT = Path(__file__).resolve().parents[2] / "toolboxes/modules/ROOT/attachments/fpp"
NAME = re.compile(r"[a-z0-9][a-z0-9._-]{0,127}")
FILENAME = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,127}\.(?:cfg|geo|msh|json)")
DIRECTORY = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]*(?:/[A-Za-z0-9_][A-Za-z0-9_.-]*)*")
# Study inputs target the Ubuntu 24.04 distribution of the release.
PROFILES = {
    model: ["noble"]
    for model in ("cfpdes", "electric", "fluid", "heat", "heatfluid", "thermoelectric")
}


def children(folder: Path) -> list[Path]:
    """Visit ordinary entries in stable order and reject links before following them."""
    paths = sorted(folder.iterdir())
    if not paths or any(p.is_symlink() for p in paths):
        raise ValueError(f"Empty folder or symbolic link in {folder}")
    return paths


def directory(text: str) -> str:
    """Get the default output path from the global CFG section."""
    for line in text.splitlines():
        if line.lstrip().startswith("["):
            break
        key, _, value = line.partition("#")[0].partition("=")
        if key.strip() == "directory" and DIRECTORY.fullmatch(value.strip()):
            return value.strip()
    raise ValueError("Missing or invalid global CFG directory")


def recipe(folder: Path) -> dict:
    """Hash only the inputs reachable from one CFG via sibling file references."""
    paths = children(folder)
    if len(paths) > 32 or any(
        not p.is_file() or not FILENAME.fullmatch(p.name) or p.stat().st_size > 8 * 1024**2
        for p in paths
    ):
        raise ValueError(f"Invalid study inputs in {folder}")
    configs = [p for p in paths if p.suffix == ".cfg"]
    if len(configs) != 1:
        raise ValueError(f"Expected one CFG in {folder}")
    files = {path.name: path.read_bytes() for path in paths}
    cfg = configs[0].name
    pending = [cfg]
    visited = set()
    while pending:
        name = pending.pop()
        if name in visited:
            continue
        if name not in files:
            raise ValueError(f"Missing sibling input {name!r} in {folder}")
        visited.add(name)
        if not name.endswith((".cfg", ".json")):
            continue
        for line in files[name].decode("utf-8").splitlines():
            if line.lstrip().startswith(("#", "//", ";")):
                continue
            pending.extend(re.findall(r"""\$cfgdir/([^\s"',;]+)""", line))
    if files.keys() != visited:
        raise ValueError(f"Unreferenced inputs in {folder}: {sorted(files.keys() - visited)}")
    return {
        "config": cfg,
        "directory": directory(files[cfg].decode("utf-8")),
        "profiles": PROFILES[folder.parent.name],
        "files": {name: hashlib.sha256(raw).hexdigest() for name, raw in files.items()},
    }


def render(root: Path) -> str:
    """Return a deterministic manifest, excluding the previous generated file."""
    entries = {}
    for model in children(root):
        if model.name == "catalog.json" and model.is_file():
            continue
        if not model.is_dir() or model.name not in PROFILES:
            raise ValueError(f"Unknown toolbox {model.name}")
        for folder in children(model):
            if not folder.is_dir() or not NAME.fullmatch(folder.name):
                raise ValueError(f"Invalid case name {folder.name}")
            entries[f"{model.name} {folder.name}"] = recipe(folder)
    if not entries:
        raise ValueError("Missing study inputs")
    data = {"schema": "feelpp-toolbox/v1", "release": root.name, "examples": entries}
    text = json.dumps(data, indent=2) + "\n"
    if len(text.encode()) > 2 * 1024**2:
        raise ValueError("Catalog exceeds the launcher size limit")
    return text


def catalog_archive(root: Path, manifest: str) -> bytes:
    """Package the manifest and its exact relative inputs for offline runs."""
    data = json.loads(manifest)
    entries = {"catalog.json": manifest.encode()}
    for selector, recipe_data in data["examples"].items():
        model, case = selector.split()
        for name in recipe_data["files"]:
            relative = f"{model}/{case}/{name}"
            entries[relative] = (root / relative).read_bytes()
    stream = io.BytesIO()
    # Fixed ZIP metadata and uncompressed bytes keep the archive portable
    # across Python runtimes and compression library versions.
    with zipfile.ZipFile(stream, "w") as archive:
        for name, contents in sorted(entries.items()):
            info = zipfile.ZipInfo(name)
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            archive.writestr(info, contents)
    return stream.getvalue()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--write", action="store_true", help="regenerate after reviewing the inputs"
    )
    args = parser.parse_args()
    for release in (RELEASE, CONDUCTOR_RELEASE):
        root = ROOT / release
        path = root / "catalog.json"
        manifest = render(root)
        bundle = ROOT / f"catalog-{release}.zip"
        archive = catalog_archive(root, manifest)
        if args.write:
            path.write_text(manifest, encoding="utf-8")
            bundle.write_bytes(archive)
        elif not path.exists() or path.read_bytes() != manifest.encode():
            raise SystemExit(f"Stale {release} catalog. Review inputs before running with --write.")
        elif not bundle.exists() or bundle.read_bytes() != archive:
            raise SystemExit(f"Stale {release} catalog archive. Regenerate with --write.")
        print(f"Verified {len(json.loads(manifest)['examples'])} Toolbox studies for {release}.")


if __name__ == "__main__":
    main()
