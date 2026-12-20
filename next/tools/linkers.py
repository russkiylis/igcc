#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Relink the same C++20 Qt objects. Mark unavailable and rejected linkers explicitly."""
from argparse import ArgumentParser
from hashlib import file_digest, sha256
import json
import os
from pathlib import Path
from random import Random
import re
import shlex
import shutil
from statistics import median
from subprocess import run
import sys
from tempfile import TemporaryDirectory
from time import perf_counter_ns

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT/"bench/edit"))
from fixture import Project
from run import check_commands
from common import ENV, source

LINKERS = ("bfd", "mold", "lld", "gold")
PATTERNS = dict(bfd=r"GNU ld ", mold=r"(?i)\bmold ", lld=r"\bLLD ", gold=r"GNU gold ")


def check(cond, reason):
    if not cond:
        raise ValueError(reason)


def sha(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def relink(root, args):
    wrapper = Path(os.getenv("IGCC_BINDIR", "/usr/bin"))/"ig++"
    prefix = Path("/usr/lib/igcc/toolchains/16")
    env = ENV | dict(IGCC_CACHE="0", IGCC_PIPE="0", IGCC_LD="system", CCACHE_DISABLE="1",
                     HOME=str(root), TMPDIR=str(root), SOURCE_DATE_EPOCH="1700000000")

    def invoke(cmd, cwd=root, ctx=env):
        result = run(cmd, cwd=cwd, env=ctx, text=True, capture_output=True, timeout=360)
        if result.returncode:
            raise RuntimeError((cmd[:3], result.stdout[-800:], result.stderr[-400:]))
        return result.stdout.strip()

    arch = invoke([wrapper, "-dumpmachine"])
    check(invoke([wrapper, "-dumpfullversion"]) == "16.2.0", "native GCC 16 required")
    runtime = prefix/"lib/gcc"/arch/"16"
    env["LD_LIBRARY_PATH"] = str(runtime)
    if args.library_dir:
        check(args.library_dir.is_absolute() and args.library_dir.is_dir(), "missing shared runtime")
        env["LDFLAGS"] = "-L"+str(args.library_dir)
    fixture = Project(root/"src", "qt", args.units)
    fingerprint = fixture.create()
    expected = str(fixture.expected())
    out = root/"build"
    invoke(["cmake", "-S", fixture.path, "-B", out, "-G", "Ninja",
            "-DCMAKE_CXX_COMPILER="+str(wrapper), "-DCMAKE_BUILD_TYPE=Debug",
            "-DCMAKE_EXPORT_COMPILE_COMMANDS=ON", "-DCMAKE_DISABLE_PRECOMPILE_HEADERS=ON",
            "-DCMAKE_UNITY_BUILD=OFF", "-DEDIT_PCH=OFF", "-DEDIT_BATCH=0",
            "-DPLOT_HEADERS="+str(source("qcustomplot"))])
    check_commands(json.loads((out/"compile_commands.json").read_text()), False)
    invoke(["ninja", "-j", str(args.jobs), "edit"], out)
    check(invoke(["./edit"], out) == expected, "original output")
    raw = invoke(["ninja", "-t", "commands", "edit"], out).splitlines()[-1]
    command = shlex.split(raw)
    check(command[:3] == [":", "&&", str(wrapper)] and command[-2:] == ["&&", ":"], raw[:160])
    args0 = command[3:-2]
    objects = [f for f in args0 if f.endswith(".o")]
    check(len(objects) == args.units+1 and args0[args0.index("-o")+1] == "edit"
          and all("-fuse-ld" not in f for f in args0), "unrecognized command")
    before = {f: sha(out/f) for f in objects}
    size = sum((out/f).stat().st_size for f in objects)
    info = dict(schema=1, compiler=sha(wrapper), arch=arch, rounds=args.rounds, source=fingerprint,
                objects=len(objects), object_bytes=size, result=expected, options={}, times=[])
    (out/"edit").unlink()
    eligible = []
    commands = {k: (wrapper, env | {"IGCC_LD": k}) for k in LINKERS}
    if args.baseline:
        check(args.baseline.is_absolute() and invoke([args.baseline, "-dumpfullversion"]) == "16.2.0",
              "use the GCC 16.2 driver")
        info["baseline"] = sha(args.baseline)
        commands["baseline-bfd"] = (args.baseline, env)
    for linker, (driver, ctx) in commands.items():
        item = info["options"][linker] = dict(status="unavailable")
        ld = linker.removeprefix("baseline-")
        exe = shutil.which("ld."+ld, path=env["PATH"])
        if not exe and ld == "lld" and not args.no_versioned_lld:
            # Debian often ships the versioned executable without ld.lld.
            exe = shutil.which("ld.lld-19", path=env["PATH"])
            if exe:
                links = root/"llvm"
                links.mkdir()
                (links/"ld.lld").symlink_to(exe)
                ctx = env | {"PATH": str(links)+":"+env["PATH"], "IGCC_LD": "lld"}
                commands[linker] = (driver, ctx)
        if not exe:
            continue
        probe = run([driver, "-Wl,-v", *args0], cwd=out, env=ctx, capture_output=True, timeout=120)
        text = (probe.stdout+probe.stderr).decode(errors="replace")
        first = invoke([exe, "--version"]).splitlines()[0]
        m = re.search(r"\b\d+\.\d+(?:\.\d+)?\b", first)
        item["version"] = m[0] if m else "unknown"
        if probe.returncode:
            item.update(status="rejected", code=probe.returncode, log_sha256=sha256(text.encode()).hexdigest())
            print(linker, "rejected", text[-800:], flush=True)
            (out/"edit").unlink(missing_ok=True)
            continue
        check(re.search(PATTERNS[ld], text), (linker, "unexpected linker", text[:300]))
        check(invoke(["./edit"], out) == expected, linker)
        item.update(status="ok", size=(out/"edit").stat().st_size, output=sha(out/"edit"))
        (out/"edit").unlink()
        eligible.append(linker)
    check("bfd" in eligible, "reference linker missing")
    rng = Random(42)
    for i in range(args.rounds):
        if not i % 2:
            rng.shuffle(eligible)
        else:
            eligible.reverse()
        times = {}
        for linker in eligible:
            driver, ctx = commands[linker]
            start = perf_counter_ns()
            invoke([driver, *args0], out, ctx)
            elapsed = perf_counter_ns()-start
            check(invoke(["./edit"], out) == expected, (linker, "wrong answer"))
            check(sha(out/"edit") == info["options"][linker]["output"], (linker, "unstable executable"))
            (out/"edit").unlink()
            times[linker] = round(elapsed/1e6, 4)
        info["times"].append(times)
    check(before == {f: sha(out/f) for f in objects}, "input objects changed")
    return info


def verify(info, package):
    labels = list(LINKERS)
    if "baseline" in info:
        check(re.fullmatch("[0-9a-f]{64}", info["baseline"]), "baseline")
        labels.append("baseline-bfd")
    check(info["schema"] == 1 and info["rounds"] >= 4 and not info["rounds"] % 2
          and len(info["times"]) == info["rounds"] and info["objects"] >= 4
          and info["object_bytes"] > 0 and list(info["options"]) == labels, "shape")
    if package:
        check(info["compiler"]+"  igcc" in package.read_text().splitlines(), "wrong driver")
    names = set()
    for name, row in info["options"].items():
        if row["status"] == "ok":
            check(row["size"] > 0 and re.fullmatch(r"[a-f0-9]{64}", row["output"]), name)
            names.add(name)
        elif row["status"] == "rejected":
            check(row["code"] != 0 and re.fullmatch(r"[a-f0-9]{64}", row["log_sha256"]), name)
        else:
            check(row["status"] == "unavailable", name)
    check("bfd" in names, "missing reference")
    for i, row in enumerate(info["times"]):
        check(set(row) == names and all(t > 0 for t in row.values()), "incomplete round")
        if i % 2:
            check(list(row) == list(reversed(info["times"][i-1])), "unbalanced order")
    print(info["arch"], info["objects"], "objects,", info["rounds"], "rounds")
    for name, row in info["options"].items():
        if name in names:
            print(name, row["version"], round(median(r[name] for r in info["times"]), 2), "ms")
        else:
            print(name, row["status"])


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("output", type=Path)
    p.add_argument("--run", action="store_true")
    p.add_argument("--no-versioned-lld", action="store_true")
    p.add_argument("--rounds", type=int, default=12)
    p.add_argument("--units", type=int, choices=[17, 65, 129], default=17)
    p.add_argument("--jobs", type=int, default=6)
    p.add_argument("--info", type=Path)
    p.add_argument("--baseline", type=Path, help="also link these objects via a second 16.2 driver")
    p.add_argument("--library-dir", type=Path, help="same leading -L for all drivers")
    a = p.parse_args()
    if a.run:
        if a.output.exists() or a.jobs < 1 or a.rounds < 4 or a.rounds % 2:
            p.error("use a new path, positive job count and at least four balanced rounds")
        with TemporaryDirectory(prefix="igcc-link-") as tmp:
            data = relink(Path(tmp), a)
        verify(data, a.info)
        with a.output.open("x") as f:
            json.dump(data, f, indent=2)
            f.write("\n")
    else:
        verify(json.loads(a.output.read_text()), a.info)
