#!/usr/bin/env python3
"""Measure installed igcc, including forced cold and forced repeated builds."""
import argparse
from collections import Counter
from functools import partial
import hashlib
from pathlib import Path
import re
import shutil
import tempfile

from common import ROOT, measure, run, save, source, timed
from components import workloads


def project_objects(out):
    # The IPO check compiles foo.cpp and main.cpp at CMake configure time.
    # These survive ninja -t clean and are never rebuilt by the candidate.
    return [p for p in sorted((out / "CMakeFiles").rglob("*.o"))
            if any(x.endswith(".dir") for x in p.parts) and
            not any(x.startswith("_CMakeLTOTest-") for x in p.parts)]


def seed_lto_rules(text):
    """Give each LTO object its own deterministic seed in this disposable Ninja file."""
    rules = {}
    target = None
    output = []
    for line in text.splitlines(keepends=True):
        if line.startswith("build "):
            match = re.match(r"build ([^ :\n]+\.o): ", line)
            target = match[1] if match else None
        if target and line.startswith("  FLAGS = ") and re.search(r" -flto(?:=|\s)", line):
            if "-frandom-seed" in line or target in rules:
                raise ValueError("unexpected seed or duplicate object "+target)
            seed = hashlib.sha256(target.encode()).hexdigest()[:16]
            rules[target] = seed
            line = line.rstrip("\n")+" -frandom-seed=0x"+seed+"\n"
        output.append(line)
    if len(set(rules.values())) != len(rules):
        raise ValueError("LTO seed collision")
    return "".join(output), rules


def isolate(root, candidates):
    # Never expose headers or auxiliary programs from the GCC build tree.
    isolated = {}
    for i, (label, path) in enumerate(candidates):
        if label == "Debian" or label in isolated:
            raise ValueError("duplicate candidate: " + label)
        directory = root / f"candidate-{i}"
        directory.mkdir()
        for frontend in ("cc1", "cc1plus"):
            (directory / frontend).symlink_to((Path(path) / frontend).resolve(strict=True))
        server = run("g++", "-print-prog-name=g++-mapper-server", read=True)
        (directory / "g++-mapper-server").symlink_to(Path(server).resolve(strict=True))
        isolated[label] = str(directory)
    return isolated


def frontends(root, rounds, candidates, eigen=False):
    isolated = isolate(root, candidates)
    variants = {"Debian": {}}
    variants.update({k: {"COMPILER_PATH": v} for k, v in isolated.items()})
    if not candidates:
        variants["igcc"] = {"IGCC_CACHE": "0", "IGCC_LD": "system"}
    jobs = list(workloads())
    if eigen:
        for config, extra in (("debug", ["-O0", "-g"]), ("release", ["-O2"])):
            jobs.append(("Eigen " + config, ["g++", "-std=c++20", "-I/usr/include/eigen3",
                                            *extra, "-c", ROOT/"eigen.cpp"]))
    for name, command in jobs:
        cc, *flags = command
        output = root / "test.o"
        hashes = {k: set() for k in variants}
        def compile_one(label):
            driver = "i"+cc if not candidates and label == "igcc" else cc
            output.unlink(missing_ok=True)
            elapsed = timed(driver, *flags, "-o", output, env=variants[label])
            hashes[label].add(hashlib.sha256(output.read_bytes()).hexdigest())
            return elapsed
        cases = {k: partial(compile_one, k) for k in variants}
        result = measure("compile " + name, cases, rounds)
        result["object_sha256"] = {k: sorted(h) for k, h in hashes.items()}
        result["flags"] = [str(x) for x in flags]
        yield result
        if len(set.union(*hashes.values())) != 1:
            raise RuntimeError(f"{name}: differing object bytes, see result file")


def project(name, root, rounds, jobs, candidates=(), config="RelWithDebInfo", with_compiler=False,
            verify_controls=False):
    opts, target = {
        "zlib": (["-DZLIB_BUILD_EXAMPLES=ON"], "all"),
        "ninja-build": (["-DBUILD_TESTING=OFF"], "ninja"),
        "fmtlib": (["-DFMT_TEST=OFF", "-DFMT_DOC=OFF"], "fmt"),
    }[name]
    src = root / name
    shutil.copytree(source(name), src)
    if name == "zlib" and not (src / "win32/zlib1.rc").exists():
        # Debian's DFSG archive omits this Windows-only resource. Adapt only
        # the disposable copy, identically for both Linux builds.
        run("sed", "-i", r"/^ *win32\/zlib1\.rc /d", src / "CMakeLists.txt")
    build = root / ("build-" + name)
    cache = root / ("cache-" + name)
    common = {"CCACHE_DIR": str(cache)}
    tools = {"Debian": ("gcc", "g++"), "igcc": ("igcc", "ig++")}
    if candidates:
        del tools["igcc"]
    for label, (cc, cxx) in tools.items():
        out = build / label
        run("cmake", "-S", src, "-B", out, "-G", "Ninja", "-DCMAKE_BUILD_TYPE="+config,
            "-DCMAKE_C_COMPILER=/usr/bin/"+cc, "-DCMAKE_CXX_COMPILER=/usr/bin/"+cxx,
            *opts, env=common | {"IGCC_CACHE": "0"})

    def check(out):
        if name == "zlib":
            run("ctest", "--test-dir", out, "--no-tests=error", "--output-on-failure")
        elif name == "ninja-build":
            version = run(out / "ninja", "--version", read=True)
            if not version.startswith("1.12"):
                raise ValueError(version)
        else:
            # fmt 10 sets FMT_DEBUG_POSTFIX to "d" by default.
            archive = out / ("libfmtd.a" if config == "Debug" else "libfmt.a")
            run("ar", "t", archive)

    def clean(out):
        run("ninja", "-C", out, "-t", "clean")

    if candidates:
        # Same driver, build directory, paths in DWARF and linker for all.
        # No launcher or cache. Detect changes to any object in the target.
        out = build / "Debian"
        options = {"Debian": {}}
        options.update({k: {"COMPILER_PATH": v} for k, v in isolate(build, candidates).items()})
        expected = {}
        # Debian Ninja 1.12 enables IPO only in Release. With default seeds even
        # two stock GCC compilations have different .gnu.lto_* section names.
        # Never alter commands for measurements of the installed package.
        seeds = {}
        linked = {}
        if name == "ninja-build" and config == "Release":
            rules = out/"build.ninja"
            seeded, seeds = seed_lto_rules(rules.read_text())
            if not seeds:
                raise RuntimeError("expected the Release configuration to enable LTO")
            rules.write_text(seeded)
        def candidate_build(label):
            clean(out)
            env = options[label] | {"SOURCE_DATE_EPOCH": "1760000000"}
            elapsed = timed("ninja", "-C", out, "-j", str(jobs), target, env=env)
            check(out)
            digests = {str(p.relative_to(out)): hashlib.sha256(p.read_bytes()).hexdigest()
                       for p in project_objects(out)}
            if not digests:
                raise RuntimeError("no project objects")
            if seeds:
                if digests.keys() != seeds.keys() or rules.read_text() != seeded:
                    raise RuntimeError("LTO seed coverage changed")
                linked.setdefault(label, []).append(hashlib.sha256((out/"ninja").read_bytes()).hexdigest())
            if not expected:
                expected.update(digests)
            if digests != expected:
                differences = sorted(p for p in set(expected) | set(digests)
                                     if expected.get(p) != digests.get(p))
                raise RuntimeError(f"{label}: differing objects: {differences!r}")
            return elapsed
        cases = {k: partial(candidate_build, k) for k in options}
        result = measure("core " + name, cases, rounds)
        result.update(sources=source(name).name, config=config, ninja_jobs=jobs,
                      object_hashes=expected)
        if seeds:
            result.update(lto_seeds=seeds, linker_outputs=linked)
        return result

    def environment(mode):
        env = common.copy()
        if mode in ("compiler", "core"):
            env.update(IGCC_CACHE="0", IGCC_LD="system")
        if mode == "compiler":
            env["IGCC_PIPE"] = "0"
        return env

    def build_once(label, mode):
        out = build / label
        clean(out)
        if mode == "empty":
            shutil.rmtree(cache, ignore_errors=True)
            cache.mkdir()
        env = environment(mode)
        elapsed = timed("ninja", "-C", out, "-j", str(jobs), target, env=env)
        check(out)
        if mode == "empty":
            # The warm test has its own directory, independent of the order in each round.
            stats = run("ccache", "--print-stats", env=env, read=True)
            counters = dict(line.split() for line in stats.splitlines())
            if int(counters["cache_miss"]) == 0:
                raise RuntimeError("No cacheable compilation in empty run")
        return elapsed

    # Separate fixed, populated cache so a shuffled empty-cache trial cannot affect a hit.
    hot = root / ("hot-" + name)
    def warm():
        out = build / "igcc"
        clean(out)
        env = {"CCACHE_DIR": str(hot)}
        elapsed = timed("ninja", "-C", out, "-j", str(jobs), target, env=env)
        check(out)
        return elapsed

    cases = {"Debian": partial(build_once, "Debian", "stock")}
    if with_compiler:
        cases["igcc-compiler"] = partial(build_once, "igcc", "compiler")
    cases.update({"igcc-core": partial(build_once, "igcc", "core"),
                  "igcc-empty": partial(build_once, "igcc", "empty"),
                  "igcc-warm": warm})
    result = measure("rebuild " + name, cases, rounds)
    result["hot_stats"] = dict(line.split() for line in
        run("ccache", "--print-stats", env={"CCACHE_DIR": str(hot)}, read=True).splitlines())
    misses = int(result["hot_stats"]["cache_miss"])
    hits = int(result["hot_stats"]["direct_cache_hit"])
    if not misses or hits != misses * rounds:
        raise RuntimeError(f"Unexpected warm build: {misses} misses, {hits} direct hits")
    result["sources"] = source(name).name
    result["config"] = config
    result["objects"] = len(project_objects(build / "igcc"))
    result["ninja_jobs"] = jobs
    if verify_controls:
        # Separate builds after timing. Check both the actual Ninja commands
        # and the driver's decisions, independent of job completion order.
        out = build / "igcc"
        traces = {}
        for mode in ("compiler", "core"):
            clean(out)
            env = environment(mode) | {"IGCC_TRACE": "1"}
            lines = run("ninja", "-C", out, "-v", "-j", str(jobs), target,
                        env=env, read=True).splitlines()
            check(out)
            decisions = Counter(x for x in lines if x.startswith("igcc: driver="))
            commands = sorted(x.partition("] ")[2].replace(str(root), "$ROOT") for x in lines
                              if x.startswith("[") and "/usr/bin/ig" in x)
            if not commands or sum(decisions.values()) != len(commands):
                raise RuntimeError(f"{name}, {mode}: incomplete driver trace: {decisions}")
            traces[mode] = dict(invocations=len(commands), decisions=dict(decisions),
                                commands_sha256=hashlib.sha256("\n".join(commands).encode()).hexdigest())
        result["control_traces"] = traces
        print(name, "identical controls", traces["compiler"] == traces["core"], flush=True)
    return result


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("output")
    p.add_argument("--frontends", action="store_true")
    p.add_argument("--with-compiler", action="store_true",
                   help="add installed compiler with cache, linker selection and -pipe disabled")
    p.add_argument("--verify-controls", action="store_true",
                   help="trace two extra builds after timing to compare uncached controls")
    p.add_argument("--eigen", action="store_true", help="include Eigen in --frontends")
    p.add_argument("--candidate", action="append", default=[], help="name=/absolute/COMPILER_PATH")
    p.add_argument("--projects", nargs="*", choices=["zlib", "ninja-build", "fmtlib"])
    p.add_argument("--jobs", type=int, default=4)
    p.add_argument("--config", default="RelWithDebInfo",
                   choices=["Debug", "RelWithDebInfo", "Release", "MinSizeRel"])
    p.add_argument("--rounds", type=int, default=5)
    args = p.parse_args()
    if not args.frontends and not args.projects:
        p.error("Specify --frontends and/or --projects")
    if args.with_compiler and (not args.projects or args.candidate):
        p.error("--with-compiler requires installed compiler project tests")
    if args.verify_controls and not args.with_compiler:
        p.error("--verify-controls requires --with-compiler")
    candidates = [spec.split("=", 1) for spec in args.candidate]
    digests = {k: {name: hashlib.sha256((Path(d)/name).read_bytes()).hexdigest()
                   for name in ("cc1", "cc1plus")} for k, d in candidates}
    trials = []
    with tempfile.TemporaryDirectory(dir="/var/tmp", prefix="bench-igcc-") as tmp:
        root = Path(tmp)
        if args.frontends:
            for result in frontends(root, args.rounds, candidates, args.eigen):
                trials.append(result)
                save(args.output, trials, candidate_sha256=digests)
        for name in args.projects or []:
            trials.append(project(name, root, args.rounds, args.jobs, candidates, args.config,
                                  args.with_compiler, args.verify_controls))
            save(args.output, trials, candidate_sha256=digests)
