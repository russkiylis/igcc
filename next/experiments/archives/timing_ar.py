#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Compare archive programs on identical CMake builds. No custom static library recipe."""
from argparse import ArgumentParser
import gzip
from hashlib import sha256
import json
import os
from pathlib import Path
import shlex
import shutil
from statistics import median
import subprocess
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]/"launch"))
import edits
from projects import CXX, LAUNCH, digest, extract, outputs, prefixes, qml, query, require

TOOLS = dict(gnu=("/usr/bin/ar", "/usr/bin/ranlib"), llvm=("/usr/bin/llvm-ar-19", "/usr/bin/llvm-ranlib-19"))
ORDERS = (("gnu", "llvm"), ("llvm", "gnu"), ("llvm", "gnu"), ("gnu", "llvm"))
LIBRARY = "lib/qtcreator/libsdktoolLib.a"
FLAGS = "f29686e3cddb703f07e22701ad3d4149d77bdbc85fb6f3c77f42a1a4b83e164c"


def settings(folder, targets, side):
    cmd = shlex.split(query(folder, "ninja", "-t", "commands", LIBRARY).splitlines()[-1])
    ar, ranlib = TOOLS[side]
    begin = cmd.index(ar)
    end = cmd.index("&&", begin)
    members = cmd[begin+3:end]
    require(cmd[begin+1:begin+3] == ["qc", LIBRARY] and cmd[end+1:end+3] == [ranlib, LIBRARY],
            ("unexpected archive command", cmd[:10], cmd[-5:]))
    require(sorted(members) == sorted(t for t in targets if t.startswith("CMakeFiles/sdktoolLib.dir/")),
            "different static target")
    require(len(members) == len(set(Path(k).name for k in members)) == 23, "ambiguous archive members")
    return members


def check_members(folder, paths):
    # Use GNU ar as an independent reader for both ordinary archives.
    names = query(folder, "/usr/bin/ar", "t", LIBRARY).splitlines()
    require(names == [Path(k).name for k in paths], "unexpected archive order")
    listing = query(folder, "/usr/bin/ar", "tv", LIBRARY).splitlines()
    require(len(listing) == len(paths), "archive directory")
    expected = sha256()
    for path, line in zip(paths, listing):
        obj = (folder/path).read_bytes()
        parts = line.split()
        require(parts[-1] == Path(path).name and int(parts[2]) == len(obj), "member length")
        expected.update(obj)
    raw = subprocess.check_output(["/usr/bin/ar", "p", LIBRARY], cwd=folder, env=qml.ENV, timeout=60)
    require(expected.hexdigest() == digest(raw), "different member bytes")
    return expected.hexdigest()


def totals(record):
    later = record["steps"][1:]
    return (record["steps"][0]["ns"]/1e9, sum(r["ns"] for r in later)/1e9,
            sum(r["ninja"]["ms"]["archive"] for r in later)/1000,
            sum(r["ninja"]["ms"]["link"] for r in later)/1000)


def run(root, args):
    qml.ENV.update(QT_HASH_SEED="0", LC_ALL="C.UTF-8")
    src = extract(root, args.input)
    originals = {k: (src/k).read_bytes() for k in edits.EDITS}
    steps = [(k, change, data) for k, buf in originals.items() for change, data in edits.changes(k, buf).items()]
    tools = {k: [dict(version=query(root, cmd, "--version").splitlines()[0],
                       binary=digest(Path(cmd).read_bytes())) for cmd in pair] for k, pair in TOOLS.items()}
    doc = dict(format=1, jobs=2, mode=args.mode, source=prefixes.ARCHIVE_SHA, tools=tools,
               engine=qml.compiler(Path("/usr/lib/igcc-lab/cxx")), reference=qml.compiler(CXX),
               client=digest(LAUNCH.read_bytes()), harness=digest(Path(__file__).read_bytes()),
               launch=digest(Path(edits.__file__).read_bytes()),
               original={k:digest(b) for k, b in originals.items()},
               edits=[dict(file=k, change=change, source=digest(data)) for k, change, data in steps],
               products=[], runs=[])

    def one(side):
        folder = root/"build"
        for k, data in originals.items():
            (src/k).write_bytes(data)
            os.utime(src/k, (edits.EPOCH, edits.EPOCH))
        # On a second configure, the cache can list LLVM while Ninja still runs
        # the GNU programs recorded during compiler detection. Set both at once.
        ar, ranlib = TOOLS[side]
        require(not folder.exists(), "old CMake tree")
        query(root, "cmake", "-G", "Ninja", "-S", src, "-B", folder, "-DCMAKE_CXX_COMPILER="+str(CXX),
              "-DCMAKE_CXX_FLAGS=-O0 -g0", "-DCMAKE_AUTOGEN_PARALLEL=2", "-DCMAKE_BUILD_TYPE=",
              "-DCMAKE_UNITY_BUILD=OFF", "-DCMAKE_DISABLE_PRECOMPILE_HEADERS=ON",
              "-DWITH_CCACHE_SUPPORT=OFF", "-DWITH_SCCACHE_SUPPORT=OFF",
              "-DQT_DIR=/usr/lib/x86_64-linux-gnu/cmake/Qt6", "-DCMAKE_EXE_LINKER_FLAGS=-fuse-ld=mold",
              "-DCMAKE_EXPORT_COMPILE_COMMANDS=ON", "-DCMAKE_CXX_COMPILER_LAUNCHER="+str(LAUNCH),
              "-DCMAKE_AR:FILEPATH="+ar, "-DCMAKE_RANLIB:FILEPATH="+ranlib)
        db = json.loads((folder/"compile_commands.json").read_text())
        flags = {}
        for unit in db:
            driver, *arguments = shlex.split(unit["command"])
            require(driver == str(CXX) and unit["directory"] == str(folder), "wrong compiler")
            flags[unit["output"]] = arguments
        targets = sorted(flags)
        require(len(targets) == len(db) == 25 and not any((folder/t).exists() for t in targets), "old object")
        members = settings(folder, targets, side)
        require(doc.setdefault("members", members) == members, "different member paths")
        options = digest(json.dumps(flags, sort_keys=True).replace(str(root), "<ROOT>").encode())
        require(doc.setdefault("options", options) == options == FLAGS, "different C++ commands")
        log = folder/".ninja_log"
        last = log.read_bytes() if log.exists() else b""
        before = None
        row = dict(side=side, steps=[])
        with edits.builder(root, folder, "live", row) as build:
            for i, (file, _, data) in enumerate([("", "", b""), *steps]):
                if i:
                    (src/file).write_bytes(data)
                elapsed = build()
                current = log.read_bytes()
                interval = edits.intervals(edits.recent(last, current), "sdktool")
                last = current
                require(interval["edges"]["archive"] == 1 and interval["edges"]["compile"] == (1 if i else 25),
                        "Ninja graph changed")
                product = outputs(folder, targets)
                if i:
                    edits.product_change(before, product, file)
                before = product
                members_sha = check_members(folder, members)
                if i:
                    change = [name for name in members if name.endswith("/"+file+".o")]
                    require(len(change) == 1, file)
                    doc["edits"][i-1]["changed"] = change
                # Archive container metadata can legitimately differ between implementations.
                # Every member, its order, and the executable are checked independently.
                comparable = {k:v for k, v in product.items() if k != "archives"}
                comparable["members"] = members_sha
                if not doc["runs"]:
                    doc["products"].append(comparable)
                require(comparable == doc["products"][i], ("changed application", side, i))
                row["steps"].append(dict(ns=elapsed, products=edits.fingerprint(comparable),
                                         archive=product["archives"][LIBRARY], ninja=interval))
        for i, event in enumerate(row["report"]["steps"]):
            require(event["served"] == (1 if i else 17) and event["reused"] > 0,
                    ("changed compiler coverage", i, event["results"]))
        doc["runs"].append(row)
        print(side, "clean, edits, archive, link", *[round(x, 4) for x in totals(row)], flush=True)
        shutil.rmtree(folder)

    for order in (ORDERS if args.mode == "balanced" else ORDERS[:1]):
        for side in order:
            one(side)
    return doc


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("input", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument("--mode", choices=("pair", "balanced"), default="pair")
    args = cli.parse_args()
    require(not args.output.exists(), "existing report")
    with TemporaryDirectory() as scratch:
        doc = run(Path(scratch).resolve(), args)
    with args.output.open("xb") as f:
        f.write(gzip.compress((json.dumps(doc, sort_keys=True, separators=(",", ":"))+"\n").encode(), mtime=0))
    for side in TOOLS:
        times = [totals(r) for r in doc["runs"] if r["side"] == side]
        print(side, "medians", *[round(median(x), 4) for x in zip(*times)])
