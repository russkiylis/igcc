#!/usr/bin/env python3
"""Screen PCH reading on tiny C/C++ inputs and an unmodified Qt channel."""
from argparse import ArgumentParser
import hashlib
import json
import os
from pathlib import Path
import random
import shlex
import statistics
import subprocess
import sys
import tempfile
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]/"bench/edit"))
from fixture import Project


def digest(f):
    with f.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def one(cmd, cwd, env, *, require_pch=False):
    with tempfile.TemporaryFile() as log:
        redirect = [(os.POSIX_SPAWN_DUP2, log.fileno(), f) for f in (1, 2)]
        old = Path.cwd()
        os.chdir(cwd)
        try:
            start = time.monotonic_ns()
            proc = os.posix_spawn("/usr/bin/"+cmd[0], cmd, env, file_actions=redirect)
            _, status, usage = os.wait4(proc, 0)
            wall = (time.monotonic_ns() - start)/1e6
        finally:
            os.chdir(old)
        log.seek(0)
        messages = log.read()
        if status or (require_pch and b"! " not in messages) or (not require_pch and messages):
            raise RuntimeError(str(cmd[:6])+" "+str(status)+" "+str(messages[:500]))
        return dict(wall_ms=round(wall, 6), cpu_ms=round((usage.ru_utime+usage.ru_stime)*1000, 6),
                    max_rss=usage.ru_maxrss)


def median(samples, key):
    return statistics.median(row["buffer"][key]/row["fix"][key] for row in samples)


def test(work, top, kind, rounds):
    qt = kind == "qt"
    lang = "c" if kind == "tiny-c" else "cxx"
    cc, exe, mode, std = ("gcc", "cc1", "c", "-std=c17") if lang == "c" else (
        "g++", "cc1plus", "c++", "-std=c++20")
    flags = [cc, std, "-fPIC", "-Werror=invalid-pch", "-frandom-seed=0x149", "-g"]
    if qt:
        project = Project(work, "qt", 9)
        project.create()
        source = "channel00002.cpp"
        include, = (top/"upstream").glob("qcustomplot-*")
        flags += shlex.split(subprocess.check_output(
            ["pkg-config", "--cflags", "Qt5Widgets", "Qt5PrintSupport", "eigen3"], text=True))
        flags += ["-DHAVE_QCUSTOMPLOT", "-I"+str(include)]
        contents = '#include "stable.hpp"\n'
    else:
        work.mkdir()
        source = "tiny." + ("c" if lang == "c" else "cc")
        (work/source).write_text("int answer(void) { return constant; }\n")
        contents = "enum { constant = 42 };\n"
        if kind == "many":
            flags += ["-DNAME_"+str(i)+"=42" for i in range(1024)]
        if kind == "wide":
            flags += ["-DLONGNAME=" + "x"*24000]
    (work/"prefix.h").write_text(contents)
    common = dict(PATH="/usr/bin:/bin", HOME=str(work), LC_ALL="C", SOURCE_DATE_EPOCH="1760000000")
    environments = {t: common | {"COMPILER_PATH": str(top/"frontends"/("pch-"+t+"-"+lang))}
                    for t in ("fix", "buffer")}
    report = dict(name=kind, language=lang, source=source, source_sha256=digest(work/source),
                  frontends={}, create={}, series={})
    pch = work/"prefix.h.gch"
    for t, env in environments.items():
        compiler = Path(env["COMPILER_PATH"])/exe
        report["frontends"][t] = digest(compiler)
        build = one(flags+["-x", mode+"-header", "prefix.h", "-o", pch.name], work, env)
        build["bytes"] = pch.stat().st_size
        report["create"][t] = build
        one(flags+["-include", "prefix.h", "-H", "-fsyntax-only", source], work, env, require_pch=True)
        pch.rename(work/(t+".gch"))
    rng = random.Random(44)
    for phase in (["syntax", "object"] if qt else ["syntax"]):
        args = flags+["-include", "prefix.h", source]
        args += ["-fsyntax-only"] if phase == "syntax" else ["-MD", "-MF", "test.d", "-c", "-o", "test.o"]
        pairs = []
        artifacts = set()
        order = list(environments)
        for i in range(-1, rounds):
            if i % 2:
                order.reverse()
            else:
                rng.shuffle(order)
            row = dict(order=list(order))
            for t in order:
                os.link(work/(t+".gch"), pch)
                try:
                    row[t] = one(args, work, environments[t])
                finally:
                    pch.unlink()
                if phase == "object":
                    artifacts.add((digest(work/"test.o"), digest(work/"test.d")))
            if i >= 0:
                pairs.append(row)
        if phase == "object" and len(artifacts) != 1:
            raise RuntimeError(f"different outputs: {artifacts}")
        report["series"][phase] = dict(samples=pairs, artifacts=list(artifacts))
        print(kind, phase, "ratios", {k: round(median(pairs,k),5) for k in ("wall_ms","cpu_ms","max_rss")},
              "faster",sum(row["buffer"]["wall_ms"] < row["fix"]["wall_ms"] for row in pairs),"/",rounds,
              flush=True)
    return report


def main():
    p = ArgumentParser(description=__doc__)
    p.add_argument("top", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--rounds", type=int, default=10)
    opts = p.parse_args()
    out = []
    for kind in ("tiny-c", "tiny-cxx", "many", "wide", "qt"):
        with tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR","/var/tmp"), prefix="igcc-pch-") as root:
            out.append(test(Path(root)/"work", opts.top.resolve(), kind, opts.rounds))
        opts.output.write_text(json.dumps(out, indent=2)+"\n")


if __name__ == "__main__":
    main()
