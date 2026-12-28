# SPDX-License-Identifier: GPL-3.0-or-later
"""Check the complete linked application and the interleaved controls."""
from collections import Counter
from itertools import permutations
from pathlib import Path
from statistics import median

from build_app import ORDER, PLAIN, SYSTEM, digest, prefixes, require
from sdktool import compare

HERE = Path(__file__).resolve().parent


def sha(value):
    return isinstance(value, str) and len(value) == 64 and set(value) <= set("0123456789abcdef")


def positive(n):
    return type(n) is int and n > 0


def application(doc, order, variants):
    require(doc["archive"] == prefixes.ARCHIVE_SHA and doc["jobs"] == 2 and doc["format"] == 1
            and doc["pch"] is doc["unity"] is False and len(doc["pairs"]) == len(order), "settings")
    require(doc["harness"] == digest((HERE/"build_app.py").read_bytes())
            and doc["sdk"] == digest((HERE.parent/"experiments/nested/sdktool.py").read_bytes()),
            "changed harness")
    require(set(doc["options"]) == set(variants.values()) and all(sha(v) for v in doc["options"].values()),
            "flags")
    controls = {}
    for row, expected in zip(doc["pairs"], order):
        require(row["order"] == expected and set(row) == {"order", *variants}, "missing build")
        for name in row["order"]:
            item = row[name]
            require(positive(item["ns"]) and sha(item["binary"]) and sha(item["help"])
                    and item["help"] != digest(b""), "binary or time")
            # The two empty AUTOMOC sources have only themselves in Clang's depfiles.
            require(len(item["objects"]) == 25 and all(sha(r["obj"]) and sha(r["deps"])
                    and positive(r["count"]) and (r["count"] > 1 or
                    (name == "clang19" and p.endswith("/mocs_compilation.cpp.o")))
                    for p, r in item["objects"].items()), "objects")
            require(sum(p.endswith("/mocs_compilation.cpp.o") for p in item["objects"]) == 2
                    and set(item["archives"]) == {"lib/qtcreator/libsdktoolLib.a"}
                    and all(sha(h) for h in item["archives"].values()), "archive")
            compare(controls.setdefault(variants[name], item), item)
            events = item["events"]
            require(len(events) == (17 if name == "shared" else 0), "coverage")
            if not events:
                continue
            lanes = {}
            require(len({e["target"] for e in events}) == len(events), "duplicated file")
            for e in events:
                require(e["obj"] == item["objects"][e["target"]]["obj"]
                        and e["target"].endswith("/"+e["file"]+".o"), "object identity")
                lane = e["lane"]
                if lane not in lanes:
                    require(positive(e["setup_ns"]) and positive(e["rss_kib"]), "initialization")
                    lanes[lane] = e["setup_ns"]
                else:
                    require("setup_ns" not in e, "repeated setup")
                require(positive(e["frontend_ns"]) and positive(e["assemble_ns"])
                        and e["frontend_ns"]+e["assemble_ns"] == e["ns"], "assembly")
                lanes[lane] += e["ns"]
            require(set(lanes) == {0, 1} and max(lanes.values()) <= item["ns"], "parallel execution")
    result = {k: median(r[k]["ns"] for r in doc["pairs"])/1e9 for k in variants}
    print("sdktool", {name: round(s, 3) for name, s in result.items()})
    return result


def verify_app(doc, other, reference, engine):
    keys = {"plain": PLAIN, "release": reference, "direct": engine, "shared": engine}
    require(doc["variants"] == {k: dict(cc1plus=h, target="x86_64-linux-gnu") for k, h in keys.items()},
            "GCC 16 engines")
    require(all(set(c) == set(keys) for c in zip(*ORDER))
            and Counter((a, b) for order in ORDER for a, b in zip(order, order[1:]))
            == Counter(permutations(keys, 2)), "unbalanced sequence")
    measured = application(doc, ORDER, {k: "gcc16" for k in keys})
    require(set(other["variants"]) == set(SYSTEM)
            and all(sha(d["binary"]) for d in other["variants"].values()), "other tools")
    require("14.2" in other["variants"]["gcc14"]["version"]
            and "19." in other["variants"]["clang19"]["version"], "other versions")
    additional = application(other, [list(SYSTEM), list(SYSTEM)[::-1]], {k: k for k in SYSTEM})
    return measured, additional
