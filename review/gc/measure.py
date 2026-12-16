#!/usr/bin/env python3
"""Screen C++ allocators on the Qt channel and upstream sources without PCH."""
from argparse import ArgumentParser
from datetime import datetime, timezone
import json
from pathlib import Path
import platform
import random
import re
import statistics
import subprocess
import tempfile
from audit import channel, select, sha, ENV, MODES
from timing import measure


def resolve(name, top):
    label, sep, size = name.partition("@")
    if not re.fullmatch("[a-zA-Z0-9_-]+", label) or (sep and not re.fullmatch("[1-9][0-9]*", size)):
        raise ValueError("expected compiler or compiler@MiB")
    folder = top/"frontends"/label
    path = (folder/"cc1plus").resolve(strict=True)
    env = ENV | {"COMPILER_PATH": str(folder)}
    driver = "/usr/bin/g++-14"
    actual = subprocess.check_output([driver, "-print-prog-name=cc1plus"], env=env, text=True)
    if not path.samefile(actual.strip()):
        raise ValueError("compiler resolution")
    params = ["--param=ggc-min-heapsize="+str(int(size)*1024)] if sep else []
    options = subprocess.check_output([driver, *params, "-Q", "--help=params", "-x", "c++", "-c",
                                       "/dev/null", "-o", "/dev/null"], env=env, text=True)
    heap = int(re.search(r"--param=ggc-min-heapsize=\s+(\d+)", options)[1])
    expand = int(re.search(r"--param=ggc-min-expand=\s+(\d+)", options)[1])
    if size and heap != int(size)*1024:
        raise ValueError("size was ignored")
    return env, dict(frontend=sha(path), heap_kib=heap, expand=expand, params=params)


def gc_trace(tmp, cmd, env):
    p = subprocess.run([*cmd, "-Q", "-H", "-ftime-report"], cwd=tmp, env=env,
                       capture_output=True, timeout=400, check=True)
    if re.search(rb"^! ", p.stderr, re.M):
        raise ValueError("PCH used")
    events = re.findall(rb"\{GC [^{}\n]{1,100} -> [^{}\n]{1,100}\}", p.stderr)
    report = [s.decode("ascii", errors="replace").strip() for s in p.stderr.splitlines()
              if re.match(rb"^ +(phase |garbage collection |template instantiation |"
                          rb"preprocessing |parser |TOTAL +:)", s) and b":" in s]
    return dict(events=[e.decode("ascii") for e in events], internal_report=report)


def verify(data):
    labels = list(data["variants"])
    if not data["rounds"] or data["rounds"] % 2 or len(labels) < 2:
        raise ValueError("incomplete rounds or variant list")
    rng = random.Random(data["seed"])
    rows = []
    for unit in data["units"]:
        if len(unit["samples"]) != data["rounds"] or not unit.get("outputs"):
            raise ValueError("incomplete trial")
        for i, sample in enumerate(unit["samples"]):
            if i % 2:
                order.reverse()
            else:
                order = labels.copy()
                rng.shuffle(order)
            if list(sample) != order or not all(
                    all(0 < v[k] < 1e12 for k in ("wall_ms", "cpu_ms", "peak_kib"))
                    for v in sample.values()):
                raise ValueError("timing or order")
        field = lambda label, k: [r[label][k] for r in unit["samples"]]
        base = labels[0]
        for name in labels:
            metrics = {}
            for key in ("wall_ms", "cpu_ms", "peak_kib"):
                a, b = field(base, key), field(name, key)
                metrics[key] = dict(median=statistics.median(b),
                                    paired=statistics.median(y/x for x, y in zip(a, b)),
                                    wins=sum(y < x for x, y in zip(a, b)))
            print(unit["name"], unit["mode"], name,
                  f"{metrics['wall_ms']['median']:.1f}ms",
                  "wall/cpu/peak", *(f"{v['paired']-1:+.2%}" for v in metrics.values()),
                  f"{metrics['peak_kib']['median']/1024:.1f}MiB",
                  f"{metrics['wall_ms']['wins']}/{data['rounds']}",
                  unit.get("gc", {}).get(name, {}).get("events", "-"), flush=True)
            rows.append(metrics)
    return rows


def run(args, tmp):
    top = args.top.resolve()
    if args.rounds < 2 or args.rounds % 2 or len(args.variants) < 2 or len(set(args.variants)) != len(args.variants):
        raise ValueError("provide unique variants and even rounds >=2")
    driver = "/usr/bin/g++-14"
    variants = {name: resolve(name, top) for name in args.variants}
    report = dict(time=datetime.now(timezone.utc).isoformat(), seed=84154, driver_sha256=sha(Path(driver)),
                  machine=platform.machine(), kernel=platform.release(), env=ENV, rounds=args.rounds, warmup=1,
                  variants={k: info for k, (env, info) in variants.items()}, units=[])
    names = args.case or ["channel"]
    corpus = select(top, tmp, cases=["project"], qt=True) + [channel(top, tmp)]
    if set(names) - {u.name for u in corpus}:
        raise ValueError("unknown input")
    rng = random.Random(report["seed"])
    for unit in corpus:
        if unit.name not in names:
            continue
        for mode in args.mode or ["debug"]:
            common = [*unit.flags, "-frandom-seed=igcc", "-fdiagnostics-color=never", *MODES[mode]]
            if mode != "syntax":
                if any("@" in label for label in variants):
                    # A command-line --param leaks into DW_AT_producer. Keep all debug data,
                    # suppress only the recording of compiler switches in this parameter sweep.
                    common.append("-gno-record-gcc-switches")
                common.extend(["-o", "unit.o", "-MD", "-MT", "unit.o", "-MF", "unit.d"])
            row = dict(**unit.details(), mode=mode, samples=[])
            row["flags"] = [f.replace(str(top), "$TOP") for f in common]
            commands = {name: [driver, *common, *info["params"], str(unit.source)]
                        for name, (env, info) in variants.items()}
            for i in range(-1, args.rounds):
                if i == -1:
                    order = list(variants)
                elif i % 2 == 0:
                    order = list(variants)
                    rng.shuffle(order)
                else:
                    order.reverse()
                sample = {}
                for name in order:
                    paths = [tmp/file for file in ("unit.o", "unit.d")]
                    for path in paths:
                        path.unlink(missing_ok=True)
                    timing, streams = measure(commands[name], tmp, variants[name][0])
                    if any(p.is_file() != (mode != "syntax") for p in paths):
                        raise ValueError("missing or unexpected outputs")
                    signatures = dict(stdout=streams[0], stderr=streams[1])
                    signatures.update({path.name: sha(path) for path in paths if path.exists()})
                    if row.setdefault("outputs", signatures) != signatures:
                        raise ValueError((unit.name, mode, name, row["outputs"], signatures))
                    sample[name] = timing
                if i >= 0:
                    row["samples"].append(sample)
            if args.trace:
                row["gc"] = {k: gc_trace(tmp, cmd, variants[k][0]) for k, cmd in commands.items()}
            report["units"].append(row)
            print("Finished", unit.name, mode, flush=True)
            partial = args.output.with_suffix(".tmp")
            partial.write_text(json.dumps(report, indent=2)+"\n")
            partial.replace(args.output)
    verify(report)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("top", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--variants", nargs="+", default=["dev-skip", "dev-drop"])
    p.add_argument("--case", action="append")
    p.add_argument("--mode", action="append", choices=MODES)
    p.add_argument("--trace", action="store_true")
    p.add_argument("--rounds", type=int, default=6)
    p.add_argument("--verify", action="store_true")
    args = p.parse_args()
    if args.verify:
        verify(json.loads(args.output.read_text()))
    else:
        with tempfile.TemporaryDirectory(prefix="igcc-heap-") as directory:
            run(args, Path(directory))
