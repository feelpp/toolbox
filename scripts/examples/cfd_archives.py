# SPDX-FileCopyrightText: 2026 University of Strasbourg
# SPDX-License-Identifier: GPL-3.0-only
"""Check CFD reference files by public Girder ID and compare their fpp inputs.

Defaults to offline verification. Supply one or more local public staging
directories via --source, then add --download to fill remaining gaps with
anonymous HTTPS requests. No archive member is extracted or executed.
"""

import argparse
import hashlib
import json
import os
import re
import tempfile
import urllib.request
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

from cfd_records import inventory as records_for
from cfd_records import unique
from fpp_catalog import RELEASE, ROOT

LAUNCHER = ROOT / RELEASE
CAP = 250_000_000


def read_json(data):
    return json.loads(data, object_pairs_hook=unique)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def inventory(records):
    """Validate identities and bound the whole batch before reading any asset."""
    if not records or len({r["selector"] for r in records}) != len(records):
        raise ValueError("expected distinct CFD selectors")
    assets = {}
    for record in records:
        for item in record["assets"].values():
            key = item["file_id"]
            if (
                not re.fullmatch("[0-9a-f]{24}", key)
                or key in assets
                or type(item["size"]) is not int
                or not 0 < item["size"] < CAP
                or not re.fullmatch("[0-9a-f]{64}", item["sha256"])
            ):
                raise ValueError(f"invalid or duplicate Girder descriptor for {key}")
            assets[key] = item
    total = sum(item["size"] for item in assets.values())
    if total + len(assets) > CAP:
        raise ValueError("declared bytes exceed download budget")
    print(f"{len(assets)} files, {total:,} bytes at most", flush=True)
    return assets


def checked(data, item):
    if len(data) != item["size"] or digest(data) != item["sha256"]:
        raise ValueError(f"bad length or SHA-256 for {item['file_id']}")
    return data


def write_once(cache, item, data):
    """Publish a verified file atomically without replacing an existing entry."""
    data = checked(data, item)
    with tempfile.NamedTemporaryFile(dir=cache) as tmp:
        tmp.write(data)
        tmp.flush()
        os.link(tmp.name, cache / item["file_id"])


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def download(cache, item):
    """No credentials, redirects, cookies, proxies, or unbounded retries."""
    url = f"https://girder.math.unistra.fr/api/v1/file/{item['file_id']}/download"
    client = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
    with client.open(url, timeout=60) as response:
        if response.status != 200:
            raise ValueError(f"{url} returned HTTP {response.status}")
        write_once(cache, item, response.read(item["size"] + 1))


def populate(cache, assets, sources, fetch):
    """Reuse exact bytes by hash even when a staging file has a different name."""
    if fetch or sources:
        cache.mkdir(parents=True, exist_ok=True)
    missing = {}
    for key, item in assets.items():
        path = cache / key
        if path.is_symlink():
            raise ValueError(f"unexpected symlink {key}")
        if path.exists():
            if path.stat().st_size != item["size"]:
                raise ValueError(f"wrong cache length {key}")
            checked(path.read_bytes(), item)
        else:
            missing[item["sha256"]] = item
    if len(missing) != sum(not (cache / k).exists() for k in assets):
        raise ValueError("unexpected duplicate asset hash")
    print(f"{len(assets) - len(missing)} already cached")
    sizes = {item["size"] for item in missing.values()}
    for root in sources:
        if not root.is_dir():
            raise FileNotFoundError(root)
        for path in root.rglob("*"):
            if not missing:
                break
            if (
                path.is_symlink()
                or not path.is_file()
                or path.stat().st_size not in sizes
            ):
                continue
            data = path.read_bytes()
            item = missing.pop(digest(data), None)
            if item:
                write_once(cache, item, data)
    total = sum(item["size"] for item in missing.values())
    print(f"{len(missing)} missing after staging, {total:,} bytes", flush=True)
    if missing and not fetch:
        raise SystemExit(
            "offline. Missing IDs: " + ", ".join(i["file_id"] for i in missing.values())
        )
    if missing:
        with ThreadPoolExecutor(max_workers=3) as pool:
            list(pool.map(lambda item: download(cache, item), missing.values()))
    for key, item in assets.items():
        checked((cache / key).read_bytes(), item)
    print(f"Verified size and SHA-256 for all {len(assets)} cached files.", flush=True)


def require(condition, label):
    if not condition:
        raise ValueError(label)


def contents(cache, record, role):
    item = record["assets"][role]
    return checked((cache / item["file_id"]).read_bytes(), item)


def inspect_archive(cache, record, catalog):
    """Match the isolated fpp entry, inputs and member digests without extraction."""
    selector = record["selector"]
    require(
        re.fullmatch(r"fluid [a-z0-9][a-z0-9.-]*", selector), f"selector {selector}"
    )
    entry = catalog["examples"][selector]
    require(entry["config"] == record["config"], f"config {selector}")
    recipe = read_json(contents(cache, record, "recipe"))
    require(recipe["inputs"] == entry["files"], f"recipe inputs {selector}")
    require(recipe["command"].startswith(f"fpp run {selector} "), f"command {selector}")
    if "girder_folder" in recipe:
        require(
            recipe["girder_folder"].endswith("/" + record["path"]), f"path {selector}"
        )
    for role, asset in record["assets"].items():
        if role == "recipe":
            continue
        if isinstance(recipe[role], dict):
            require(recipe[role]["size"] == asset["size"], f"{selector} {role} size")
            expected = recipe[role]["sha256"]
        else:
            expected = recipe[role + "_sha256"]
        require(expected == asset["sha256"], f"{selector} {role} digest")
    require(
        contents(cache, record, "figure").startswith(b"\x89PNG\r\n\x1a\n"),
        f"PNG {selector}",
    )

    with ZipFile(BytesIO(contents(cache, record, "archive"))) as archive:
        names = set(archive.namelist())
        require(len(names) == len(archive.infolist()), f"duplicate ZIP path {selector}")
        require(
            sum(m.file_size for m in archive.infolist()) < 50_000_000,
            f"expanded size {selector}",
        )
        for path in names:
            parts = path.split("/")
            require(
                not (set(parts) & {"", ".", ".."}) and "\\" not in path,
                f"ZIP path {path!r}",
            )
        embedded = [name for name in names if name.split("/")[-1] == "catalog.json"]
        require(len(embedded) == 1, f"catalog count {selector}")
        path = embedded[0]
        require(
            path in ("catalog.json", RELEASE + "/catalog.json"), f"catalog path {path}"
        )
        require(
            "--catalog " + path + " " in recipe["command"] + " ",
            f"catalog flag {selector}",
        )
        source = read_json(archive.read(path))
        require(
            source["release"] == RELEASE and source["schema"] == catalog["schema"],
            selector,
        )
        require(source["examples"] == {selector: entry}, f"archived entry {selector}")
        folder = selector.replace(" ", "/") + "/"
        prefix = path.removesuffix("catalog.json") + folder
        for filename, expected in entry["files"].items():
            require(re.fullmatch(r"[\w.-]+", filename), f"filename {filename}")
            require(
                digest(archive.read(prefix + filename)) == expected,
                f"ZIP {selector}/{filename}",
            )
            require(
                digest((LAUNCHER / folder / filename).read_bytes()) == expected,
                f"working catalog {selector}/{filename}",
            )

        # Read all members to enforce CRC and any supplied SHA-256 manifest.
        hashes = {name: digest(archive.read(name)) for name in sorted(names)}
        if "members" in recipe:
            require(hashes == recipe["members"], f"recipe member hashes {selector}")
        if "SHA256SUMS" in names:
            lines = archive.read("SHA256SUMS").decode().splitlines()
            sums = unique(
                (name, sha) for sha, name in (line.split(None, 1) for line in lines)
            )
            actual = {name: sha for name, sha in hashes.items() if name != "SHA256SUMS"}
            require(sums == actual, f"internal member hashes {selector}")
        require(
            "members" in recipe or "SHA256SUMS" in names, f"member manifest {selector}"
        )
        return len(entry["files"]), len(hashes)


def audit(cache, records):
    """Validate all replay bundles offline and report counts by physical study."""
    catalog = read_json((LAUNCHER / "catalog.json").read_bytes())
    require(
        catalog["release"] == RELEASE and catalog["schema"] == "feelpp-toolbox/v1",
        RELEASE,
    )
    cases, files, members = Counter(), Counter(), Counter()
    for record in records:
        study = record["study"]
        file_count, member_count = inspect_archive(cache, record, catalog)
        cases[study] += 1
        files[study] += file_count
        members[study] += member_count
    print("study,variants,inputs,zip_members")
    for study in sorted(cases):
        print(study, cases[study], files[study], members[study], sep=",")
    print(
        "total",
        sum(cases.values()),
        sum(files.values()),
        sum(members.values()),
        sep=",",
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache", type=Path, help="directory of files by Girder ID")
    parser.add_argument(
        "--study", action="append", default=[], help="select a study slug"
    )
    parser.add_argument("--source", nargs="+", type=Path, default=[])
    parser.add_argument("--download", action="store_true")
    args = parser.parse_args()
    records = records_for(studies=args.study)
    populate(args.cache, inventory(records), args.source, args.download)
    audit(args.cache, records)
    records_for(studies=args.study, cache=args.cache)


if __name__ == "__main__":
    main()
