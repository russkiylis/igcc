#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Attribute work inside a regular or resumed cc1plus, outside all speed measurements."""
from argparse import ArgumentParser
from collections import Counter
from dataclasses import replace
import gzip
import json
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent/"focus"))
from timing_focus import CXX, configure, extract, focus, query, prefixes, require
from driver import Job, compiler, digest, run
from creator import group
import qt_tasks as tasks
from debug_modes import sections

TOOL = Path("/usr/lib/igcc/toolchains/16/bin/g++")
LIVE = focus.ENGINE/"cxx"
SOURCES = ("main", "findkeyoperation", "getoperation", "rmdeviceoperation", "addkitoperation")
ALL = (*SOURCES, "main-debug", "tasks", "lexer", "messagemanager", "settings")
PREFIX = b"igcc-observe "
STAGES = ("first", "ipa", "other", "function")
SHA = re.compile("[a-f0-9]{64}")


def build(out, name="events"):
    require(name in ("events", "sample"), "unknown research plugin")
    compiler_dir = run([TOOL, "-print-file-name=plugin"], out)
    compiler_dir.check_returncode()
    inc = Path(compiler_dir.stdout.decode().strip())/"include"
    require(inc.is_absolute() and (inc/"gcc-plugin.h").is_file(), "missing plugin headers")
    lib = out/(name+".so")
    cmd = [TOOL, "-std=gnu++17", "-fPIC", "-fno-rtti", "-O2", "-Wall", "-Wextra", "-shared",
           "-pthread", "-isystem", inc, HERE/(name+".cc"), "-o", lib]
    proc = run(cmd, out)
    require(proc.returncode == 0 and not proc.stderr and lib.is_file(), ("plugin build failed", proc.stderr[:1000]))
    return lib


def jobs(root, archive, original, names):
    src = extract(root, archive)
    if {*SOURCES, "main-debug"}.intersection(names):
        folder = root/"build"
        configure(folder, src, CXX, False)
        rows = json.loads((folder/"compile_commands.json").read_text())
        for name in (*SOURCES, "main-debug"):
            if name in names:
                source = src/(name.split("-")[0]+".cpp")
                task = focus.choose(rows, folder, source)
                flags = list(task.flags)
                if name == "main-debug":
                    flags[flags.index("-g0")] = "-g"
                yield name, Job(folder, source, root, flags, focus.boundary(source.read_bytes()), task.output)
    if "tasks" in names:
        data = original.read_bytes()
        require(digest(data) == tasks.PIN, "QtConcurrent source")
        src, folder = root/"qt", root/"tasks"
        src.mkdir()
        path = src/tasks.SOURCE
        path.write_bytes(data)
        (src/"CMakeLists.txt").write_text(tasks.CMAKE)
        tasks.configure(src, folder, CXX, False)
        query(folder, "ninja", "-j2", "tasks_autogen")
        task = focus.choose(json.loads((folder/"compile_commands.json").read_text()), folder, path)
        yield "tasks", Job(folder, path, root, list(task.flags), focus.boundary(data), task.output)
    for group_name, targets in (("lexer", ("lexer",)), ("lua", ("messagemanager", "settings"))):
        if not set(targets).intersection(names):
            continue
        family = group(root, group_name)[0]
        for name in targets:
            if name in names:
                job, = family[:1] if name == "lexer" else (j for j in family if j.source.stem == name)
                yield name, replace(job, cut=focus.boundary(job.source.read_bytes()))


def validate(row, child):
    require(row["child"] == int(child) and 0 <= row["gc_ns"] <= row["span_ns"] and row["collections"] >= 0,
            "wrong child or GC time")
    bins = row["stages"]
    require(set(bins) == set(STAGES) and all(x["ns"] >= 0 and x["count"] >= 0 for x in bins.values())
            and sum(x["ns"] for x in bins.values()) == row["span_ns"], "stage partition")
    passes = row["passes"]
    functions = bins["function"]["count"]
    require(functions > 0 and bins["ipa"]["count"] == 1 and bins["first"]["count"] == 1 and
            0 < row["minimum_ns"] <= row["maximum_ns"] <= bins["function"]["ns"], "function boundaries")
    require(sum(r["ns"] for r in passes) <= bins["function"]["ns"] and
            all(0 < r["count"] and 0 <= r["ns"] and 0 <= r["kind"] <= 3
                and re.fullmatch(r"[a-zA-Z0-9_ .*-]{1,100}", r["name"]) for r in passes), "pass interval")
    for key in ("expand", "final"):
        require(sum(r["count"] for r in passes if r["name"] == key) == functions,
                (key, functions, [r["count"] for r in passes if key in r["name"]]))


def parse(stderr, child):
    rest, lines = [], []
    for line in stderr.splitlines(keepends=True):
        if line.startswith(PREFIX):
            lines.append(line[len(PREFIX):].decode("ascii").rstrip())
        else:
            rest.append(line)
    require(len(lines) > 5 and lines[0].startswith("clock "), ("no pass records", stderr[:650]))
    keys = ("child", "span_ns", "collections", "gc_ns", "minimum_ns", "maximum_ns")
    clock = dict(zip(keys, map(int, lines[0].split()[1:]), strict=True))
    stages, passes = {}, []
    for line in lines[1:]:
        fields = line.split(" ", 5)
        if fields[0] == "stage":
            _, name, count, ns = fields
            require(name not in stages, "duplicate stage")
            stages[name] = dict(count=int(count), ns=int(ns))
        else:
            what, i, kind, count, ns, name = fields
            require(what == "pass", "unexpected record")
            passes.append(dict(index=int(i), kind=int(kind), count=int(count), ns=int(ns), name=name))
    row = dict(**clock, stages=stages, passes=sorted(passes, key=lambda r:(r["index"], r["name"])))
    validate(row, child)
    return row, b"".join(rest)


def invocation(job, child):
    if not child:
        return job.direct(LIVE).success(), {}
    with focus.SingleFile(job, LIVE) as parser:
        metrics = dict(tokens=parser.tokens, setup_ns=parser.setup_ns, rss=parser.rss_kib)
        require(not parser.prefix_diagnostics, ("prefix warnings", parser.prefix_diagnostics[:500]))
        return parser.compile().success(), metrics


def producer_control(job, plugin):
    # With -g, -fplugin changes the command recorded in DW_AT_producer.
    # Prove the recording is present before disabling that feature for
    # these profiling jobs only. The timing and launcher studies have no plugin.
    base = job.direct(TOOL).success()
    job.direct(LIVE).success().check(base)
    flag = "-fplugin="+str(plugin)
    trial = replace(job, flags=[*job.flags, flag]).direct(LIVE).success()
    _, trial.diagnostics = parse(trial.diagnostics, False)
    require(trial.deps == base.deps and trial.diagnostics == base.diagnostics, "debug inputs")
    query = run(["readelf", "--wide", "--debug-dump=info", "--dwarf-depth=1", job.obj], job.cwd)
    query.check_returncode()
    require(any(b"DW_AT_producer" in line and flag.encode() in line for line in query.stdout.splitlines()),
            "missing recorded debug option")
    a,b = sections(base.obj), sections(trial.obj)
    changed = sorted(k for k in set(a)|set(b) if a.get(k) != b.get(k))
    require(".debug_str" in changed and all(k.startswith((".debug", ".rela.debug")) for k in changed),
            ("plugin changed ordinary sections", changed))
    print("DWARF producer control", changed, flush=True)
    return changed


def probe(root, job, plugin, repeats):
    # The program is fixed. There are no editing or build-system costs here.
    changed = []
    if "-g" in job.flags:
        changed = producer_control(job, plugin)
        job = replace(job,flags=[*job.flags,"-gno-record-gcc-switches"])
    identity = job.direct(TOOL).success()
    require(not identity.diagnostics and b".gch" not in identity.deps, "unexpected diagnostics or PCH")
    instrumented = replace(job, flags=[*job.flags, "-fplugin="+str(plugin)])
    item = dict(options=digest(b"\0".join(x.replace(str(root), "<ROOT>").encode() for x in job.flags)),
                input=digest(job.source.read_bytes()), cut=job.cut, product=identity.signatures(), producer_control=changed, runs=[])
    for iteration in range(repeats):
        for child in ((False, True) if iteration % 2 == 0 else (True, False)):
            plain, _ = invocation(job, child)
            plain.check(identity)
            trial, detail = invocation(instrumented, child)
            parsed, trial.diagnostics = parse(trial.diagnostics, child)
            trial.check(identity)
            item["runs"].append(dict(parsed, **detail, plain_ns=plain.elapsed, trial_ns=trial.elapsed,
                                     product=trial.signatures()))
    return item


def display(key, item):
    for mode in (0, 1):
        rows = [r for r in item["runs"] if r["child"] == mode]
        t = sum(r["span_ns"] for r in rows)
        costs = Counter()
        for row in rows:
            for p in row["passes"]:
                costs[p["name"]] += p["ns"]
        bins = [round(100*sum(r["stages"][k]["ns"] for r in rows)/t, 1) for k in STAGES]
        print(key, "child" if mode else "ordinary", round(t/1e6/len(rows),1), "ms", bins,
              rows[0]["stages"]["function"]["count"], "functions",
              [(name,round(100*ns/t,1)) for name,ns in costs.most_common(5)], flush=True)


def main(root, args):
    plugin = build(root)
    out = dict(format=1, plugin=digest((HERE/"events.cc").read_bytes()), library=digest(plugin.read_bytes()),
               script=digest(Path(__file__).read_bytes()), version=compiler(LIVE), control=compiler(TOOL),
               archive=prefixes.ARCHIVE_SHA, tasks=tasks.PIN, repeats=args.repeat, cases={})
    for key, job in jobs(root,args.creator,args.task,args.cases):
        print("inspecting",key,flush=True)
        out["cases"][key] = item = probe(root, job, plugin,args.repeat)
        display(key,item)
    require(set(out["cases"]) == set(args.cases), "missing input")
    return out


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("creator", type=Path)
    cli.add_argument("task", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument("--cases", choices=ALL, nargs="+", default=ALL)
    cli.add_argument("--repeat", type=int, choices=(1, 2, 3, 4), default=1)
    opt = cli.parse_args()
    require(not opt.output.exists() and len(set(opt.cases)) == len(opt.cases), "existing output or duplicate input")
    with TemporaryDirectory() as temp:
        results = main(Path(temp).resolve(), opt)
    with opt.output.open("xb") as dest:
        dest.write(gzip.compress((json.dumps(results, sort_keys=True, separators=(",", ":"))+"\n").encode(), mtime=0))
