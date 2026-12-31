#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Time concurrent Qt compiles. Sample anonymous RSS of these children only."""
from argparse import ArgumentParser
import json
import os
from pathlib import Path
import selectors
import subprocess
from time import monotonic_ns

from measure import QT, cc, digest, options

INTERVAL_NS = 10_000_000
JOBS = (3, 6, 12, 24)


def anon_kib(pid):
    # An exited child remains ours until wait(), so its PID cannot be reused.
    with Path(f"/proc/{pid}/status").open("rb") as status:
        for line in status:
            if line.startswith(b"RssAnon:"):
                key, value, unit = line.split()
                if unit != b"kB":
                    raise ValueError("unknown procfs memory units")
                return int(value)
    return 0  # A zombie no longer has its address space.


def collect(active, begin):
    peak, count, sample_at = 0, 0, 0
    with selectors.DefaultSelector() as events:
        try:
            for child in active:
                fd = os.pidfd_open(child.pid)
                try:
                    events.register(fd, selectors.EVENT_READ, child)
                except BaseException:
                    os.close(fd)
                    raise
            while active:
                now = monotonic_ns()
                if now - begin > 300_000_000_000:
                    raise TimeoutError("batch exceeded 300 s")
                if now >= sample_at:
                    peak = max(peak, sum(anon_kib(child.pid) for child in active))
                    count += 1
                    sample_at = now + INTERVAL_NS
                for event, _ in events.select(max(0, sample_at - monotonic_ns()) / 1e9):
                    child = event.data
                    events.unregister(event.fd)
                    os.close(event.fd)
                    code = child.wait()
                    active.remove(child)
                    if code:
                        raise ValueError(("compiler exit", code))
            elapsed = monotonic_ns() - begin
            if not peak or count < 2:
                raise ValueError("no usable anonymous RSS samples")
            return elapsed, peak, count
        finally:
            for fd in list(events.get_map()):
                os.close(fd)


def batch(image, inputs, flags, work):
    env = dict(PATH="/usr/bin:/bin", LC_ALL="C", SOURCE_DATE_EPOCH="1750000000", TMPDIR=str(work / "tmp"))
    outputs = []
    for i, path in enumerate(inputs):
        files = [work / f"job-{i}.{ext}" for ext in ("s", "d", "err", "out")]
        for file in files:
            file.unlink(missing_ok=True)
        outputs.append(files)
    active = set()
    start_cpu = cc.cpu()
    begin = monotonic_ns()
    try:
        for path, (asm, dep, diag, stdout) in zip(inputs, outputs):
            cmd = [image, *flags, "-MD", dep, "-MT", "probe.o", path, "-o", asm]
            with diag.open("xb") as err, stdout.open("xb") as out:
                active.add(subprocess.Popen(cmd, env=env, stdout=out, stderr=err, stdin=subprocess.DEVNULL))
        elapsed, peak, samples = collect(active, begin)
        usage = cc.cpu() - start_cpu
    finally:
        for child in active:
            if child.poll() is None:
                child.kill()
            child.wait()
    products = {}
    for path, (asm, dep, diag, stdout) in zip(inputs, outputs):
        if (stdout.stat().st_size or b"internal compiler error" in diag.read_bytes()
                or not asm.stat().st_size or not dep.stat().st_size):
            raise ValueError(("invalid output", path.name))
        hashes = [digest(f) for f in (asm, dep, diag)]
        if products.setdefault(path.name, hashes) != hashes:
            raise ValueError(("different replicas", path.name))
    return [elapsed, usage, peak, samples], products


def main():
    cli = ArgumentParser(description=__doc__)
    for key in ("control", "trial", "work"):
        cli.add_argument(key, type=Path)
    cli.add_argument("--source", type=Path, required=True)
    cli.add_argument("--private", type=Path)
    cli.add_argument("--sysroot", type=Path, default=Path("/"))
    cli.add_argument("--rounds", type=int, default=6)
    cli.add_argument("--jobs", type=int, choices=JOBS, default=12)
    cli.add_argument("--reverse", action="store_true")
    args = cli.parse_args()
    if not hasattr(os, "pidfd_open") or args.rounds not in range(2, 33, 2):
        cli.error("need Linux pidfd support and even 2..32 rounds")
    images = {"base": args.control.resolve(strict=True), "step": args.trial.resolve(strict=True)}
    for image in images.values():
        with image.open("rb") as stream:
            if stream.read(4) != b"\x7fELF":
                cli.error("pass both cc1plus ELF binaries directly")
    hashes = {key: digest(file) for key, file in images.items()}
    if hashes["base"] == hashes["step"]:
        cli.error("need distinct compilers")
    source = args.source.resolve(strict=True)
    work = args.work.resolve()
    if work.is_relative_to(source):
        cli.error("work directory must be separate from source")
    flags = options(args.sysroot.resolve(), source, args.private.resolve() if args.private else None)
    names = [source / file for file in QT.values()]
    before = {path.name: digest(path) for path in names}
    work.mkdir(mode=0o700)
    (work / "tmp").mkdir(mode=0o700)
    report = dict(images=hashes, jobs=args.jobs, reverse=args.reverse, interval_ns=INTERVAL_NS,
                  inputs=before, rows=[])
    for i in range(args.rounds):
        k = i % len(names)
        inputs = (names[k:] + names[:k]) * (args.jobs // len(names))
        row = {}
        for side in reversed(images) if (i % 2) ^ args.reverse else images:
            row[side], products = batch(images[side], inputs, flags, work)
            if report.setdefault("products", products) != products:
                raise ValueError(("different assembly, dependencies or diagnostics", side, i))
        report["rows"].append(row)
        print("matched pair", i + 1, "of", args.rounds, flush=True)
    if before != {p.name: digest(p) for p in names} or hashes != {k: digest(v) for k, v in images.items()}:
        raise ValueError("input or compiler changed")
    with (work / "report.json").open("x") as output:
        json.dump(report, output, indent=2)


if __name__ == "__main__":
    main()
