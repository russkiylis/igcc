#!/usr/bin/env python3
"""Paired compiler measurements. Same driver, flags, working directory and source per pair."""
from argparse import ArgumentParser
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import platform
import random
import statistics
import subprocess
import tempfile
import time

from corpus import select, sha


MODES = {"syntax": ["-fsyntax-only"], "debug": ["-O0", "-g", "-c"],
         "opt": ["-O2", "-c"], "release": ["-O3", "-DNDEBUG", "-c"]}
ENV = {"PATH": "/usr/bin:/bin", "LC_ALL": "C", "SOURCE_DATE_EPOCH": "1760000000",
       "CCACHE_DISABLE": "1", "IGCC_CACHE": "0", "IGCC_PIPE": "0", "IGCC_LD": "system"}
METRICS = ("wall_ms", "cpu_ms", "peak_kib")


def measure(cmd, directory, env):
    """wait4 includes resource usage of descendants waited for by the driver on Linux."""
    with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
        start = time.perf_counter_ns()
        with subprocess.Popen(cmd, env=env, cwd=directory, stdout=out, stderr=err) as p:
            pid, status, usage = os.wait4(p.pid, 0)
            elapsed = (time.perf_counter_ns()-start)/1e6
            p.returncode = os.waitstatus_to_exitcode(status)
            if pid != p.pid or p.returncode:
                err.seek(0)
                raise RuntimeError(f"{cmd} exit {p.returncode}\n" + err.read(1600).decode(errors="replace"))
        out.seek(0)
        err.seek(0)
        pair = [hashlib.sha256(s.read()).hexdigest() for s in (out, err)]
    return dict(wall_ms=round(elapsed, 6), cpu_ms=round((usage.ru_utime+usage.ru_stime)*1000, 6),
                peak_kib=usage.ru_maxrss, involuntary_switches=usage.ru_nivcsw), pair


def summarize(samples, labels):
    fields = {}
    a, b = labels
    for metric in METRICS:
        times = {k: [s[k][metric] for s in samples] for k in labels}
        med = {k: statistics.median(v) for k, v in times.items()}
        ratios = [t/s for s, t in zip(times[a], times[b])]
        fields[metric] = dict(median=med, ratio=med[b]/med[a], paired=statistics.median(ratios),
                              wins=sum(r < 1.0 for r in ratios))
    return fields


def run(args, directory, *, make_inputs=select):
    top = args.top.resolve()
    labels = [args.base, args.candidate]
    if len(set(labels)) != 2 or args.rounds < 2 or args.rounds % 2:
        raise ValueError("Two different variants and an even number of timed rounds required")
    drivers = {}
    driver_envs = {}
    for label in labels:
        binary = (top/"frontends"/label/"cc1plus").resolve(strict=True)
        env = ENV | {"COMPILER_PATH": str(binary.parent)}
        driver = "/usr/bin/g++-14"
        found = subprocess.check_output([driver, "-print-prog-name=cc1plus"], text=True, env=env)
        if not binary.samefile(found.strip()):
            raise ValueError(f"Incorrect program resolution for {label}")
        drivers[label] = sha(binary)
        driver_envs[label] = env
    seed = 19432
    rng = random.Random(seed)
    common = ["-frandom-seed=igcc", "-fdiagnostics-color=never"]
    corpus = make_inputs(top, directory, qt=args.qt, cases=args.case)
    data = dict(time=datetime.now(timezone.utc).isoformat(), driver=driver, driver_sha256=sha(Path(driver)),
                frontends=drivers, labels=labels, cpus=os.cpu_count(), machine=platform.machine(),
                kernel=platform.release(), env=ENV, flags=common, rounds=args.rounds, seed=seed,
                warmup=1, trials=[])
    obj = directory/"unit.o"
    for unit in corpus:
        for mode in args.mode or ["syntax"]:
            args_mode = MODES[mode][:]
            if mode != "syntax":
                args_mode += ["-o", obj.name]
            cmd = [driver, *unit.flags, *common, *args_mode, unit.source]
            detail = unit.details()
            detail["flags"] = [f.replace(str(top), "$TOP") for f in detail["flags"]]
            row = dict(**detail, mode=mode, options=args_mode, samples=[])
            reference = None
            order = labels[:]
            for i in range(-1, args.rounds):
                if i % 2 == 0:
                    rng.shuffle(order)
                elif i > 0:
                    order.reverse()
                sample = {"order": order.copy(), "load1": round(os.getloadavg()[0], 3)}
                for name in order:
                    obj.unlink(missing_ok=True)
                    sample[name], streams = measure(cmd, directory, driver_envs[name])
                    if obj.exists() != (mode != "syntax"):
                        raise ValueError(f"Unexpected object in {mode}")
                    result = dict(stdout=streams[0], stderr=streams[1],
                                  object_sha256=sha(obj) if obj.exists() else None)
                    if reference is None:
                        reference = result
                    if result != reference:
                        raise ValueError(f"Compiler output mismatch {unit.name} {mode} {name}: "
                                         f"{result!r} != {reference!r}")
                if i >= 0:
                    row["samples"].append(sample)
            row["outputs"] = reference
            row["stats"] = summarize(row["samples"], labels)
            data["trials"].append(row)
            tmp = args.output.with_suffix(".tmp")
            tmp.write_text(json.dumps(data, indent=2)+"\n")
            tmp.replace(args.output)
            summary = row["stats"]["wall_ms"]
            print(unit.name, mode, [round(x, 3) for x in summary["median"].values()],
                  "wall %.2f%%" % ((summary["ratio"] - 1)*100), "wins", summary["wins"],
                  "CPU %.2f%%" % ((row["stats"]["cpu_ms"]["ratio"] - 1)*100), flush=True)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("top", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--base", default="control")
    p.add_argument("--candidate", default="skip")
    p.add_argument("--mode", action="append", choices=MODES)
    p.add_argument("--case", action="append")
    p.add_argument("--qt", action="store_true")
    p.add_argument("--rounds", type=int, default=8)
    with tempfile.TemporaryDirectory(prefix="igcc-paired-") as temp:
        run(p.parse_args(), Path(temp))
