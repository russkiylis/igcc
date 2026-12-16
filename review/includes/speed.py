#!/usr/bin/env python3
"""Untraced, paired Qt -E timing with distinct COMPILER_PATH directories."""
import argparse
import json
from pathlib import Path
import shlex
import sys
import tempfile

sys.dont_write_bytecode = True
from measure import digest, frontend_directory, require, run, timing


def experiment(a, tmp):
    driver = "/usr/bin/g++-14"
    env = dict(PATH="/usr/bin:/bin", LC_ALL="C", HOME=str(tmp), TMPDIR=str(tmp),
               CCACHE_DISABLE="1", SOURCE_DATE_EPOCH="1760000000")
    plot = a.source.resolve(strict=True)
    require(plot.name == "qcustomplot.cpp" and plot.with_suffix(".h").is_file(), "expected QCustomPlot")
    folders = {"default": frontend_directory(a.base), "variant": frontend_directory(a.candidate)}
    digest_by_name = {name: digest(root/"cc1plus") for name, root in folders.items()}
    require((len(set(digest_by_name.values())) == 1) == a.aa, "identical frontends require --aa")
    report = dict(frontends=digest_by_name, aa=a.aa, plot_header=digest(plot.with_suffix(".h")),
                  target=run([driver, "-dumpmachine"], tmp, env)[0].stdout.decode().strip(),
                  stage=a.stage, cases={})
    paths = {name: ["/usr/bin/env", "COMPILER_PATH="+str(folder), driver] for name, folder in folders.items()}
    for name in ("plot", "channel") if a.channel else ("plot",):
        source, flags, modules = plot, ["-std=c++17", "-fPIC"], ["Qt5Widgets", "Qt5PrintSupport"]
        if name == "channel":
            sys.path.insert(0, str(Path(__file__).resolve().parents[2]/"bench/edit"))
            from fixture import Project
            fixture = Project(tmp/"fixture", "qt", 17)
            fixture.create()
            source = fixture.path/"channel00007.cpp"
            flags = ["-std=c++20", "-fPIC", "-DHAVE_QCUSTOMPLOT", "-I"+str(plot.parent)]
            modules.append("eigen3")
        opts = run(["pkg-config", "--cflags", *modules], tmp, env)[0].stdout.decode()
        flags += shlex.split(opts)+[str(source)]
        require(not any(x.startswith(("-include", "-fpch", "-imacros")) for x in flags),
                "unexpected preinclude")
        stage = ["-E", "-o", "/dev/null"] if a.stage == "E" else ["-fsyntax-only"]
        commands = {key: path+flags+stage for key, path in paths.items()}
        for key, command in commands.items():
            plan = run(command+["-###"], tmp, env)[0].stderr
            require(str(folders[key]/"cc1plus").encode() in plan, "unexpected frontend")
        samples = timing(commands, tmp, env, a.rounds)
        report["cases"][name] = dict(source=digest(source), timing=samples)
        print(name, samples["wall_ns"], flush=True)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base", type=Path, help="directory with original cc1plus")
    parser.add_argument("candidate", type=Path, help="directory with candidate cc1plus")
    parser.add_argument("source", type=Path, help="qcustomplot.cpp")
    parser.add_argument("output", type=Path, help="new JSON report")
    parser.add_argument("--rounds", type=int, default=8)
    parser.add_argument("--channel", action="store_true", help="also run Qt + Eigen")
    parser.add_argument("--aa", action="store_true", help="require identical frontends")
    parser.add_argument("--stage", choices=("E", "syntax"), default="E")
    args = parser.parse_args()
    if args.output.exists() or args.rounds < 2 or args.rounds % 2:
        parser.error("use a new output file and an even number of pairs >= 2")
    with tempfile.TemporaryDirectory(prefix="igcc-header-speed-") as td:
        result = experiment(args, Path(td).resolve())
    with args.output.open("x") as fd:
        json.dump(result, fd, sort_keys=True, indent=2)
        fd.write("\n")
