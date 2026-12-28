#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Compare downloaded lab2 assets with the checked-in experiment. No installation or execution."""
from argparse import ArgumentParser
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path, PurePosixPath
import subprocess
import tarfile

from session import VERSION
from routes import HERE, need
from driver import digest

RESULTS = HERE/"results"
NAME = "igcc-lab_"+VERSION+"_amd64"
PUBLIC = NAME.replace("~", ".")
LAB = HERE.parent/"lab"
CLIENT = "usr/bin/igcc-lab-launch"

DOC = "usr/share/doc/igcc-lab/"
LIB = "usr/lib/igcc-lab/"
TOOLS = ["cxx", "nested", "plan.py", "main.py", "measure.py"]
RUN = ["entry.py", "session.py", "workers.py", "routes.py", "environment.inc"]
FILES = {
    "usr/bin/igcc-lab": HERE/"igcc-lab",
    DOC+"README.md": HERE/"README.md",
    **{DOC+f: HERE.parents[1]/f for f in ("COPYING", "NOTICE.md")},
    DOC+"bench.md": LAB/"README.md",
    **{LIB+f: LAB/f for f in TOOLS},
    **{LIB+f: HERE/f for f in RUN},
    LIB+"branch.py": HERE.parent/"experiments/watch/branch.py",
    LIB+"driver.py": HERE.parent/"experiments/resume/driver.py",
}


def file_sha(path):
    with path.open("rb") as f:
        return sha256(f.read()).hexdigest()


def members(tf):
    seen = set()
    for entry in tf:
        path = PurePosixPath(entry.name)
        need(path not in seen and not path.is_absolute() and ".." not in path.parts, "invalid tar path")
        seen.add(path)
        need(entry.uid == entry.gid == 0 and (entry.isdir() or entry.isfile()), "owner or type")
        if entry.isfile():
            yield path, entry.mode, tf.extractfile(entry).read()


def ar(deb, name):
    return subprocess.check_output(["ar", "p", str(deb), name])


def binary(deb, identity):
    names = subprocess.check_output(["ar", "t", str(deb)]).decode().splitlines()
    need(names == ["debian-binary", "control.tar.xz", "data.tar.xz"]
         and ar(deb, "debian-binary") == b"2.0\n", "deb members")
    with tarfile.open(fileobj=BytesIO(ar(deb, names[1])), mode="r:xz") as t:
        control = {str(p): data.decode() for p, _, data in members(t)}
    need(set(control) == {"control", "md5sums"}, "unexpected control scripts")
    meta = control["control"].splitlines()
    for line in ("Package: igcc-lab", "Version: "+VERSION, "Architecture: amd64",
                 "Depends: igcc (= 0.5.0~exp2), python3 (>= 3.11), libc6 (>= 2.34), libssl3t64, cmake (>= 3.20), ninja-build"):
        need(meta.count(line) == 1, "package metadata")
    files = {}
    with tarfile.open(fileobj=BytesIO(ar(deb, names[2])), mode="r:xz") as t:
        for path, mode, data in members(t):
            key = str(path)
            need(mode == (0o755 if path.name in ("cc1plus", "cxx", "nested", "igcc-lab", "igcc-lab-launch") else 0o644),
                 "mode "+key)
            files[key] = digest(data)
            if key == DOC+"build-info":
                info = data.decode().splitlines()
    need(files.keys() == {*FILES, CLIENT, DOC+"copyright", DOC+"build-info", LIB+"cc1plus"}, "installed paths")
    for k, p in FILES.items():
        need(files[k] == file_sha(p), "installed contents "+k)
    need(files[LIB+"cc1plus"] == identity["cc1plus"], "installed compiler")
    need(files[CLIENT] == identity["client"], "launcher")
    for k in ("cc1plus", *TOOLS, *RUN, "branch.py", "driver.py"):
        need(info.count(files[LIB+k]+"  "+k) == 1, "build info")
    need(info.count(identity["reference"]+"  igcc-16-cc1plus") == 1, "base engine")
    for k in (CLIENT, "usr/bin/igcc-lab"):
        need(info.count(files[k]+"  "+Path(k).name) == 1, "client digest")
    print(len(files), "installed files checked")


def sources(src, identity):
    hashes = {}
    meta = {}
    with tarfile.open(src, mode="r|xz") as t:
        for path, _, data in members(t):
            rel = path.relative_to(PUBLIC+"_source")
            key = str(rel)
            if key in ("SHA256SUMS", "binary.sha256"):
                meta[key] = data.decode()
            if key != "SHA256SUMS":
                hashes[key] = digest(data)
            if rel.parts[0] == "next" or key in ("COPYING", "LICENSE", "NOTICE.md", "rebuild") \
                    or rel.parts[0] == "src":
                check = HERE/"rebuild" if key == "rebuild" else HERE.parents[1]/key
                need(file_sha(check) == digest(data), "source mismatch "+key)
    records = [s.split("  ./", 1) for s in meta["SHA256SUMS"].splitlines()]
    need(len(records) == len(hashes) and {k: v for v, k in records} == hashes, "source manifest")
    need(meta["binary.sha256"] == identity["assets"][PUBLIC+".deb"]+"  "+NAME+".deb\n", "unpaired source")
    need(hashes["distfiles/gcc-16.2.0.tar.xz"] ==
         "e6738e29597f733270731aa90600f37ffdc045079dfc27ec7e8192cc81085c3e"
         and hashes["profiles/cc1plus.fdata"] == identity["fdata"]
         and hashes["profiles/compiler.profdata"] == identity["profdata"], "base materials")
    for rel in ("next/lab/prepare", "next/launch/package", "next/lab/compiler.py", "rebuild",
                "next/experiments/watch/generate.py", "next/experiments/qml/patch.py", "next/launch/engine.py",
                "next/launch/client.c", "next/launch/environment.inc", "next/launch/session.py"):
        need(rel in hashes, "missing "+rel)
    print(len(hashes), "source inputs checked")


def verify_assets(directory):
    identity = json.loads((RESULTS/"identity.json").read_text())
    for key, expected in identity["assets"].items():
        p = directory/key
        need(file_sha(p) == expected and (directory/(key+".sha256")).read_text() ==
             expected+"  "+key+"\n", "release digest "+key)
    binary(directory/(PUBLIC+".deb"), identity)
    sources(directory/(PUBLIC+"_source.tar.xz"), identity)


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("directory", type=Path)
    verify_assets(cli.parse_args().directory.absolute())
