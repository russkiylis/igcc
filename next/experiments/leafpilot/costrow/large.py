#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Run the verified settings.cpp workload with the x86 cost-table compiler."""
from argparse import ArgumentParser
from hashlib import sha256
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from time import monotonic_ns
import re
import subprocess

HERE = Path(__file__).resolve().parent
spec = spec_from_file_location("costrow_workload", HERE.parent / "iramove/large.py")
settings = module_from_spec(spec)
spec.loader.exec_module(settings)
ENV, FLAGS, SETTINGS = settings.ENV, settings.FLAGS, settings.SETTINGS
cpu, digest, need = settings.cpu, settings.digest, settings.need
FIELDS = ("calls", "hits", "registers", "store", "load", "hard_store")
TRACE = re.compile(rb"^igcc-costrow-audit" + rb" ([0-9]+)" * len(FIELDS) + rb"\n", re.M)


def counters(raw):
    found = list(TRACE.finditer(raw))
    need(len(found) == 1, "expected one audit line")
    stats = dict(zip(FIELDS, map(int, found[0].groups()), strict=True))
    need(stats["calls"] >= stats["hits"] == sum(stats[k] for k in FIELDS[2:]),
         "inconsistent audit counters")
    return TRACE.sub(b"", raw), stats


def sample(image, root, role, flags=FLAGS):
    env = dict(ENV, TMPDIR=str(root))
    if role in ("0", "1"):
        env["IGCC_TEST_COSTROW"] = role
    out = root / "settings.s"
    out.unlink(missing_ok=True)
    cmd = [image, *flags, "settings.ii", "-o", out.name]
    first = cpu()
    start = monotonic_ns()
    proc = subprocess.run(cmd, env=env, cwd=root, stdin=subprocess.DEVNULL,
                          capture_output=True, timeout=300)
    elapsed = dict(wall_ns=monotonic_ns() - start, cpu_ns=cpu() - first)
    need(proc.returncode == 0 and not proc.stdout, "unexpected compiler status or output")
    diag, stats = proc.stderr, None
    if role in ("0", "1"):
        marker = f"igcc-costrow-mode={role}\n".encode()
        need(diag.count(marker) == 1, "missing or duplicated binary selector")
        diag = diag.replace(marker, b"")
    if role == "audit":
        diag, stats = counters(diag)
    need(b"igcc-costrow-" not in diag, "unexpected experiment output")
    products = dict(assembly=digest(out), diagnostics=sha256(diag).hexdigest(),
                    diagnostic_bytes=len(diag))
    out.unlink()
    return elapsed, products, stats


# The common workload owns ordering, file validation, timing and reports.
# The subprocess here uses the selector and audit schema for this experiment.
settings.sample = sample
run = settings.run


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("image", type=Path, help="paired compiler, or control with --trial")
    cli.add_argument("source", type=Path)
    cli.add_argument("report", type=Path)
    cli.add_argument("--rounds", type=int, default=2, help="pairs, balanced AB then BA")
    cli.add_argument("--trial", type=Path, help="separately linked candidate")
    cli.add_argument("--audit", type=Path, help="optional fifth run, excluded from timing")
    cli.add_argument("--sha256", default=SETTINGS, help="expected SHA-256 of decompressed .ii")
    run(cli.parse_args())
