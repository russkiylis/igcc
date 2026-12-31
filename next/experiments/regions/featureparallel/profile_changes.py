#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Separate serial GCC phase costs in the two changed Qt objects at -O0 -g."""
from argparse import ArgumentParser
from contextlib import chdir
import os
from pathlib import Path
import re
import subprocess
import sys
from time import monotonic_ns as now

import jobs as j
from jobs import digest, need, read
from parallel import private_file, replaced, sources_checked, store

NAMES = {
    "inputeventcommand.cpp": "input",
    "nodeinstanceserverinterface.cpp": "server",
}
TIMERS = {
    "phase parsing": "parse", "phase lang. deferred": "deferred",
    "phase opt and generate": "backend", "preprocessing": "cpp",
    "template instantiation": "template", "|name lookup": "lookup",
    "|overload resolution": "overload", "symout": "symbols",
    "integrated RA": "ira", "garbage collection": "gc", "TOTAL": "total",
}


def report(raw):
    """Only read elapsed seconds from GCC 16's wall/GGC table, rounded to 10 ms."""
    text = raw.decode("ascii").strip().splitlines()
    need(text and text[0].split() == ["Time", "variable", "wall", "GGC"], "timer heading")
    times = {}
    for line in text[1:]:
        m = re.fullmatch(r" (.{35,}):\s*([0-9]+)\.([0-9]{2})\s+.*", line)
        need(m is not None, "timer format")
        name = m[1].rstrip()
        if name in TIMERS:
            need(TIMERS[name] not in times, "ambiguous timer")
            times[TIMERS[name]] = 1000*int(m[2])+10*int(m[3])
    need({"parse", "backend", "total"} <= set(times) and times["total"] > 0
         and max(times.values()) == times["total"], "unusable timers")
    return times


def measure(test, src, instrument, timers, *, omit_switches=False):
    cmd = test.command(src, instrument)
    if omit_switches:
        cmd.insert(1, "-gno-record-gcc-switches")
    if timers:
        cmd.insert(1, "-ftime-report")
    out = j.member(src)
    dep = out.with_suffix(".d")
    need(not any(os.path.lexists(p) for p in (out, dep)), "occupied output")
    if instrument:
        need(not any(os.path.lexists(j.stage(src, log)) for log in j.native.LOGS), "occupied logs")
    env = test.env(src, instrument)
    begin = now()
    result = subprocess.run(cmd, env=env, stdin=subprocess.DEVNULL, capture_output=True, timeout=300)
    elapsed = now()-begin
    need(not result.returncode and not result.stdout and (timers or not result.stderr), "compiler refused")
    data = read(out, 512 << 20)[0]
    deps = read(dep)[0]
    need(data.startswith(b"\x7fELF") and b".gch" not in deps and bytes(src) in deps, "bad products")
    ids = [digest(data), digest(deps)]
    for p in (out, dep):
        p.unlink()
    if instrument:
        for name in j.native.LOGS:
            path = j.stage(src, name)
            need(path.stat().st_size > 0, "missing observation")
            path.unlink()
    return dict(elapsed_ns=elapsed, products=ids, bytes=len(data),
                timers=report(result.stderr) if timers else {})


def study(a):
    test, sources, context = j.setup(a)
    sources_checked(context)
    need(set(NAMES) == j.linked.CHANGED and "-g" in test.flags and "-O0" in test.flags,
         "wrong workload")
    selected = sorted((s for s in sources if s.name in NAMES), key=lambda p: p.name)
    need(len(selected) == 2, "missing edited sources")
    old = private_file(test.header, j.m.slots.BEFORE)
    rows = {}
    j.OBJ.mkdir(mode=0o700)
    j.LOG.mkdir(mode=0o700)
    with replaced(test.header, old, j.m.slots.switch(old)):
        for i, src in enumerate(selected):
            sample = {}
            for trace in ([False, True] if i == 0 else [True, False]):
                sample["trace" if trace else "gcc"] = measure(test, src, trace, False)
            need(sample["trace"]["products"] == sample["gcc"]["products"],
                 "different original products")
            # A GCC switch may change DW_AT_producer in debug output.
            # Keep the timer and its own control on identical recording flags.
            control = measure(test, src, False, False, omit_switches=True)
            sample["profile_control"] = control
            sample["timed"] = measure(test, src, False, True, omit_switches=True)
            need(sample["timed"]["products"] == control["products"], "different profiling products")
            need(control["products"][1] == sample["gcc"]["products"][1], "different dependencies")
            rows[NAMES[src.name]] = sample
    need(j.setup(a)[2] == context and private_file(test.header, j.m.slots.BEFORE) == old,
         "fixture changed")
    return dict(format=1, context=context, rows=rows)


def main():
    p = ArgumentParser(description=__doc__)
    p.add_argument("--autogen", type=Path, required=True)
    a = j.native.options(p)
    a.autogen = a.autogen.resolve(strict=True)
    a.mkspec = None
    need(a.private and not a.sysroot, "native Qt required")
    j.native.prepare(a)
    with chdir(a.work):
        doc = study(a)
        store(Path("phases.json"), doc)
        for name, sample in doc["rows"].items():
            print(name, "KiB", sample["gcc"]["bytes"]//1024,
                  "GCC/trace ms", *(round(sample[k]["elapsed_ns"]/1e6) for k in ("gcc", "trace")),
                  "GCC timers ms", sample["timed"]["timers"])


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        tb = e.__traceback__
        sites = []
        while tb:
            if Path(tb.tb_frame.f_code.co_filename).name == "profile_changes.py":
                sites.append(tb.tb_lineno)
            tb = tb.tb_next
        print("phase profile refused", type(e).__name__, sites, file=sys.stderr)
        sys.exit(2)
