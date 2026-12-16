#!/usr/bin/env python3
"""Check the scope experiment offline. Does not call any C++ compiler."""
from collections import Counter
import gzip
import hashlib
import json
import math
from pathlib import Path
import random
import re
import statistics
import tempfile

from corpus import HERE, ROOT, sha, synthetic

DATA = HERE / "data"
PROJECTS = ("ninja", "fmt", "eigen", "qcustomplot")
EMPTY = hashlib.sha256(b"").hexdigest()
METRICS = ("wall_ms", "cpu_ms", "peak_kib")
ROUNDS = {"scale": 8, "syntax": 10, "objects": 6}
OPTIONS = {"syntax": ["-fsyntax-only"], "debug": ["-O0", "-g", "-c", "-o", "unit.o"],
           "opt": ["-O2", "-c", "-o", "unit.o"], "release": ["-O3", "-DNDEBUG", "-c", "-o", "unit.o"]}
SIZES = {"namespace": (0, 500, 2000, 6000), "global": (0, 500, 2000, 6000),
         "both": (256, 512, 1024, 2048, 4096)}
BASE_ENV = {"PATH": "/usr/bin:/bin", "LC_ALL": "C", "SOURCE_DATE_EPOCH": "1760000000",
            "CCACHE_DISABLE": "1", "IGCC_CACHE": "0", "IGCC_PIPE": "0", "IGCC_LD": "system"}


def read(name):
    return json.loads((DATA/(name+".json")).read_text())


def require(test, what):
    if not test:
        raise ValueError(what)


def check_builds():
    meta = {variant: read("build-"+variant) for variant in ("control", "meter", "skip")}
    require(len({v["profile"] for v in meta.values()}) == 1, "different training inputs")
    control = meta["control"]
    require(not control["patches"], "control must be unaltered")
    require(len({v["cc1plus"][1] for v in meta.values()}) == 3, "wrong frontend set")
    for name, logs in meta.items():
        require(logs["cc1plus"][0] == control["cc1plus"][0], name + " build base")
        require(len(logs["commands"]) == 4, name + " cc1plus recipe")
        require("build/genchecksum" == logs["commands"][1]["args"][0], name + " checksum tool")
        # The generated checksum TU uses a different source filename. Check its
        # contents and the final ELF, not path-dependent LLVM bitcode metadata.
        for pair in [logs["cc1plus"], logs["checksum"], logs["changed"]["cp/name-lookup.o"]]:
            require((pair[0] == pair[1]) == (name == "control"), name + " object identity")
        if name != "control":
            path = (HERE / "counts.patch" if name == "meter"
                    else ROOT / "patches/skip-namespace.patch")
            require(logs["patches"] == [[path.name, sha(path)]], name + " patch provenance")
    return {name: data["cc1plus"][1] for name, data in meta.items()}


def check_counts(data, frontends):
    require(data["stage"] == "-fsyntax-only", "wrong counter stage")
    require(data["cc1plus"] == frontends["meter"], "counter frontend")
    require(data["patch"] == sha(HERE/"counts.patch"), "wrong instrumentation")
    rows = {unit["name"]: unit for unit in data["units"]}
    roles = {name: "project" for name in PROJECTS}
    roles.update(empty="control", shadow="control")
    roles.update({f"{k}-{n}": "scaling" for k, sizes in SIZES.items() for n in sizes})
    require(len(rows) == len(data["units"]) and {k: v["role"] for k, v in rows.items()} == roles,
            "unit inventory")
    require(rows["empty"]["sha256"] == hashlib.sha256(b"\n").hexdigest(), "wrong empty input")
    require(rows["shadow"]["sha256"] == sha(HERE/"shadow.cc"), "wrong regression input")
    require(rows["eigen"]["sha256"] == sha(ROOT/"bench/eigen.cpp"), "wrong Eigen input")
    for name, unit in rows.items():
        c = unit["counts"]
        require(all(type(v) is int and v >= 0 for v in c.values()), name + " count sign")
        require(c["pushes"] >= c["empty"] and c["max_saved"] <= c["total_saved"]
                and c["max_scanned"] <= c["namespace_names"], name + " counter range")
        require(c["local_hits"] + c["class_hits"] == c["total_saved"], name + " saved")
        require(c["namespace_hits"] == c["namespace_shadows"] == c["after_namespace"] == 0,
                name + " unsafe scope shortcut")
        require(c["pushes"] == c["pops"]+1 and c["pushes"] >= c["reused"], name + " scope stack")
        require(c["over_100000"] <= c["over_10000"] <= c["over_1000"] <= c["with_namespace"],
                name + " thresholds")
        for field in ("class", "local"):
            require(c[field+"_names"] >= c[field+"_hits"], name + " impossible hits")
    with tempfile.TemporaryDirectory() as d:
        for scope, sizes in SIZES.items():
            for n in sizes:
                unit = rows[f"{scope}-{n}"]
                uses = n if scope == "both" else 1024
                path = Path(d) / (unit["name"] + ".cc")
                require(unit["source"] == path.name, "wrong synthetic source")
                synthetic(path, n, uses, namespace=scope != "global")
                require(sha(path) == unit["sha256"], unit["name"] + " synthetic data")
                expected = 0 if scope == "global" else 2*uses*(n+1)
                require(unit["counts"]["namespace_names"] == expected, unit["name"] + " n*m")
    return rows


def check_measurements(series, base, candidate, *, frontend_digests=None, inputs=None,
                       calibration=False, expected_stderr=None):
    labels = [base, candidate]
    rounds = series["rounds"]
    require(rounds >= 2 and rounds % 2 == 0 and series["warmup"] == 1, "incomplete series")
    require(series["driver"] == "/usr/bin/g++-14" and series["env"] == BASE_ENV
            and series["flags"] == ["-frandom-seed=igcc", "-fdiagnostics-color=never"],
            "compiler environment")
    require(series["seed"] == 19432, "incorrect seed")
    rng = random.Random(series["seed"])
    require(series["labels"] == labels, "variant labels")
    if frontend_digests:
        require(series["frontends"] == {k: frontend_digests[k] for k in labels}, "wrong binaries")
    require(base != candidate and set(series["frontends"]) == set(labels), "variant identity")
    identical = series["frontends"][base] == series["frontends"][candidate]
    require(identical == calibration, "expected A/A binaries" if calibration else "identical binaries")
    seen = set()
    for row in series["trials"]:
        name = row["name"]
        require(row["mode"] in OPTIONS and row["options"] == OPTIONS[row["mode"]], name + " options")
        require((name, row["mode"]) not in seen, name + " duplicate trial")
        seen.add((name, row["mode"]))
        if inputs:
            require(all(row[k] == inputs[name][k] for k in ("sha256", "bytes", "role", "flags", "source")),
                    name + " measurement input differs")
        out = row["outputs"]
        expected_err = EMPTY
        if expected_stderr and (name, row["mode"]) in expected_stderr:
            expected_err = hashlib.sha256(expected_stderr[name, row["mode"]]).hexdigest()
        elif name == "qcustomplot" and row["mode"] == "syntax":
            with gzip.open(DATA/"qcustomplot.stderr.gz", "rb") as f:
                expected_err = hashlib.sha256(f.read()).hexdigest()
        require(out["stdout"] == EMPTY and out["stderr"] == expected_err, name + " diagnostics")
        obj = out["object_sha256"]
        require((obj is None if row["mode"] == "syntax" else bool(
            re.fullmatch("[0-9a-f]{64}", obj or ""))), name + " invalid output")
        samples = row["samples"]
        require(len(samples) == rounds, name + " missing samples")
        order = labels.copy()
        for i, sample in enumerate(samples):
            if i % 2:
                order.reverse()
            else:
                rng.shuffle(order)
            require(sample["order"] == order, name + " order")
        for metric in METRICS:
            a = [v[base][metric] for v in samples]
            b = [v[candidate][metric] for v in samples]
            require(all(math.isfinite(x) and x > 0 for x in a+b), name + " invalid " + metric)
            stats = row["stats"][metric]
            require(stats["median"] == {base: statistics.median(a), candidate: statistics.median(b)},
                    name + " median " + metric)
            require(stats["ratio"] == statistics.median(b) / statistics.median(a), name + " ratio")
            require(stats["paired"] == statistics.median(y/x for x, y in zip(a, b)), name + " paired")
            require(stats["wins"] == sum(x > y for x, y in zip(a, b)), name + " wins")
    return seen


def overview(trials):
    stats = [row["stats"]["wall_ms"] for row in trials]
    return (sum(t["wins"] for t in stats), sum(len(row["samples"]) for row in trials),
            (statistics.geometric_mean(t["ratio"] for t in stats)-1)*100,
            (statistics.geometric_mean(t["paired"] for t in stats)-1)*100)


def verify():
    compilers = check_builds()
    inputs = check_counts(read("counts"), compilers)
    total = Counter()
    for key in PROJECTS:
        total.update(inputs[key]["counts"])
    print("Namespace entries", total["namespace_names"], "saved", total["namespace_hits"])
    print("Other entries", total["class_names"]+total["local_names"], "saved", total["total_saved"])
    groups = {
        "scale": {(k, "syntax") for k in inputs if k not in PROJECTS},
        "syntax": {(k, "syntax") for k in PROJECTS},
        "objects": {(k, m) for k in ("shadow", "ninja", "eigen", "fmt") for m in ("debug", "opt")},
    }
    for group, expected in groups.items():
        data = read(group)
        require(data["rounds"] == ROUNDS[group], group + " round count")
        require(data["driver_sha256"] == "ac4f48ec03aa3988b0c087fd8a0ae681c2922354b321065ff49911b8ab20db73"
                and data["cpus"] == 4 and data["machine"] == "aarch64", group + " compiler host")
        actual = check_measurements(data, "control", "skip", frontend_digests=compilers, inputs=inputs)
        require(actual == expected, group + " coverage")
        project = [t for t in data["trials"] if t["role"] == "project"]
        if project:
            print(group, "%d/%d wins, ratio of medians %+.3f%%, paired %+.3f%%" % overview(project))
        print(group, len(actual), "inputs and modes checked")


if __name__ == "__main__":
    verify()
