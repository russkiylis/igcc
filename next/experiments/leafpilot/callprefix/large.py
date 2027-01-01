#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Time call-clobber prefix reuse over one preprocessed unit in both orders."""
from argparse import ArgumentParser
from hashlib import sha256
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import monotonic_ns
import json
import os
import re
import subprocess

HERE = Path(__file__).resolve().parent
spec = spec_from_file_location("settings_input", HERE.parent / "iramove/large.py")
settings = module_from_spec(spec)
spec.loader.exec_module(settings)
ENV, FLAGS, SETTINGS = settings.ENV, settings.FLAGS, settings.SETTINGS
cpu, digest, need, prepare = settings.cpu, settings.digest, settings.need, settings.prepare
FIELDS = ("calls", "enabled", "matched", "unchanged", "changed", "skipped", "restored")
TRACE = re.compile(rb"^igcc-callprefix-audit" + rb" ([0-9]+)" * len(FIELDS) + rb"\n", re.M)


def counters(raw):
    found = list(TRACE.finditer(raw))
    need(len(found) == 1, "expected one audit line")
    stats = dict(zip(FIELDS, map(int, found[0].groups()), strict=True))
    need(stats["calls"] >= stats["enabled"] >= stats["matched"]
         == stats["unchanged"] + stats["changed"], "inconsistent audit counters")
    need(stats["skipped"] + stats["restored"] >= stats["matched"]
         and stats["restored"] >= stats["changed"], "inconsistent record counts")
    return TRACE.sub(b"", raw), stats


def sample(image, root, role, flags=FLAGS):
    env = dict(ENV, TMPDIR=str(root))
    if role in ("0", "1"):
        env["IGCC_TEST_CALLPREFIX"] = role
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
        marker = f"igcc-callprefix-mode={role}\n".encode()
        need(diag.count(marker) == 1, "missing or duplicated binary selector")
        diag = diag.replace(marker, b"")
    if role == "audit":
        diag, stats = counters(diag)
    need(b"igcc-callprefix-" not in diag, "unexpected experiment output")
    products = dict(assembly=digest(out), diagnostics=sha256(diag).hexdigest(),
                    diagnostic_bytes=len(diag))
    out.unlink()
    return elapsed, products, stats


def run(a):
    os.umask(0o077)
    need(2 <= a.rounds <= 32 and a.rounds % 2 == 0, "use an even number of paired rounds")
    need(not a.report.exists() and not a.report.is_symlink(), "choose a fresh report")
    images = dict(base=a.image.resolve(strict=True))
    if a.trial:
        images["trial"] = a.trial.resolve(strict=True)
    if a.audit:
        images["audit"] = a.audit.resolve(strict=True)
    pins = {k: digest(path) for k, path in images.items()}
    need(len(set(pins.values())) == len(images), "duplicate compiler image")
    flags = list(FLAGS)
    if a.heap_kib is not None:
        need(0 < a.heap_kib <= 8388608, "invalid heap floor")
        flags.append(f"--param=ggc-min-heapsize={a.heap_kib}")
    blocks = []
    expected = stats = None
    with TemporaryDirectory(dir=a.report.parent) as directory:
        root = Path(directory).resolve()
        prepare(a.source, root / "settings.ii", a.sha256)
        for i in range(a.rounds):
            order = "AB" if i % 2 == 0 else "BA"
            block = dict(order=order)
            for side in order:
                label = "base" if side == "A" else "trial"
                image = images.get(label, images["base"])
                role = label if a.trial else ("0" if side == "A" else "1")
                timing, products, _ = sample(image, root, role, flags)
                if expected is None:
                    expected = products
                need(products == expected, "assembly or diagnostics changed")
                block[label] = timing
                print(i + 1, order, label, timing["wall_ns"], timing["cpu_ns"], flush=True)
            blocks.append(block)
        if a.audit:
            _, products, stats = sample(images["audit"], root, "audit", flags)
            need(expected == products and stats["skipped"] > 0, "audit output or coverage changed")
        need(digest(root / "settings.ii") == a.sha256, "input changed during timing")
    need(all(digest(p) == pins[k] for k, p in images.items()), "compiler changed during timing")
    ratios = {}
    for key in ("wall_ns", "cpu_ns"):
        values = [r["trial"][key] / r["base"][key] for r in blocks]
        ratios[key] = dict(median=median(values), AB=median(values[::2]), BA=median(values[1::2]),
                           faster=sum(v < 1 for v in values))
    report = dict(input=a.sha256, images=pins, flags=flags, switched=not a.trial,
                  rounds=a.rounds, blocks=blocks, trial_over_base=ratios,
                  products=expected, audit=stats)
    with a.report.open("x") as stream:
        json.dump(report, stream, sort_keys=True, indent=2)
        stream.write("\n")
    print("trial/base", json.dumps(ratios, sort_keys=True))
    print("products", json.dumps(expected, sort_keys=True))


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("image", type=Path, help="paired compiler, or control with --trial")
    cli.add_argument("source", type=Path)
    cli.add_argument("report", type=Path)
    cli.add_argument("--rounds", type=int, default=2, help="pairs, balanced AB then BA")
    cli.add_argument("--trial", type=Path, help="separately linked candidate")
    cli.add_argument("--audit", type=Path, help="optional fifth run, excluded from timing")
    cli.add_argument("--sha256", default=SETTINGS, help="expected SHA-256 of decompressed .ii")
    cli.add_argument("--heap-kib", type=int, help="same explicit GGC floor for every run")
    run(cli.parse_args())
