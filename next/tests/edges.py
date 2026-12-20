#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Targeted checks for the GCC 16 patch set and host plugin loader."""
from argparse import ArgumentParser
from collections import Counter
import json
from pathlib import Path
from subprocess import run
import sys
from tempfile import TemporaryDirectory

from standards import BIN, PREFIX, digest, environment, require

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT/"review/options"))
import edge
import system

VISIBILITY = """
struct Public { int n; };
struct __attribute__((visibility("hidden"))) Hidden { int n; };
namespace { struct Internal { int n; }; }
template<class T> struct Box { T x; };
template<class T> __attribute__((noinline)) int ident(T value) { return sizeof(value); }
using Fn = Hidden (*)(Public const &, Box<Hidden> *);
using Member = Public (Hidden::*)(Internal, Public **) const;
using Deeper = void (*)(Fn, Hidden (&)[2]);
int force(Fn first, Member ptr, Deeper second, Hidden ****deep) {
    return ident(first) + ident(ptr) + ident(second) + ident(deep) + ident(Internal{1});
}
extern "C" __attribute__((visibility("default"))) int exported(int n) { return ident(n); }
"""
PLUGIN = """
#include "gcc-plugin.h"
#include "plugin-version.h"
#include <cstdio>
int plugin_is_GPL_compatible;
static void finish(void *, void *) { std::fputs("igcc-plugin-loaded\\n", stderr); }
int plugin_init(plugin_name_args *args, plugin_gcc_version *version) {
#ifdef WRONG_CONFIGURATION
    gcc_version.configuration_arguments = "intentionally mismatched test SDK";
#endif
    if (!plugin_default_version_check(version, &gcc_version))
        return 1;
    std::fputs("igcc-plugin-init\\n", stderr);
    register_callback(args->base_name, PLUGIN_FINISH_UNIT, finish, nullptr);
    return 0;
}
"""


def exercise(work, original):
    env = environment(work)
    target = run([BIN/"igcc", "-dumpmachine"], text=True, check=True, capture_output=True).stdout.strip()
    env["LD_LIBRARY_PATH"] = str(PREFIX/"lib/gcc"/target/"16")
    front = PREFIX/"libexec/gcc"/target/"16"
    control = original.resolve(strict=True)
    report = dict(target=target, reference={}, candidate={}, tests={})
    for program in ("cc1", "cc1plus"):
        report["reference"][program] = digest((control/program).read_bytes())
        report["candidate"][program] = digest((front/program).read_bytes())
        require(report["candidate"][program] != report["reference"][program], "duplicate compiler")
    common = ["-frandom-seed=igcc", "-fdiagnostics-color=never", "-fmessage-length=0"]

    def invoke(driver, flags, rc=0):
        p = run([*driver, *common, *flags], capture_output=True, env=env, cwd=work, timeout=120)
        require(p.returncode == rc and b"internal compiler error" not in p.stderr,
                (flags, p.returncode, p.stderr[:450]))
        return p.stdout, p.stderr

    def pair(tool, key, flags, rc=0, files=(), setup=None):
        rows = []
        for cmd in ([PREFIX/"bin"/tool, "-B"+str(control)+"/"], [BIN/("i"+tool)]):
            if setup is not None:
                setup(cmd)
            for f in files:
                (work/f).unlink(missing_ok=True)
            stdout, stderr = invoke(cmd, flags, rc)
            rows.append(dict(status=rc, stdout=digest(stdout), stderr=digest(stderr),
                             files={name: digest((work/name).read_bytes()) for name in files}))
        require(rows[0] == rows[1], (key, rows))
        report["tests"][key] = rows[0]
        return stdout, stderr

    # Force the diagnostic reader to refill on either side of a CRLF.
    for n in (4096, 8192, 16384, 65536):
        for delta in (-1, 0, 1):
            for line_name, ending in (("lf", b"\n"), ("crlf", b"\r\n"), ("cr", b"\r"), ("eof", b"")):
                source = b"int n = missing_name; //".ljust(n+delta, b"x") + ending
                (work/"bad.c").write_bytes(source)
                key = f"line/{n}/{delta}/{line_name}"
                flags = ["-fsyntax-only", "bad.c"]
                if len(source) == 65536 and line_name in ("eof", "cr"):
                    # A full final buffer may force a realloc just as fread
                    # discovers EOF. Record upstream's intermittent short
                    # message separately. Require the full diagnostic on
                    # every igcc run, byte-for-byte against the same physical
                    # line terminated by a newline in the original compiler.
                    original_cc = [PREFIX/"bin/gcc", "-B"+str(control)+"/"]
                    (work/"bad.c").write_bytes(source+b"\n")
                    expected = invoke(original_cc, flags, rc=1)
                    require(not expected[0] and source.rstrip(b"\r") in expected[1]
                            and b"error: 'missing_name' undeclared" in expected[1], "control line")
                    (work/"bad.c").write_bytes(source)
                    short = b"\nbad.c:1: confused by earlier errors, bailing out\n"
                    full = brief = 0
                    for turn in range(40):
                        ref = invoke(original_cc, flags, rc=1)
                        candidate = invoke([BIN/"igcc"], flags, rc=1)
                        require(ref in (expected, (b"", short)), ("unknown control diagnostic", key))
                        require(candidate == expected, ("wrong or partial diagnostic", key, turn))
                        full += int(ref == expected)
                        brief += int(ref == (b"", short))
                    report["tests"][key] = dict(status=1, stdout=digest(b""), stderr=digest(expected[1]),
                                                 control_full=full, control_short=brief, candidate_full=40)
                else:
                    _, msg = pair("gcc", key, flags, 1)
                    require(b"missing_name" in msg, ("diagnostic", n))
    # Shift all four stopping bytes over every 32-byte alignment.
    for offset in range(32):
        (work/"scan.c").write_bytes(b" "*offset + b"#define VALUE 4??/\r\n2\r\n"
                                   b"int x = VAL\\\nUE; /* ??! */\rint y = VALUE;")
        text, _ = pair("gcc", f"scan/{offset}", ["-std=c11", "-trigraphs", "-E", "-P", "scan.c"])
        require(text.count(b"42") == 2, ("trigraph", offset))
    for visibility in ("default", "hidden"):
        for dialect in ("17", "20", "23", "26"):
            (work/"lib.cc").write_text(VISIBILITY)
            key = "symbols/"+visibility+"/"+dialect
            pair("g++", key, ["-std=c++"+dialect, "-fvisibility="+visibility, "-fPIC", "-O2",
                              "-c", "lib.cc", "-o", "lib.o"], files=["lib.o"])
            invoke([BIN/"ig++"], ["-shared", "lib.o", "-o", "lib.so"])
            symbols = run(["nm", "-D", "--defined-only", "lib.so"], cwd=work, env=env,
                          check=True, capture_output=True).stdout
            require(b" exported\n" in symbols, (key, symbols))
            report["tests"][key]["dynamic"] = digest(symbols)

    (work/"unit.h").write_text("#define HEADER 42\nstruct Item { int n; };\n")
    (work/"unit.cc").write_text("int answer() { return Item{HEADER}.n; }\n")
    def pch(cmd):
        (work/"unit.h.gch").unlink(missing_ok=True)
        invoke(cmd, ["-std=c++20", "-x", "c++-header", "unit.h", "-o", "unit.h.gch"])
        invoke(cmd, ["-std=c++20", "-E", "-fpch-preprocess", "-include", "unit.h",
                     "unit.cc", "-o", "unit.ii"])
        require(b"#pragma GCC pch_preprocess" in (work/"unit.ii").read_bytes(), "unused PCH")
    pair("g++", "pch/pragma", ["-std=c++20", "-c", "unit.ii", "-o", "unit.o"],
         files=["unit.o"], setup=pch)

    (work/"reflect.cc").write_text("using Info = decltype(^^int);\nconstexpr Info i = ^^int;\n")
    pair("g++", "reflect/minimal", ["-std=c++26", "-freflection", "-c", "reflect.cc",
                                    "-o", "reflect.o"], files=["reflect.o"])
    plugin = Path(invoke([BIN/"ig++"], ["-print-file-name=plugin"])[0].decode().strip())/"include"
    require((plugin/"gcc-plugin.h").is_file(), "missing plugin development headers")
    (work/"plugin.cc").write_text(PLUGIN)
    invoke([BIN/"ig++"], ["-I"+str(plugin), "-std=c++17", "-fno-rtti", "-shared", "-fPIC",
                           "plugin.cc", "-o", "plugin.so"])
    for tool, suffix in (("gcc", "c"), ("g++", "cc")):
        (work/("ok."+suffix)).write_text("int api(void) { return 7; }\n")
        # A plugin belongs to the exact compiler configuration that provided
        # its SDK. Compare its object with the clean control, then exercise
        # the packaged C, C++ and LTO plugin hosts with the packaged SDK.
        flags = ["-c", "ok."+suffix, "-o", "api.o"]
        base, error = invoke([PREFIX/"bin"/tool, "-B"+str(control)+"/"], flags)
        expected = digest((work/"api.o").read_bytes())
        (work/"api.o").unlink()
        output, msg = invoke([BIN/("i"+tool)], ["-fplugin=./plugin.so", *flags])
        require(base == output and not error and b"igcc-plugin-loaded" in msg and
                expected == digest((work/"api.o").read_bytes()), (suffix, msg))
        report["tests"]["plugin/"+suffix] = dict(object=expected, diagnostic=digest(msg))
    (work/"lto.c").write_text("int main(void) { return 0; }\n")
    invoke([BIN/"igcc"], ["-flto", "-c", "lto.c", "-o", "lto.o"])
    _, msg = invoke([BIN/"igcc"], ["-flto=1", "-fplugin=./plugin.so", "lto.o", "-o", "lto"])
    require(b"igcc-plugin-init" in msg, ("lto", msg))
    run([work/"lto"], check=True, cwd=work, env=env, timeout=10)
    report["tests"]["plugin/lto"] = dict(loaded=True, runs=True)
    invoke([BIN/"ig++"], ["-I"+str(plugin), "-std=c++17", "-DWRONG_CONFIGURATION", "-fno-rtti",
                           "-shared", "-fPIC", "plugin.cc", "-o", "bad.so"])
    _, msg = invoke([BIN/"igcc"], ["-fplugin=./bad.so", "-fsyntax-only", "ok.c"], rc=1)
    require(b"failed to initialize plugin" in msg, msg)
    report["tests"]["plugin/reject"] = dict(refused=True)
    if target.startswith("x86_64-"):
        # Use the existing input generators. Select the same installed driver
        # and headers, changing only the two real program directories.
        edge.DRIVERS.update(c=(str(PREFIX/"bin/gcc"), "cc1", "gnu17"),
                            cc=(str(PREFIX/"bin/g++"), "cc1plus", "gnu++20"))
        edge.ENV.update(COMPILER_PATH=str(control))
        for title, data in (("options", edge.run(front)), ("headers", system.run(front, False))):
            for key, row in data["rows"].items():
                require(row["status"] in (0, 1), key)
                report["tests"][title+"/"+key] = row
    return report


def verify(report, info):
    if info:
        lines = info.read_text().splitlines()
        require(all(value+"  "+prog in lines for prog, value in report["candidate"].items()), "wrong package")
    counts = Counter(key.split("/")[0] for key in report["tests"])
    expect = dict(line=48, scan=32, symbols=8, plugin=4, pch=1, reflect=1)
    if report["target"].startswith("x86_64-"):
        expect.update(options=len(list(edge.plan())), headers=len(list(system.plan(("c", "cc")))))
    require(counts == expect, (counts, expect))
    for key in ("line/65536/0/eof", "line/65536/-1/cr"):
        row = report["tests"][key]
        require(row["control_full"] + row["control_short"] == row["candidate_full"] == 40
                and min(row["control_full"], row["control_short"]) >= 0, key)
        print(key, "control short", row["control_short"], "igcc full", row["candidate_full"])
    require(report["tests"]["plugin/lto"] == dict(loaded=True, runs=True)
            and report["tests"]["plugin/reject"] == dict(refused=True), "plugin version checks")
    print(sum(counts.values()), "targeted checks", dict(counts))


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("report", type=Path)
    p.add_argument("--original", type=Path, help="control cc1/cc1plus directory")
    p.add_argument("--info", type=Path)
    a = p.parse_args()
    if a.original:
        with TemporaryDirectory(prefix="igcc-edges-") as d:
            report = exercise(Path(d), a.original)
        verify(report, a.info)
        with a.report.open("x") as f:
            json.dump(report, f, indent=2)
            f.write("\n")
    else:
        verify(json.loads(a.report.read_text()), a.info)
