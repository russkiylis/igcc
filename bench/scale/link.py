#!/usr/bin/env python3
"""Measure the driver, collect2 and linker on one generated CMake response file.

The replay accepts only our local Debug fixture with ordinary objects and mold.
A successful replay of this input says nothing about arbitrary response files.
"""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import random
import re
import resource
import shlex
from statistics import median
import subprocess
import sys
from types import SimpleNamespace
import tempfile
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"edit"))
from run import Build, ENV, Project
from verify import require

BASE = ["/usr/bin/g++", "-g", "-fuse-ld=mold"]
OUT = ["-o", "edit"]
RSP = "CMakeFiles/edit.rsp"
SEED = 67824


def file_sha(path):
    return sha256(path.read_bytes()).hexdigest()


def do(cmd, path):
    before = resource.getrusage(resource.RUSAGE_CHILDREN)
    start = time.monotonic_ns()
    p = subprocess.run(cmd, cwd=path, env=ENV, capture_output=True, timeout=180)
    wall = time.monotonic_ns()-start
    after = resource.getrusage(resource.RUSAGE_CHILDREN)
    cpu = after.ru_utime + after.ru_stime - before.ru_utime - before.ru_stime
    return p, {"wall_ms": round(wall/1e6, 4), "cpu_ms": round(1000*cpu, 4)}


def output(out):
    exe = out/"edit"
    data = subprocess.check_output([str(exe)], cwd=out, env=ENV, text=True, timeout=30)
    return dict(sha256=file_sha(exe), size=exe.stat().st_size, result=int(data))


def commands(link, rsp, n):
    args = shlex.split(link)
    if args[:2] == [":", "&&"] and args[-2:] == ["&&", ":"]:
        args = args[2:-2]
    require(args == BASE + ["@"+RSP] + OUT, "unexpected CMake command: "+link[:130])
    names = rsp.split()
    expected = ["CMakeFiles/edit.dir/main.cpp.o"] + [
        f"CMakeFiles/edit.dir/channel{i:05}.cpp.o" for i in range(n-1)]
    require(names == expected, "unexpected objects or input order")
    return dict(driver=args, argv=BASE+names+OUT, linker=BASE+["-Wl,@"+RSP]+OUT)


def build(root, n, jobs):
    project = Project(root/"source", "scale", n)
    fingerprint = project.create()
    spec = SimpleNamespace(config="Debug", jobs=jobs, linker="mold", batch=4)
    out = Build(root, project, "gcc", spec, None).out
    commands_text = subprocess.check_output(["ninja", "-t", "commands", "edit"], cwd=out,
                                            env=ENV, text=True, timeout=60).splitlines()
    require(len(commands_text) == n+1, "Ninja plan size")
    print("Building", n, "files", flush=True)
    made, timing = do(["ninja", "-d", "keeprsp", "-j", str(jobs), "edit"], out)
    require(made.returncode == 0, "Ninja failure: "+(made.stdout+made.stderr)[-350:].decode(errors="replace"))
    require("mold " in subprocess.check_output(["readelf", "-p", ".comment", "edit"], cwd=out,
                                               env=ENV, text=True), "mold signature missing")
    baseline = output(out)
    require(baseline["result"] == project.expected(), "reference result")
    rsp = out/RSP
    opts = commands(commands_text[-1], rsp.read_text(), n)
    require(all((out/key).is_file() for key in rsp.read_text().split()), "missing object")
    return out, opts, dict(units=n, source=fingerprint, original=baseline, build=timing,
                           rsp_bytes=rsp.stat().st_size, rsp_sha256=file_sha(rsp),
                           command=commands_text[-1])


def replay_mold(out, original, names):
    # In this fixture all linker arguments are known, whitespace-free tokens.
    # collect2 records the final ordered arguments when GCC saw a response file.
    saved, timing = do(BASE + ["-save-temps=obj", "@"+RSP] + OUT, out)
    result = dict(save=timing, exit=saved.returncode, replays={})
    files = list(out.glob("*ld1_args"))
    if saved.returncode or len(files) != 1:
        result["files"] = len(files)
        return result
    result["saved_product"] = output(out)
    arguments = files[0].read_text().splitlines()
    require(not files[0].is_symlink() and all(re.fullmatch(r"[-_.+/:a-zA-Z0-9=,]+", token)
            for token in arguments) and arguments.count("-o") == 1
            and arguments[arguments.index("-o")+1] == "edit", "unexpected collect2 arguments")
    set_names = set(names)
    require([a for a in arguments if a in set_names] == names, "ld input order")
    result["arguments"] = len(arguments)
    result["ld_rsp"] = file_sha(files[0])
    result["plugin"] = "-plugin" in arguments
    for label, args in (("response", ["@"+files[0].name]), ("argv", arguments)):
        samples = []
        for i in range(4):
            (out/"edit").unlink(missing_ok=True)
            p, usage = do(["/usr/bin/ld.mold", *args], out)
            if p.returncode:
                result["replays"][label] = {"exit": p.returncode, "stderr_bytes": len(p.stderr)}
                break
            item = output(out)
            require(item["result"] == original["result"], "link replay output")
            samples.append(dict(**usage, product=item))
        else:
            result["replays"][label] = dict(exit=0, trials=samples)
    return result


def instrument(out, original):
    info = {}
    options = {"plan": ["-###"], "null-plan": ["-###"], "time": ["-time"],
               "perf": ["-Wl,--perf"], "child": ["-wrapper", "/usr/bin/time,-f,%e/%U/%S,-o,child.time"]}
    for name, flags in options.items():
        target = ["-o", "/dev/null"] if name == "null-plan" else OUT
        p, sample = do(BASE + flags + ["@"+RSP] + target, out)
        item = dict(**sample, exit=p.returncode, bytes=len(p.stdout)+len(p.stderr))
        if name.endswith("plan"):
            item["collect2"] = b"/collect2 " in p.stderr
        elif not p.returncode:
            item["product"] = output(out)
            require(item["product"]["result"] == original["result"], "instrumented result")
            if name == "child":
                item["child_seconds"] = list(map(float, (out/"child.time").read_text().split("/")))
            else:
                lines = (p.stdout+p.stderr).decode(errors="replace").splitlines()
                item["stats"] = [s[:190] for s in lines if re.fullmatch(r"[\w().# +:=\t%,\-]{1,190}", s)][:120]
        info[name] = item
    return info


def sequence(labels, rounds):
    rng = random.Random(SEED)
    for i in range(rounds):
        if i % 2:
            order.reverse()
        else:
            order = list(labels)
            rng.shuffle(order)
        yield list(order)


def verify(data):
    require(data["units"] >= 9 and data["rounds"] >= 2 and data["rounds"]%2 == 0, "settings")
    require(data["seed"] == SEED and data["jobs"] > 0 and data["original"]["size"] > 0,
            "metadata")
    variants = data["variants"]
    require(list(variants) == ["driver", "argv", "linker"], "missing arms")
    labels = [k for k,v in variants.items() if v["same_product"]]
    require("driver" in labels and len(data["trials"]) == data["rounds"], "missing reference")
    for name in variants:
        item = variants[name]
        require(item["same_product"] == (item["exit"] == 0 and item["product"] == data["original"]
                and item["stdout"] == item["stderr"] == 0), "warmup inconsistent")
    for row, order in zip(data["trials"], sequence(labels, data["rounds"]), strict=True):
        require(list(row) == order and all(v["product"] == data["original"] and
                0 < v["wall_ms"] < 180000 and 0 <= v["cpu_ms"] < 3600000 for v in row.values()),
                "order, flags, output or time changed")
    for k in labels:
        wall = [r[k]["wall_ms"] for r in data["trials"]]
        cpu = [r[k]["cpu_ms"] for r in data["trials"]]
        ratio = [r["driver"]["wall_ms"]/r[k]["wall_ms"] for r in data["trials"]]
        print(k, f"wall {median(wall):.2f} ms, CPU {median(cpu):.2f} ms, "
              f"x{median(ratio):.3f} vs driver, {sum(x>1 for x in ratio)}/{len(ratio)} wins")
    for k, row in data["mold"]["replays"].items():
        if row["exit"] == 0:
            require(len(row["trials"]) == 4 and all(s["product"] == data["original"]
                    for s in row["trials"]), "direct linker product differs")
            print("ld.mold", k, median(r["wall_ms"] for r in row["trials"]), "ms")
    for k, row in data["stages"].items():
        print(k, row["exit"], f"{row['wall_ms']:.2f} ms", row.get("child_seconds", ""))


def collect(out, opts, data, args):
    baseline = data["original"]
    variants = {}
    for name, cmd in opts.items():
        (out/"edit").unlink(missing_ok=True)
        proc, sample = do(cmd, out)
        product = output(out) if proc.returncode == 0 else None
        same = product == baseline and not proc.stdout and not proc.stderr
        variants[name] = dict(exit=proc.returncode, product=product, same_product=same,
                              stdout=len(proc.stdout), stderr=len(proc.stderr), **sample)
        print(name, "warmup", sample["wall_ms"], "identical", same, flush=True)
        if proc.returncode:
            print(proc.stderr[:450].decode(errors="replace"))
    labels = [k for k,v in variants.items() if v["same_product"]]
    require("driver" in labels, "reference not stable")
    trials = []
    for order in sequence(labels, args.rounds):
        row = {}
        for key in order:
            (out/"edit").unlink(missing_ok=True)
            proc, sample = do(opts[key], out)
            require(not proc.returncode and not proc.stdout and not proc.stderr, "replay error "+key)
            row[key] = dict(product=output(out), **sample)
            require(row[key]["product"] == baseline, "product mismatch")
        trials.append(row)
    stages = instrument(out, baseline)
    data["mold"] = replay_mold(out, baseline, (out/RSP).read_text().split())
    versions = {cmd: subprocess.check_output([cmd, "--version"], cwd=out, env=ENV,
                                             text=True).splitlines()[0] for cmd in ("g++", "mold", "ninja")}
    data.update(seed=SEED, variants=variants, rounds=args.rounds, jobs=args.jobs, versions=versions,
                trials=trials, stages=stages, machine=platform.machine(), script=file_sha(Path(__file__)))
    with args.output.open("x") as dest:
        json.dump(data, dest, indent=2)
        dest.write("\n")
    verify(data)


if __name__ == "__main__":
    ap = ArgumentParser(description=__doc__)
    ap.add_argument("output", type=Path)
    ap.add_argument("--verify", action="store_true")
    ap.add_argument("--units", type=int, default=9000)
    ap.add_argument("--rounds", type=int, default=6)
    ap.add_argument("--jobs", type=int, default=8)
    args = ap.parse_args()
    if args.verify:
        verify(json.loads(args.output.read_bytes()))
    else:
        require(not args.output.exists() and args.jobs > 0 and args.rounds >= 2
                and not args.rounds % 2 and 9 <= args.units <= 20000, "invalid plan or output exists")
        with tempfile.TemporaryDirectory(prefix="scale-link-") as tmp:
            collect(*build(Path(tmp), args.units, args.jobs), args)
