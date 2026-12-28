#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Recompute Qt Quick command coverage, timings, parser use and output equivalence."""
from argparse import ArgumentParser
from collections import Counter
import gzip
import json
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory

import app
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
import boundary
import screen
from inputs import HERE, PIN, START, END, digest, manifest, names, require
from build_app import ORDER, PLAIN

RESULTS = HERE/"results"
REF, = (s.split()[0] for s in (HERE.parents[1]/"results/validation/amd64/build-info").read_text().splitlines()
        if s.endswith("  cc1plus"))
EMPTY = digest(b"")
BASE = ("build", "patch.py", "header.inc", "link.mk")


def sha(h):
    return isinstance(h, str) and len(h) == 64 and not (set(h)-set("0123456789abcdef"))


def positive(n):
    return type(n) is int and n > 0


def compiler(sha):
    return dict(target="x86_64-linux-gnu", cc1plus=sha)


def scripts(files):
    return {k: digest((HERE/k).read_bytes()) for k in files}


def check_engine(info, source):
    require(info["format"] == 1 and info["inputs"] == scripts(BASE), "implementation")
    require(all(sha(info[k]) for k in ("before_bolt", "profdata", "fdata", "cc1plus")) and
            info["cc1plus"] not in (REF, PLAIN, info["before_bolt"]), "engine")
    previous = json.loads((HERE.parent/"watch/results/identity.json").read_text())
    require(info["profdata"] == previous["profdata"] and info["fdata"] == previous["fdata"]
            and info["units"].keys() == previous["units"].keys()
            and [k for k, h in info["units"].items() if h != previous["units"][k]] == ["lex.cc"], "input delta")
    if source:
        import patch
        with TemporaryDirectory() as tmp:
            dest = Path(tmp)
            patch.transform(source, dest)
            require({p.name: digest(p.read_bytes()) for p in dest.glob("*.cc")} == info["units"], "source output")


def checkpoint(e):
    require(positive(e["setup_ns"]) and positive(e["rss_kib"]) and e["tokens"] > 100000, "parser")
    s = e["search"]
    require(all(positive(s[k]) for k in ("hits", "dirs", "misses", "path_bytes")), "include lookups")


def child(e):
    require(positive(e["frontend_ns"]) and positive(e["assemble_ns"]) and positive(e["maxrss_kib"])
            and e["frontend_ns"] + e["assemble_ns"] == e["ns"], "child time")


def initial(doc):
    require(doc["scripts"] == scripts(("screen.py", "inputs.py", "inputs.json", "prepare.py"))
            and doc["jobs"] == 1 and doc["opt"] == "-O0" and len(doc["pairs"]) == 1, "speed test")
    inputs = doc["inputs"]
    require(inputs["qt"] == "qmlcachegen 6.8.2" and sha(inputs["tool"]) and inputs["revision"] == PIN
            and doc["opt"] in inputs["flags"], "generator")
    files = {START+k[:-4]+END: v for k, v in list(manifest().items())[:6]}
    require(inputs["files"].keys() == files.keys(), "generated files")
    for name, row in inputs["files"].items():
        require(row["source"] == files[name] and sha(row["cpp"]) and 0 < row["cut"] < row["size"], "input")
    pair, = doc["pairs"]
    require(pair["order"] == ["direct", "shared"], "pair order")
    reference = screen.signatures(doc["released"])
    require([s["file"] for s in reference] == list(files), "files")
    for k in pair["order"]:
        run = pair[k]
        require(screen.signatures(run) == reference and all(s["status"] == 0 and positive(s["size"])
                and sha(s["obj"]) and sha(s["deps"]) and s["stderr"] == EMPTY for s in run["rows"]), "products")
        require(all(positive(e["ns"]) for e in run["rows"]) and
                sum(e["ns"] for e in run["rows"])+run.get("setup_ns", 0) <= run["ns"], "time")
    checkpoint(pair["shared"])
    for e in pair["shared"]["rows"]:
        child(e)
    print("six generated files", [round(pair[k]["ns"]/1e9, 3) for k in pair["order"]])


def boundaries(doc):
    require(doc["script"] == digest((HERE/"boundary.py").read_bytes())
            and set(doc["levels"]) == set(boundary.LEVELS), "edge inputs")
    n = Counter()
    for cases in doc["levels"].values():
        require(set(cases) == set(boundary.CASES), "edge coverage")
        for name, (source, status) in boundary.CASES.items():
            row = cases[name]
            t = row["test"]
            require(row["source"] == digest(source) and t["status"] == status, "case")
            n[status] += 1
            if status != 125:
                require(t == row["direct"], "diagnostics or binary differ")
                if name == "diagnostic" or status:
                    require(t["stderr"] != EMPTY, "diagnostic missing")
                if not status:
                    require(sha(t["obj"]) and sha(t["deps"]), "missing output")
            else:
                require(t["obj"] is t["deps"] is None and t["stderr"] != EMPTY, "unsafe reuse")
    print("boundary status counts", dict(n))


def application(doc, engine, opt, mode):
    controls = list(manifest())
    require(doc["format"] == 1 and doc["jobs"] == 2 and doc["controls"] == controls and doc["revision"] == PIN
            and doc["scripts"] == scripts(app.SCRIPTS) and doc["mode"] == mode and doc["opt"] == opt
            and sha(doc["options"]), "CMake run")
    require(doc["compilers"] == {k: compiler(v) for k, v in
            dict(plain=PLAIN, release=REF, direct=engine, shared=engine).items()}, "compilers")
    require([r["order"] for r in doc["rounds"]] == (ORDER if mode == "balanced" else ORDER[:1]), "order")
    forms = {"probe_"+x[:-4]+"_qml.cpp" for x in controls}
    expected = "".join(f"{k} {v}\n" for k, v in manifest().items())+"Action.qml ready\nButton.qml ready\n"
    base = doc["rounds"][0]["plain"]
    require(set(base["generated"]) == forms and all(sha(h) for h in base["generated"].values()),
            "generated C++ files")
    require(sha(base["binary"]) and base["probe"] == digest(expected.encode()), "runtime result")
    objects = base["objects"]
    require(len(objects) == 70 and all(sha(x["obj"]) and sha(x["deps"]) and positive(x["count"])
                                      for x in objects.values()), "objects and Ninja dependencies")
    for row in doc["rounds"]:
        require(set(row) == {"order", *app.ACTIVE}, "missing engine")
        for k in row["order"]:
            d = row[k]
            app.same(d, base)
            require(positive(d["ns"]), "build time")
            if k != "shared":
                require(not d["events"], "unexpected reuse")
                continue
            events = d["events"]
            require(len(events) == len(forms) and set(e["file"] for e in events) == forms, "missed requests")
            slots = {}
            for e in events:
                child(e)
                require(e["target"].endswith("/"+e["file"]+".o") and e["obj"] == objects[e["target"]]["obj"]
                        and e["cpp"] == base["generated"][e["file"]], "stale source")
                slot = e["lane"]
                if slot not in slots:
                    checkpoint(e)
                    slots[slot] = e["setup_ns"]
                else:
                    require("setup_ns" not in e, "extra setup")
                slots[slot] += e["ns"]
            require(set(slots) == {0, 1} and max(slots.values()) <= d["ns"], "parallel timing")
    times = {k: median(r[k]["ns"] for r in doc["rounds"])/1e9 for k in app.ACTIVE}
    print(opt, {k: round(v, 3) for k, v in times.items()},
          {k: round(v/times["shared"], 3) for k, v in times.items()})
    return times


def read(key):
    return gzip.decompress((RESULTS/(key+".json.gz")).read_bytes())


def verify(source=None):
    require(list(manifest()) == names(), "archived build plan")
    info = json.loads((RESULTS/"identity.json").read_text())
    check_engine(info, source)
    require(set(info["reports"]) == {"screen", "boundary", "app", "optimized"}, "reports")
    for k, h in info["reports"].items():
        raw = read(k)
        require(digest(raw) == h, "changed report")
        d = json.loads(raw)
        if k in ("app", "optimized"):
            application(d, info["cc1plus"], "-O0" if k == "app" else "-O3",
                        "balanced" if k == "app" else "group")
        else:
            require(d["format"] == 1 and d["compiler"] == compiler(info["cc1plus"])
                    and d["reference"] == compiler(REF), "controls")
            (initial if k == "screen" else boundaries)(d)


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("--source", type=Path)
    verify(cli.parse_args().source)
