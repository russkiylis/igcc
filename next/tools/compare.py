#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""One Qt project, same source edits, explicit compiler paths and measured cache activity."""
from argparse import ArgumentParser
from hashlib import file_digest
import json
from pathlib import Path
import re
from statistics import median
from subprocess import check_output
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT/"bench/edit"))
from run import ENV, STEPS, benchmark


def toolchains(base, runtime, extra):
    lib = str(runtime.parent)
    # Debian 13 Qt requires CXXABI_1.3.15. Select the same shared runtime
    # for linking all versions, including the older 13 compiler.
    common = {"IGCC_CACHE": "0", "IGCC_PIPE": "0", "LD_LIBRARY_PATH": lib,
              "LDFLAGS": "-L" + str(base/"shared")}
    llvm = str(base/"llvm/usr/lib/x86_64-linux-gnu")
    tools = {f"gcc{n}": (str(base/folder/"usr/bin"/f"g++-{n}"), "GNU",
                         common)
             for n, folder in ((13, "old13"), (15, "old15"), (16, "new16"))}
    tools.update(gcc14=("/usr/bin/g++-14", "GNU", common),
                 igcc14=("/usr/bin/ig++", "GNU", common),
                 igcc16=("/usr/bin/ig++", "GNU", common),
                 clang19=("/usr/bin/clang++-19", "Clang", common),
                 clang23=(str(base/"llvm/usr/bin/clang++-23"), "Clang", common | {"LD_LIBRARY_PATH": llvm + ":" + lib}))
    for arg in extra:
        label, sep, path = arg.partition("=")
        if (not sep or not re.fullmatch(r"[a-z0-9-]+[0-9]{2}", label)
                or not Path(path).is_absolute() or not Path(path).is_file()):
            raise ValueError(arg)
        tools[label] = (path, "Clang" if label.startswith("clang") else "GNU", common)
    return tools


def identify(label, tool):
    """Reject a mislabeled tool before building any of the timed projects."""
    path, kind, settings = tool
    env = ENV | settings | {"IGCC_CACHE": "0", "CCACHE_DISABLE": "1"}

    def query(option):
        return check_output([path, option], env=env, timeout=15, text=True).strip()

    def sha(file):
        with Path(file).open("rb") as f:
            return file_digest(f, "sha256").hexdigest()

    if kind == "Clang":
        match = re.search(r"\bclang version (\d+(?:\.\d+)+)", query("--version"))
        version = match[1] if match else ""
        program = path
    else:
        version = query("-dumpfullversion")
        program = query("-print-prog-name=cc1plus")
    if version.split(".")[0] != label[-2:] or not Path(program).is_absolute():
        raise ValueError(f"{label} expected version {label[-2:]}, got {version!r} from {path}")
    return dict(version=version, driver_sha256=sha(path), program_sha256=sha(program))


def verify(data):
    modes, steps, rounds = data["modes"], data["steps"], data["rounds"]
    if (not modes or not steps or steps[0] != "clean" or rounds <= 0 or rounds % 2
            or len(set(steps)) != len(steps) or set(steps) - set(STEPS)
            or data["units"] != 17 or data["jobs"] < 1 or data["config"] not in ("Debug", "Release")
            or data["linker"] != "system" or data["kind"] != "qt"
            or len(data["trials"]) != len(steps) * rounds):
        raise ValueError("incomplete comparison")
    orders = {}
    for i, trial in enumerate(data["trials"]):
        turn = 1 + i // len(steps)
        order = [s["mode"] for s in trial["samples"]]
        step = steps[i % len(steps)]
        want = data["units"] + 1 if step in ("clean", "warm") else trial["affected"]
        if (trial["round"] != turn or trial["step"] != step or sorted(order) != sorted(modes)
                or step in ("local", "undo") and want != 1 or step == "public" and want != 16
                or any(s["round"] != turn or s["step"] != step or s["objects"] != want
                       for s in trial["samples"])):
            raise ValueError(("wrong sample", i))
        if turn % 2:
            orders[step] = order
        elif order != orders[step][::-1]:
            raise ValueError(("unbalanced sample order", i))
    for label, item in data["modes"].items():
        required = {"-DCMAKE_DISABLE_PRECOMPILE_HEADERS=ON", "-DCMAKE_UNITY_BUILD=OFF",
                    "-DEDIT_PCH=OFF", "-DEDIT_BATCH=0"}
        if (not required.issubset(item["options"]) or item["elf_mold"]
                or item["compiler_id"] != ("Clang" if label.startswith("clang") else "GNU")):
            raise ValueError(("unexpected build options", label))
        if "identity" in item:
            identity = item["identity"]
            if identity["version"] != item["compiler"] or not all(
                    re.fullmatch("[a-f0-9]{64}", identity[key]) for key in ("driver_sha256", "program_sha256")):
                raise ValueError(("unexpected compiler identity", label))
        rows = [next(s for s in e["samples"] if s["mode"] == label) for e in data["trials"]]
        for e, s in zip(data["trials"], rows, strict=True):
            counts = s["cache_delta"]
            hit = counts["direct_cache_hit"] + counts["preprocessed_cache_hit"]
            miss = counts["cache_miss"]
            if e["expected"] != s["observed"] or s["ms"] <= 0 or min(counts.values()) < 0:
                raise ValueError(("incorrect output, status or duration", label, e["step"]))
            cache = item.get("cache", "off")
            if cache == "off":
                if hit or miss:
                    raise ValueError(("cache contamination", label, counts))
            elif cache in ("ccache", "driver"):
                if (hit + miss != s["objects"] or
                        (e["step"] in ("warm", "undo") and hit != s["objects"]) or
                        (e["step"] not in ("warm", "undo") and hit)):
                    raise ValueError(("unexpected cache behavior", label, e["step"], counts))
            else:
                raise ValueError(cache)
        if item["compiler"].split(".")[0] != label[-2:]:
            raise ValueError(("unexpected compiler version", label, item["compiler"]))
        elapsed = []
        for step in data["steps"]:
            samples = [s["ms"] for s in rows if s["step"] == step]
            if len(samples) != data["rounds"]:
                raise ValueError("missing run")
            elapsed.append(round(median(samples)/1000, 3))
        print(label, item["compiler"], *elapsed)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("output", type=Path)
    p.add_argument("--run", type=Path, help="local compiler root, otherwise replay")
    p.add_argument("--tool", action="append", default=[], metavar="LABEL16=/absolute/path/to/g++")
    p.add_argument("--runtime", type=Path, help="libstdc++.so.6 shared by all compilers")
    p.add_argument("--ccache", nargs="+", default=[], help="use ccache as a CMake launcher")
    p.add_argument("--auto", nargs="+", default=[], help="use the igcc driver's default cache and pipe")
    p.add_argument("--rounds", type=int, default=4)
    p.add_argument("--jobs", type=int, default=6)
    p.add_argument("--config", default="Debug", choices=["Debug", "Release"])
    p.add_argument("--modes", nargs="+", default=["gcc13", "gcc14", "gcc15", "gcc16", "igcc16", "clang19", "clang23"])
    p.add_argument("--steps", nargs="+", choices=STEPS, default=["clean", "local", "public"])
    args = p.parse_args()
    if args.run:
        if (args.output.exists() or len(set(args.modes)) != len(args.modes) or args.rounds % 2
                or args.steps[0] != "clean" or args.rounds < 2 or len(set(args.steps)) != len(args.steps)
                or args.jobs < 1 or "undo" in args.steps and args.steps[args.steps.index("undo")-1] != "local"):
            p.error("fresh file, even rounds and distinct tools required")
        shared = args.run.resolve()/"shared"
        shared.mkdir(exist_ok=True)
        runtime = (args.runtime or args.run/"new16/usr/lib/x86_64-linux-gnu/libstdc++.so.6").absolute()
        if not runtime.is_file():
            p.error("missing common runtime " + str(runtime))
        link = shared/"libstdc++.so"
        if not link.exists():
            link.symlink_to(runtime)
        if not link.samefile(runtime):
            p.error("unexpected C++ runtime")
        args.toolchains = toolchains(args.run.resolve(), runtime, args.tool)
        if set(args.modes) - set(args.toolchains):
            p.error("each comparison mode must specify a compiler")
        if set(args.ccache) & set(args.auto) or (set(args.ccache) | set(args.auto)) - set(args.modes):
            p.error("declare disjoint cache modes from --modes")
        for label in args.auto:
            exe, kind, env = args.toolchains[label]
            args.toolchains[label] = (exe, kind, env | {"IGCC_CACHE": "auto", "IGCC_PIPE": "auto"})
        identities = {m: identify(m, args.toolchains[m]) for m in args.modes}
        args.kind, args.batch, args.linker = "qt", 4, "system"
        args.units, args.no_plot = 17, False
        with TemporaryDirectory() as temp:
            benchmark(Path(temp), args)
        text = args.output.read_text().replace(str(args.run.resolve()), "$TOOLCHAINS")
        saved = json.loads(text)
        for name, details in saved["modes"].items():
            details["identity"] = identities[name]
            details["cache"] = "driver" if name in args.auto else "ccache" if name in args.ccache else "off"
            details["pipe"] = "auto" if name in args.auto else "off"
        args.output.write_text(json.dumps(saved, indent=2)+"\n")
    verify(json.loads(args.output.read_text()))
