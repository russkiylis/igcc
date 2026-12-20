#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Extract pinned GCC, runtime and comparison packages without system installs."""
from argparse import ArgumentParser
from hashlib import file_digest
import json
import os
import platform
from pathlib import Path
import re
from subprocess import run
from urllib.parse import urlsplit

TRIPLES = {"amd64": "x86_64-linux-gnu", "arm64": "aarch64-linux-gnu"}


def check(packages, arch):
    for name, item in packages.items():
        if not re.fullmatch(r"[a-z0-9+.-]+", name) or item["dir"] not in {"new16", "old13", "old15", "llvm", "mold", "binutils"}:
            raise ValueError(name)
        url = urlsplit(item["url"])
        if url.scheme != "https" or url.netloc not in ("snapshot.debian.org", "deb.debian.org", "apt.llvm.org"):
            raise ValueError(item["url"])
        if not re.fullmatch("[a-f0-9]{64}", item["sha256"]) or item["size"] <= 0:
            raise ValueError(name)
    for compiler, version in (("g++-13", "13.5.0"), ("g++-15", "15.3.0"),
                              ("g++-16", "16.2.0"), ("clang-23", "23.1.8")):
        if compiler == "clang-23" and arch == "arm64":
            continue
        if version not in packages[compiler]["version"]:
            raise ValueError(compiler)


def verify(deb, item):
    with deb.open("rb") as f:
        if deb.stat().st_size != item["size"] or file_digest(f, "sha256").hexdigest() != item["sha256"]:
            raise ValueError(f"wrong size or SHA256 for {deb}")


def extract(dest, cache, packages, arch):
    if dest.exists():
        raise FileExistsError(f"use a new directory for the toolchains: {dest}")
    cache.mkdir(exist_ok=True, parents=True)
    for name, item in packages.items():
        deb = cache/(name + ".deb")
        if not deb.is_file():
            tmp = deb.with_suffix(".part")
            run(["curl", "--proto", "=https", "-fsSL", "--retry", "2", "-o", tmp, item["url"]], check=True)
            verify(tmp, item)
            tmp.replace(deb)
        verify(deb, item)
    dest.mkdir(parents=True)
    for name, item in packages.items():
        run(["dpkg-deb", "-x", cache/(name + ".deb"), dest/item["dir"]], check=True)
    lib = Path("usr/lib")/TRIPLES[arch]
    for d in ("old13", "old15"):
        if not (dest/d).is_dir():
            continue
        (dest/d/lib).mkdir(exist_ok=True, parents=True)
        for so in (dest/"new16"/lib).glob("lib*.so.*"):
            path = dest/d/lib/so.name
            if not path.is_symlink() and not path.exists():
                path.symlink_to(os.path.relpath(so, path.parent))
    if (dest/"binutils").is_dir():
        folder = dest/"binutils/assembler"
        folder.mkdir()
        (folder/"as").symlink_to("../usr/bin/"+TRIPLES[arch]+"-as")
        # GCC looks here before its absolute /usr/bin target name. This is
        # only the unpacked Debian control, not the system toolchain.
        libexec = dest/"new16/usr/libexec/gcc"/TRIPLES[arch]/"16"
        if (libexec/"cc1plus").is_file():
            (libexec/"as").symlink_to(os.path.relpath(folder/"as", libexec))
    print("Toolchains extracted into", dest)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--into", type=Path, help="new directory, omit for offline checks only")
    p.add_argument("--cache", type=Path, help="directory containing downloaded debs")
    p.add_argument("--arch", choices=TRIPLES, default={"aarch64": "arm64", "arm64": "arm64"}.get(
        platform.machine(), "amd64"), help="Debian architecture for the comparison")
    group = p.add_mutually_exclusive_group()
    group.add_argument("--only-gcc16", action="store_true", help="only fetch Debian GCC 16.2 and its runtime")
    group.add_argument("--compat", choices=("13", "15"), nargs="+", help="older drivers plus runtime libraries")
    group.add_argument("--only-binutils", action="store_true", help="GNU assembler for Debian arm64 GCC 16")
    group.add_argument("--only-mold", action="store_true", help="isolated mold 3.0 and its allocator")
    p.add_argument("--with-mold", action="store_true", help="also extract the newer linker")
    a = p.parse_args()
    entries = json.loads(Path(__file__).with_name(f"versions-{a.arch}.json").read_text())
    check(entries, a.arch)
    groups = {"new16", "old13", "old15", "llvm"}
    if a.only_gcc16:
        groups = {"new16"}
    if a.only_mold:
        groups = {"mold"}
    if a.only_binutils:
        if a.arch != "arm64":
            p.error("--only-binutils is specific to the arm64 package set")
        groups = {"binutils"}
    if a.compat:
        groups = {"old"+major for major in a.compat}
    if a.arch == "arm64" and "new16" in groups:
        groups.add("binutils")
    if a.with_mold:
        groups.add("mold")
    packages = {k: v for k, v in entries.items() if v["dir"] in groups or
                (a.compat and v["dir"] == "new16" and k.startswith("lib") and not k.endswith("-dev"))}
    if a.into:
        extract(a.into.resolve(), a.cache or a.into.resolve().with_suffix(".debs"), packages, a.arch)
    elif a.cache:
        for name, item in packages.items():
            verify(a.cache/(name+".deb"), item)
    print("Checked", len(packages), "manifest entries")
