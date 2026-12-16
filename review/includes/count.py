#!/usr/bin/env python3
"""Read libcpp counters only if an independent -E -dI -H -MD run matches byte for byte."""
import argparse
import json
import os
from pathlib import Path
import shlex
import sys
import tempfile

sys.dont_write_bytecode = True
from measure import digest, frontend_directory, includes, require, run

PREFIX = b"igcc-include-v1 "
KEYS = ("find probes direct chain cache_hops directory negative canonical shorter canon_negative "
        "canon_miss open_ok missing reopened reads buffer_hits skip_once skip_guard "
        "seen_guard_undefined skip_pch stacked restacked marked scans visits eligible candidates "
        "duplicate").split()


def parse(log):
    lines = log.splitlines(keepends=True)
    row, = [s for s in lines if s.startswith(PREFIX)]
    entries = [s.split("=", 1) for s in row[len(PREFIX):].decode("ascii").split()]
    require([a for a, _ in entries] == KEYS and all(b.isdigit() for _, b in entries),
            "unexpected counter format")
    c = {a: int(b) for a, b in entries}
    require(c["visits"] >= c["eligible"] >= c["candidates"] >= c["duplicate"]
            and c["visits"] >= c["scans"] and c["find"] >= c["chain"]+c["direct"]
            and c["canonical"] >= c["canon_negative"]+c["canon_miss"]
            and c["canon_negative"] <= c["negative"] and c["canon_miss"] <= c["missing"]
            and c["skip_pch"] == 0 and c["stacked"] > c["restacked"],
            "counter invariants failed")
    return c, b"".join(s for s in lines if not s.startswith(PREFIX))


def experiment(args, root):
    common = dict(PATH="/usr/bin:/bin", LC_ALL="C", HOME=str(root), TMPDIR=str(root),
                  SOURCE_DATE_EPOCH="1760000000", IGCC_CACHE="0", CCACHE_DISABLE="1")
    driver = "/usr/bin/g++-14"
    plot = args.source.resolve(strict=True)
    require(plot.name == "qcustomplot.cpp" and plot.with_suffix(".h").is_file(), "expected QCustomPlot")
    report = dict(before=digest(args.base/"cc1plus"), counters=digest(args.counters/"cc1plus"),
                  target=run([driver, "-dumpmachine"], root, common)[0].stdout.decode().strip(),
                  plot_header=digest(plot.with_suffix(".h")), cases={})
    require(report["before"] != report["counters"], "identical frontends")
    for name in ("plot", "channel") if args.channel else ("plot",):
        modules = ["Qt5Widgets", "Qt5PrintSupport"]
        source, flags = plot, ["-std=c++17", "-fPIC"]
        if name == "channel":
            sys.path.insert(0, str(Path(__file__).resolve().parents[2]/"bench/edit"))
            from fixture import Project
            fixture = Project(root/"fixture", "qt", 17)
            fixture.create()
            source = fixture.path/"channel00007.cpp"
            flags = ["-std=c++20", "-fPIC", "-DHAVE_QCUSTOMPLOT", "-I"+str(plot.parent)]
            modules.append("eigen3")
        packages = run(["pkg-config", "--cflags", *modules], root, common)[0].stdout
        command = [driver, *flags, *shlex.split(packages.decode()), str(source), "-E", "-dI",
                   "-H", "-MD", "-MT", "unit.o", "-MF", "unit.d", "-o", "unit.ii"]
        paths = [os.fsencode(p) for p in {plot.parent, source.parent}]
        case = dict(source=digest(source))
        for variant, folder in (("before", args.base), ("counters", args.counters)):
            cwd = root/(name+"-"+variant)
            cwd.mkdir()
            env = common | {"COMPILER_PATH": str(frontend_directory(folder))}
            frontend = run([driver, "-print-prog-name=cc1plus"], cwd, env)[0].stdout.decode().strip()
            require((folder/"cc1plus").samefile(frontend), "unexpected cc1plus")
            p, _ = run(command, cwd, env | {"IGCC_INCLUDE_COUNTS": "1"})
            stderr = p.stderr
            if variant == "counters":
                case["counts"], stderr = parse(stderr)
                require(stderr == original, "diagnostics or -H changed")
            else:
                require(PREFIX not in stderr, "expected uninstrumented reference")
                original = stderr
            row = dict(ii=digest(cwd/"unit.ii"), dependencies=digest(cwd/"unit.d"))
            if variant == "before":
                case["hashes"] = row
                h, _ = includes((cwd/"unit.ii").read_bytes(), original, paths)
                require("qt" in h["H_paths"]["groups"], "expected Qt5")
                case["tree"] = h
            else:
                require(row == case["hashes"], "changed -E -dI or -MD output")
        report["cases"][name] = case
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base", type=Path, help="directory with original cc1plus")
    parser.add_argument("counters", type=Path, help="directory from build.py --counters")
    parser.add_argument("source", type=Path, help="qcustomplot.cpp")
    parser.add_argument("output", type=Path, help="new JSON report")
    parser.add_argument("--channel", action="store_true", help="also run Qt + Eigen fixture")
    args = parser.parse_args()
    if args.output.exists():
        parser.error("choose a new output file")
    with tempfile.TemporaryDirectory(prefix="igcc-count-") as tmp:
        report = experiment(args, Path(tmp).resolve())
    with args.output.open("x") as out:
        json.dump(report, out, indent=2, sort_keys=True)
        out.write("\n")
    for key, case in report["cases"].items():
        print(key, case["counts"])
