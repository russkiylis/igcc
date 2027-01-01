#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise the unmodified upstream sdktool build graph with independent empty local caches."""
from argparse import ArgumentParser
import json
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic_ns

import verify_policy as v

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]/"launch"))
import projects as p

KEYS = ("direct_cache_hit", "preprocessed_cache_hit", "cache_miss")
MODES = ("off", "auto", "adaptive")
EDITS = ("cold", "mixed", "header", "comment")
HELP = (b"Print this help text", b"List available commands", b"Show available commands")
require = v.need


def stats(env):
    stats = subprocess.run(["/usr/bin/ccache", "--print-stats"], env=env, timeout=15,
                           capture_output=True, check=True)
    items = [line.split() for line in stats.stdout.decode().splitlines()]
    require(not stats.stderr and len(dict(items)) == len(items), "cache counters")
    return [int(dict(items)[k]) for k in KEYS]


def inputs(h, cpp):
    token = HELP[0]+b'"'
    require(cpp.count(token) == 1 and b'#include "operation.h"' in cpp
            and b"IGCC_SDK_HELP" not in h+cpp, "source mismatch")
    changed = cpp.replace(token, b'" IGCC_SDK_HELP')
    def header(i):
        return h+b'\n#define IGCC_SDK_HELP "'+HELP[i]+b'"\n'
    return ((h, cpp, HELP[0]), (header(1), changed, HELP[1]), (header(2), changed, HELP[2]),
            (header(2)+b"// revised usage notes\n", changed, HELP[2]))


def edit(path, previous, data):
    require(not path.is_symlink() and path.read_bytes() == previous, "input drift")
    if previous != data:
        path.write_bytes(data)


def measure(a, root):
    tool = a.tool.resolve(strict=True)
    require(tool.name == "ig++" and not tool.is_symlink(), "driver")
    p.qml.ENV.update(QT_HASH_SEED="0", LC_ALL="C.UTF-8")
    cc1 = Path(p.query(root, tool, "-print-prog-name=cc1plus").strip())
    require(p.digest(cc1.read_bytes()) == v.FRONTEND, "unexpected compiler")
    src = p.extract(root, a.archive)
    h, cpp = src/"operation.h", src/"main.cpp"
    cases = inputs(h.read_bytes(), cpp.read_bytes())
    work = root/"build"
    results, refs, commands, modified, sizes = [], {}, None, {}, {}
    for i in range(a.rounds):
        for mode in (MODES if i%2 == 0 else MODES[::-1]):
            require(not work.exists(), "dirty build")
            _, _, targets = p.configure(work, src, tool, False)
            db = json.loads((work/"compile_commands.json").read_bytes())
            require(len(db) == len(targets) >= 23 and all(shlex.split(r["command"])[0] == str(tool)
                    and not (work/r["output"]).exists() for r in db), "compile plan")
            commands = db if commands is None else commands
            require(db == commands, "different commands")
            cache = root/f"cache-{i}-{mode}"
            cache.mkdir(mode=0o700)
            (cache/"ccache.conf").touch(exist_ok=False)
            env = dict(p.qml.ENV, CCACHE_DIR=str(cache), CCACHE_CONFIGPATH=str(cache/"ccache.conf"))
            del env["CCACHE_DISABLE"], env["IGCC_CACHE"], env["IGCC_PIPE"]
            if mode != "adaptive":
                env["IGCC_CACHE"] = "0" if mode == "off" else mode
            before = stats(env)
            require(before == [0,0,0], "nonempty cache")
            old, previous = cases[0], None
            for name, case in zip(EDITS, cases, strict=True):
                edit(h, old[0], case[0])
                edit(cpp, old[1], case[1])
                stamps = {t:(work/t).stat().st_mtime_ns for t in targets if (work/t).exists()}
                start = monotonic_ns()
                proc = subprocess.run(["cmake", "--build", work, "--parallel", str(a.jobs)],
                                      env=env, cwd=root, capture_output=True, timeout=360)
                ns = monotonic_ns()-start
                require(not proc.returncode and not proc.stderr and b"warning:" not in proc.stdout,
                        "build failed or warned")
                after = stats(env)
                counters = [n-m for m,n in zip(before, after, strict=True)]
                edges = sum((work/t).stat().st_mtime_ns != stamps.get(t) for t in targets)
                require(edges == sizes.setdefault(name, edges) and edges >= 10
                        and (name != "cold" or edges == len(targets))
                        and all(n >= 0 for n in counters)
                        and sum(counters) == (0 if mode == "off" else edges), "cache coverage")
                require("no work to do" in p.query(work, "ninja", "-n"), "dirty after build")
                product = p.outputs(work, targets)
                require(product == refs.setdefault(name, product), "products or dependencies differ")
                exe, = [f for f in work.rglob("sdktool") if f.is_file() and f.stat().st_mode & 0o111]
                usage = p.query(work, exe, "--help").encode()
                require([t for t in HELP if t in usage] == [case[2]], "wrong program behavior")
                count = 0
                if previous:
                    changed = [t for t in targets if product["objects"][t] != previous["objects"][t]]
                    count = len(changed)
                    require(count == (0 if name == "comment" else 1)
                            and all(t.endswith("/main.cpp.o") for t in changed)
                            and (previous == product) == (not count), "unexpected product change")
                modified[name] = count
                results.append([mode, name, ns, *counters])
                print(i+1, mode, name, round(ns/1e9,3), edges, counters, flush=True)
                old, previous, before = case, product, after
            edit(h, old[0], cases[0][0])
            edit(cpp, old[1], cases[0][1])
            shutil.rmtree(work)
    return dict(format=1, archive=p.prefixes.ARCHIVE_SHA, driver=p.digest(tool.read_bytes()),
                compiler=v.FRONTEND, jobs=a.jobs, pairs=a.rounds, edges=sizes,
                changed=modified, records=results)


def main():
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("archive", type=Path)
    cli.add_argument("tool", type=Path)
    cli.add_argument("out", type=Path)
    cli.add_argument("--rounds", type=int, choices=(1,2), default=2)
    cli.add_argument("--jobs", type=int, choices=range(1,13), default=6)
    a = cli.parse_args()
    require(not a.out.exists() and not a.out.is_symlink(), "existing report")
    with TemporaryDirectory(dir=a.out.parent) as path:
        data = measure(a, Path(path).resolve())
    with a.out.open("x") as out:
        json.dump(data, out, sort_keys=True)
        out.write("\n")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        tb, trace = e.__traceback__, []
        while tb:
            module = Path(tb.tb_frame.f_code.co_filename).stem
            if module in {"sdk", "projects", "sdktool", "build_test", "verify_policy"}:
                trace.append(f"{module}@{tb.tb_lineno}")
            tb = tb.tb_next
        print(type(e).__name__, *trace, file=sys.stderr)
        sys.exit(2)
