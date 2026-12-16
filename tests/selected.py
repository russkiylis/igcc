#!/usr/bin/env python3
"""Run selected upstream GCC tests in separate directories, preserving failure codes."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import subprocess as sp
from threading import Lock

from compare_sums import OUTCOME, read

SUITE = Path(__file__).resolve().parent
OUTPUT = Lock()
GROUPS = {
    "execute": ("gcc", "execute.exp"),
    "dg-torture": ("g++", "dg-torture.exp"),
    "modules": ("g++", "modules.exp"),
    "pch-lto-gcc": ("gcc", "pch.exp", "lto.exp"),
    "pch-lto-g++": ("g++", "pch.exp", "lto.exp"),
    "compat-gcc": ("gcc", "compat.exp"),
    "compat-g++": ("g++", "compat.exp"),
    "coroutines": ("g++", "coroutines.exp", "coro-torture.exp"),
    "abi": ("g++", "dg.exp=abi/*.C"),
    "exceptions": ("g++", "dg.exp=eh/*.C"),
    "cpp20": ("g++", "dg.exp=cpp2a/*.C"),
    "cpp23": ("g++", "dg.exp=cpp23/*.C"),
}


def run(name, source, root, env):
    tool, *filters = GROUPS[name]
    directory = root / name
    log = root / (name + ".output")
    with OUTPUT:
        print("Starting", name, flush=True)
    with log.open("xb") as output:
        proc = sp.run(["bash", SUITE/"dejagnu", source, directory, tool, *filters],
                      env=env, stdout=output, stderr=sp.STDOUT)
    path = directory / (tool + ".sum")
    try:
        with OUTPUT:
            results = read(path)
    except (OSError, ValueError) as err:
        with OUTPUT:
            print(name, "invalid or missing summary:", err, flush=True)
        return 1
    counts = Counter()
    for entry, n in results.items():
        counts[entry.partition(b":")[0].decode("ascii")] += n
    # The large original summary remains available in the group directory.
    lines = path.read_bytes().splitlines()
    failures = [s for s in lines if OUTCOME.match(s) and not s.startswith(b"PASS:")]
    executions = sum(s.startswith(b"PASS:") and s.rstrip().endswith((b" execute", b" execution test"))
                     for s in lines)
    sources = {s.split()[1] for s in lines if s.startswith(b"PASS:")}
    with (root / (name + ".sum")).open("xb") as output:
        output.write(("DejaGNU " + " ".join(GROUPS[name]) + "\n").encode())
        output.write(f"PASS outcomes: {counts['PASS']}\n".encode())
        output.write(f"PASS execution lines: {executions}\n".encode())
        if name == "execute":
            output.write(f"Sources with PASS: {len(sources)}\n".encode())
        for line in failures + [s for s in lines if s.startswith((b"# of ", b"/usr/bin/"))]:
            output.write(line.rstrip() + b"\n")
    with OUTPUT:
        print("Finished", name, "exit", proc.returncode, dict(counts), flush=True)
    return proc.returncode


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("source", type=Path, help="GCC source tree with gcc/testsuite")
    p.add_argument("output", type=Path, help="new directory for all the logs and .sum files")
    p.add_argument("--group", action="append", choices=GROUPS, help="default: all groups")
    p.add_argument("--baseline", action="store_true", help="use the system GCC for both compilers")
    p.add_argument("-j", "--jobs", type=int, default=2)
    args = p.parse_args()
    groups = args.group or list(GROUPS)
    if args.jobs < 1 or len(set(groups)) != len(groups):
        p.error("use a positive number of jobs and distinct groups")
    source = args.source.resolve(strict=True)
    if not (source/"gcc/testsuite/lib").is_dir():
        p.error("missing gcc/testsuite/lib")
    root = args.output.resolve()
    root.mkdir(parents=True, exist_ok=False)
    env = os.environ.copy()
    env["BASELINE"] = "1" if args.baseline else "0"
    with ThreadPoolExecutor(max_workers=args.jobs) as pool:
        statuses = list(pool.map(lambda g: run(g, source, root, env), groups))
    failed = [g for g, status in zip(groups, statuses) if status]
    if failed:
        print("Non-zero exit in:", ", ".join(failed))
        raise SystemExit(1)


if __name__ == "__main__":
    main()
