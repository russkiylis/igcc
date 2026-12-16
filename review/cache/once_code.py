#!/usr/bin/env python3
"""Record a cold ccache comparison on Debian or compare saved ELF64 objects offline."""
import argparse
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import sys
import tempfile

import experiment as e
from experiment import call, digest, require
from once_elf import compare
import qt


MODES = ("none", "cpp", "once")
CHANNEL = "channel00007.cpp.o"


def audit_cache(mode, log, counters):
    """Verify a real cold miss and the input passed to the compiler."""
    require(mode in MODES, "unknown mode")
    cached = mode != "none"
    require([counters[k] for k in e.COUNTERS] == [int(cached), 0, 0], f"{mode}: cache statistics")
    if not cached:
        require(not log, "none: unexpected ccache invocation")
        return dict(miss=False, run_second_cpp=None, preprocessed_input=False)
    once = mode == "once"
    require("Result: cache_miss" in log, f"{mode}: no cold miss")
    for key, value in (("depend_mode", False), ("run_second_cpp", not once)):
        settings = re.findall(r"\b"+key+r"\s*=\s*(true|false)\b", log)
        require(set(settings) == {str(value).lower()}, f"{mode}: wrong {key}")
    commands = [shlex.split(c) for c in re.findall(r"\] Executing:?\s+([^\n]+)", log)]
    compiled = [c for c in commands if "-c" in c and "-E" not in c]
    require(len(compiled) == 1, f"{mode}: expected one compiler invocation")
    args = compiled[0]
    processed = any(s.endswith(".ii") or s == "-fpreprocessed" for s in args)
    require(processed == once, f"{mode}: wrong preprocessor input")
    if not once:
        require(any(s.endswith(CHANNEL[:-2]) for s in args), "cpp: missing original source")
    return dict(miss=True, run_second_cpp=not once, preprocessed_input=processed)


def prepare(root, plot, debug):
    env = e.private_env(root) | {"IGCC_PIPE": "0"}
    driver, compiler = e.build_driver(root, env)
    cxx = driver.with_name("ig++")
    front = Path(call(root, env, cxx, "-print-prog-name=cc1plus"))
    require(front.samefile(call(root, env, "ig++", "-print-prog-name=cc1plus")), "wrong cc1plus")
    compiler["cc1plus"] = digest(front.read_bytes())
    require(compiler["cc1plus"]+"  cc1plus" in Path("/usr/share/doc/igcc/build-info").read_text().splitlines(),
            "cc1plus does not match build-info")
    case = qt.Case(root/"source", 11, 1)
    initial = case.create()
    out = root/"build"
    (root/"plot").mkdir()
    header = root/"plot/qcustomplot.h"
    shutil.copyfile(plot/"qcustomplot.h", header)
    compiler["qcustomplot"] = digest(header.read_bytes())
    plan = qt.configure(root, case, out, cxx, env, "Debug", root/"plot")
    call(out, env, "ninja", "-j2", "edit_autogen")
    commands = call(out, env, "ninja", "-t", "commands", "edit")
    tokens, = [t for t in map(shlex.split, commands.splitlines()) if "-c" in t
               and Path(t[t.index("-o")+1]).name == CHANNEL]
    require(tokens[0] == str(cxx) and str(case.path/CHANNEL[:-2]) in tokens and
            {"-DHAVE_QCUSTOMPLOT", "-MD", "-MF", "-g", "-std=c++20", "-pipe"} <= set(tokens),
            "unexpected channel command")
    normalized = [s.replace(str(cxx), "$CXX").replace(str(root), "$LAB").replace("/usr/", "$USR/")
                  for s in tokens]
    require(normalized in list(map(shlex.split, plan["plan"])), "Ninja command changed")
    if not debug:
        tokens.append("-g0")
        normalized.append("-g0")
    scripts = [e.HERE/name for name in ("once_code.py", "once_elf.py", "experiment.py", "qt.py")]
    scripts.append(e.REPO/"bench/edit/fixture.py")
    info = dict(schema="igcc-once-code-1", machine=os.uname().machine, unit=CHANNEL,
                debug=debug, initial=initial, compiler=compiler, command=normalized,
                scripts={p.name: digest(p.read_bytes()) for p in scripts},
                tools={t: call(root, env, t, "--version").splitlines()[0]
                       for t in ("g++", "ccache", "objcopy", "readelf", "objdump", "ninja", "cmake")})
    return out, env, tokens, info


def compile_one(dest, out, env, tokens, mode):
    obj = out/tokens[tokens.index("-o")+1]
    dep = out/tokens[tokens.index("-MF")+1]
    require(obj.is_relative_to(out) and ".." not in obj.parts and obj.name == CHANNEL
            and dep == Path(str(obj)+".d"), "unexpected output path")
    obj.parent.mkdir(parents=True, exist_ok=True)
    obj.unlink(missing_ok=True)
    dep.unlink(missing_ok=True)
    with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
        local = e.fresh_cache(env, tmp) | {"IGCC_CACHE": "0" if mode == "none" else "cpp"}
        if mode == "once":
            local["CCACHE_NOCPP2"] = "1"
        log = Path(tmp)/"ccache.log"
        diagnostics = call(out, local | {"CCACHE_LOGFILE": str(log)}, *tokens)
        require(obj.is_file() and dep.is_file() and qt.HEADER in dep.read_text(), "missing outputs or header")
        # Preserve the actual compiler outputs before inspecting or normalizing anything.
        saved = dest/(mode+".o")
        shutil.copyfile(obj, saved)
        shutil.copyfile(dep, dest/(mode+".d"))
        cache = audit_cache(mode, log.read_text() if log.is_file() else "", e.stats(out, local))
        stripped = Path(tmp)/"stripped.o"
        call(out, env, "objcopy", "--strip-debug", obj, stripped)
        return dict(object=digest(saved.read_bytes()), stripped=digest(stripped.read_bytes()),
                    dependencies=digest(dep.read_bytes()), diagnostic=digest(diagnostics.encode()),
                    cache=cache)


def capture(dest, plot, debug, limit):
    require((plot/"qcustomplot.h").is_file(), "qcustomplot.h missing")
    dest.mkdir(mode=0o700, exist_ok=False)
    with tempfile.TemporaryDirectory(dir=dest, prefix="build-") as tmp:
        out, env, tokens, report = prepare(Path(tmp), plot, debug)
        records = report["modes"] = {m: compile_one(dest, out, env, tokens, m) for m in MODES}
        e.check_inputs(out)
        # These dumps are for local inspection and may contain absolute paths.
        for mode in MODES:
            obj = mode+".o"
            for suffix, command in ((".asm", ["objdump", "-drwC"]),
                                    (".elf", ["readelf", "-W", "-h", "-S", "-s", "-r", "-g"])):
                (dest/(mode+suffix)).write_text(call(dest, env, *command, obj)+"\n")
    result = compare((dest/"none.o").read_bytes(), (dest/"once.o").read_bytes(), limit)
    report["comparison"] = result
    require(report["machine"] == result["machine"], "compiler target differs from host")
    require(result["left"]["functions"] and result["right"]["functions"], "no sized functions")
    checks = ("object", "stripped", "dependencies", "diagnostic")
    report["differences"] = {m: [k for k in checks if records["none"][k] != records[m][k]]
                             for m in ("cpp", "once")}
    report["control_ok"] = not report["differences"]["cpp"]
    (dest/"report.json").write_text(json.dumps(report, indent=2)+"\n")
    require(report["control_ok"], "none/ordinary cpp control mismatch, see saved artifacts")
    return result


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="action", required=True)
    run = sub.add_parser("run", help="build channel00007 and save private evidence in a new directory")
    run.add_argument("dest", type=Path)
    run.add_argument("plot", type=Path, help="directory containing qcustomplot.h")
    run.add_argument("--debug", action="store_true", help="keep Debug -g instead of appending -g0")
    compare_cmd = sub.add_parser("compare", help="print structural differences as JSON, no tools required")
    compare_cmd.add_argument("left", type=Path)
    compare_cmd.add_argument("right", type=Path)
    for command in (run, compare_cmd):
        command.add_argument("--limit", type=int, default=4, help="maximum examples per category and side")
        command.add_argument("--require-identical-object", action="store_true",
                             help="exit 3 when the complete object bytes differ")
    args = p.parse_args(argv)
    if args.limit < 0:
        p.error("--limit must be nonnegative")
    try:
        if args.action == "run":
            result = capture(args.dest.resolve(), args.plot.resolve(), args.debug, args.limit)
            print("Saved report.json and private .o, .d, .asm, .elf files.")
            print("Identical objects:", result["object_equal"],
                  "uniquely paired functions with different bytes:", result["changed_unique_functions"])
        else:
            result = compare(args.left.read_bytes(), args.right.read_bytes(), args.limit)
            print(json.dumps(result, indent=2))
    except (OSError, RuntimeError, ValueError) as exc:
        print("once_code:", exc, file=sys.stderr)
        return 1
    return 3 if args.require_identical_object and not result["object_equal"] else 0


if __name__ == "__main__":
    sys.exit(main())
