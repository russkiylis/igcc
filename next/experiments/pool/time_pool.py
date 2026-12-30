#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Take turns editing independent Qt Creator source files in a linked Debug application."""
from argparse import ArgumentParser
import gzip
import json
import os
from pathlib import Path
import shlex
import shutil
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]/"launch"))
import edits
from projects import CXX, LAUNCH, digest, extract, outputs, prefixes, qml, query, require

ENGINE = Path("/usr/lib/igcc-lab")
MARKERS = {
    "main.cpp": b"Print this help text",
    "operation.cpp": b'QLatin1String("yes")',
    "settings.cpp": b'"/profiles"',
    "sdkpersistentsettings.cpp": b"Save file path empty",
}
# (extra parsers, smallest permitted group)
CONFIG = {"lab5": (0,3), "extra": (2,3), "pairs": (0,2), "both": (2,2)}
SIDES = tuple(CONFIG)
ORDERS = {
    "screen": [SIDES],
    "balanced": [tuple(SIDES[(i+j)%4] for j in (0,1,3,2)) for i in range(4)],
    "reference": [("gnu","exp2"), ("exp2","gnu")],
    "check": [("extra","both")],
    "control": [("lab5","extra"), ("extra","lab5")],
}
INPUTS = ("pool.py","time_pool.py","../../launch/projects.py","../../launch/edits.py",
          "../../lab/build_app.py","../nested/sdktool.py")


def signature():
    return {s:digest((HERE/s).read_bytes()) for s in INPUTS}


def schedule(mode):
    rounds = 2 if mode in ("screen","check") else 3
    if mode == "control":
        # Match total count, edit each file repeatedly before switching.
        return [(n,i) for n in MARKERS for i in range(1,rounds+1)]
    return [(n,i) for i in range(1,rounds+1) for n in MARKERS]


def change(original, name, n):
    marker = MARKERS[name]
    require(original.count(marker) == 1, "source marker changed")
    result = marker.replace(b"yes", b"yes%d" % n) if name == "operation.cpp" else (
        marker[:-1] + b"-%d" % n + marker[-1:] if name == "settings.cpp" else marker + b" %d" % n)
    return original.replace(marker, result)


def idle():
    """PSS of sleeping cc1plus descendants, after the controller has printed its prompt."""
    pid = os.getpid()
    stack = [pid]
    values = []
    while stack:
        p = Path("/proc")/str(stack.pop())
        for f in (p/"task").glob("*/children"):
            stack.extend(int(c) for c in f.read_bytes().split())
        if (p/"comm").read_bytes().strip() == b"cc1plus":
            lines = (p/"smaps_rollup").read_bytes().splitlines()
            values.append(int(next(s.split()[1] for s in lines if s.startswith(b"Pss:"))))
    return dict(count=len(values), pss_kib=sum(values))


def configure(root, src, build, driver, interactive):
    require(not build.exists(), "nonempty CMake build")
    entry = ["-DCMAKE_CXX_COMPILER_LAUNCHER="+str(LAUNCH)] if interactive else []
    query(root, "cmake", "-S", src, "-B", build, "-G", "Ninja",
          "-DCMAKE_CXX_COMPILER="+str(driver), "-DCMAKE_BUILD_TYPE=Debug",
          "-DCMAKE_CXX_FLAGS=-O0", "-DCMAKE_CXX_FLAGS_DEBUG=-g",
          "-DCMAKE_AUTOGEN_PARALLEL=2", "-DCMAKE_DISABLE_PRECOMPILE_HEADERS=ON",
          "-DCMAKE_UNITY_BUILD=OFF", "-DWITH_CCACHE_SUPPORT=OFF", "-DWITH_SCCACHE_SUPPORT=OFF",
          "-DQT_DIR=/usr/lib/x86_64-linux-gnu/cmake/Qt6", "-DCMAKE_EXE_LINKER_FLAGS=-fuse-ld=mold",
          "-DCMAKE_AR=/usr/bin/ar", "-DCMAKE_RANLIB=/usr/bin/ranlib",
          "-DCMAKE_EXPORT_COMPILE_COMMANDS=ON", *entry)
    rows = json.loads((build/"compile_commands.json").read_bytes())
    opts = {}
    for row in rows:
        tool, *args = shlex.split(row["command"])
        require(tool == str(driver) and row["directory"] == str(build)
                and [s for s in args if s.startswith("-O")] == ["-O0"]
                and [s for s in args if s.startswith("-g")] == ["-g"]
                and not any(k in row["command"] for k in (".gch","cmake_pch","Unity/","ccache ")),
                "compiler, build tree or options")
        opts[row["output"]] = args
    require(len(opts) == len(rows) == 25 and not any((build/key).exists() for key in opts), "objects")
    lines = query(build, "ninja", "-t", "commands").splitlines()
    require(any("-fuse-ld=mold" in s and "-o " in s and "sdktool " in s for s in lines),
            "link command")
    cleaned = json.dumps(opts, sort_keys=True).replace(str(root), "<ROOT>").encode()
    return sorted(opts), digest(cleaned)


def delta(old, new, name):
    require(old["objects"].keys() == new["objects"].keys()
            and new["binary"] != old["binary"], "stale executable")
    changed = []
    for key, v in new["objects"].items():
        w = old["objects"][key]
        require(w["deps"] == v["deps"] and w["count"] == v["count"], "unexpected header change")
        if w["obj"] != v["obj"]:
            changed.append(key)
    require(len(changed) == 1 and changed[0].endswith("/"+name+".o"), "wrong updated object")
    require((old["help"] != new["help"]) == (name == "main.cpp"), "unexpected executable behaviour")
    require((old["archives"] != new["archives"]) == (name != "main.cpp"), "unexpected archive change")


def command(side, build):
    if side not in CONFIG:
        return None
    extra, minimum = CONFIG[side]
    start = ["/usr/bin/python3", "-IB", HERE/"pool.py", str(extra)] if extra else ["igcc-lab","edit"]
    return [*start, build, "--overlap", "--minimum", str(minimum)]


def trial(root, opt):
    qml.ENV.update(QT_HASH_SEED="0", LC_ALL="C.UTF-8")
    src = extract(root, opt.input)
    initial = {n:(src/n).read_bytes() for n in MARKERS}
    steps = [(n,i,change(initial[n],n,i)) for n,i in schedule(opt.mode)]
    controls = {"gnu":qml.baseline(root,opt.plain), "exp2":CXX, "editor":ENGINE/"cxx"}
    data = dict(format=1, mode=opt.mode, jobs=2, scripts=signature(), source=prefixes.ARCHIVE_SHA,
                compiler={k:qml.compiler(t) for k,t in controls.items()}, launcher=digest(LAUNCH.read_bytes()),
                runtime={x:digest((ENGINE/x).read_bytes()) for x in ("editor.py","session.py","planner.py")},
                originals={n:digest(s) for n,s in initial.items()},
                changes=[dict(name=n,step=i,source=digest(s)) for n,i,s in steps], products=[],runs=[])
    for cycle in ORDERS[opt.mode]:
        for side in cycle:
            build = root/"build"
            for n,s in initial.items():
                (src/n).write_bytes(s)
                os.utime(src/n,(edits.EPOCH,edits.EPOCH))
            tasks, key = configure(root, src, build, controls.get(side, CXX), side in CONFIG)
            require(data.setdefault("options",key) == key, "flags changed")
            record = dict(side=side,steps=[])
            mode = ("checked" if opt.mode == "check" else "live") if side in CONFIG else "default"
            log = build/".ninja_log"
            last = log.read_bytes() if log.exists() else b""
            previous = None
            with edits.builder(root,build,mode,record,interactive_command=command(side,build)) as step:
                for j,(name,_,blob) in enumerate([("",0,b""),*steps]):
                    if j:
                        (src/name).write_bytes(blob)
                    elapsed = step()
                    mem = idle()
                    current = log.read_bytes()
                    ninja = edits.intervals(edits.recent(last,current),"sdktool")
                    last = current
                    edges = ninja["edges"]
                    require(edges["link"] == 1 and edges.get("archive",0) == int(name!="main.cpp")
                            and edges["compile"] == (1 if j else 25), "unexpected build graph")
                    product = outputs(build,tasks)
                    if j:
                        delta(previous,product,name)
                    if not data["runs"]:
                        data["products"].append(product)
                    require(data["products"][j] == product, ("different products",side,j))
                    record["steps"].append(dict(ns=elapsed,ninja=ninja,idle=mem,
                                                products=edits.fingerprint(product)))
                    previous = product
            require(idle()["count"] == 0,"editor left behind")
            data["runs"].append(record)
            shutil.rmtree(build)
            print(side,"clean, edits, total (seconds)",*[round(n/1e9,3) for n in totals(record)],
                  "reused",sum(x["reused"] for x in record.get("report",{}).get("steps",[])[1:]),
                  "max idle KiB",max(x["idle"]["pss_kib"] for x in record["steps"]),flush=True)
    return data


def totals(run):
    clean = run["steps"][0]["ns"]
    edit = sum(t["ns"] for t in run["steps"][1:])
    return clean, edit, clean + edit + run.get("close_ns",0)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    for name in ("input","plain","report"):
        parser.add_argument(name,type=Path)
    parser.add_argument("--mode", choices=ORDERS, required=True)
    opt = parser.parse_args()
    require(not opt.report.exists(),"new report required")
    with TemporaryDirectory() as d:
        doc = trial(Path(d).resolve(),opt)
    with opt.report.open("xb") as f:
        f.write(gzip.compress(json.dumps(doc,sort_keys=True,separators=(",",":")).encode(),mtime=0))
