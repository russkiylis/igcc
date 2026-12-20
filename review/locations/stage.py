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


OPT_PATCH = "f826c77b0dbab7d9f64d74a172f3d82e8ede276788bde0b09c2bf46d44586f76"
OPT_SOURCE = "c465cae66b70a308e4b4e1d49e392b72dc780dfd0119b8bf99eb8a0b862c748e"
OPT_VERSION = "0.4.1~exp4"
OPT_LOG = f"""igcc ({OPT_VERSION}) unstable; urgency=medium

  * Test exact matches against the default optimization settings.
  * Keep the ordinary GCC lookup on every representation mismatch.
  * Retain the location index and the checked ELF backtrace configuration.

 -- igcc local builds <igcc@localhost.invalid>  Sun, 20 Dec 2026 16:55:00 +0300

"""


X86_PATCH = "04f7656dfa99bb357e4e9507e306e02df4862c2534c0e06560ffeccf33d6f8dc"
X86_SOURCE = "1b8f9a60bebf7a072367d1c230d1a7b0d93e5e14b15bbe929cb9996a3a9b730b"
X86_VERSION = "0.4.1~exp5"
X86_LOG = f"""igcc ({X86_VERSION}) unstable; urgency=medium

  * Test reuse of validated function target options in x86 system headers.
  * Start from exp3. Preserve the location index, ELF backtraces and ISA baseline.
  * Keep the regular validation path for nonmatching and diagnostic cases.

 -- igcc local builds <igcc@localhost.invalid>  Sun, 20 Dec 2026 17:37:00 +0300

"""


VIS_PATCH = "15e5f7ed38c8d1e292ea52c3a05e3666cbb4282ea8f1fb496c369ca275c25f37"
VIS_SOURCE = "47d70067cb2cec1b5a5efc9f6660e72786d39b92bfcbfe5c3850e0007a2d1e55"
VIS_VERSION = "0.4.1~exp6"
VIS_LOG = f"""igcc ({VIS_VERSION}) unstable; urgency=medium

  * Add an amd64 experiment with visibility of simple C++ types and signatures.
  * Keep exp5 target validation, location indexing and ELF backtraces.

 -- igcc local builds <igcc@localhost.invalid>  Sun, 20 Dec 2026 19:07:00 +0300

"""


def transform(name, data, *, options=False, x86=False, visibility=False):
    if name == "VERSION":
        version = X86_VERSION if x86 else OPT_VERSION if options else VERSION
        return ((VIS_VERSION if visibility else version) + "\n").encode()
    if name == "packaging/changelog":
        log = X86_LOG if x86 else OPT_LOG if options else ""
        return ((VIS_LOG if visibility else "") + log + CHANGELOG).encode() + data
    if name == "tools/build-gcc":
        if x86:
            anchor = b"for change in amd64-scanner amd64-memory;"
            if data.count(anchor) != 1:
                raise ValueError("unexpected amd64 build recipe")
            layer = b" simple-type-visibility" if visibility else b""
            data = data.replace(anchor, anchor[:-1] + b" ixreuse" + layer + b";")
        extra = b"location-index optbytes" if options else b"location-index"
        need = b" || ! -e stamps/igcc-optbytes" if options else b""
        for before, after in (
            (b"for change in line-resume pch-close pch-defns;",
             b"for change in line-resume pch-close pch-defns " + extra + b";"),
            (b"! -e stamps/igcc-pch-defns &&",
             b"( ! -e stamps/igcc-pch-defns || ! -e stamps/igcc-location-index" + need + b" ) &&"),
        ):
            if data.count(before) != 1:
                raise ValueError("unexpected build recipe")
            data = data.replace(before, after)
    if name in ("patches/gcc14.sha256", "patches/gcc14-amd64.sha256"):
        rows = data.splitlines()
        if x86 and name == "patches/gcc14-amd64.sha256":
            rows.append(f"{X86_SOURCE}  gcc/config/i386/i386-options.cc".encode())
            if visibility:
                rows.append(f"{VIS_SOURCE}  gcc/cp/decl2.cc".encode())
        if options:
            rows.append(f"{OPT_SOURCE}  gcc/tree.cc".encode())
        rows.extend(f"{digest}  {path}".encode() for path, digest in UPDATED.items())
        return b"\n".join(sorted(rows, key=lambda line: line[66:])) + b"\n"
    return data


def stage(dest, *, options=False, x86=False, visibility=False):
    x86 = x86 or visibility
    if options and x86:
        raise ValueError("use one GCC change per experiment")
    patch = (HERE / "location-index.patch").read_bytes()
    if sha256(patch).hexdigest() != PATCH:
        raise ValueError("unexpected index patch")
    extra_patches = {"location-index": patch}
    if options:
        body = (HERE.parent / "options/optbytes.patch").read_bytes()
        if sha256(body).hexdigest() != OPT_PATCH:
            raise ValueError("unexpected options patch")
        extra_patches["optbytes"] = body
    if x86:
        body = (HERE.parent / "options/ixreuse.patch").read_bytes()
        if sha256(body).hexdigest() != X86_PATCH:
            raise ValueError("unexpected target reuse patch")
        extra_patches["ixreuse"] = body
    if visibility:
        body = (HERE.parent / "walk/visibility2.patch").read_bytes()
        if sha256(body).hexdigest() != VIS_PATCH:
            raise ValueError("unexpected visibility patch")
        extra_patches["simple-type-visibility"] = body
    snapshot = subprocess.check_output(["git", "archive", "--format=tar", BASE], cwd=HERE.parents[1])
    with tarfile.open(fileobj=io.BytesIO(snapshot)) as src, tarfile.open(dest, "x:gz", compresslevel=1) as out:
        changed = set()
        for entry in src:
            if not entry.isfile():
                out.addfile(entry)
                continue
            original = src.extractfile(entry).read()
            data = transform(entry.name, original, options=options, x86=x86, visibility=visibility)
            if data != original:
                changed.add(entry.name)
            entry.size = len(data)
            out.addfile(entry, io.BytesIO(data))
        if changed != {"VERSION", "packaging/changelog", "tools/build-gcc",
                       "patches/gcc14.sha256", "patches/gcc14-amd64.sha256"}:
            raise ValueError(changed)
        for stem, contents in extra_patches.items():
            extra = tarfile.TarInfo(f"patches/{stem}.patch")
            extra.size = len(contents)
            extra.mtime = src.getmember("VERSION").mtime
            out.addfile(extra, io.BytesIO(contents))


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("dest", type=Path)
    g = p.add_mutually_exclusive_group()
    g.add_argument("--visibility", action="store_true", help="add C++ visibility shortcut on exp5 (exp6)")
    g.add_argument("--x86", action="store_true", help="reuse x86 target pragma validation on exp3 (exp5)")
    g.add_argument("--options", action="store_true", help="include exact optimization state lookup (exp4)")
    args = p.parse_args()
    stage(args.dest, options=args.options, x86=args.x86, visibility=args.visibility)
