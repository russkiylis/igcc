#!/usr/bin/env python3
"""Time isolated ig++ calls on one Qt channel. Only untimed controls use ccache logs."""
import argparse
import json
from pathlib import Path
import random
import re
import resource
import shlex
from statistics import median
import subprocess
import sys
import tempfile
import time

import experiment as e
from experiment import digest, require
import once_code as probe
from once_dwarf import compare_files
import once_partial


MODES = {"direct": {"IGCC_CACHE": "0"}, "depend": {"IGCC_CACHE": "auto"},
         "cpp": {"IGCC_CACHE": "cpp"}, "partial": {"IGCC_CACHE": "cpp", "CCACHE_NOCPP2": "1"}}
FIELDS = ("object", "dependencies", "stdout", "stderr")
SEED = 14043


def order(rounds):
    require(rounds in (4, 6), "choose four or six rounds")
    rng = random.Random(SEED)
    a, b, c, d = first = rng.sample(list(MODES), 4)
    # Each mode occupies each position exactly once in the first four rounds.
    starts = [first, [b, a, d, c], rng.sample(list(MODES), 4)]
    return [row for start in starts[:rounds//2] for row in (start, start[::-1])]


def check_counts(mode, counts):
    wanted = [int(mode != "direct"), 0, 0]
    require([counts[k] for k in e.COUNTERS] == wanted, mode+": expected a real cold miss or no cache")


def audit(mode, log, counts):
    check_counts(mode, counts)
    if mode == "direct":
        return probe.audit_cache("none", log, counts)
    commands = [shlex.split(c) for c in re.findall(r"\] Executing:?\s+([^\n]+)", log)]
    cpp = [c for c in commands if "-E" in c]
    compile_calls = [c for c in commands if "-c" in c and "-E" not in c]
    require(len(compile_calls) == 1 and len(cpp) == int(mode != "depend"), "unexpected ccache passes")
    if mode == "partial":
        return once_partial.audit(log, counts, True)
    require(all(once_partial.DIRECTIVES not in cmd for cmd in commands), "unexpected partial preprocessing")
    if mode == "cpp":
        return probe.audit_cache("cpp", log, counts)
    settings = re.findall(r"\bdepend_mode\s*=\s*(true|false)\b", log)
    require(set(settings) == {"true"} and "Result: cache_miss" in log
            and any(s.endswith(probe.CHANNEL[:-2]) for s in compile_calls[0]), "wrong depend configuration")
    return dict(miss=True, depend_mode=True, preprocessed_input=False)


def invoke(out, env, command, measured):
    if measured:
        require("CCACHE_LOGFILE" not in env and "IGCC_TRACE" not in env, "logging during measurement")
        before = resource.getrusage(resource.RUSAGE_CHILDREN)
        start = time.perf_counter_ns()
    process = subprocess.run(command, cwd=out, env=env, capture_output=True)
    if not measured:
        return process, {}
    elapsed = time.perf_counter_ns()-start
    after = resource.getrusage(resource.RUSAGE_CHILDREN)
    user = after.ru_utime-before.ru_utime
    system = after.ru_stime-before.ru_stime
    return process, dict(wall_ms=elapsed/1e6, cpu_ms=round(1000*(user+system), 6),
                         user_ms=round(1000*user, 6), system_ms=round(1000*system, 6))


def sample(out, env, command, mode, measured, dest):
    obj, dep = (out/command[command.index(k)+1] for k in ("-o", "-MF"))
    require(obj.is_relative_to(out) and ".." not in obj.parts and obj.name == probe.CHANNEL
            and dep == Path(str(obj)+".d"), "unexpected output path")
    obj.parent.mkdir(parents=True, exist_ok=True)
    for path in (obj, dep):
        path.unlink(missing_ok=True)
    args = command+([once_partial.DIRECTIVES] if mode == "partial" else [])
    with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
        local = e.fresh_cache(env, tmp) | MODES[mode]
        require(all(not any(Path(local[key]).iterdir()) for key in ("CCACHE_DIR", "CCACHE_TEMPDIR")),
                "cache not initially empty")
        log = Path(tmp)/"audit.log"
        proc, row = invoke(out, local if measured else local | {"CCACHE_LOGFILE": str(log)}, args, measured)
        if proc.returncode:
            (dest/"failed.stdout").write_bytes(proc.stdout)
            (dest/"failed.stderr").write_bytes(proc.stderr)
            raise ValueError(f"{mode}: compiler exit {proc.returncode}, see private failed.stderr")
        stats = e.stats(out, local)
        check_counts(mode, stats)
        if not measured:
            text = log.read_text() if log.is_file() else ""
            try:
                row["audit"] = audit(mode, text, stats)
            except ValueError:
                (dest/"failed.log").write_text(text)
                raise
        outputs = dict(object=obj.read_bytes(), dependencies=dep.read_bytes(),
                       stdout=proc.stdout, stderr=proc.stderr)
        require(outputs["object"] and b"cache-gain.hpp" in outputs["dependencies"], "missing channel output")
        row.update(hashes={k: digest(v) for k, v in outputs.items()}, counts=stats, exit=proc.returncode)
        return row, outputs


def differences(left, right):
    return [field for field in FIELDS if left[field] != right[field]]


def summarize(trials):
    result = {}
    for mode in MODES:
        result[mode] = {}
        for field in ("wall_ms", "cpu_ms"):
            times = [trial[mode][field] for trial in trials]
            partial = [trial["partial"][field] for trial in trials]
            require(min(times) > 0, "invalid duration")
            result[mode][field] = dict(median=median(times),
                partial_delta=median(p-t for p, t in zip(partial, times)),
                partial_pct=median(100*(p/t-1) for p, t in zip(partial, times)),
                partial_faster=sum(p < t for p, t in zip(partial, times)))
    return result


def write(dest, report):
    tmp = dest/"report.tmp"
    tmp.write_text(json.dumps(report, indent=2, allow_nan=False)+"\n")
    tmp.replace(dest/"report.json")


def capture(dest, plot, rounds, debug):
    plan = order(rounds)
    require((plot/"qcustomplot.h").is_file(), "qcustomplot.h missing")
    dest.mkdir(mode=0o700)
    with tempfile.TemporaryDirectory(dir=dest, prefix="work-") as tmp:
        out, env, command, info = probe.prepare(Path(tmp), plot, debug)
        info.update(schema="igcc-partial-time-1", status="running", rounds=rounds, seed=SEED, pch=False,
                    modes=MODES, partial_extra=[once_partial.DIRECTIVES], clock="perf_counter_ns",
                    cache="fresh-object-and-inode-per-command", warmup={}, trials=[], errors=[])
        for name in ("partial_time.py", "once_dwarf.py", "once_partial.py"):
            info["scripts"][name] = digest((e.HERE/name).read_bytes())
        references = {}
        serial, mode = 0, "direct"
        try:
            for serial, modes in enumerate([list(MODES)]+plan):
                if serial:
                    group = {}
                    info["trials"].append(group)
                else:
                    group = info["warmup"]
                for mode in modes:
                    row, data = sample(out, env, command, mode, bool(serial), dest)
                    if not serial:
                        references[mode] = data
                    row["different"] = differences(references["direct"], data)
                    row["unstable"] = differences(references[mode], data)
                    group[mode] = row
                    allowed = [["object"], []] if mode == "partial" and debug else [[]]
                    if row["different"] not in allowed or row["unstable"]:
                        info["errors"].append([serial, mode, "output mismatch"])
                    if serial:
                        print(serial, mode, round(row["wall_ms"], 2), "ms", row["different"], flush=True)
                    else:
                        print("verified control", mode, row["different"], flush=True)
                write(dest, info)
            e.check_inputs(out)
            if info["warmup"]["partial"]["different"] == ["object"] and debug:
                info["dwarf"] = compare_files(references["direct"]["object"], references["partial"]["object"])
            info["summary"] = summarize(info["trials"])
            info["status"] = "failed" if info["errors"] else "ok"
        except (OSError, RuntimeError, ValueError):
            info["errors"].append([serial, mode, "incomplete or unverified measurement"])
            info["status"] = "failed"
            raise
        finally:
            write(dest, info)
    return 1 if info["errors"] else 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dest", type=Path, help="new private directory for report.json")
    parser.add_argument("plot", type=Path, help="directory containing qcustomplot.h")
    parser.add_argument("--rounds", type=int, choices=(4, 6), default=4)
    parser.add_argument("--debug", action="store_true", help="leave -g enabled instead of appending -g0")
    args = parser.parse_args()
    try:
        sys.exit(capture(args.dest.resolve(), args.plot.resolve(), args.rounds, args.debug))
    except (OSError, RuntimeError, ValueError) as exc:
        print(exc, file=sys.stderr)
        sys.exit(1)
