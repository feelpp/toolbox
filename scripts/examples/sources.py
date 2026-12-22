# SPDX-FileContributor: Christophe Prud'homme <christophe.prudhomme@feelpp.org>
#
# SPDX-FileCopyrightText: 2026 University of Strasbourg
#
# SPDX-License-Identifier: GPL-3.0-only

"""Read the pinned example trees locally. Never execute the case files."""

from __future__ import annotations

import hashlib
import json
import os
import posixpath
import re
import subprocess
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path, PurePosixPath

from topics import NAMES, RUNS

ROOT = Path(__file__).resolve().parents[2]
MODULES = ROOT / "toolboxes/modules"
TAG = "v0.112.0"
LAUNCHER = "8e16e3b2cb20fa3dfff844d09d080e5ad171ebce"
LAUNCHER_PACKAGE = "feelpp-cli==0.1.0"
STUDIES = "9d31707637dab91949cfb8b078cec587e496cb24"
# A squash can drop the input commit from the local history. Check the content
# by its tree ID and reserve the commit ID for the permanent source links.
SOLID_STUDIES = "d63ee06fe24ce720903b77b01998411afc43d284"
SOLID_FOLDER = "toolboxes/modules/csm/examples"
SOLID_TREE = "7887f2365054c329b9f408b9bc0ff5fad9c76c1a"
RENAMES = {"solid": "csm", "fluid": "cfd", "coefficientformpdes": "cfpdes"}


def git(repo: Path, *args: str, data: bytes = b"") -> bytes:
    """Read local Git objects, including symlinks, without following them on disk."""
    return subprocess.check_output(
        ["git", "-C", repo, *args], input=data, env={**os.environ, "GIT_NO_LAZY_FETCH": "1"}
    )


def tree(repo: Path, ref: str, folder: str) -> dict[str, tuple[str, str]]:
    """Return repository paths mapped to Git modes and object IDs."""
    files = {}
    for entry in git(repo, "ls-tree", "-rz", ref, "--", folder).split(b"\0"):
        if entry:
            header, name = entry.decode().split("\t", 1)
            mode, kind, oid = header.split()
            if kind == "blob":
                files[name] = (mode, oid)
    return files


def read_configs(repo: Path, files: dict[str, tuple[str, str]]) -> dict[str, str]:
    """Read only CFG blobs in one batch, preserving duplicates and input order."""
    configs = {k: v[1] for k, v in files.items() if k.endswith(".cfg")}
    request = "".join(oid + "\n" for oid in configs.values())
    stream = BytesIO(git(repo, "cat-file", "--batch", data=request.encode()))
    result = {}
    for path, oid in configs.items():
        actual, kind, size = stream.readline().decode().split()
        if actual != oid or kind != "blob":
            raise ValueError(f"Unexpected object for {path}")
        result[path] = stream.read(int(size)).decode()
        stream.read(1)
    return result


@dataclass(frozen=True)
class Case:
    """A tracked path and its direct dependencies, independent of any execution."""

    module: str
    source: str
    path: str
    relative: str
    inputs: tuple[str, ...]
    settings: tuple[str, ...]
    issues: tuple[str, ...]
    command: str = ""
    alias: str = ""


def parse(text: str, path: str) -> tuple[list[str], list[str], list[str]]:
    """Extract explicit CFG settings and direct files in order, without inferring defaults."""
    files, settings, issues = [], [], []
    if not text.strip():
        issues.append("Empty configuration")
    for line in text.splitlines():
        line = line.partition("#")[0].strip()
        if not line or line.startswith((";", "//")):
            continue
        key, _, value = line.partition("=")
        key, value = key.strip(), value.strip()
        if key == "case.dimension" and value in ("1", "2", "3"):
            settings.append(value + "D")
        if key == "case.discretization" and re.fullmatch(r"[a-zA-Z0-9]+", value):
            settings.append(value)
        for match in re.finditer(r"""\$cfgdir/([^\s"']+\.(?:json|geo|msh))\b""", value):
            files.append(posixpath.normpath(posixpath.join(posixpath.dirname(path), match[1])))
        if re.search(r"\.(?:json|geo|msh)\b", value) and "$cfgdir/" not in value:
            issues.append("Check the external file path")
    return files, settings, list(dict.fromkeys(issues))


def cases(
    repo: Path, ref: str, source: str, commands: dict[str, str]
) -> tuple[list[Case], set[str]]:
    """Enumerate both standard case folders and CFGs outside them."""
    solver = source == "Solver"
    folder = "toolboxes" if solver else "toolboxes/modules"
    files = tree(repo, ref, folder)
    if not solver:
        files = {p: v for p, v in files.items() if "/examples/" in p}
        current = tree(repo, "HEAD", folder)
        if ref == STUDIES and repo == ROOT:
            if git(repo, "rev-parse", f"HEAD:{SOLID_FOLDER}").decode().strip() != SOLID_TREE:
                raise ValueError("Solid inputs have changed. Review the pinned Solid tree.")
            prefix = SOLID_FOLDER + "/"
            files = {path: obj for path, obj in files.items() if not path.startswith(prefix)}
            files.update({path: obj for path, obj in current.items() if path.startswith(prefix)})
        if files != {p: v for p, v in current.items() if "/examples/" in p}:
            raise ValueError("Study inputs have changed. Review the pinned study revision.")
        if git(
            repo,
            "status",
            "--porcelain",
            "--untracked-files=all",
            "--",
            "toolboxes/modules/*/examples/",
        ):
            raise ValueError("Commit or review pending changes to study inputs first.")
    result = []
    configs = read_configs(repo, files)
    for path, text in configs.items():
        parts = path.removeprefix(folder + "/").split("/")
        module = RENAMES.get(parts[0], parts[0])
        if module not in NAMES:
            raise ValueError(f"Unmapped toolbox: {path}")
        relative = "/".join(parts[2:] if parts[1] in ("cases", "examples") else parts[1:])
        if files[path][0] == "120000":
            target = posixpath.normpath(posixpath.join(posixpath.dirname(path), text))
            if target not in configs or files[target][0] == "120000":
                raise ValueError(f"Invalid or chained alias: {path}")
            result.append(Case(module, source, path, relative, (), (), (), alias=target))
            continue
        inputs, settings, issues = parse(text, path)
        for dep in inputs:
            if dep not in files:
                issues.append("Missing " + PurePosixPath(dep).name)
        if path.endswith(("/pc.cfg", "/pmm_gamg_gamg.cfg")):
            issues.append("Solver settings only")
        if module == "generator":
            issues.append("Generate inputs first")
        if "/attic/" in path:
            issues.append("Unmaintained")
        result.append(
            Case(
                module,
                source,
                path,
                relative,
                tuple(inputs),
                tuple(settings),
                tuple(issues),
                commands.get(path, ""),
            )
        )
    return result, set(files)


def solid_results() -> dict[str, dict]:
    """Return one record per measured variant, including both T9 geometries."""
    manifest = Path(__file__).with_name("solid-results.json")
    return json.loads(manifest.read_text(encoding="utf-8"))


def check_solid_commands(examples: dict[str, dict], paths: set[str]) -> None:
    """Compare the launcher with the reviewed inputs and recorded solver options."""
    results = solid_results()
    expected = {key.replace("-", " ", 1) for key in results}
    actual = {name for name in examples if name.startswith("solid ")} - RUNS.keys()
    if expected != actual:
        raise ValueError(f"Unmatched Solid commands: {sorted(expected ^ actual)}")
    for key, result in results.items():
        name = key.replace("-", " ", 1)
        case = examples[name]
        path = result["cfg"]
        manual = path.startswith(SOLID_FOLDER + "/")
        installed = "/usr/share/feelpp/data/testcases/" + path
        if (
            path not in paths
            or case["config"] != (path if manual else installed)
            or case["program"] != "feelpp_toolbox_solid"
            or case.get("options", []) != result["options"]
            or ("input_archive" in case) != manual
        ):
            raise ValueError(f"Check the Solid recipe for {name}")
        if not manual:
            continue
        archive = case["input_archive"]
        cfg = ROOT / path
        if (
            archive["file"] != result["archive_id"]
            or archive["sha256"] != result["archive_sha256"]
            or cfg.name not in archive["files"]
        ):
            raise ValueError(f"Check the input archive for {name}")
        for filename, digest in archive["files"].items():
            if hashlib.sha256(cfg.with_name(filename).read_bytes()).hexdigest() != digest:
                raise ValueError(f"Check {filename} for {name}")


def has_field_view(command: str, section: str) -> bool:
    indexes = {
        "electric quarter-turn": "quarterturn/electric-quarter-turn.json",
        "heat thermo2d": "thermo2d/heat-thermo2d.json",
        "heatfluid cavity": "naturalconvection/heatfluid-cavity.json",
        "thermoelectric test": "joule-heating/thermoelectric-test.json",
    }
    if command not in indexes:
        return "role=vtk-scene" in section
    target = "xref:attachment$" + indexes[command] + "["
    return any(
        line.startswith(target) and line.endswith(",role=study-view]") for line in section.splitlines()
    )


def inventory(repo: Path) -> tuple[list[Case], set[str]]:
    """Join verified runs by exact packaged path and check their published manual anchors."""
    launch = json.loads(git(repo, "show", f"{LAUNCHER}:ops/cli/src/feelpp/simulate/release.json"))
    if (
        launch["release"] != TAG
        or launch["commit"] != git(repo, "rev-parse", TAG + "^{commit}").decode().strip()
    ):
        raise ValueError("Launcher and solver revisions disagree")
    commands = {}
    for name in RUNS:
        example = launch["examples"][name]
        path = example["config"].removeprefix("/usr/share/feelpp/data/testcases/")
        if path in commands:
            raise ValueError(f"Review distinct run variants for {path}")
        if name == "fluid cfd3-start" and "--ts.time-final=0.1" not in example["options"]:
            raise ValueError("Wrong CFD3 time window")
        commands[path] = name
    solver, sources = cases(repo, TAG, "Solver", commands)
    docs, studies = cases(ROOT, STUDIES, "Study", {})
    check_solid_commands(launch["examples"], {c.path for c in solver + docs if c.module == "csm"})
    matched = set()
    for case in solver:
        if case.command:
            manual = (MODULES / case.module / "pages/manual.adoc").read_text()
            anchor = "[[" + case.command.replace(" ", "-") + "]]"
            section = manual.split(anchor)[-1].split("\n[[")[0]
            if (
                case.issues
                or manual.count(anchor) != 1
                or f"\nfpp run {case.command}\n" not in section
                or not has_field_view(case.command, section)
                or "Inputs and results (ZIP)" not in section
            ):
                raise ValueError(f"Review the published result for {case.command}")
            matched.add(case.command)
    if matched != set(RUNS):
        raise ValueError(f"Missing packaged commands: {set(RUNS) - matched}")
    related = set()
    for folder in ("python/notebooks", "mor", "feelpp/quickstart"):
        related.update(tree(repo, TAG, folder))
    return solver + docs, sources | studies | related
