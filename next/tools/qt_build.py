#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Run a pinned Qt 6.8.2 CMake build with GCC 16, igcc or Clang 23 in an isolated directory."""
from argparse import ArgumentParser
from math import isfinite
from hashlib import file_digest, sha256
import json
import os
from pathlib import Path
import platform
import re
from subprocess import run
import sys

ROOT = Path(__file__).resolve().parents[2]
BENCH = ROOT/"bench/github"
sys.path.insert(0, str(BENCH))
import check

require = check.require
LINKER = "mold 3.0.0"
SPIRV = Path("src/qtshadertools/src/3rdparty/glslang/SPIRV/SpvBuilder.h")
BEFORE = "b6d76de8ee16362abb6bd3cb9e49e5d8c01dc0ada3936005563b83ae37ca18b6"
AFTER = "d15a2b2d903d5062d76e157967222b7065a58f90c356b5f6c756e2dee8fd2a7e"


def prepare():
    """Explicit opt-in on the pinned, disposable Qt copy, before any timed build."""
    require(os.geteuid() and SPIRV.resolve() == Path.cwd()/SPIRV and SPIRV.stat().st_nlink == 1
            and not any(Path.cwd().glob("real-*")), "use a fresh, extracted Qt source tree")
    require(sha(SPIRV) == BEFORE, "not the expected glslang header")
    patched = SPIRV.read_bytes().replace(b"#include <algorithm>\n",
                                         b"#include <algorithm>\n#include <cstdint>\n", 1)
    require(sha256(patched).hexdigest() == AFTER, "unexpected glslang edit")
    SPIRV.write_bytes(patched)
    print(SPIRV, sha(SPIRV))


def sha(file):
    with Path(file).open("rb") as f:
        return file_digest(f, "sha256").hexdigest()


def inputs(toolchains, driver, jobs):
    root = toolchains.resolve(strict=True)
    require(platform.machine() == "x86_64" and not re.search(r"\s", str(root)), "use an amd64 build root")
    cpp = root/"new16/usr/bin"
    clang = root/"llvm/usr/bin"
    triple = "x86_64-linux-gnu"
    mold = root/"mold/usr"
    shared = root/"shared"
    lib = root/"new16/usr/lib"/triple
    shared.mkdir(exist_ok=True)
    if not (shared/"libstdc++.so").exists():
        (shared/"libstdc++.so").symlink_to(lib/"libstdc++.so.6")
    require((shared/"libstdc++.so").samefile(lib/"libstdc++.so.6"), "runtime")
    cc, cxx, family, version = {
        "gcc": (cpp/"gcc-16", cpp/"g++-16", "GNU", "16.2.0"),
        "igcc": (Path("/usr/bin/igcc"), Path("/usr/bin/ig++"), "GNU", "16.2.0"),
        "clang": (clang/"clang-23", clang/"clang++-23", "Clang", "23.1.8"),
    }[driver]
    env = dict(HOME=os.environ["HOME"], USER=os.environ.get("USER", "builder"),
               PATH="/usr/bin:/bin", LC_ALL="C", QT_QPA_PLATFORM="offscreen",
               SOURCE_DATE_EPOCH="1735689600", PYTHONDONTWRITEBYTECODE="1",
               LD_LIBRARY_PATH=":".join(str(x) for x in (lib, mold/"lib"/triple, root/"llvm/usr/lib"/triple)),
               LDFLAGS=f"-L{shared} -B{mold}/bin/", IGCC_BENCH_CC=str(cc), IGCC_BENCH_CXX=str(cxx),
               IGCC_CACHE="0", IGCC_PIPE="0", CCACHE_DISABLE="1", JOBS=str(jobs))

    def get(*cmd):
        return run(cmd, check=True, capture_output=True, text=True, env=env).stdout.strip()

    linker = get(mold/"bin/ld.mold", "--version").splitlines()[0]
    require(linker.startswith(LINKER+" "), "mold")
    identity = dict(driver=driver, version=version, cc=sha(cc), cxx=sha(cxx), compiler_id=family,
                    linker=linker, mold=sha(mold/"bin/ld.mold"), libstdcpp=sha(lib/"libstdc++.so.6"))
    for tool, frontend in ((cc, "cc1"), (cxx, "cc1plus")):
        if family == "GNU":
            require(get(tool, "-dumpfullversion") == version, (tool, version))
            identity[frontend] = sha(get(tool, "-print-prog-name="+frontend))
        else:
            require("clang version "+version in get(tool, "--version"), version)
    return env, (str(cc), str(cxx), family, version), identity


def save(path, data):
    with path.open("x") as output:
        output.write(json.dumps(data, sort_keys=True, indent=2)+"\n")


def build(args):
    require(os.geteuid() != 0 and (Path("src")/"qtbase/CMakeLists.txt").is_file(), "use the extracted Qt tree")
    folder = Path("results")
    folder.mkdir(exist_ok=True)
    label = "real-"+args.driver
    env, compiler, identity = inputs(args.tools, args.driver, args.jobs)
    header = dict(schema=1, system=platform.machine(), project="Qt 6.8.2", package=identity,
                  sources=sha(BENCH/"sources.json"), jobs=args.jobs, target=args.target,
                  pch=False, unity=False, cache=False, mode="Debug")
    if args.target == "all":
        require(sha(SPIRV) == AFTER, "run prepare before configuring the full Qt build")
        header["glslang"] = AFTER
    configure = folder/(label+"-plan.json")
    command = ["bash", BENCH/"run.sh", "real", args.driver]
    if args.action == "configure":
        run([*command, "configure"], check=True, env=env)
    plan, counts, database = check.plan(Path.cwd(), "real", args.driver, compiler=compiler)
    require(counts["commands"] > 8000, "unexpected CMake configuration")
    header.update(plan=counts, database=database)
    if args.action == "configure":
        save(configure, header)
        print("configured", label, len(plan), "commands", counts["normalized_sha256"])
        return
    require(json.loads(configure.read_text()) == header, "configuration changed")
    if args.action in ("tests", "edits"):
        require(args.target == "all", "requires the full build")
        if args.action == "edits":
            require(args.jobs == 10 and args.driver == "gcc", "the edit replay uses both GNU builds at -j10")
            compare([folder/f"real-{d}-summary.json" for d in ("gcc", "igcc")])
            # Both trees see the same runtime and linker environment.
            run([sys.executable, "-B", BENCH/"edits.py", "real", folder/"edits", "--rounds", "4"],
                env=env, check=True)
        else:
            run(["bash", BENCH/"test_qt.sh", args.driver, folder/(label+"-tests")], env=env, check=True)
        return
    if args.action == "build":
        require(not any((Path(label)/obj).exists() for obj in plan), "need a clean CMake tree")
        run([*command, "build", args.target], env=env, check=True)
    # Qt tests compiler capabilities in a separate config.tests project.
    # This one probe runs before timing, even with BUILD_WITH_PCH=OFF.
    suffix = "pch" if identity["compiler_id"] == "Clang" else "gch"
    probe_dir = Path(label)/"config.tests/precompile_header/CMakeFiles/precompile_header.dir"
    probe = probe_dir/f"cmake_pch.hxx.{suffix}"
    for pattern in ("*.gch", "*.pch"):
        for file in Path(label).rglob(pattern):
            require(file == probe and file.is_file() and not file.is_symlink(), f"unexpected PCH: {file}")
    plan_again, counts_again, _ = check.plan(Path.cwd(), "real", args.driver, compiler=compiler)
    require(plan_again == plan and counts == counts_again, "plan changed")
    compiled = []
    lines = (folder/f"{label}.ninja_log").read_text().splitlines()
    for line in lines[1:]:
        output = line.split("\t")[3]
        require(not output.endswith((".gch", ".pch")), f"timed PCH: {output}")
        if output.endswith(".o"):
            compiled.append(output)
    require(len(compiled) == len(set(compiled)) and plan.keys() >= set(compiled), "objects")
    require(len(compiled) == len(plan) if args.target == "all" else len(compiled) >= 300, "target size")
    files = {k: plan[k] for k in sorted(compiled)}
    timing = check.timing(folder, label, files, jobs=args.jobs, target=args.target)
    messages, warnings = check.diagnostics(folder, label)
    header.update(diagnostics=messages,
                  warning_set=sha256(json.dumps(warnings, sort_keys=True).encode()).hexdigest())
    require(messages["cxx"] + messages["c"] == len(compiled), "build output")
    library = Path(label)/"qtbase/lib/libQt6Core.so.6"
    elf = run(["readelf", "-p", ".comment", library], env=env, capture_output=True,
              check=True, text=True).stdout
    require(LINKER+" " in elf, "unexpected linker in QtCore")
    libs = run(["ldd", library], capture_output=True, check=True, env=env, text=True).stdout
    require("not found" not in libs and "libstdc++.so.6" in libs, "runtime link")
    executed = sha256(json.dumps(files, sort_keys=True).encode()).hexdigest()
    header.update(timing=timing, flags=executed, objects=dict(C=messages["c"], CXX=messages["cxx"]),
                  link_steps=messages["link_steps"], core_sha256=sha(library), linked_with=LINKER)
    for f in ("-build.time", ".ninja_log", "-build.log"):
        header.setdefault("logs", {})[f] = sha(folder/(label+f))
    save(folder/f"{label}-summary.json", header)
    print(label, len(files), "objects", timing["seconds"], "seconds", executed)


def compare(paths):
    docs = [json.loads(p.read_text()) for p in paths]
    ids = [d["package"]["driver"] for d in docs]
    require(len(ids) == len(set(ids)) and {"gcc", "igcc"} <= set(ids) <= {"gcc", "igcc", "clang"},
            "expected one GNU pair and optionally one Clang result")
    require(len({"timing" in doc for doc in docs}) == 1, "mixed plans and completed builds")
    base = docs[ids.index("gcc")]
    for d in docs:
        require(d["schema"] == 1 and d["sources"] == sha(BENCH/"sources.json")
                and d["project"] == "Qt 6.8.2" and d["mode"] == "Debug"
                and all(d[k] is False for k in ("pch", "unity", "cache")), "workload")
        require(all(d[k] == base[k] for k in ("target", "jobs", "system", "mode", "project")), "configuration")
        ident = d["package"]
        clang = ident["driver"] == "clang"
        require((ident["compiler_id"], ident["version"]) ==
                (("Clang", "23.1.8") if clang else ("GNU", "16.2.0")), "compiler")
        if d["target"] == "all":
            require(d.get("glslang") == AFTER, "glslang source")
        plan = d["plan"]
        require(d["system"] == "x86_64" and d["target"] in ("Core", "all") and 1 <= d["jobs"] <= 40
                and plan["commands"] > 8000 and 0 < plan["distinct_files"] <= plan["commands"]
                and all(sum(plan[k].values()) == plan["commands"]
                        and all(type(n) is int and n >= 0 for n in plan[k].values())
                        for k in ("languages", "classes", "modules", "optimization")), "invalid plan")
        require(all(re.fullmatch("[a-f0-9]{64}", h) for h in (plan["normalized_sha256"], d["database"])),
                "configuration digests")
        keys = ["cc", "cxx", "libstdcpp", "mold"] + ([] if clang else ["cc1", "cc1plus"])
        require(all(re.fullmatch("[a-f0-9]{64}", ident[k]) for k in keys), "compiler digests")
        if ident["driver"] == "igcc":
            require(ident["cc1plus"] != base["package"]["cc1plus"], "same front end on both sides")
        require(ident["linker"].startswith(LINKER+" ") and all(ident[k] == base["package"][k]
                for k in ("mold", "libstdcpp")), "linker or runtime")
        if not clang:
            require(plan == base["plan"], "different GNU command sets")
        if "timing" in base:
            require(d["linked_with"] == LINKER and d["objects"] == base["objects"]
                    and d["timing"]["seconds"] > 0
                    and d["timing"]["object_count"] == sum(d["objects"].values()), "build results")
            timing = d["timing"]
            count = timing["object_count"]
            require(set(d["logs"]) == {"-build.time", "-build.log", ".ninja_log"}
                    and all(re.fullmatch("[a-f0-9]{64}", h) for h in
                            (d["flags"], d["core_sha256"], d["warning_set"], *d["logs"].values())),
                    "missing build digests")
            require(len(timing["slowest"]) == 10 and
                    all(0 <= ms <= timing["last_edge_ms"] and path.endswith(".o")
                        and not Path(path).is_absolute() and ".." not in Path(path).parts
                        for ms, path in timing["slowest"]), "invalid object timing")
            require(isfinite(timing["seconds"]) and 300 <= count <= plan["commands"] and
                    abs(timing["last_edge_ms"]/1000 - timing["seconds"]) < 5, "incomplete Ninja log")
            require(d["objects"] == {"C": d["diagnostics"]["c"], "CXX": d["diagnostics"]["cxx"]}
                    and d["link_steps"] == d["diagnostics"]["link_steps"] > 0, "build log")
            if d["target"] == "all":
                require(count == plan["commands"] and d["flags"] == plan["normalized_sha256"]
                        and plan["languages"] == {"C": d["objects"]["C"], "C++": d["objects"]["CXX"]},
                        "incomplete full build")
            if not clang:
                require(d["flags"] == base["flags"], "different executed commands")
            print(ident["driver"], d["target"], d["objects"], d["timing"]["seconds"],
                  round(base["timing"]["seconds"]/d["timing"]["seconds"], 4))
        else:
            print(ident["driver"], d["plan"]["commands"], "configured")


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("action", choices=("prepare", "configure", "build", "collect", "edits", "tests", "verify"))
    p.add_argument("paths", type=Path, nargs="*")
    p.add_argument("--tools", type=Path)
    p.add_argument("--driver", choices=("gcc", "igcc", "clang"))
    p.add_argument("--jobs", type=int, choices=range(1, 41), default=10)
    p.add_argument("--target", choices=("Core", "all"), default="all")
    args = p.parse_args()
    if args.action == "prepare":
        if args.paths or args.tools or args.driver:
            p.error("run prepare in the fresh source tree without arguments")
        prepare()
    elif args.action == "verify":
        compare(args.paths)
    elif not args.tools or not args.driver or args.paths:
        p.error("supply --tools and --driver for a build in the extracted root")
    else:
        build(args)
