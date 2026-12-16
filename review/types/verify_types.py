#!/usr/bin/env python3
"""Validate type-walk observations and initial timings on the non-LTO build."""
import json
from pathlib import Path
import tempfile

from audit import HERE, generate, sha, check
import verify as scopes
from verify import PROJECTS, require
import screen

DATA = HERE/"data"
SKIP = HERE.parents[1]/"patches/skip-namespace.patch"


def read(key):
    return json.loads((DATA/(key+".json")).read_text())


def builds():
    patches = {"dev-control": [], "dev-skip": [SKIP], "dev-layout": [SKIP, HERE/"layout.patch"],
               "dev-previous": [SKIP, HERE.parent/"bindings/previous.patch"],
               "type-audit": [SKIP, HERE/"counts.patch"]}
    original = read("build-dev-control")["cc1plus"][0]
    digests = {}
    for label, paths in patches.items():
        d = read("build-"+label)
        require(d["review_checking"] == "release" and d["profile"] is None, label+" dev settings")
        require(d["cc1plus"][0] == original and (not paths) == (d["cc1plus"][1] == original),
                label+" executable identity")
        require(d["patches"] == [[p.name, sha(p)] for p in paths], label+" patch list")
        digests[label] = d["cc1plus"][1]
        contents = {"cp/name-lookup.o", "cc1plus-checksum.o"}
        if label not in ("dev-skip", "dev-previous"):
            contents.update(("tree.o", "libbackend.a"))
        require(set(d["changed"]) == contents, label+" replacement objects")
        for obj in contents - {"cc1plus-checksum.o"}:
            before, after = d["changed"][obj]
            require((before != after) == bool(paths), label+" object "+obj)
        require(all(c["seconds"] > 0 for c in d["commands"]), label+" elapsed time")
    require(len(set(digests.values())) == 5, "distinct variants")
    samples = dict(line.split("  ")[::-1] for line in (DATA/"sample.sha256").read_text().splitlines())
    require({f"results/check-{k}" for k in patches} == set(samples) and len(set(samples.values())) == 1,
            "smoke executable")
    return digests


def counts(compilers, inputs):
    d = read("counts")
    require(d["frontend"] == compilers["type-audit"] and d["patch"] == sha(HERE/"counts.patch"),
            "instrumentation provenance")
    require(d["driver"] == scopes.read("syntax")["driver_sha256"], "driver identity")
    hashes = {k: inputs[k]["sha256"] for k in PROJECTS}
    hashes["language"] = sha(HERE/"language.cc")
    with tempfile.TemporaryDirectory() as root:
        path = Path(root)/"layout.cc"
        generate(path)
        hashes["layout"] = sha(path)
    wanted = {(name, mode) for name in hashes for mode in ("syntax", "opt")} - {("qcustomplot","opt")}
    for unit in d["units"]:
        name, mode = unit["name"], unit["mode"]
        require(hashes[name] == unit["sha256"], name+" source")
        wanted.remove((name, mode))
        c = unit["counts"]
        check(c)
        require(c["scans"] == c["records"], name+" early returns, revisit interpretation")
        require((mode == "opt") == bool(unit["object_sha256"]), "object")
        if name == "layout":
            require(c["scans"] == 256 and c["nodes"] == 4097*256 and c["fields"] == 2048*256
                    and c["repeated_fixed_nodes"] == 4097*255, "known layout")
        if name == "language":
            require(c["incomplete_nodes"] > 0 and c["fixed_layouts"] > 0, "incomplete type")
        if name in PROJECTS:
            print(name, mode, "scans", c["scans"], "members", c["nodes"], "fields", c["fields"],
                  "same key", c["same_nodes"], "eligible repeats", c["repeated_fixed_nodes"])
    require(not wanted, "missing count units")


def timings(compilers, inputs):
    ctrl = "dev-skip"
    aa = "dev-aacheck"
    compilers[aa] = compilers[ctrl]
    calibration = read("time-"+aa)
    expected = {(n, "syntax") for n in PROJECTS}
    for name in (aa, "dev-layout", "dev-previous"):
        d = read("time-"+name)
        require(d["rounds"] == 6, "rounds")
        observed = scopes.check_measurements(d, ctrl, name, frontend_digests=compilers, inputs=inputs,
                                              calibration=name == aa)
        require(observed == expected, "timing inputs")
        if name == aa:
            print("calibration", screen.stats(d, expected, calibration=True))
            continue
        result = screen.screen(d, expected, reference=calibration)
        print(name, result["metrics"], result["advance"])
        extra = "time-"+name+"-objects"
        require((DATA/(extra+".json")).is_file() == result["advance"], "screening order")
        if result["advance"]:
            obj = read(extra)
            actual = scopes.check_measurements(obj, ctrl, name, frontend_digests=compilers, inputs=inputs)
            require(actual == {(k, m) for k in ("ninja", "fmt", "eigen") for m in ("debug", "opt")}
                    and obj["rounds"] == 4, "object screen")
            print(name, "objects", screen.screen(obj, actual)["metrics"])


if __name__ == "__main__":
    binaries = builds()
    inputs = {r["name"]: r for r in scopes.read("counts")["units"]}
    counts(binaries, inputs)
    timings(binaries, inputs)
