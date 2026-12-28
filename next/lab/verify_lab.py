#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Validate the exact lab engine, standalone controls, scanner totals and sampled rebuilds offline."""
from argparse import ArgumentParser
import gzip
from hashlib import sha256
import json
from pathlib import Path
from statistics import median
import subprocess
import sys
from tempfile import TemporaryDirectory

import compiler as lab
from main import VERSION
from measure import compare_rows
from plan import need

HERE = Path(__file__).resolve().parent
EXPERIMENTS = HERE.parent/"experiments"
RESULTS = HERE/"results"
DIGEST_EMPTY = sha256(b"").hexdigest()
SAMPLES = dict(sdk=("nested", 17), utils=("nested", 8), cpp=("nested", 8), lua=("literal", 4))
GUARDS = {
    "single": ("resume", "verify", "verify_probes"),
    "siblings": ("siblings", "verify_family", "verify_guard"),
    "nested": ("nested", "verify_nested", "check_probe"),
}
NAME = f"igcc-lab_{VERSION}_amd64"
PUBLIC = NAME.replace("~", ".")
UNITS = {s+".cc" for s in ("parser", "lex", "macro", "files", "mkdeps")}


def digest(data):
    return sha256(data).hexdigest()


def sha(s):
    return isinstance(s, str) and len(s) == 64 and set(s) <= set("0123456789abcdef")


def pos(n):
    return type(n) is int and n > 0


def load(name, where=RESULTS):
    return gzip.decompress((where/(name+".json.gz")).read_bytes())


def profile(scan):
    sys.path.insert(0, str(HERE.parent/"review"))
    import prefixes
    need(scan["version"] == VERSION and scan["archive"] == prefixes.ARCHIVE_SHA
         and scan["plan"] == prefixes.PLAN_SHA, "scan inputs")
    total, _ = prefixes.commands()
    need(scan["commands"] == total["commands"] and scan["parsed"] == scan["grouped"] + scan["ungrouped"]
         and sum(scan["excluded"].values()) + scan["parsed"] == scan["commands"], "accounting")
    hist = scan["histogram"]
    need(all(r["mode"] in ("literal", "nested") and pos(r["groups"]) and pos(r["files"])
             and r["files"] >= 2 for r in hist)
         and len({(r["mode"], r["files"]) for r in hist}) == len(hist), "buckets")
    need(sum(r["groups"] for r in hist) == scan["groups"]
         and sum(r["files"]*r["groups"] for r in hist) == scan["grouped"]
         and scan["potential_repeats"] == scan["grouped"]-scan["groups"], "overlap")
    print(scan["commands"], "commands,", scan["groups"], "groups,", scan["potential_repeats"], "candidates")


def control(row):
    need(row["status"] == 0 and pos(row["size"]) and pos(row["ns"])
         and all(sha(row[k]) for k in ("obj", "deps", "stderr")), "failed product")


def group(doc, mode, n, system=True):
    need(doc["format"] == doc["jobs"] == 1 and doc["version"] == VERSION and doc["mode"] == mode
         and doc["files"] == n and len(doc["pairs"]) == 2 and doc["refusals"] == 0, "sample setup")
    hashes = doc["source_sha256"]
    need(len(hashes) == (2 if mode == "nested" else 1)*n and all(sha(h) for h in hashes), "sources")

    def block(b):
        need(pos(b["ns"]) and len(b["rows"]) == n and sum(r["ns"] for r in b["rows"])
             + b.get("setup_ns", 0) <= b["ns"], "time or row count")
        for r in b["rows"]:
            control(r)
        need(len({r["deps"] for r in b["rows"]}) == n, "duplicate input")

    released = doc["released"]
    block(released)
    if system:
        need(sha(doc["database_sha256"]) and doc["system"]["version"].startswith("14."), "system control")
        block(doc["system"])
    else:
        need("system" not in doc, "unexpected control")
    for i, r in enumerate(doc["pairs"]):
        need(r["order"] == (["direct", "shared"] if not i else ["shared", "direct"]), "order")
        for side in r["order"]:
            b = r[side]
            block(b)
            compare_rows(released["rows"], b["rows"], side)
        b = r["shared"]
        need(b["refusals"] == 0 and all(pos(b[k]) for k in ("setup_ns", "tokens", "parent_rss_kib")),
             "prefix setup")
        for item in b["rows"]:
            need(pos(item["frontend_ns"]) and pos(item["assemble_ns"])
                 and item["frontend_ns"]+item["assemble_ns"] == item["ns"]
                 and pos(item["child_rss_kib"]) and "refused_ns" not in item, "split time")
    a, b = (median(r[side]["ns"] for r in doc["pairs"]) for side in ("direct", "shared"))
    need((a, b, a/b) == (doc["direct_ns"], doc["shared_ns"], doc["ratio"]), "medians")
    print(f"{mode}, {n} files: {a/1e9:.3f} -> {b/1e9:.3f} s, {a/b:.3f}x")


def guard(name, payload):
    directory, module, function = GUARDS[name]
    # The three historical experiments have distinct modules named probe.
    # Load each in an isolated interpreter to prevent cross-imports.
    code = ("import sys, json; sys.path.insert(0,sys.argv[1]); "
            f"from {module} import {function}; {function}(json.load(sys.stdin))")
    subprocess.run([sys.executable, "-I", "-B", "-c", code, str(EXPERIMENTS/directory)],
                   input=payload, check=True)


def verify(source=None, root=RESULTS):
    idx = json.loads((root/"identity.json").read_text())
    need(idx["version"] == VERSION and idx["arch"] == "amd64" and idx["format"] == 1, "identity")
    need(idx["scripts"] == {k: digest((HERE/k).read_bytes()) for k in (
        "compiler.py", "creator.py", "main.py", "measure.py", "plan.py", "boundaries.py", "cxx", "nested",
        "igcc-lab", "build_app.py", "package", "prepare", "source", "rebuild")}, "sources")
    need(set(idx["units"]) == UNITS and all(sha(v) for v in idx["units"].values()), "generated units")
    if source:
        with TemporaryDirectory() as tmp:
            path = Path(tmp)
            lab.generate(source, path)
            need(idx["units"] == {p.name: digest(p.read_bytes()) for p in path.glob("*.cc")}, "generation")
    reference, = (line.split()[0] for line in (HERE.parent/"results/validation/amd64/build-info")
                  .read_text().splitlines() if line.endswith("  cc1plus"))
    need(idx["reference"] == reference and len({reference, idx["cc1plus"], idx["before_bolt"]}) == 3
         and all(sha(idx[k]) for k in ("cc1plus", "before_bolt", "fdata", "profdata")), "engines")
    need(set(idx["assets"]) == {PUBLIC+".deb", PUBLIC+"_source.tar.xz"}
         and all(sha(h) for h in idx["assets"].values()), "asset identity")
    expected = {"creator", "demo", "limits", "app", "additional", *GUARDS}
    need(set(idx["reports"]) == expected, "missing reports")
    docs = {}
    for key in sorted(expected):
        raw = load(key, root)
        need(digest(raw) == idx["reports"][key], "report bytes "+key)
        docs[key] = json.loads(raw)
        if key in GUARDS:
            guard(key, raw)
    from boundaries import check
    check(docs["limits"])
    db = docs["creator"]
    profile(db["scan"])
    need(db["format"] == 1 and set(db["samples"]) == set(SAMPLES)
         and len({s["database_sha256"] for s in db["samples"].values()}) == 1, "sample set")
    for d in [*(docs[k] for k in GUARDS), docs["limits"], docs["demo"], *db["samples"].values()]:
        need(d["compiler"] == {"cc1plus": idx["cc1plus"], "target": "x86_64-linux-gnu"}
             and d["reference"] == {"cc1plus": reference, "target": "x86_64-linux-gnu"}, "tool")
    group(docs["demo"], "nested", 6, False)
    for name, pair in SAMPLES.items():
        print(name, end=" ")
        group(db["samples"][name], *pair)
    from verify_app import verify_app
    verify_app(docs["app"], docs["additional"], reference, idx["cc1plus"])


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("--source", type=Path)
    verify(cli.parse_args().source)
