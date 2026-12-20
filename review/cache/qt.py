#!/usr/bin/env python3
"""Measure actual fan-out and ccache reuse in the Qt edit fixture, without PCH."""
from argparse import ArgumentParser
import json
import math
import os
from pathlib import Path
import re
import resource
import shlex
import shutil
from statistics import median
import sys
import tempfile
import time

import experiment as e
from experiment import call, digest, require

sys.path.insert(0, str(e.REPO/"bench/edit"))
from fixture import Project, digest_tree  # noqa: E402

MODES = {"gcc": "0", "none": "0", "depend": "auto", "cpp": "cpp"}
STEPS = ("cold", "body", "conditional", "all")
HEADER = "cache-gain.hpp"
MOC = "mocs_compilation.cpp.o"
NINJA = ["ninja", "-d", "keepdepfile"]


def channel(i):
    return f"channel{i:05}.cpp.o"


class Case(Project):
    def __init__(self, root, units, selected):
        super().__init__(root, "qt", units)
        require(1 <= selected < self.n, "select a proper subset of channels")
        self.selected = selected
        self.factor = 1
        self.extra = 0

    def source(self, i):
        name = super().source(i)
        text = (self.path/name).read_text()
        marker = "return impl->transform(sample);"
        require(text.count(marker) == 1, "channel fixture changed")
        guard = "#define IGCC_SELECTED 1\n" if i < self.selected else ""
        output = f"return impl->transform(sample) + {i+1} * IGCC_FACTOR + IGCC_EXTRA;"
        return self.write(name, guard+f'#include "{HEADER}"\n'+text.replace(marker, output))

    def shared(self):
        content = ("#pragma once\n#if defined(IGCC_SELECTED)\n"
                   f"#define IGCC_FACTOR {self.factor}\n"
                   "#else\n#define IGCC_FACTOR 0\n#endif\n"
                   f"#define IGCC_EXTRA {self.extra}\n")
        previous = self.path/HEADER
        if previous.exists():
            before, after = previous.read_text().splitlines(), content.splitlines()
            require(len(before) == len(after) and sum(a != b for a, b in zip(before, after)) == 1,
                    "expected exactly one changed header line")
        self.write(HEADER, content)

    def create(self):
        super().create()
        self.shared()
        # main.cpp and the generated moc source both include worker.hpp. Use a
        # real meta-call so that a changed result in moc is externally visible.
        worker = (self.path/"worker.hpp").read_text()
        main = (self.path/"main.cpp").read_text()
        require(worker.count("public slots:") == 1 and main.count("quint64 sum = 0;") == 1,
                "worker fixture changed")
        worker = worker.replace("public slots:", """public:
    Q_INVOKABLE int headerExtra() const { return IGCC_EXTRA; }
public slots:""")
        self.write("worker.hpp", f'#include "{HEADER}"\n'+worker)
        self.write("main.cpp", main.replace("quint64 sum = 0;", """int from_moc = -1;
    if (!QMetaObject::invokeMethod(this, "headerExtra", Qt::DirectConnection, Q_RETURN_ARG(int, from_moc)))
        qFatal("headerExtra invocation failed");
    quint64 sum = IGCC_EXTRA + from_moc;"""))
        return digest_tree(self.path)

    def change(self, step, serial):
        if step == "body":
            self.edit("local", serial)
        elif step in ("conditional", "again"):
            self.factor = serial + (1 if step == "conditional" else 2)
            self.shared()
        elif step == "all":
            self.extra = serial
            self.shared()
        else:
            require(step == "cold", "invalid step")

    def expected(self):
        selected = sum(i*i for i in range(1, self.selected+1))
        return (super().expected() + self.factor*selected
                + self.extra*(self.n*(self.n+1)//2 + 2)) % (1 << 64)


def target_objects(case):
    return {channel(i) for i in range(case.n)} | {"main.cpp.o", MOC}


def configure(root, case, out, cxx, env, config, plot):
    args = ["cmake", "-G", "Ninja", "-S", str(case.path), "-B", str(out),
            "-DCMAKE_CXX_COMPILER="+str(cxx), "-DCMAKE_CXX_FLAGS=-pipe",
            "-DCMAKE_BUILD_TYPE="+config, "-DCMAKE_LINKER_TYPE=MOLD",
            "-DCMAKE_DISABLE_PRECOMPILE_HEADERS=ON", "-DCMAKE_UNITY_BUILD=OFF",
            "-DEDIT_BATCH=0", "-DEDIT_PCH=OFF"]
    if plot:
        args.append("-DPLOT_HEADERS="+str(plot))
    call(root, env | {"IGCC_CACHE": "0"}, *args)
    marker, = (out/"CMakeFiles").glob("*/CMakeCXXCompiler.cmake")
    require('set(CMAKE_CXX_COMPILER_ID "GNU")' in marker.read_text(), "expected GNU compiler ID")
    commands = call(out, env, "ninja", "-t", "commands", "edit")
    require(e.compile_count(commands) == case.n+2, "wrong number of compile commands")
    compiled = set()
    for line in commands.splitlines():
        tokens = shlex.split(line)
        if "-c" in tokens:
            require(tokens[0] == str(cxx) and "-pipe" in tokens and "-MF" in tokens, "wrong driver or flags")
            compiled.add(Path(tokens[tokens.index("-o")+1]).name)
    require(compiled == target_objects(case) and "-fuse-ld=mold" in commands, "unexpected build plan")

    def clean(s):
        s = s.replace(str(cxx), "$CXX").replace(str(root), "$LAB").replace("/usr/", "$USR/")
        require(not re.search(r"/(?:home|Users|private|var/tmp|tmp)/|://|[^\s]+@[^\s]+", s),
                "nonportable command")
        return s
    return {"configure": [clean(s) for s in args], "plan": [clean(s) for s in commands.splitlines()]}


def object_snapshot(out):
    objects, deps, stamps = {}, {}, {}
    for directory in (out/"CMakeFiles").glob("*.dir"):
        for obj in directory.rglob("*.o"):
            name = obj.name
            require(name not in objects, "duplicate object name")
            data = Path(str(obj)+".d").read_bytes()
            require(re.search(rb"(?:^|[/\s])cache-gain\.hpp(?:\s|$)", data),
                    "shared header missing from "+name)
            objects[name] = digest(obj.read_bytes())
            deps[name] = digest(data)
            stamps[name] = obj.stat().st_ctime_ns
    return objects, deps, stamps


def timed(out, env, jobs):
    def cpu():
        r = resource.getrusage(resource.RUSAGE_CHILDREN)
        return r.ru_utime + r.ru_stime
    log = out/".ninja_log"
    prior = log.read_text().splitlines() if log.exists() else []
    before = cpu()
    start = time.monotonic_ns()
    call(out, env, *NINJA, "-j", str(jobs), "edit")
    elapsed = (time.monotonic_ns()-start)/1e6
    cpu_ms = (cpu()-before)*1000
    lines = log.read_text().splitlines()
    require(lines[:len(prior)] == prior, "Ninja log rewritten mid-run")
    records = [s.split("\t") for s in lines[len(prior):] if s and not s.startswith("#")]
    actual = sorted(Path(r[3]).name for r in records if r[3].endswith(".o"))
    link, = [int(r[1])-int(r[0]) for r in records if r[3] == "edit"]
    return dict(ms=round(elapsed, 4), cpu_ms=round(cpu_ms, 4), link_ms=link, executed=actual)


def trial(case, out, env, jobs, mode, serial, *, plan=None):
    rows, previous = {}, {}
    for step in (STEPS if plan is None else plan):
        if plan is not None:
            env = env | {"IGCC_CACHE": plan[step]}
        case.change(step, serial)
        before = e.stats(out, env)
        if step == "cold":
            require(not any(before.values()), "nonempty cache")
        row = timed(out, env, jobs)
        after = e.stats(out, env)
        actual = int(call(out, env, "./edit"))
        require(actual == case.expected(), f"{mode}/{step}: incorrect program output")
        if step == "cold":
            require("mold " in call(out, env, "readelf", "-p", ".comment", "edit"), "missing mold")
            require(any((out/"edit_autogen").rglob("moc_worker.cpp")), "missing moc output")
        objects, deps, stamps = object_snapshot(out)
        require(set(stamps) == target_objects(case), "incomplete build")
        touched = sorted(k for k in stamps if previous.get(k) != stamps[k])
        require(touched == row["executed"], "Ninja commands and object timestamps disagree")
        previous = stamps
        counters = {k: after[k]-before[k] for k in e.COUNTERS}
        row.update(output=actual, expected=case.expected(), objects=objects, dependencies=deps,
                   kib=after["cache_size_kibibyte"], counters=counters)
        rows[step] = row
        print(serial-1, step, mode, row["ms"], "ms", len(touched), "obj", counters,
              file=sys.stderr, flush=True)
    e.check_inputs(out)
    return rows


def check_trial(mode, rows, case, *, plan=None):
    require(tuple(rows) == (STEPS if plan is None else tuple(plan)), "step order")
    objects = target_objects(case)
    local = {channel(case.local)}
    active = {channel(i) for i in range(case.selected)}
    previous = {}
    for step, row in rows.items():
        name = f"{mode}/{step}"
        attempted = local if step == "body" else objects
        conditional = step in ("conditional", "again")
        changed = active if conditional else attempted
        require(row["executed"] == sorted(attempted), name+": wrong build scope")
        require(row["output"] == row["expected"], name+": wrong output")
        for field in ("objects", "dependencies"):
            require(set(row[field]) == objects and
                    all(re.fullmatch("[0-9a-f]{64}", h) for h in row[field].values()), name+": missing hash")
        delta = {k for k, v in row["objects"].items() if previous.get(k) != v}
        require(delta == changed, name+": wrong changed objects")
        previous = row["objects"]
        require(all(math.isfinite(row[k]) and row[k] > 0 for k in ("ms", "cpu_ms")), "invalid time")
        miss, direct, cpp = (row["counters"][k] for k in e.COUNTERS)
        policy = MODES[mode] if plan is None else plan[step]
        n = len(attempted) if policy != "0" else 0
        require(min(miss, direct, cpp) >= 0 and miss+direct+cpp == n and direct == 0,
                name+": unexpected cache accounting")
        if conditional and policy == "cpp":
            require(miss >= len(active), "changed objects reused")
        else:
            require(miss == n, name+": unexpected reuse")


def check(report):
    require(report["schema"] == "igcc-qt-cache-1" and not report["pch"] and
            not report["unity"], "invalid protocol")
    rounds = report["rounds"]
    require(rounds >= 2 and rounds % 2 == 0 and len(report["trials"]) == rounds+1, "round count")
    case = Case(Path("."), report["units"], report["selected"])
    require(e.compile_count("\n".join(report["commands"]["plan"])) == case.n+2, "missing commands")
    for group, order in zip(report["trials"], e.schedule(MODES, rounds)):
        require(list(group) == order, "mode order")
        for mode, rows in group.items():
            check_trial(mode, rows, case)
            for step, row in rows.items():
                baseline = group["gcc"][step]
                for k in ("objects", "dependencies", "output"):
                    require(row[k] == baseline[k], f"{mode}/{step}: inconsistent {k}")
        require(len({r["output"] for r in group["gcc"].values()}) == len(STEPS), "ineffective edit")


def run(root, args, *, plans=None):
    modes = MODES if plans is None else plans
    env = e.private_env(root) | {"IGCC_PIPE": "0"}
    driver, compiler = e.build_driver(root, env)
    cxx = driver.with_name("ig++")
    front = Path(call(root, env, cxx, "-print-prog-name=cc1plus"))
    require(front.samefile(call(root, env, "ig++", "-print-prog-name=cc1plus")), "wrong cc1plus")
    compiler["cc1plus"] = digest(front.read_bytes())
    require(compiler["cc1plus"]+"  cc1plus" in Path("/usr/share/doc/igcc/build-info").read_text().splitlines(),
            "unexpected cc1plus")
    gcc = Path("/usr/bin/g++")
    require(gcc.samefile("/usr/bin/g++-14"), "expected Debian g++ 14")
    plot = None
    if args.plot:
        plot = root/"plot"
        plot.mkdir()
        shutil.copyfile(args.plot/"qcustomplot.h", plot/"qcustomplot.h")
        compiler["qcustomplot"] = digest((plot/"qcustomplot.h").read_bytes())
    tools = {t: call(root, env, t, "--version").splitlines()[0] for t in ("g++", "cmake", "ninja", "ccache", "mold")}
    tools.update({p: call(root, env, "pkg-config", "--modversion", p) for p in ("Qt5Core", "eigen3")})
    result = dict(schema="igcc-qt-cache-1" if plans is None else "igcc-qt-switch-1",
                  machine=os.uname().machine, jobs=args.jobs, cpus=os.cpu_count(),
                  config=args.config, time=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                  rounds=args.rounds, warmup=1, units=args.units, selected=args.selected, pch=False, unity=False,
                  modes=modes, drivers={"gcc": "$USR/bin/g++", "igcc": "$LAB/driver/build/ig++"},
                  tools=tools, compiler=compiler, script=digest(Path(__file__).read_bytes()), trials=[])
    for serial, order in enumerate(e.schedule(modes, args.rounds), 1):
        group = {}
        for mode in order:
            with tempfile.TemporaryDirectory(dir=root) as storage:
                plan = None if plans is None else plans[mode]
                local = e.fresh_cache(env, storage) | {"IGCC_CACHE": modes[mode] if plan is None else plan["cold"]}
                case = Case(root/"source", args.units, args.selected)
                initial = case.create()
                require(initial == result.setdefault("initial", initial), "inputs differ")
                out = root/"build"
                commands = configure(root, case, out, gcc if mode == "gcc" else cxx, local, args.config, plot)
                commands["ninja"] = [*NINJA, "-j", str(args.jobs), "edit"]
                require(commands == result.setdefault("commands", commands), "compiler commands differ")
                rows = trial(case, out, local, args.jobs, mode, serial, plan=plan)
                check_trial(mode, rows, case, plan=plan)
                group[mode] = rows
                shutil.rmtree(out)
                shutil.rmtree(case.path)
        result["trials"].append(group)
    if plans is None:
        check(result)
    return result


def summarize(report):
    check(report)
    trials = report["trials"][1:]
    print("step / mode | wall ms | CPU ms | link ms | vs depend (paired) | faster | miss / direct / cpp",
          file=sys.stderr)
    for step in STEPS:
        for mode in MODES:
            rows = [g[mode][step] for g in trials]
            times = [median(row[k] for row in rows) for k in ("ms", "cpu_ms", "link_ms")]
            ratios = [row["ms"]/g["depend"][step]["ms"]-1 for row, g in zip(rows, trials)]
            counts = [sum(row["counters"][k] for row in rows) for k in e.COUNTERS]
            print(f"{step:11} {mode:6} | {times[0]:8.2f} | {times[1]:8.2f} | {times[2]:6.1f}"
                  f" | {median(ratios):+7.2%} | {sum(v < 0 for v in ratios)}/{len(rows)} |",
                  *counts, file=sys.stderr)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--plot", type=Path, help="directory containing qcustomplot.h")
    parser.add_argument("--jobs", type=int, default=4)
    parser.add_argument("--rounds", type=int, default=2)
    parser.add_argument("--units", type=int, default=9, help="main and channels, plus one moc object")
    parser.add_argument("--selected", type=int, default=1, help="channels using the conditional factor")
    parser.add_argument("--config", choices=["Debug", "RelWithDebInfo", "Release"], default="Debug")
    parser.add_argument("--check", type=Path, help="verify and summarize an existing JSON")
    args = parser.parse_args()
    if args.check:
        summarize(json.loads(args.check.read_text()))
        return
    if args.jobs < 1 or args.rounds < 2 or args.rounds % 2 or not 1 <= args.selected < args.units-1:
        parser.error("positive jobs, an even number of rounds and a proper subset of channels required")
    with tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR", "/var/tmp"), prefix="igcc-qt-") as temp:
        result = run(Path(temp).resolve(), args)
    summarize(result)
    json.dump(result, sys.stdout, indent=2)
    print()


if __name__ == "__main__":
    main()
