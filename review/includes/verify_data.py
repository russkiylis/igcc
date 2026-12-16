#!/usr/bin/env python3
"""Recompute measured ratios and check the archived Qt and deferred-error controls."""
from pathlib import Path
from hashlib import sha256
import gzip
import json
import re
from statistics import geometric_mean, median
import subprocess
import sys

sys.dont_write_bytecode = True
from build import BASE, NEW, ONCE, COUNTS, MANIFEST, METER, ONCE_PATCH
from count import parse, PREFIX, KEYS
from deferred import cases, LANGS, MODES
from measure import digest, require

DATA = Path(__file__).resolve().parent/"data"
REVIEW = DATA.parents[1]
WALK_041 = "5838ba1b41ba4664aefcf56d91d7148bc30351509421fc7b3ec6ee2d7870515d"
EMPTY = sha256(b"").hexdigest()


def load(path):
    report = json.loads(path.read_text())
    checked = report
    if path.name == "once-total.json":
        require(report["env"]["PATH"] == "/usr/bin:/bin", "unexpected system PATH")
        checked = report | {"env": report["env"] | {"PATH": "system"}}
    require(not re.search(r'"/|/Users/|/home/|/work/|/tmp/', json.dumps(checked)), "raw path in report")
    return report


def timing(summary):
    rows = summary["pairs"]
    require(len(rows) >= 2 and len(rows) % 2 == 0, "pair count")
    for i, row in enumerate(rows):
        order = ["default", "variant"]
        require(row["order"] == (order[::-1] if i % 2 else order), "timing order")
    for key in ("cpu_ns", "wall_ns"):
        original = [r["default"][key] for r in rows]
        variant = [r["variant"][key] for r in rows]
        require(min(original+variant) > 0, "nonpositive time")
        ratios = [v/b for b, v in zip(original, variant)]
        require(summary[key] == dict(default_median=median(original),
                variant_median=median(variant), median_paired_ratio=median(ratios),
                faster_pairs=sum(r < 1 for r in ratios)), "timing summary")
    return summary["wall_ns"]


def paired(report):
    wall = timing(report["timing"])
    for k, same in report["same"].items():
        require(same == (report["default"][k] == report["variant"][k]), "hash comparison")
    for name in ("default", "variant"):
        data = report[name]
        require(data["dI_minus_H"] == sum(data["directives"].values())-data["H_paths"]["total"]["calls"],
                "different header totals")
        require(("syscalls" in data) == report["trace"], "trace status")
        for group, detail in data.get("syscalls", {}).items():
            if group != "errors":
                for k in ("calls", "unique", "extra", "repeated_keys"):
                    require(detail["total"][k] == sum(v[k] for v in detail["groups"].values()),
                            "group summary "+group)
    return wall


def qt(folder, name):
    experiment = load(folder/(name+".json"))
    control = load(folder/(name+"-aa.json"))
    for key in ("target", "compiler", "driver_sha256", "frontend_sha256", "source_sha256",
                "plot_header_sha256", "stage", "packages"):
        require(control[key] == experiment[key], "control mismatch "+key)
    require(not control["variant_flags"] and all(control["same"].values()), "bad A/A")
    require(experiment["variant_flags"] == ["-fno-canonical-system-headers"], "variant")
    main, aa = paired(experiment), paired(control)
    print(folder.name, name, *[round(x["median_paired_ratio"]*100-100, 4) for x in (main, aa)],
          "percent, wins", main["faster_pairs"], "of", len(experiment["timing"]["pairs"]))


def regression(report):
    expect = {lang+"-"+c.name: c for lang in report["tools"] for c in cases()}
    require(set(report["rows"]) == set(expect) and report["modes"] == MODES, "input mismatch")
    for name, row in report["rows"].items():
        c = expect[name]
        require(row["input_sha256"] == c.identity(), "source mismatch "+name)
        for version in report["tools"][name.split("-")[0]]:
            line = getattr(c, version)
            for m in MODES:
                data = row[version][m]
                require(data["code"] == int(line != 0 and m != "dependency"), "status "+name)
                if m == "dependency":
                    require(data["missing_dep"] == int(bool(line) or c.name == "current-shadows-miss"),
                            "dependency "+name)


def hash_ok(value):
    return isinstance(value, str) and bool(re.fullmatch("[0-9a-f]{64}", value)) and value != EMPTY


def once_builds(meter, once):
    require(meter["inputs"] == once["inputs"], "different build inputs or PGO profile")
    inputs = meter["inputs"]
    keys = {"src/libcpp/files.cc", "compiler.profdata", "optimize.log", "build/libcpp/libcpp.a",
            "build/libcpp/files.o", "build/gcc/checksum-options", "build/gcc/build/genchecksum",
            "build/gcc/cc1plus", "build/gcc/cc1plus-checksum.o", "build/gcc/cc1plus-checksum.cc",
            "thin-cache"}
    require(set(inputs) == keys and inputs["src/libcpp/files.cc"] == BASE
            and all(hash_ok(h) for h in inputs.values()),
            "libcpp input identity")
    require(digest(REVIEW.parent/"patches/gcc14-amd64.sha256") == MANIFEST, "manifest identity")
    for record, variant, expected in ((meter, "counts", METER), (once, "once-list", ONCE_PATCH)):
        require(record["jobs"] == 4 and record["manifest"] == MANIFEST and record["walk"] == WALK_041
                and record["relink"] == digest(REVIEW/"scopes/relink.py"), "build recipe")
        require(record["variant"] == variant and record["patch"] == expected
                and digest(DATA.parent/(variant+".patch")) == expected, "libcpp patch identity")
        require(set(record["outputs"]) == {"cc1plus"}, "unexpected build products")
    ids = inputs["build/gcc/cc1plus"], meter["outputs"]["cc1plus"], once["outputs"]["cc1plus"]
    require(len(set(ids)) == 3 and all(hash_ok(h) for h in ids), "compiler identities")
    return ids


def once_cases(counts, speed, aa, refs, ids):
    base, meter, candidate = ids
    require(counts["target"] == "x86_64-linux-gnu" and counts["before"] == base
            and counts["counters"] == meter and set(counts["cases"]) == set(refs), "counter setup")
    for report, same in ((speed, False), (aa, True)):
        require(report["aa"] is same and report["stage"] == "E"
                and report["frontends"] == dict(default=base, variant=base if same else candidate)
                and report["target"] == counts["target"] and report["plot_header"] == counts["plot_header"]
                and set(report["cases"]) == set(refs), "preprocessor setup")
    for name, ref in refs.items():
        case = counts["cases"][name]
        require(counts["plot_header"] == ref["plot_header_sha256"]
                and counts["target"] == ref["target"] and case["source"] == ref["source_sha256"],
                "different Qt source")
        c = case["counts"]
        require(set(c) == set(KEYS) and all(type(v) is int for v in c.values()), "counter fields")
        raw = PREFIX+" ".join(f"{k}={c[k]}" for k in KEYS).encode()+b"\n"
        require(parse(raw) == (c, b""), "counter round trip")
        tree = case["tree"]
        fields = {"directives", "dI_spellings", "dI_minus_H", "H_paths", "max_depth", "H_advice_lines"}
        require(tree == {k: ref["default"][k] for k in fields}, "different -H or -dI data")
        require(c["stacked"] == tree["H_paths"]["total"]["calls"]+2
                and c["skip_guard"] == tree["dI_minus_H"] and c["reopened"] == c["restacked"],
                "header counters and tree disagree")
        require(set(case["hashes"]) == {"ii", "dependencies"}
                and all(hash_ok(v) for v in case["hashes"].values()), "counter outputs")
        if name == "plot":
            require(case["hashes"] == dict(ii=ref["default"]["marked_sha256"],
                                           dependencies=ref["default"]["deps_sha256"]), "plot outputs")
        for label, report in (("A/B", speed), ("A/A", aa)):
            trial = report["cases"][name]
            require(trial["source"] == case["source"] and len(trial["timing"]["pairs"]) == 12,
                    "different -E input or rounds")
            wall = timing(trial["timing"])
            print(name, "-E", label, f"{wall['median_paired_ratio']-1:+.4%}", wall["faster_pairs"], "/ 12")


def once_total(total, refs, ids):
    base, _, candidate = ids
    variants = dict(reference=base, same=base, once=candidate)
    expected = {k: dict(frontend=h, heap_kib=327680, expand=100, params=[]) for k, h in variants.items()}
    require(total["variants"] == expected and list(total["variants"]) == list(expected), "total frontends")
    require(total["rounds"] == 6 and total["warmup"] == 1 and total["machine"] == "x86_64"
            and all(total["driver_sha256"] == r["driver_sha256"] for r in refs.values())
            and total["seed"] == 84154 and total["env"] == dict(PATH="/usr/bin:/bin", LC_ALL="C",
                SOURCE_DATE_EPOCH="1760000000", CCACHE_DISABLE="1", IGCC_CACHE="0", IGCC_PIPE="0",
                IGCC_LD="system"), "total setup")
    warnings = gzip.decompress((REVIEW/"scopes/data/qcustomplot.stderr.gz").read_bytes())
    warnings = warnings.replace(b"/var/tmp/igcc-review.OavvYVnw", b"/work/includes041/paired")
    warnings = warnings.replace(b"aarch64-linux-gnu", b"x86_64-linux-gnu")
    warn = sha256(warnings).hexdigest()
    require(warn == "baa6568bd5f83204508d45b5a4cd9f387031cffa1b0c4eaa5e289d39d5ba8296",
            "Qt diagnostics reference")
    qt = "-I/usr/include/x86_64-linux-gnu/qt5"
    includes = [qt+"/QtWidgets", qt, qt+"/QtCore", qt+"/QtGui", "-DQT_PRINTSUPPORT_LIB",
                qt+"/QtPrintSupport", "-DQT_WIDGETS_LIB", "-DQT_GUI_LIB", "-DQT_CORE_LIB"]
    flags = {"qcustomplot": ["-std=c++17", "-fPIC", *includes],
             "channel": ["-std=c++20", "-fPIC", "-DHAVE_QCUSTOMPLOT",
                         "-I$TOP/upstream/qcustomplot-2.1.0+dfsg1", *includes, "-I/usr/include/eigen3"]}
    modes = dict(syntax=["-fsyntax-only"], debug=["-O0", "-g", "-c", "-o", "unit.o",
                                                "-MD", "-MT", "unit.o", "-MF", "unit.d"])
    require([(u["name"], u["mode"]) for u in total["units"]] ==
            [(name, mode) for name in flags for mode in modes], "total units")
    for u in total["units"]:
        name, mode = u["name"], u["mode"]
        plot = name == "qcustomplot"
        require(u["sha256"] == refs["plot" if plot else "channel"]["source_sha256"]
                and u["source"] == ("qcustomplot.cpp" if plot else "channel00007.cpp")
                and u["flags"] == [*flags[name], "-frandom-seed=igcc", "-fdiagnostics-color=never",
                                    *modes[mode]], "total source and flags")
        out = u["outputs"]
        require(out["stdout"] == EMPTY and out["stderr"] == (warn if plot else EMPTY),
                "total diagnostics")
        products = {"unit.o", "unit.d"} if mode == "debug" else set()
        require(set(out) == products | {"stdout", "stderr"} and all(hash_ok(out[k]) for k in products),
                "total products")
    require(all(len(u["samples"]) == total["rounds"] for u in total["units"]), "total rounds")
    results = {}
    for label in ("same", "once"):
        pairs = [[s[label]["wall_ms"]/s["reference"]["wall_ms"] for s in u["samples"]]
                 for u in total["units"]]
        ratio = geometric_mean(map(median, pairs))
        wins = sum(value < 1 for row in pairs for value in row)
        results[label] = ratio, wins
    return results


def once_reports(folder):
    def read(name):
        return load(folder/(name+".json"))
    ids = once_builds(read("meter-verified"), read("once-verified"))
    refs = dict(plot=read("includes"), channel=read("channel"))
    once_cases(read("counts"), read("once-speed"), read("once-aa"), refs, ids)
    total = once_total(read("once-total"), refs, ids)
    # Separate process because the two experiments both have a measure.py.
    sys.stdout.flush()
    subprocess.run([sys.executable, "-B", REVIEW/"gc/measure.py", "/dev/null",
                    folder/"once-total.json", "--verify"], check=True)
    for label, (ratio, wins) in total.items():
        print(label, "total", f"{ratio-1:+.4%}", wins, "/ 24")


def main():
    native = load(DATA/"native.json")
    require(native["sources"] == dict(before=BASE, after=NEW, index=ONCE, meter=COUNTS), "sources")
    for c in cases():
        row = native["rows"][c.name]
        require(row["inputs"] == c.identity(), "native input "+c.name)
        for lang in LANGS:
            require(row[lang] == dict(before=int(bool(c.before)), after=int(bool(c.after)),
                                      meter=int(bool(c.before))), "native statuses "+c.name)
    for n in (8, 64, 256):
        tests = native["synthetic"][str(n)]
        require(tests["guard"]["visits"] == tests["guard"]["indexed_visits"] == 0, "only guards")
        single = tests["first_once"]
        require(single["visits"] == n*(n+1)//2+n-2 and single["indexed_visits"] == n-1, "once")
    for folder in sorted(DATA.iterdir()):
        if folder.is_dir():
            for name in ("channel", "includes"):
                qt(folder, name)
            for path in folder.glob("deferred-*.json"):
                regression(load(path))
    once_reports(DATA/"amd64")
    print("Data checks passed")


if __name__ == "__main__":
    main()
