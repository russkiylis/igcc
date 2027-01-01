#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Time complete, fresh Ninja builds of the 47-object Qt Creator fixture."""
from argparse import ArgumentParser
from collections import Counter
from contextlib import chdir
from copy import copy
import json
import os
from pathlib import Path
import resource
import shlex
import shutil
from statistics import median
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic_ns

from stage import DRIVER, SIDES, digest, need, query, variant_of, verify

REGIONS = Path(__file__).resolve().parents[1] / "regions"
sys.path[:0] = [str(REGIONS / "featureninja"), str(REGIONS / "featureimpact/native")]
import ninja_graph as g
import members

# From igcc_0.5.0~exp2_amd64.deb. The installed driver is the packaged g++ itself.
EXP2 = {"cxx": "2e62b9ecc46f9b11defb5c8aa32aaa11ddfef058d840f1ff02c6532a78bbd3c9",
        "cc1plus": "ab9964d15bd4456932677cda84ece4db71acb7e898d151610fdbc2aab0d1413c"}


def selected(a):
    drivers, kit = verify(a.kit)
    active = dict(kit)
    if a.installed:
        drivers["base"] = DRIVER
        exe = Path(query(DRIVER, "-print-prog-name=cc1plus")).resolve(strict=True)
        active["base"] = {"cxx": digest(DRIVER), "cc1plus": digest(exe, elf=True)}
        need(active["base"] == EXP2, "expected installed igcc 0.5.0~exp2 amd64")
    return drivers, kit, active


def configure(test, sources, fixture):
    """No compiler launcher, no cache variables and no flags from the shell."""
    inputs = "\n  ".join(map(g.safe, sources))
    flags = " ".join(map(g.safe, test.flags))
    probe = g.safe(g.PROBE.resolve())
    project = f'''cmake_minimum_required(VERSION 3.20)
project(leafpilot LANGUAGES CXX)
if(NOT CMAKE_CXX_COMPILER_ID STREQUAL "GNU" OR
   NOT CMAKE_CXX_COMPILER_VERSION VERSION_EQUAL "16.2.0" OR
   CMAKE_CXX_COMPILER_LAUNCHER)
  message(FATAL_ERROR "Expected native GCC 16.2.0 without compiler launcher")
endif()
add_library(commands STATIC
  {inputs})
target_compile_options(commands PRIVATE {flags})
set_source_files_properties({probe} PROPERTIES EXTERNAL_OBJECT TRUE)
add_executable(app {probe})
set_property(TARGET app PROPERTY LINKER_LANGUAGE CXX)
target_link_libraries(app PRIVATE -Wl,--whole-archive commands -Wl,--no-whole-archive Qt6Gui Qt6Core)
target_link_options(app PRIVATE -fuse-ld=mold)
'''
    cmake = fixture / "CMakeLists.txt"
    if not cmake.exists():
        fixture.mkdir()
        cmake.write_text(project)
    need(cmake.read_text() == project, "changed CMake fixture")
    g.run(test.tool.env, ["cmake", "-G", "Ninja", "-S", fixture, "-B", Path.cwd(),
                          "-DCMAKE_CXX_COMPILER=" + g.safe(test.tool.ref),
                          "-DCMAKE_EXPORT_COMPILE_COMMANDS=ON", "-DCMAKE_CXX_FLAGS="])


class Plan(g.Plan):
    def __init__(self, test, sources):
        # Reuse the fixture's depfile and edge checks with the driver directly.
        g.j.Plan.__init__(self, test)
        self.outputs = {}
        for row in json.loads(g.read(g.DB)[0]):
            src = Path(row["file"])
            args = shlex.split(row["command"])
            target = Path(args[-3])
            need(row["directory"] == str(Path.cwd()) and src in sources and src not in self.outputs
                 and g.routes.OBJECT.fullmatch(str(target)) and target.name == src.name + ".o"
                 and ".." not in target.parts
                 and Path(row.get("output", target)).absolute() == target.absolute()
                 and args == [str(self.tool.ref), *self.flags, "-o", str(target), "-c", str(src)],
                 "unexpected compiler invocation")
            self.outputs[src] = target
        need(len(set(self.outputs.values())) == len(sources) == len(self.outputs), "partial graph")
        commands = g.run(self.tool.env, ["ninja", "-t", "commands", "app"]).decode().splitlines()
        expected = Counter(tuple(self.command(src, False)) for src in sources)
        actual = Counter(tuple(shlex.split(s)) for s in commands if s.startswith(str(self.tool.ref) + " "))
        need(actual == expected and len(commands) == len(sources) + 2, "different Ninja edges")


def cpu():
    r = resource.getrusage(resource.RUSAGE_CHILDREN)
    return round((r.ru_utime + r.ru_stime) * 1e9)


def timed(plan, jobs):
    cmd = ["ninja", "--quiet", "-j", str(jobs), "-d", "keepdepfile", "app"]
    used = cpu()
    start = monotonic_ns()
    result = subprocess.run(cmd, env=plan.tool.env, capture_output=True,
                            stdin=subprocess.DEVNULL, timeout=900)
    elapsed = monotonic_ns() - start
    consumed = cpu() - used
    need(not result.returncode, "Ninja build failed")
    need(not result.stdout and not result.stderr, "unexpected Ninja diagnostics")
    return {"wall_ns": elapsed, "cpu_ns": consumed}


def diagnose(a, plan, name, reference):
    """On failure only, compare an ordinary driver, a fresh -B and both kit images."""
    for src, obj in plan.outputs.items():
        paths = (obj, g.depfile(obj))
        if name not in {path.name for path in paths}:
            continue
        expected = [digest(reference / path.name) for path in paths]
        row = {}
        with TemporaryDirectory(dir=a.work) as folder:
            exe = Path(query(DRIVER, "-print-prog-name=cc1plus")).resolve(strict=True)
            (Path(folder) / "cc1plus").symlink_to(exe)
            for label, command in (
                    ("installed", [DRIVER]), ("installed_B", [DRIVER, "-B" + folder + "/"]),
                    ("kit_base", [a.kit / "base/bin/ig++"]), ("kit_trial", [a.kit / "leaf/bin/ig++"])):
                for path in paths:
                    path.unlink(missing_ok=True)
                g.j.linked.command(plan.tool.env, [*command, *plan.command(src, False)[1:]])
                row[label] = [digest(p) == want for p, want in zip(paths, expected, strict=True)]
        print(json.dumps({"object_depfile_equal_to_reference": row}), flush=True)
        return


def build(a, base, driver, sources, reference, save):
    test = copy(base)
    test.tool = copy(base.tool)
    test.tool.ref = driver
    tree = a.work / "tree"
    tree.mkdir()
    with chdir(tree):
        g.j.linked.command(test.tool.env, [driver, *test.flags, "-c", a.work / "probe.cpp",
                                         "-o", g.PROBE])
        probe = g.digest(g.read(g.PROBE)[0])
        configure(test, sources, a.work / "fixture")
        plan = Plan(test, sources)
        times = timed(plan, a.jobs)
        log = g.check_edges(plan, b"")
        try:
            products = g.verify_files(plan, sources, reference, save=save)
        except ValueError as exc:
            failure = exc.args[0] if exc.args else None
            if not save and isinstance(failure, tuple) and failure[:1] == ("mismatched output",):
                diagnose(a, plan, failure[1], reference)
            raise
        objects = ((plan.outputs[s].name.encode(), g.read(plan.outputs[s], 512 << 20)[0])
                   for s in sources)
        count = members.match(g.read(g.ARCHIVE, 512 << 20)[0], objects)
        need(count == len(sources), "archive does not contain all objects")
        g.check_noop(plan, a.jobs, log)
    shutil.rmtree(tree)
    return times, g.digest(g.canonical([probe, products]))


def study(a, drivers, kit, hashes, *, select=selected, variant=variant_of):
    with chdir(a.work):
        base, sources, ctx = g.j.configure(a)
    need(ctx["kind"] == "object" and not ctx["skipped"] and len(sources) == 47,
         "need all 47 native sources")
    for side, label in zip(SIDES, ("base_cc1plus", "trace_cc1plus"), strict=True):
        need(ctx["images"][label] == hashes[side]["cc1plus"] and
             ctx["images"][label.removesuffix("_cc1plus")] == digest(drivers[side]),
             "changed driver or frontend")
    base.flags = tuple("-O" + a.opt if f == "-O0" else f for f in base.flags)
    need(base.flags[:3] == ("-std=gnu++20", "-O" + a.opt, "-g"), "unexpected compiler flags")
    (a.work / "probe.cpp").write_bytes(g.j.linked.MAIN)
    ref = a.work / "reference"
    ref.mkdir()
    rows, baseline = [], None
    for pair in range(a.pairs):
        order = SIDES if pair % 2 == 0 else SIDES[::-1]
        row = {"order": list(order)}
        for side in order:
            times, signature = build(a, base, drivers[side], sources, ref, baseline is None)
            if baseline is None:
                baseline = signature
            need(signature == baseline, "changed probe or graph")
            row[side] = times
            print(json.dumps({"pair": pair + 1, "side": side, **times}), flush=True)
        rows.append(row)
    with chdir(a.work):
        need(g.j.configure(a)[2] == ctx and select(a) == (drivers, kit, hashes), "changed inputs")
    ratio = {key: median(r["base"][key] / r["leaf"][key] for r in rows)
             for key in ("wall_ns", "cpu_ns")}
    return dict(schema=1, variant=variant(kit), pairs=rows, jobs=a.jobs,
                control="igcc-0.5.0~exp2" if a.installed else "matched",
                flags=base.flags[:3], units=len(sources),
                drivers={side: digest(driver) for side, driver in drivers.items()},
                median_base_over_leaf=ratio, inputs=g.digest(g.canonical(ctx["sources"])),
                outputs=baseline, compilers=hashes)


def main(a, *, select=selected, variant=variant_of):
    os.umask(0o077)
    for k in ("kit", "source", "private", "autogen"):
        setattr(a, k, getattr(a, k).resolve(strict=True))
    drivers, kit, hashes = select(a)
    a.control, a.trace = drivers["base"], drivers["leaf"]
    a.mkspec, a.sysroot, a.frozen = None, None, True
    a.output = a.output.absolute()
    need(all(not a.output.resolve().is_relative_to(path) for path in
             (a.kit, a.source, a.private, a.autogen)), "choose a separate output directory")
    a.output.mkdir()
    with TemporaryDirectory(dir=a.output) as tmp:
        a.work = Path(tmp).resolve() / "work"
        g.safe(a.work)
        g.j.native.prepare(a)
        report = study(a, drivers, kit, hashes, select=select, variant=variant)
    with (a.output / "result.json").open("x") as out:
        json.dump(report, out, indent=2)
        out.write("\n")
    print(json.dumps(report["median_base_over_leaf"]))


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    for key in ("kit", "source", "private", "autogen", "output"):
        cli.add_argument(key, type=Path)
    cli.add_argument("--opt", choices=("0", "2"), default="0")
    cli.add_argument("--installed", action="store_true",
                     help="use the installed exp2 g++ directly as the control")
    cli.add_argument("--jobs", type=int, choices=range(1, 13), default=4)
    cli.add_argument("--pairs", type=int, choices=range(1, 13), default=2)
    try:
        main(cli.parse_args())
    except Exception as error:
        # No raw commands, paths or compiler diagnostics in the progress stream.
        tb = error.__traceback__
        while tb.tb_next:
            tb = tb.tb_next
        print("Qt pilot failed", type(error).__name__, Path(tb.tb_frame.f_code.co_filename).name,
              tb.tb_lineno, file=sys.stderr)
        raise SystemExit(1) from None
