#!/usr/bin/env python3
"""Exercise the distributed pilot on Qt with a CTest oracle after each build."""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/"bench/edit"))
from fixture import Project

PILOT = "9fcc64f260e2e8caad05025b6adffb126526566bba60e653ce2b077580dd61db"
STEPS = ("clean", "clean", "local", "undo", "idle", "spread", "private", "public")
SCENARIOS = ("clean", "clean", "new", "known", "idle", "new", "new", "new")
OBJECTS = (18, 18, 1, 1, 0, 4, 4, 16)
ORACLE = """
file(READ "${CMAKE_CURRENT_LIST_DIR}/expected.txt" expected)
execute_process(COMMAND "${APP}" RESULT_VARIABLE rc OUTPUT_VARIABLE got
                OUTPUT_STRIP_TRAILING_WHITESPACE TIMEOUT 20)
if(NOT rc STREQUAL "0" OR NOT got STREQUAL expected)
  message(FATAL_ERROR "Unexpected Qt result ${rc} ${got} vs ${expected}")
endif()
"""


def require(test, explanation):
    if not test:
        raise ValueError(explanation)


def plan(rounds):
    require(rounds in (1, 2, 4), "expected one, two or four header rounds")
    steps = list(zip(STEPS, SCENARIOS, OBJECTS, strict=True))
    # Each consecutive pair of rounds tries each editing pattern in both orders.
    for i in range(1, rounds):
        steps.extend(steps[6:8][::-1] if i % 2 else steps[6:8])
    return steps


def validate(report, header_rounds=1):
    require(report["schema"] == 2 and report["ctest"] and report["linker"] == "mold" and
            report["config"] == "Debug" and report["gcc_cache"] and report["igcc_cache"] and
            report["pch"] == "disabled" and not report["unity_allowed"] and
            not report["igcc_overrides"], "invalid benchmark conditions")
    require(report["versions"]["package"] == "0.4.0" and report["jobs"] > 0
            and report["languages"] == ["CXX"], "unexpected package or language")
    for index, ((step, expected, objects), line) in enumerate(zip(
            plan(header_rounds), report["pairs"], strict=True)):
        require(line["first"] == ("gcc" if index % 2 == 0 else "igcc"), "order not reversed")
        require(line["kind"] == {"clean": "none", "idle": "none", "undo": "local"}.get(step, step),
                "wrong kind: "+step)
        require(line["scenario"] == expected and line["same_commands"] and line["comparable"],
                "lost equivalence or wrong scenario: "+step)
        for side in ["gcc", "igcc"]:
            item = line[side]
            require(item["objects"] == objects and not item["pch"] and item["unity_units"] == 0
                    and item["elf_mold"] == item["elf_checked"] == 1
                    and item["idle"] is (step == "idle"), "workload mismatch: "+step+" "+side)
            stats = item["cache"]
            hits = stats["direct_cache_hit"]+stats["preprocessed_cache_hit"]
            require((stats["cache_miss"], hits) == ((0, 1) if step=="undo" else (objects, 0)),
                    "cache mismatch: "+step+" "+side)
        print(step, expected, objects, *(line[k]["wall_ms"] for k in ("gcc", "igcc")))
    require(all(p[k]["wall_ms"] > 0 and p[k]["cpu_ms"] >= 0 for p in report["pairs"]
                for k in ("gcc", "igcc")), "invalid timing")


def run(opts):
    require(not opts.output.exists(), "new report path required")
    plot = opts.plot.resolve(strict=True)
    require((plot/"qcustomplot.h").is_file(), "need the QCustomPlot header directory")
    require(sha256(opts.deb.read_bytes()).hexdigest() == PILOT, "wrong pilot package")
    with tempfile.TemporaryDirectory(prefix="igcc-pilot-qt-") as d:
        work = Path(d).resolve()
        tool = work/"package/usr/bin/igcc-pilot"
        subprocess.run(["dpkg-deb", "-x", opts.deb, work/"package"], check=True)
        require(tool.read_bytes() == (ROOT/"pilot/igcc-pilot").read_bytes(), "launcher mismatch")
        proj = Project(work/"private-source", "qt", 17)
        proj.create()
        with (proj.path/"CMakeLists.txt").open("a") as cm:
            print('\nenable_testing()\nadd_test(NAME run_igcc_qt COMMAND "${CMAKE_COMMAND}" '
                  '"-DAPP=$<TARGET_FILE:edit>" -P "${CMAKE_CURRENT_SOURCE_DIR}/oracle.cmake")', file=cm)
        (proj.path/"oracle.cmake").write_text(ORACLE)
        session = work/"trial"

        def invoke(*args):
            subprocess.run([tool, *args], cwd=work, check=True, env=dict(
                PATH="/usr/bin:/bin", LC_ALL="C.UTF-8", HOME=str(work), TMPDIR=str(work)))

        def oracle():
            (proj.path/"expected.txt").write_text(str(proj.expected()))

        oracle()
        invoke("init", proj.path, session, "--config", "Debug", "-j", str(opts.jobs),
               "--rounds", "2", "--test", "--gcc-cache", "-D", "PLOT_HEADERS="+str(plot))
        for number, (step, _, _) in enumerate(plan(opts.header_rounds)[2:], 1):
            proj.edit(step, number)
            oracle()
            hint = {"undo": "local", "idle": "auto"}.get(step, step)
            invoke("run", session, "--kind", hint)
        invoke("report", session)
        data = (session/"share.json").read_text()
        require(not any(secret in data for secret in (str(work), str(plot), "private-source",
                                                       "expected.txt", "channel000", "QCustomPlot")),
                "unexpected source detail")
        result = json.loads(data)
        validate(result, opts.header_rounds)
        with opts.output.open("x") as out:
            out.write(data)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--deb", type=Path, default=ROOT/"dist/igcc-pilot_0.1.0_all.deb")
    parser.add_argument("--plot", type=Path)
    parser.add_argument("-j", "--jobs", type=int, default=6)
    parser.add_argument("--header-rounds", type=int, choices=(1, 2, 4), default=1)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    if args.verify:
        validate(json.loads(args.output.read_text()), args.header_rounds)
    elif args.plot and 0 < args.jobs <= 128:
        run(args)
    else:
        parser.error("use --verify or supply --plot DIR and a positive job count")
