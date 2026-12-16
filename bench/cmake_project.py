#!/usr/bin/env python3
"""Compare installed igcc with GCC on a local CMake project in fresh private trees."""
import argparse
from functools import partial
import json
from pathlib import Path
import re
import shutil
import tempfile

from common import measure, run, save, timed


def number(value):
    n = int(value)
    if n < 1:
        raise argparse.ArgumentTypeError("expected a positive integer")
    return n


def linked_targets(out):
    """Use CMake's list of targets. Compiler probes in CMakeFiles don't count."""
    reply = out / ".cmake/api/v1/reply"
    model, = reply.glob("codemodel-v2-*.json")
    config, = json.loads(model.read_text())["configurations"]
    products = {}
    for entry in config["targets"]:
        data = json.loads((reply / entry["jsonFile"]).read_text())
        if (data["type"] not in ("EXECUTABLE", "SHARED_LIBRARY", "MODULE_LIBRARY")
                or data.get("link", {}).get("language") not in ("C", "CXX")):
            continue
        for artifact in data.get("artifacts", []):
            path = (out / artifact["path"]).resolve()
            if path.is_relative_to(out) and path.is_file():
                comment = run("readelf", "-p", ".comment", path, read=True)
                products[data["name"]] = bool(re.search(r"\]\s+mold \d", comment))
                break
    if not products:
        raise RuntimeError("--compare-mold needs a linked C/C++ executable or shared "
                           "library in the build directory, not just static archives")
    return products


def compare(root, args):
    bare = {"IGCC_CACHE": "0", "IGCC_LD": "system", "IGCC_PIPE": "0"}
    profiles = {
        "GCC": ("gcc", "g++", {}),
        "igcc-compiler": ("igcc", "ig++", bare),
        "igcc-empty": ("igcc", "ig++", {}),
        "igcc-warm": ("igcc", "ig++", {}),
    }
    if args.compare_mold:
        profiles["gcc-mold"] = ("gcc", "g++", {})
        profiles["igcc-compiler-mold"] = ("igcc", "ig++", bare)
    products = {}
    counts = {name: [] for name in profiles}
    langs = set()

    def build(name):
        cc, cxx, options = profiles[name]
        cache, out = root / ("cache-" + name), root / "build"
        # Same paths in debug data for every variant. Only delete disposable
        # trees created under this invocation's own TemporaryDirectory.
        for directory in [out] + ([] if name == "igcc-warm" else [cache]):
            if directory.exists():
                shutil.rmtree(directory)
        cache.mkdir(exist_ok=True)
        env = {"CCACHE_DIR": str(cache), **options}
        flags = ["-D" + value for value in args.define]
        if args.compare_mold:
            query = out / ".cmake/api/v1/query"
            query.mkdir(parents=True)
            (query / "codemodel-v2").touch()
            if name.endswith("-mold"):
                flags.append("-DCMAKE_LINKER_TYPE=MOLD")
        run("cmake", "-S", args.project, "-B", out, "-G", "Ninja", *flags,
            "-DCMAKE_BUILD_TYPE=" + args.config, "-DCMAKE_EXPORT_COMPILE_COMMANDS=ON",
            "-DCMAKE_C_COMPILER=/usr/bin/" + cc, "-DCMAKE_CXX_COMPILER=/usr/bin/" + cxx,
            "-DCMAKE_C_COMPILER_LAUNCHER=", "-DCMAKE_CXX_COMPILER_LAUNCHER=",
            env=env | {"CCACHE_DISABLE": "1"}, read=True)
        files = list((out / "CMakeFiles").glob("*/CMake*Compiler.cmake"))
        found = set()
        for lang, compiler in (("C", cc), ("CXX", cxx)):
            for file in files:
                if file.name != f"CMake{lang}Compiler.cmake":
                    continue
                data = file.read_text()
                if (f'set(CMAKE_{lang}_COMPILER "/usr/bin/{compiler}")' not in data
                        or f'set(CMAKE_{lang}_COMPILER_ID "GNU")' not in data):
                    raise RuntimeError("CMake changed the requested compiler: " + lang)
                found.add(lang)
        if not found or (langs and found != langs):
            raise RuntimeError("inconsistent C or C++ configuration")
        langs.update(found)
        run("ccache", "--zero-stats", env=env)
        targets = [args.target] if args.target else []
        elapsed = timed("ninja", "-C", out, "-j", str(args.jobs), *targets, env=env, read=True)
        if args.compare_mold:
            observed = linked_targets(out)
            if name.endswith("-mold") and not all(observed.values()):
                raise RuntimeError(f"{name}: expected mold in .comment of every target: {observed}")
            if name in ("GCC", "igcc-compiler") and any(observed.values()):
                raise RuntimeError(f"{name}: mold already active in the baseline: {observed}")
            previous = products.setdefault(name, observed)
            if observed.keys() != products["GCC"].keys() or previous != observed:
                raise RuntimeError(f"{name}: different output targets or unstable linker choice")
        stats = dict(line.split() for line in run(
            "ccache", "--print-stats", env=env, read=True).splitlines())
        counts[name].append({k: int(stats[k]) for k in
                             ("direct_cache_hit", "preprocessed_cache_hit", "cache_miss")})
        if args.test:
            run("ctest", "--test-dir", out, "--no-tests=error", "--output-on-failure",
                read=True, env=env)
        return elapsed

    result = measure("clean " + args.project.name,
                     {k: partial(build, k) for k in profiles}, args.rounds)
    result.update(cache_stats={k: v[1:] for k, v in counts.items()},
                  config=args.config, ninja_jobs=args.jobs, target=args.target or "default",
                  ctest=args.test, languages=sorted(langs))
    if products:
        result["mold_targets"] = products
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("project", type=Path)
    p.add_argument("output", type=Path, help="JSON file with all timings and cache counters")
    p.add_argument("--rounds", type=number, default=3)
    p.add_argument("-j", "--jobs", type=number, default=4)
    p.add_argument("--target")
    p.add_argument("--config", default="Release")
    p.add_argument("-D", "--define", action="append", default=[], metavar="NAME=VALUE")
    p.add_argument("--test", action="store_true", help="run CTest outside the timed region")
    p.add_argument("--compare-mold", action="store_true",
                   help="also benchmark GCC and uncached igcc with CMake MOLD, verify ELF output")
    args = p.parse_args()
    args.project = args.project.resolve(strict=True)
    if not (args.project / "CMakeLists.txt").is_file():
        p.error("no CMakeLists.txt in the source directory")
    if args.compare_mold and any(x.split("=", 1)[0].split(":")[0] == "CMAKE_LINKER_TYPE"
                                 for x in args.define):
        p.error("--compare-mold sets CMAKE_LINKER_TYPE for the two additional variants")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="igcc-compare-", dir="/var/tmp") as tmp:
        result = compare(Path(tmp), args)
        save(args.output, [result])
    print("Медиана времени сборки, секунды")
    for key, ms in result["median_ms"].items():
        print(f"{key:<19} {ms / 1000:>9.3f}  {result['speedup'][key]:>7.2f}x")
    if args.compare_mold:
        times = result["median_ms"]
        delta = 100 * (times["igcc-compiler-mold"] / times["gcc-mold"] - 1)
        print(f"Изменение времени с одним и тем же mold, без кеша и авто -pipe  {delta:+.2f}%")
    warm = result["cache_stats"]["igcc-warm"]
    hits = sum(x["direct_cache_hit"] + x["preprocessed_cache_hit"] for x in warm)
    print("Попаданий при сборках с заполненным кешем", hits)
    print("Результаты сохранены в", args.output)


if __name__ == "__main__":
    main()
