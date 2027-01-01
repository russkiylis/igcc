#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Time the same C++ input in both orders and verify output."""
from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import monotonic_ns
import json
import lzma
import os
import re
import resource
import subprocess

# Public Qt Creator 16.0.1 Lua settings.cpp, preprocessed without PCH.
SETTINGS = "4cc082d044f883b48a805f36820890bd5bb6ebcad9009aa492da574c8dc58e08"
FLAGS = ["-quiet", "-std=c++20", "-O0", "-g0", "-fPIC", "-fvisibility=hidden",
         "-fvisibility-inlines-hidden", "-nostdinc", "-fpreprocessed",
         "-fdiagnostics-color=never", "-frandom-seed=iramove"]
ENV = dict(PATH="/usr/bin:/bin", LC_ALL="C", SOURCE_DATE_EPOCH="1750000000")
FIELDS = ("calls", "hits", "di", "si", "qi")
TRACE = re.compile(rb"^igcc-iramove-audit" + rb" ([0-9]+)" * len(FIELDS) + rb"\n", re.M)


def need(ok, message):
    if not ok:
        raise ValueError(message)


def digest(path):
    need(path.is_file() and not path.is_symlink() and path.stat().st_size, "empty or missing input")
    value = sha256()
    with path.open("rb") as data:
        for chunk in iter(lambda: data.read(1048576), b""):
            value.update(chunk)
    return value.hexdigest()


def prepare(path, destination, expected):
    need(path.is_file() and not path.is_symlink(), "expected a regular input")
    if path.name.endswith(".ii.xz"):
        reader = lzma.open
    elif path.suffix == ".ii":
        reader = open
    else:
        raise ValueError("expected a .ii or .ii.xz file")
    with reader(path, "rb") as source, destination.open("xb") as output:
        size = 0
        for chunk in iter(lambda: source.read(1048576), b""):
            size += len(chunk)
            need(size <= 128 * 1024 * 1024, "unexpected input size")
            output.write(chunk)
    need(digest(destination) == expected, "preprocessed input changed")


def counters(raw):
    found = list(TRACE.finditer(raw))
    need(len(found) == 1, "expected one audit line")
    stats = dict(zip(FIELDS, map(int, found[0].groups()), strict=True))
    need(stats["calls"] >= stats["hits"] == sum(stats[k] for k in FIELDS[2:]),
         "inconsistent audit counters")
    return TRACE.sub(b"", raw), stats


def cpu():
    usage = resource.getrusage(resource.RUSAGE_CHILDREN)
    return round((usage.ru_utime + usage.ru_stime) * 1e9)


def sample(image, root, role, flags=FLAGS):
    env = dict(ENV, TMPDIR=str(root))
    if role in ("0", "1"):
        env["IGCC_TEST_IRAMOVE"] = role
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
        marker = f"igcc-iramove-mode={role}\n".encode()
        need(diag.count(marker) == 1, "missing or duplicated binary selector")
        diag = diag.replace(marker, b"")
    if role == "audit":
        diag, stats = counters(diag)
    need(b"igcc-iramove-" not in diag, "unexpected experiment output")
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
                timing, products, _ = sample(image, root, role)
                if expected is None:
                    expected = products
                need(products == expected, "assembly or diagnostics changed")
                block[label] = timing
                print(i + 1, order, label, timing["wall_ns"], timing["cpu_ns"], flush=True)
            blocks.append(block)
        if a.audit:
            _, products, stats = sample(images["audit"], root, "audit")
            need(expected == products and stats["hits"] > 0, "audit output or coverage changed")
        need(digest(root / "settings.ii") == a.sha256, "input changed during timing")
    need(all(digest(p) == pins[k] for k, p in images.items()), "compiler changed during timing")
    ratios = {}
    for key in ("wall_ns", "cpu_ns"):
        values = [r["trial"][key] / r["base"][key] for r in blocks]
        ratios[key] = dict(median=median(values), AB=median(values[::2]), BA=median(values[1::2]),
                           faster=sum(v < 1 for v in values))
    report = dict(input=a.sha256, images=pins, flags=FLAGS, switched=not a.trial,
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
    run(cli.parse_args())
