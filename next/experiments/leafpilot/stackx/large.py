#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Compare two private pilot3 states on one or two independently pinned .ii files."""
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

PILOT = Path(__file__).resolve().parents[1]
GUI = "090dd7a0a9bb8b6294b2b60ee831e96b23fb93cf7a237111006dd96b643b13b1"


def load(name, path):
    spec = spec_from_file_location(name, path)
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    return module



ira = load("stackx_ira_bench", PILOT / "iramove/large.py")
calls = load("stackx_call_bench", PILOT / "callprefix/large.py")
cpu, digest, need, prepare = ira.cpu, ira.digest, ira.need, ira.prepare
FLAGS, ENV, SETTINGS = ira.FLAGS, ira.ENV, ira.SETTINGS
FIELDS = ("ira", "calls", "cost")
MODES = {"0": "base", "1": "duo", "2": "trio"}
LIMITS = {"pairduo": "1", "paired": "2"}
TAGS = (b"igcc-stackx-", b"igcc-costrow-", b"igcc-iramove-", b"igcc-callprefix-",
        b"igcc-stack-", b"igcc-foldreuse-")


def mode(path):
    marker = path.parent / "mode"
    need(marker.is_file() and not marker.is_symlink(), "missing mode file")
    return marker.read_text().strip()


def encode(images):
    return {k: {"mode": mode(path), "sha256": digest(path)} for k, path in images.items()}


def selectors(image, states, audit, trial=None):
    need(states in ("01", "02", "12", "012"), "invalid states")
    image = image.resolve(strict=True)
    images = {}
    if trial:
        need(len(states) == 2, "two independent states required")
        for key, path in zip(states, (image, trial.resolve(strict=True)), strict=True):
            need(mode(path) == MODES[key], "wrong independent image")
            images[key] = path
    else:
        high = LIMITS.get(mode(image))
        need(high and states[-1] <= high, "paired image does not support those states")
        images["pair"] = image
    if audit:
        audit = audit.resolve(strict=True)
        need(mode(audit) == ("audit" if "2" in states else "auditduo"), "wrong audit mode")
        images["audit"] = audit
    pins = encode(images)
    need(len({v["sha256"] for v in pins.values()}) == len(pins), "duplicate image")
    return images, pins


def strip(raw, state, image_mode):
    info = None
    if image_mode in LIMITS:
        marker = f"igcc-stackx-mode={state}/{LIMITS[image_mode]}\n".encode()
        need(raw.count(marker) == 1, "missing, wrong or duplicate selector")
        raw = raw.replace(marker, b"")
    elif image_mode in ("audit", "auditduo"):
        raw, moves = ira.counters(raw)
        raw, records = calls.counters(raw)
        info = dict(ira=moves, calls=records)
        if image_mode == "audit":
            costs = load("stackx_cost_bench", PILOT / "costrow/large.py")
            raw, info["cost"] = costs.counters(raw)
    else:
        need(image_mode == MODES[state], "wrong independent state")
    need(not any(key in raw for key in TAGS), "unexpected experimental diagnostics")
    return raw, info


def sample(images, root, state, flags=FLAGS, name="settings"):
    image = images.get("pair") if state != "audit" and "pair" in images else images[state]
    image_mode = mode(image)
    env = dict(ENV, TMPDIR=str(root))
    if image_mode in LIMITS:
        env["IGCC_TEST_STACKX"] = state
    out = root / (name + ".s")
    need(not out.exists(), "stale product")
    cmd = [image, *flags, name + ".ii", "-o", out.name]
    first = cpu()
    start = monotonic_ns()
    p = subprocess.run(cmd, env=env, cwd=root, stdin=subprocess.DEVNULL,
                       capture_output=True, timeout=300)
    elapsed = {"wall_ns": monotonic_ns() - start, "cpu_ns": cpu() - first}
    need(p.returncode == 0 and not p.stdout,
         f"compiler failed for {name}/{state}, code {p.returncode}, "
         f"stderr SHA256 {sha256(p.stderr).hexdigest()}")
    diag, stats = strip(p.stderr, state, image_mode)
    products = {"assembly": digest(out), "diagnostics": sha256(diag).hexdigest(),
                "diagnostic_bytes": len(diag)}
    out.unlink()
    return elapsed, products, stats


def ratios(blocks):
    result = {}
    for key in ("wall_ns", "cpu_ns"):
        values = [r["trial"][key] / r["base"][key] for r in blocks]
        result[key] = dict(median=median(values), AB=median(values[::2]), BA=median(values[1::2]),
                           faster=sum(v < 1 for v in values))
    return result


def timed(a, images, root, name, pin):
    blocks = []
    expected = stats = None
    for i in range(a.rounds):
        order = "AB" if i % 2 == 0 else "BA"
        block = {"order": order}
        for side in order:
            label = "base" if side == "A" else "trial"
            state = a.states[int(side == "B")]
            elapsed, products, _ = sample(images, root, state, name=name)
            if expected is None:
                expected = products
            need(expected == products, f"assembly or diagnostics changed for {name}")
            block[label] = elapsed
            print(name, i + 1, order, MODES[state], elapsed["wall_ns"], elapsed["cpu_ns"], flush=True)
        blocks.append(block)
    if a.audit:
        _, output, stats = sample(images, root, "audit", name=name)
        need(output == expected, "audit output changed")
        need(stats["ira"]["hits"] and stats["calls"]["skipped"]
             and ("cost" not in stats or stats["cost"]["hits"]), "missing audit coverage")
    need(digest(root / (name + ".ii")) == pin, "input changed during timing")
    result = dict(input=pin, blocks=blocks, trial_over_base=ratios(blocks),
                  products=expected, audit=stats)
    print(name, "trial/base", json.dumps(result["trial_over_base"], sort_keys=True), flush=True)
    return result


def run(a):
    os.umask(0o077)
    need(not a.report.exists() and not a.report.is_symlink(), "choose a new report")
    need(2 <= a.rounds <= 32 and not a.rounds % 2, "expected even pair count")
    if a.other and not a.other_sha256:
        a.other_sha256 = GUI
    if not a.sha256:
        a.sha256 = GUI if a.name == "gui" else SETTINGS
    need(bool(a.other) == bool(a.other_sha256), "--other-sha256 requires --other")
    cases = [(a.name, a.source, a.sha256)]
    if a.other:
        need(a.name == "settings" and a.sha256 != a.other_sha256, "choose different files")
        cases.append(("gui", a.other, a.other_sha256))
    images, pins = selectors(a.image, a.states, a.audit, a.trial)
    results = {}
    with TemporaryDirectory(dir=a.report.parent) as directory:
        root = Path(directory).resolve()
        for name, path, pin in cases:
            need(re.fullmatch("[0-9a-f]{64}", pin), "bad decompressed SHA256")
            prepare(path, root / (name + ".ii"), pin)
        for name, _, pin in cases:
            results[name] = timed(a, images, root, name, pin)
    need(encode(images) == pins, "compiler changed during timing")
    report = dict(experiment="stackx", images=pins, flags=FLAGS, states=a.states,
                  base=MODES[a.states[0]], trial=MODES[a.states[1]],
                  rounds=a.rounds, switched=not a.trial, cases=results)
    with a.report.open("x") as output:
        json.dump(report, output, indent=2, sort_keys=True)
        output.write("\n")


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("image", type=Path)
    cli.add_argument("source", type=Path)
    cli.add_argument("report", type=Path)
    cli.add_argument("--states", choices=("01", "02", "12"), default="01")
    cli.add_argument("--rounds", type=int, default=2)
    cli.add_argument("--trial", type=Path, help="separate candidate image")
    cli.add_argument("--audit", type=Path, help="extra full verification outside timing")
    cli.add_argument("--name", choices=("settings", "gui"), default="settings")
    cli.add_argument("--sha256", help="override the first decompressed SHA256")
    cli.add_argument("--other", type=Path, help="also time gui.ii or gui.ii.xz")
    cli.add_argument("--other-sha256", help="override the decompressed gui.ii SHA256")
    run(cli.parse_args())
