#!/usr/bin/env python3
"""Paired build-and-edit benchmark on Debian. Only writes generated sources."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import random
import re
import shutil
import sys
import tempfile
import time

from fixture import Project

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from common import ENV, run, source, timed

MODES = ("gcc", "gcc-cache", "clang", "igcc", "igcc-core", "igcc-nocache", "igcc-nopipe",
         "gcc-batch", "igcc-batch")
DEFAULT_MODES = ("gcc", "igcc")
OVERRIDES = {"igcc-core": {"IGCC_CACHE": "0", "IGCC_PIPE": "0"},
             "igcc-nocache": {"IGCC_CACHE": "0"}, "igcc-nopipe": {"IGCC_PIPE": "0"}}
STEPS = ("clean", "local", "undo", "spread", "private", "public", "warm", "idle")
RESET = {"clean", "warm", "initial"}


def ninja(out, jobs, env):
    args = ["ninja", "-C", str(out), "-j", str(jobs), "edit"]
    with tempfile.TemporaryFile() as log:
        redirect = [(os.POSIX_SPAWN_DUP2, log.fileno(), x) for x in (1, 2)]
        before = time.monotonic_ns()
        proc = os.posix_spawn("/usr/bin/ninja", args, ENV | env, file_actions=redirect)
        _, status, usage = os.wait4(proc, 0)
        elapsed = (time.monotonic_ns() - before) / 1e6
        log.seek(0)
        raw = log.read()
        if status or b"[-Winvalid-pch]" in raw:
            print(raw[-4800:].decode(errors="replace"), file=sys.stderr)
            raise RuntimeError("build failed or PCH ignored, status "+str(status))
        return dict(ms=round(elapsed, 4), cpu_ms=round((usage.ru_utime + usage.ru_stime)*1000, 3),
                    max_child_rss_kib=usage.ru_maxrss)


def stats(env):
    if not Path("/usr/bin/ccache").exists():
        return dict(cache_miss=0, direct_cache_hit=0, preprocessed_cache_hit=0,
                    cache_size_kibibyte=0, files_in_cache=0)
    stats = dict(line.split() for line in run("ccache", "--print-stats", env=env, read=True).splitlines())
    return {k: int(stats[k]) for k in ("cache_miss", "direct_cache_hit", "preprocessed_cache_hit",
                                      "cache_size_kibibyte", "files_in_cache")}


def mtimes(out):
    return {p.name: p.stat().st_mtime_ns for p in (out/"CMakeFiles").rglob("*.o")
            if any(d.endswith(".dir") for d in p.parts)}


def expected_objects(action, hits, n, batch, qt):
    full = action in RESET
    leaves = range(n) if full else hits
    if batch:
        touched = {f"unity_{i//batch}_cxx.cxx.o" for i in leaves}
    else:
        touched = {f"channel{i:05}.cpp.o" for i in leaves}
    if full:
        touched.add("main.cpp.o")
        if qt:
            touched.add("mocs_compilation.cpp.o")
    return touched


def check_commands(commands, batch):
    if not commands:
        raise RuntimeError("missing compile commands")
    for entry in commands:
        cmd = entry["command"]
        if re.search(r"cmake_pch|\.(?:gch|pch)\b|-include-pch|-x\s*\S+-header\b", cmd):
            raise RuntimeError("unexpected precompiled header in compile database")
    unity = any("/Unity/" in entry["file"] for entry in commands)
    if unity != bool(batch):
        raise RuntimeError("unexpected Unity setting")


class Build:
    def __init__(self, root, project, mode, args, include):
        self.name = mode
        self.out = out = root/("build-"+mode)
        self.cache = root/("cache-"+mode)
        self.cache.mkdir()
        self.env = {"CCACHE_DIR": str(self.cache)}
        self.project = project
        self.batch = args.batch if mode.endswith("-batch") else 0
        self.jobs = args.jobs
        self.hash_objects = getattr(args, 'hash_objects', False)
        self.mold = args.linker == "mold"
        self.expected_mold = getattr(args, "expected_mold", None)
        self.qt = project.kind == "qt"
        compiler = "ig++" if mode.startswith("igcc") else "g++"
        if mode == "clang":
            compiler = "clang++-19"
        compiler_id = "Clang" if mode == "clang" else "GNU"
        compiler = "/usr/bin/" + compiler
        if mode in getattr(args, "toolchains", {}):
            compiler, compiler_id, settings = args.toolchains[mode]
            self.env.update(settings)
        flags = ["-G", "Ninja", "-DCMAKE_BUILD_TYPE="+args.config,
                 "-DCMAKE_CXX_COMPILER="+compiler, "-DEDIT_BATCH="+str(self.batch),
                 "-DCMAKE_DISABLE_PRECOMPILE_HEADERS=ON", "-DCMAKE_UNITY_BUILD=OFF",
                 "-DCMAKE_EXPORT_COMPILE_COMMANDS=ON"]
        if self.mold:
            flags.insert(3, "-DCMAKE_LINKER_TYPE=MOLD")
        else:
            self.env["IGCC_LD"] = "system"
        if self.qt:
            if include:
                flags += ["-DPLOT_HEADERS="+str(include)]
            flags += ["-DEDIT_PCH=OFF"]
        if mode == "gcc-cache" or mode in getattr(args, "ccache", ()):
            flags += ["-DCMAKE_CXX_COMPILER_LAUNCHER=/usr/bin/ccache;depend_mode=true"]
        self.env.update(OVERRIDES.get(mode, {}))
        ms = timed("cmake", "-S", project.path, "-B", out, *flags, env=self.env | {"IGCC_CACHE": "0"})
        marker, = (out/"CMakeFiles").glob("*/CMakeCXXCompiler.cmake")
        cmake = marker.read_text()
        if f'set(CMAKE_CXX_COMPILER_ID "{compiler_id}")' not in cmake:
            raise RuntimeError("CMake did not recognize " + compiler_id)
        commands = json.loads((out/"compile_commands.json").read_text())
        check_commands(commands, self.batch)
        public_flags = ["-DPLOT_HEADERS=$UPSTREAM/" + include.name if f.startswith("-DPLOT_HEADERS=")
                        else f for f in flags]
        self.record = dict(configure_ms=round(ms, 3), options=public_flags, compiler_id=compiler_id,
                           overrides=OVERRIDES.get(mode, {}), compile_commands=len(commands),
                           compiler=re.search(r'set\(CMAKE_CXX_COMPILER_VERSION "([^"]+)"', cmake)[1])

    def execute(self, step, hits, expected, turn):
        out, env = self.out, self.env
        if step in RESET:
            run("ninja", "-C", out, "-t", "clean", env=env)
            if step != "warm":
                shutil.rmtree(self.cache)
                self.cache.mkdir()
        before = mtimes(out)
        if step in RESET and (before or (out/"edit").exists() or any(out.rglob("*.gch"))):
            raise RuntimeError("incomplete clean")
        previous = stats(env)
        if step in ("clean", "initial") and any(previous.values()):
            raise RuntimeError("cache not empty")
        target = out/"edit"
        old_link = target.stat().st_mtime_ns if target.exists() else None
        row = ninja(out, self.jobs, env)
        new_link = target.stat().st_mtime_ns
        if (new_link == old_link) != (step == "idle"):
            raise RuntimeError(f"unexpected link behavior in {step}")
        actual = int(run(target, read=True, env=env))
        if actual != expected:
            raise RuntimeError(f"{self.name} {step} output {actual} != {expected}")
        after = mtimes(out)
        touched = {p for p, t in after.items() if before.get(p) != t}
        want = expected_objects(step, hits, self.project.n, self.batch, self.qt)
        all_objects = expected_objects("clean", (), self.project.n, self.batch, self.qt)
        if touched != want or set(after) != all_objects:
            raise RuntimeError(f"{step} missing {sorted(want-touched)[:4]} extra {sorted(touched-want)[:4]}")
        if self.qt and not any((out/"edit_autogen").rglob("moc_worker.cpp")):
            raise RuntimeError("missing meta-object source")
        if step in RESET:
            comments = run("readelf", "-p", ".comment", target, read=True)
            self.record["elf_mold"] = "mold " in comments
            if getattr(self, "expected_mold", None):
                if "mold " + self.expected_mold + " " not in comments:
                    raise RuntimeError("unexpected mold version " + comments[:300])
                self.record["mold_version"] = self.expected_mold
            if self.mold and not self.record["elf_mold"]:
                raise RuntimeError("missing mold signature "+comments[:500])
        if any(out.rglob("*.gch")) or any(out.rglob("*.pch")):
            raise RuntimeError("unexpected precompiled header in build directory")
        counts = stats(env)
        delta = {k: counts[k]-previous[k] for k in ("cache_miss", "direct_cache_hit", "preprocessed_cache_hit")}
        if step in ("local", "spread", "private", "public", "clean", "initial") and (
                delta["direct_cache_hit"] or delta["preprocessed_cache_hit"]):
            raise RuntimeError(f"unexpected object reuse in {step}: {delta}")
        link = None
        if step != "idle":
            links = [x.split("\t") for x in (out/".ninja_log").read_text().splitlines()
                     if "\tedit\t" in x]
            link = int(links[-1][1]) - int(links[-1][0])
        if self.hash_objects:
            # Outside the Ninja timer. Compare each mode to its own clean
            # baseline, since Debug embeds a per-mode build directory.
            hashes = {}
            for path in sorted((out/"CMakeFiles").rglob("*.o")):
                if not any(d.endswith(".dir") for d in path.parts):
                    continue
                if path.name in hashes or not path.is_file() or not path.stat().st_size:
                    raise RuntimeError("missing, empty or ambiguous object: "+path.name)
                with path.open("rb") as stream:
                    hashes[path.name] = hashlib.file_digest(stream, "sha256").hexdigest()
            if set(hashes) != all_objects:
                raise RuntimeError("incomplete object inventory")
            row["object_bytes"] = hashes
        row.update(mode=self.name, round=turn, step=step, observed=actual, objects=len(touched),
                   link_ms=link, cache_delta=delta, cache_kib=counts["cache_size_kibibyte"],
                   objects_sha256=hashlib.sha256("\n".join(sorted(touched)).encode()).hexdigest())
        return row


def benchmark(root, args):
    project = Project(root/"source", args.kind, args.units)
    fingerprint = project.create()
    qt = project.kind == "qt"
    include = source("qcustomplot") if qt and not args.no_plot else None
    builds = {m: Build(root, project, m, args, include) for m in args.modes}
    tools = {name: run(name, "--version", read=True).splitlines()[0]
             for name in ("gcc", "g++", "ig++", "ccache", "mold", "cmake", "ninja")
             if Path("/usr/bin", name).is_file()}
    if "clang" in args.modes:
        tools["clang++-19"] = run("/usr/bin/clang++-19", "--version", read=True).splitlines()[0]
    if any(m.startswith("igcc") for m in args.modes):
        tools["package"] = run("dpkg-query", "-W", "igcc", read=True)
    if qt:
        tools["Qt5Core"] = run("pkg-config", "--modversion", "Qt5Core", read=True)
        tools["Eigen"] = run("pkg-config", "--modversion", "eigen3", read=True)
    if include:
        tools["QCustomPlot"] = include.name
        tools["qcustomplot.h"] = hashlib.sha256((include/"qcustomplot.h").read_bytes()).hexdigest()
    record = dict(schema=2, time=time.strftime("%Y-%m-%d %H:%M:%S %z"), machine=platform.machine(),
                  kernel=platform.release(), cpus=os.cpu_count(), tools=tools, initial_sha256=fingerprint,
                  jobs=args.jobs, kind=args.kind, units=args.units, config=args.config,
                  modes={m: b.record for m, b in builds.items()}, batch=args.batch, steps=args.steps,
                  rounds=args.rounds, linker=args.linker, trials=[])
    rng = random.Random(42)
    orders = {}
    serial = 0
    work = [(i+1, s) for i in range(args.rounds) for s in args.steps]
    if args.steps[0] != "clean":
        work.insert(0, (0, "initial"))
    for turn, step in work:
        serial += 1
        changed, hits = project.edit(step, serial)
        expected = project.expected()
        if turn % 2 or not turn:
            order = list(builds)
            rng.shuffle(order)
            orders[step] = order
        else:
            order = list(reversed(orders[step]))
        case = dict(step=step, round=turn, revision=serial, sources=changed, expected=expected,
                    affected=len(hits), samples=[])
        record["trials"].append(case)
        for m in order:
            result = builds[m].execute(step, hits, expected, turn)
            case["samples"].append(result)
            print(turn, step, m, result["ms"], "ms", result["objects"], "obj",
                  result["cache_delta"], flush=True)
            tmp = args.output.with_name(args.output.name+".tmp")
            tmp.write_text(json.dumps(record, indent=2)+"\n")
            tmp.replace(args.output)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("output", type=Path)
    p.add_argument("--kind", choices=["qt", "scale"], default="qt")
    p.add_argument("--units", type=int, default=17)
    p.add_argument("--rounds", type=int, default=4)
    p.add_argument("--modes", nargs="+", choices=MODES, default=list(DEFAULT_MODES))
    p.add_argument("--steps", nargs="+", choices=STEPS, default=list(STEPS))
    p.add_argument("--batch", type=int, default=4)
    p.add_argument("--jobs", type=int, default=4)
    p.add_argument("--linker", choices=["mold", "system"], default="mold")
    p.add_argument("--no-plot", action="store_true", help="omit QCustomPlot for an independent Qt run")
    p.add_argument("--hash-objects", action="store_true",
                   help="record each object's SHA256 after Ninja stops, for same-build cache checks")
    p.add_argument("--config", choices=["Debug", "RelWithDebInfo", "Release"], default="Debug")
    args = p.parse_args()
    if args.jobs < 1 or args.rounds < 1 or args.batch < 2 or len(set(args.modes)) != len(args.modes):
        p.error("invalid jobs, rounds, batch size or duplicate modes")
    if (len(set(args.steps)) != len(args.steps) or "clean" in args.steps[1:] or
        "undo" in args.steps and (args.steps[0] == "undo" or args.steps[args.steps.index("undo")-1] != "local")):
        p.error("unique steps with clean first (if used) and undo immediately following local")
    with tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR", "/var/tmp"), prefix="edit-igcc-") as tmp:
        benchmark(Path(tmp), args)


if __name__ == "__main__":
    main()
