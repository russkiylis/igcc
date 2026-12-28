#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Six code changes to Qt's actual concurrent task tests, with AUTOMOC, DWARF and execution."""
from argparse import ArgumentParser
from collections import Counter
import gzip
import json
import os
from pathlib import Path
import shlex
import shutil
from statistics import median
import subprocess
from tempfile import TemporaryDirectory
from xml.etree import ElementTree

from timing_focus import CXX, LAUNCH, HERE, digest, edits, focus, qml, query, require, totals

SOURCE = "tst_qtconcurrenttask.cpp"
PIN = "979f255a2c3916f3aca7b14c4e1a1ba65531ec066515d7287e7a715a623ce330"
CMAKE = """cmake_minimum_required(VERSION 3.22)
project(ExerciseTasks LANGUAGES CXX)
find_package(Qt6 6.8.2 EXACT REQUIRED COMPONENTS Core Test Concurrent)
add_executable(tasks tst_qtconcurrenttask.cpp)
set_target_properties(tasks PROPERTIES AUTOMOC ON AUTOGEN_PARALLEL 2)
target_compile_features(tasks PRIVATE cxx_std_20)
target_link_libraries(tasks PRIVATE Qt6::Test Qt6::Concurrent)
"""
TESTS = ("initTestCase", "taskWithFreeFunction", "taskWithClassMethod", "taskWithCallableObject",
         "taskWithLambda", "taskWithArguments", "useCustomThreadPool", "setPriority", "adjustAllSettings",
         "ignoreFutureResult", "withPromise", "cleanupTestCase")
ADDITION = """
void tst_QtConcurrentTask::extraTask()
{
    auto work = QtConcurrent::task([](int n) { return n * n; }).withArguments(7).spawn();
    QCOMPARE(work.result(), 49);
}

"""


def change(src, operations):
    for old, new in operations:
        require(src.count(old) == 1, old)
        src = src.replace(old, new)
    return src


def revisions(original):
    require(digest(original) == PIN and focus.boundary(original) == 201, "wrong Qt 6.8.2 source")
    src = original.decode()
    src = change(src, [('"foobar"', '"reader"'), ('result, "foo"', 'result, "rea"')])
    yield "method", src.encode()
    start, end = src.index("::taskWithArguments()"), src.index("::useCustomThreadPool()")
    src = src[:start]+change(src[start:end], [("arg1 + arg2", "arg1 * arg2 + 1"), ("result, 42", "result, 81")])+src[end:]
    yield "lambda", src.encode()
    src = change(src, [("tasksCount = 10", "tasksCount = 13")])
    yield "priority", src.encode()
    src = change(src, [(".withArguments(1, 2, 3)", ".withArguments(1, 2, 3, 4)"),
                       ("{ 1, 2, 3 }", "{ 1, 2, 3, 4 }")])
    yield "parameter-pack", src.encode()
    src = change(src, [("i < 10;", "i < 15;"), ("value, 10", "value, 15")])
    yield "atomic", src.encode()
    src = change(src, [("    void withPromise();", "    void withPromise();\n    void extraTask();"),
                       ("QTEST_MAIN(", ADDITION+"QTEST_MAIN(")])
    yield "moc-slot", src.encode()


def configure(src, folder, tool, live):
    args = ["cmake", "-S", src, "-B", folder, "-G", "Ninja",
            "-DCMAKE_CXX_COMPILER="+str(tool), "-DCMAKE_CXX_FLAGS_DEBUG=-Og -g",
            "-DCMAKE_AUTOGEN_PARALLEL=2", "-DCMAKE_DISABLE_PRECOMPILE_HEADERS=ON",
            "-DCMAKE_UNITY_BUILD=OFF", "-DCMAKE_BUILD_TYPE=Debug", "-DCMAKE_EXPORT_COMPILE_COMMANDS=ON",
            "-DCMAKE_EXE_LINKER_FLAGS=-fuse-ld=mold"]
    if live:
        args.append("-DCMAKE_CXX_COMPILER_LAUNCHER="+str(LAUNCH))
    query(src, *args)
    db = json.loads((folder/"compile_commands.json").read_text())
    require(len(db) == 2, "expected AUTOMOC and one hand-written source")
    flags = {}
    for r in db:
        path, target = Path(r["file"]), r["output"]
        driver, *opts = shlex.split(r["command"])
        require(driver == str(tool) and r["directory"] == str(folder) and "-Og" in opts and "-g" in opts
                and opts[-4:] == ["-o", target, "-c", str(path)] and not (folder/target).exists()
                and (folder/target).resolve().is_relative_to(folder), "compiler options")
        flags[target] = opts
    if live:
        job = focus.choose(db, folder, src/SOURCE)
        require(job.command == shlex.split(query(folder, "ninja", "-t", "commands", job.output).splitlines()[-1])[1:],
                "mismatched launcher request")
    return sorted(flags), digest(json.dumps(flags, sort_keys=True).replace(str(src.parent), "<ROOT>").encode())


def test_cases(xml, extra):
    root = ElementTree.fromstring(xml)
    require(root.tag == "TestCase" and root.attrib["name"] == "tst_QtConcurrentTask", "QtTest suite")
    require(root.findtext("Environment/QtVersion") == "6.8.2", "Qt version")
    found = Counter()
    for test in root.findall("TestFunction"):
        for event in test.findall("Incident"):
            require(event.attrib["type"] == "pass", "failure or skip")
            found[test.attrib["name"]] += 1
    require(found == expected(extra), ("incomplete test suite", found))
    return dict(found)


def expected(extra):
    counts = Counter(TESTS)
    counts["setPriority"] += 1  # with and without QPromise
    if extra:
        counts["extraTask"] += 1
    return counts


def outputs(folder, targets, extra):
    obj = {}
    for t in targets:
        listing = query(folder, "ninja", "-t", "deps", t).splitlines()
        paths = [p.strip() for p in listing[1:] if p.strip()]
        require("(VALID)" in listing[0] and paths and not any(p.endswith(".gch") for p in paths), "deps")
        obj[t] = dict(obj=digest((folder/t).read_bytes()), deps=digest("\n".join(paths).encode()), count=len(paths))
    source, = (t for t in targets if t.endswith("/"+SOURCE+".o"))
    table = query(folder, "readelf", "--wide", "--section-headers", source)
    require(".debug_info " in table and ".debug_line " in table, "missing debug data")
    moc, = folder.rglob("tst_qtconcurrenttask.moc")
    binary = folder/"tasks"
    completed = subprocess.run([binary, "-o", "-,xml"], cwd=folder, env=qml.ENV, timeout=30,
                               stdin=subprocess.DEVNULL, capture_output=True)
    require(completed.returncode == 0, ("concurrent tests failed", completed.returncode, completed.stderr[:100]))
    return dict(objects=obj, binary=digest(binary.read_bytes()), moc=digest(moc.read_bytes()), sections=digest(table.encode()),
                tests=test_cases(completed.stdout, extra))


def delta(a, b, extra):
    target, = [t for t in a["objects"] if t.endswith("/"+SOURCE+".o")]
    require(a["objects"].keys() == b["objects"].keys() and a["binary"] != b["binary"]
            and (a["moc"] != b["moc"]) == extra, "stale link or MOC")
    for k, v in a["objects"].items():
        new = b["objects"][k]
        require((v["obj"] != new["obj"]) == (k == target) and v["deps"] == new["deps"]
                and v["count"] == new["count"], "wrong object or dependencies")


def run(root, args):
    original = args.source.read_bytes()
    steps = list(revisions(original))
    src, folder = root/"src", root/"build"
    src.mkdir()
    path = src/SOURCE
    (src/"CMakeLists.txt").write_text(CMAKE)
    qml.ENV.update(QT_HASH_SEED="0", LC_ALL="C.UTF-8")
    tools = dict(default=CXX, live=CXX, checked=CXX)
    report = dict(format=1, mode=args.mode, jobs=2, source=PIN, script=digest(Path(__file__).read_bytes()),
                  edits=[dict(kind=k, sha=digest(data)) for k,data in steps],
                  focus=digest((HERE/"focus.py").read_bytes()), launch=digest(Path(edits.__file__).read_bytes()),
                  client=digest(LAUNCH.read_bytes()), engine=qml.compiler(focus.ENGINE/"cxx"),
                  reference=qml.compiler(CXX), runs=[], products=[])
    if args.mode == "balanced":
        tools["plain"] = qml.baseline(root, args.plain)
        report["plain"] = qml.compiler(tools["plain"])
    groups = {"pilot": [["live"]], "balanced": edits.ORDERS, "checked": [["checked"]], "pair": [["live", "default"]]}
    for order in groups[args.mode]:
        for side in order:
            path.write_bytes(original)
            os.utime(path, (edits.EPOCH, edits.EPOCH))
            targets, key = configure(src, folder, tools[side], side in ("live", "checked"))
            require(report.setdefault("options", key) == key, "changed compiler configuration")
            query(folder, "cmake", "--build", folder, "--parallel", "2")
            last = outputs(folder, targets, False)
            require(report.setdefault("initial", last) == last, "initial product differs")
            record = dict(side=side, steps=[], close_ns=0)
            log = folder/".ninja_log"
            before = log.read_bytes()
            cmd = ["/usr/bin/python3", "-I", "-B", HERE/"focus.py", folder, "--file", path]
            with edits.builder(root, folder, side, record, interactive_command=cmd) as step:
                for i, (key, data) in enumerate(steps):
                    path.write_bytes(data)
                    elapsed = step()
                    after = log.read_bytes()
                    info = edits.intervals(edits.recent(before, after), "tasks")
                    before = after
                    require(info["edges"]["compile"] == 1 and info["edges"].get("other", 0) > 0, "no AUTOMOC")
                    new = outputs(folder, targets, i == len(steps)-1)
                    delta(last, new, i == len(steps)-1)
                    last = new
                    if not report["runs"]:
                        report["products"].append(new)
                    require(report["products"][i] == new, ("different product", side, key))
                    record["steps"].append(dict(ns=elapsed, products=edits.fingerprint(new), ninja=info))
            if "report" in record:
                for i, item in enumerate(record["report"]["steps"]):
                    require(item["served"] == 1 and item["reused"] == int(i != 0)
                            and item["verified"] == int(side == "checked"),
                            ("missed reuse", i, item["results"]))
            report["runs"].append(record)
            print(side, "first, next five, total", *[round(v/1e9, 4) for v in totals(record)], flush=True)
            shutil.rmtree(folder)
    return report


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("source", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument("--mode", choices=("pilot", "pair", "balanced", "checked"), default="pilot")
    cli.add_argument("--plain", type=Path)
    args = cli.parse_args()
    require(not args.output.exists() and (args.plain or args.mode != "balanced"), "missing baseline or existing result")
    with TemporaryDirectory() as tmp:
        data = run(Path(tmp).resolve(), args)
    with args.output.open("xb") as out:
        out.write(gzip.compress((json.dumps(data, sort_keys=True, separators=(",", ":"))+"\n").encode(), mtime=0))
    if args.mode == "balanced":
        for side in edits.SIDES:
            rows = [totals(r) for r in data["runs"] if r["side"] == side]
            print(side, "median total", round(median(r[-1] for r in rows)/1e9, 4))
