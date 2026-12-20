#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Reproduce the isolated amd64 comparison tools, without any system installs."""
from argparse import ArgumentParser
from hashlib import file_digest
import json
from pathlib import Path
import re
from subprocess import run
from urllib.parse import urlsplit

MANIFEST = Path(__file__).with_name("versions-amd64.json")
DEBS = json.loads(MANIFEST.read_text())


def check():
    for name, item in DEBS.items():
        if not re.fullmatch(r"[a-z0-9+.-]+", name) or item["dir"] not in {"new16", "old13", "old15", "llvm"}:
            raise ValueError(name)
        url = urlsplit(item["url"])
        if url.scheme != "https" or url.netloc not in ("snapshot.debian.org", "deb.debian.org", "apt.llvm.org"):
            raise ValueError(item["url"])
        if not re.fullmatch("[a-f0-9]{64}", item["sha256"]) or item["size"] <= 0:
            raise ValueError(name)
    for compiler, version in (("g++-13", "13.5.0"), ("g++-15", "15.3.0"),
                              ("g++-16", "16.2.0"), ("clang-23", "23.1.8")):
        if version not in DEBS[compiler]["version"]:
            raise ValueError(compiler)


def verify(deb, item):
    with deb.open("rb") as f:
        if deb.stat().st_size != item["size"] or file_digest(f, "sha256").hexdigest() != item["sha256"]:
            raise ValueError(f"wrong size or SHA256 for {deb}")


def extract(dest, cache):
    if dest.exists():
        raise FileExistsError(f"use a new directory for the toolchains: {dest}")
    cache.mkdir(exist_ok=True, parents=True)
    for name, item in DEBS.items():
        deb = cache/(name + ".deb")
        if not deb.is_file():
            tmp = deb.with_suffix(".part")
            run(["curl", "--proto", "=https", "-fsSL", "--retry", "2", "-o", tmp, item["url"]], check=True)
            verify(tmp, item)
            tmp.replace(deb)
        verify(deb, item)
    dest.mkdir(parents=True)
    for name, item in DEBS.items():
        run(["dpkg-deb", "-x", cache/(name + ".deb"), dest/item["dir"]], check=True)
    lib = Path("usr/lib/x86_64-linux-gnu")
    for d in ("old13", "old15"):
        (dest/d/lib).mkdir(exist_ok=True, parents=True)
        for so in (dest/"new16"/lib).glob("lib*.so.*"):
            path = dest/d/lib/so.name
            if not path.is_symlink() and not path.exists():
                path.symlink_to(so)
    print("Toolchains extracted into", dest)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--into", type=Path, help="new directory, omit for offline checks only")
    p.add_argument("--cache", type=Path, help="directory containing downloaded debs")
    a = p.parse_args()
    check()
    if a.into:
        extract(a.into.resolve(), a.cache or a.into.resolve().with_suffix(".debs"))
    elif a.cache:
        for name, item in DEBS.items():
            verify(a.cache/(name+".deb"), item)
    print("Checked", len(DEBS), "manifest entries")
