#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Stage the full compiler experiment from a fixed, tracked tree and the typed patch."""
from argparse import ArgumentParser
from hashlib import sha256
import io
from pathlib import Path
import subprocess
import tarfile

HERE = Path(__file__).resolve().parent
BASE = "974407b929f5a6c7d45e113cccbb638950845053"
VERSION = "0.4.1~exp3"
PATCH = "804568a23e80a049c535e083e2906a306bbdd726895d1594e65e563429927538"
UPDATED = {
    "libcpp/line-map.cc": "8451e27e4752b4251df91af94d15bf3a07f6cdc04b82ac00041484c46ab962b2",
    "libcpp/include/line-map.h": "f12b89aa05d40f34f2b6e399d1a92087dfbf5e0db37895b85abb26ed2a8cfcab",
}
CHANGELOG = f"""igcc ({VERSION}) unstable; urgency=medium

  * Experiment with a location index that survives relocation of the data array.
  * Keep the ELF backtrace configuration checks from the first experiment.
  * Build fresh C and C++ frontends. Keep the x86-64 baseline.

 -- igcc local builds <igcc@localhost.invalid>  Sun, 20 Dec 2026 15:20:00 +0300

"""


def transform(name, data):
    if name == "VERSION":
        return (VERSION + "\n").encode()
    if name == "packaging/changelog":
        return CHANGELOG.encode() + data
    if name == "tools/build-gcc":
        for before, after in (
            (b"for change in line-resume pch-close pch-defns;",
             b"for change in line-resume pch-close pch-defns location-index;"),
            (b"! -e stamps/igcc-pch-defns &&",
             b"( ! -e stamps/igcc-pch-defns || ! -e stamps/igcc-location-index ) &&"),
        ):
            if data.count(before) != 1:
                raise ValueError("unexpected build recipe")
            data = data.replace(before, after)
    if name in ("patches/gcc14.sha256", "patches/gcc14-amd64.sha256"):
        rows = data.splitlines()
        rows.extend(f"{digest}  {path}".encode() for path, digest in UPDATED.items())
        return b"\n".join(sorted(rows, key=lambda line: line[66:])) + b"\n"
    return data


def stage(dest):
    patch = (HERE / "location-index.patch").read_bytes()
    if sha256(patch).hexdigest() != PATCH:
        raise ValueError("unexpected index patch")
    snapshot = subprocess.check_output(["git", "archive", "--format=tar", BASE], cwd=HERE.parents[1])
    with tarfile.open(fileobj=io.BytesIO(snapshot)) as src, tarfile.open(dest, "x:gz", compresslevel=1) as out:
        changed = set()
        for entry in src:
            if not entry.isfile():
                out.addfile(entry)
                continue
            original = src.extractfile(entry).read()
            data = transform(entry.name, original)
            if data != original:
                changed.add(entry.name)
            entry.size = len(data)
            out.addfile(entry, io.BytesIO(data))
        if changed != {"VERSION", "packaging/changelog", "tools/build-gcc",
                       "patches/gcc14.sha256", "patches/gcc14-amd64.sha256"}:
            raise ValueError(changed)
        extra = tarfile.TarInfo("patches/location-index.patch")
        extra.size = len(patch)
        extra.mtime = src.getmember("VERSION").mtime
        out.addfile(extra, io.BytesIO(patch))


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("dest", type=Path)
    stage(p.parse_args().dest)
