#!/usr/bin/env python3
"""Recompute the syntax screen and debug medians for the recorded Ryzen candidate."""
from contextlib import redirect_stdout
import io
import json
import re
from statistics import geometric_mean, median
import sys

from build import BASE, VIS, HERE, MANIFEST, sha
from screen_vis import decide, PC_STDERR, verify
from verify import require

sys.path.insert(0, str(HERE.parent/"gc"))
import measure

DATA = HERE/"data"


def read(name):
    return json.loads((DATA/(name+".json")).read_text())


def check_build(meta, build, syntax):
    require(meta["base"] == "040" and meta["variant"] == "visibility2", "wrong build")
    require(meta["manifest"] == MANIFEST["040"][1], "wrong manifest")
    require(meta["recipe"] == sha(HERE.parent/"scopes/relink.py"), "recipe has changed")
    require((BASE | VIS).items() <= meta["inputs"].items(), "source mismatch")
    require(build["patches"] == [["visibility2.patch", sha(HERE/"visibility2.patch")]], "wrong patch")
    require(meta["inputs"]["compiler.profdata"] == build["profile"], "profile mismatch")
    require(build["cc1plus"] == [syntax["frontends"][k] for k in ("control", "vis")]
            and meta["inputs"]["build/gcc/cc1plus"] == build["cc1plus"][0], "wrong compiler")
    expected = {"tree.o": False, "libbackend.a": False, "cp/decl2.o": True, "cc1plus-checksum.o": True}
    require(set(build["changed"]) == set(expected), "unexpected object list")
    for key, changed in expected.items():
        a, b = build["changed"][key]
        require(a == meta["inputs"]["build/gcc/"+key] and (a != b) == changed
                and re.fullmatch("[0-9a-f]{64}", b), "object mismatch "+key)


def input_cases(syntax):
    """Return metadata for the shared public files and the deterministic channel."""
    inputs = {r["name"]: r for r in syntax["trials"]}
    qt = inputs["qcustomplot"]["flags"][2:]
    channel_sha, = [r["source"] for r in read("ryzen040-counts")["units"]
                    if r["name"] == "channel" and r["mode"] == "debug"]
    inputs["channel"] = dict(source="channel00007.cpp", bytes=1196, sha256=channel_sha, role="fixture",
                             flags=["-std=c++20", "-fPIC", "-DHAVE_QCUSTOMPLOT",
                                    "-I$TOP/upstream/qcustomplot-2.1.0+dfsg1", *qt, "-I/usr/include/eigen3"])
    return inputs


def check_units(units, syntax, machine):
    inputs = input_cases(syntax)
    require(machine in ("aarch64", "x86_64"), "unknown target")
    for row in units:
        ref = inputs[row["name"]]
        require(all(row[k] == ref[k] for k in ("source", "bytes", "sha256", "role")),
                "measurement source mismatch")
        flags = [f.replace("x86_64-linux-gnu", machine+"-linux-gnu") for f in ref["flags"]]
        flags += syntax["flags"] + verify.OPTIONS[row["mode"]]
        products = set()
        if row["mode"] == "debug":
            flags += ["-MD", "-MT", "unit.o", "-MF", "unit.d"]
            products = {"unit.o", "unit.d"}
        require(row["flags"] == flags, "measurement flags mismatch")
        out = row["outputs"]
        require(out["stdout"] == verify.EMPTY and out["stderr"] ==
                (PC_STDERR if row["name"] == "qcustomplot" else verify.EMPTY), "measurement diagnostics")
        require(set(out) == {"stdout", "stderr"} | products
                and all(re.fullmatch("[0-9a-f]{64}", out[k]) and out[k] != verify.EMPTY
                        for k in products), "missing object or dependencies")


def paired_metrics(units, checks, labels):
    control, candidate = labels
    result = {k: geometric_mean(row[k]["paired"] for row in checks) for k in verify.METRICS}
    result["wins"] = sum(row["wall_ms"]["wins"] for row in checks)
    result["runs"] = sum(len(u["samples"]) for u in units)
    for name in labels:
        result["first_"+name] = geometric_mean(median(s[candidate]["wall_ms"]/s[control]["wall_ms"]
            for s in row["samples"] if next(iter(s)) == name) for row in units)
    result["projects"] = {r["name"]: m["wall_ms"]["paired"] for r, m in zip(units, checks)}
    return result


def check_debug(debug, syntax):
    require(all(debug[k] == syntax[k] for k in ("driver_sha256", "machine", "env", "kernel",
                                               "warmup", "rounds")), "different debug setup")
    require(debug["seed"] == 84154 and list(debug["variants"]) == ["control", "vis"], "debug labels")
    for name, variant in debug["variants"].items():
        require(variant == dict(frontend=syntax["frontends"][name], heap_kib=327680, expand=100, params=[]),
                "debug compiler or GC parameters")
    require([(r["name"], r["mode"]) for r in debug["units"]] ==
            [(n, "debug") for n in input_cases(syntax)], "debug units")
    check_units(debug["units"], syntax, debug["machine"])
    with redirect_stdout(io.StringIO()):
        checks = measure.verify(debug)[1::2]
    return paired_metrics(debug["units"], checks, list(debug["variants"]))


def rtti_products(extra, syntax):
    require(extra["driver"] == syntax["driver_sha256"] and extra["frontends"] ==
            [syntax["frontends"][k] for k in ("control", "vis")], "different RTTI compiler")
    require(extra["script"] == sha(HERE/"differential.py"), "different RTTI script")
    expected = [module+[mode] for module in ([], ["-fmodules-ts"])
                for mode in ("-fvisibility-inlines-hidden", "-fvisibility-ms-compat")]
    require([r["flags"] for r in extra["trials"]] == expected, "RTTI and module flags")
    seen = {}
    for row in extra["trials"]:
        module = "-fmodules-ts" in row["flags"]
        files = ["api", "client"] if module else ["rtti"]
        products = {name+ext for name in files for ext in (".o", ".d")}
        if module:
            products.add("cmi")
        streams = {name+ext for name in files + ["link", "run"] for ext in (".stdout", ".stderr")}
        out = row["matched"]
        require(set(out) == products | streams, "missing RTTI or module outputs")
        require(all(out[name] == verify.EMPTY for name in streams), "unexpected RTTI or module output")
        for name in products:
            require(re.fullmatch("[0-9a-f]{64}", out[name]) and out[name] != verify.EMPTY,
                    "invalid RTTI or module product")
            seen.setdefault(name, set()).add(out[name])
    return seen


def check_extra(extra, syntax):
    seen = rtti_products(extra, syntax)
    # The new mode actually changed the observed object and interface bytes.
    # This checks that the comparison was sensitive to the options in this run.
    require(all(len(digests) == (1 if name.endswith(".d") else 2) for name, digests in seen.items()),
            "unexpected option sensitivity")
    return dict(pairs=len(extra["trials"]), module_pairs=len(seen["cmi"]))


def main():
    vis, same = read("vis"), read("same")
    check_build(read("vis-verified"), read("vis-build"), vis)
    screen = decide(vis, same)
    return dict(screen=screen, debug=check_debug(read("debug"), vis),
                extra=check_extra(read("extra"), vis))


if __name__ == "__main__":
    print(json.dumps(main(), indent=2))
