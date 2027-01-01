#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Sample anonymous RSS of the instrumented cc1plus children only. Linux, untimed pass."""
from dataclasses import replace
import json
import os
from pathlib import Path
import subprocess
import sys
from time import monotonic_ns, sleep


def check(ok):
    if not ok:
        raise ValueError("invalid child measurement")


def wrap(out, program, *args):
    if Path(program).name != "cc1plus":
        os.execvp(program, [program, *args])
    samples = []
    with subprocess.Popen([program, *args]) as child:
        # Only poll an unreaped child. Its PID cannot be reused during the read.
        status = Path(f"/proc/{child.pid}/status")
        while child.poll() is None:
            for line in status.read_bytes().splitlines():
                if line.startswith(b"RssAnon:"):
                    key, kib, unit = line.split()
                    check(unit == b"kB")
                    samples.append([monotonic_ns(), int(kib)])
                    break
            sleep(0.02)
        samples.append([monotonic_ns(), 0])
    check(child.returncode == 0 and len(samples) >= 3)
    with Path(out).open("x") as f:
        json.dump(samples, f)


def peak(samples):
    # Hold each sample until the next point or the process exits.
    events = []
    for trace in samples:
        check(len(trace) >= 3 and trace[-1][1] == 0)
        last = prev = 0
        for t, kib in trace:
            check(type(kib) is int and kib >= 0 and type(t) is int and t > last)
            events.append((t, kib-prev))
            prev, last = kib, t
    total = top = 0
    for _, delta in sorted(events):
        total += delta
        top = max(top, total)
    check(top > 0 and total == 0)
    return [top, len(events)-len(samples)]


def instrument(selected, tool, policy, workers, expected):
    import family
    wrapper = Path(__file__).resolve()
    jobs, traces = {}, {}
    for name, job in selected.items():
        out = job.out/(policy+".samples")
        parts = [sys.executable, "-I", "-B", str(wrapper), str(out)]
        check(all("," not in s for s in parts) and not out.exists() and not out.is_symlink())
        jobs[name] = replace(job, flags=[*job.flags, "-wrapper", ",".join(parts)])
        traces[name] = out
    observed = family.speed(jobs, tool, policy, workers)
    check({k:v["product"] for k,v in observed["results"].items()} == expected)
    return peak([json.loads(out.read_bytes()) for out in traces.values()])


if __name__ == "__main__":
    wrap(*sys.argv[1:])
