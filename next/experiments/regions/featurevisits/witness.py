#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Check two-visit evidence against real GCC before and after every synthetic edit."""
from argparse import ArgumentParser
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from repeated import canonical, digest, h, j, need, read, same_header

K = b"QT_FEATURE_sample"
ORIGINAL = b"#define QT_FEATURE_sample 1\n#define QT_FEATURE_other -1\n"
INCLUDE = '#include "config.h"\n'
ACTIVE = "int value = QT_FEATURE_sample;"
PASTE = "#define JOIN_(a,b) a ## b\n#define JOIN(a,b) JOIN_(a,b)\nint value = JOIN(QT_FEATURE_,sample);"
STRING = '#define STR_(x) #x\n#define STR(x) STR_(x)\nconst char value[] = STR(QT_FEATURE_sample);'
YES = {
    "empty": "int value;",
    "inactive": "#if 0\nint value = QT_FEATURE_sample;\n#endif",
    "unused-alias": "#define FUTURE QT_FEATURE_sample\nint value;",
    "other": "int value = QT_FEATURE_other;",
    "literal": 'const char name[] = "QT_FEATURE_sample";',
    "raw-stringize": "#define RAW(x) #x\nconst char name[] = RAW(QT_FEATURE_sample);",
    "unused-argument": "#define DROP(x) 0\nint value = DROP(QT_FEATURE_sample);",
}
NO = {
    "use":ACTIVE,
    "expr":"#if QT_FEATURE_sample == 1\nint one;\n#else\nint two;\n#endif",
    "defined":"#if defined(QT_FEATURE_sample)\nint one;\n#endif",
    "ifdef":"#ifdef QT_FEATURE_sample\nint one;\n#endif",
    "ifndef":"#ifndef QT_FEATURE_sample\nint two;\n#endif",
    "alias":"#define ALIAS QT_FEATURE_sample\nint value = ALIAS;",
    "paste":PASTE, "stringize":STRING,
    "assertion":"static_assert(QT_FEATURE_sample == 1);",
    "stack":'#pragma push_macro("QT_FEATURE_sample")\n#pragma pop_macro("QT_FEATURE_sample")',
    "undef":"#undef QT_FEATURE_sample",
    "repeat":"#define QT_FEATURE_sample 1",
    "lambda":"int x = [] { return QT_FEATURE_sample; }();",
    "template":"template<int Number> int value() { return Number; }\nint x = value<QT_FEATURE_sample>();",
    "constant":"constexpr int n = QT_FEATURE_sample;\nint x = n;",
}


def cases():
    for when in ("middle", "after"):
        for name, body in {**YES, **NO}.items():
            source = INCLUDE + (body+"\n"+INCLUDE if when == "middle" else INCLUDE+body+"\n")
            yield when+"-"+name, source, name in YES, False
    yield "prior", "#ifdef QT_FEATURE_sample\n#error present\n#endif\n"+INCLUDE*2+"int x;", False, False
    yield "once", INCLUDE+"int value;", False, False
    yield "three", INCLUDE*3+"int value;", False, False
    yield "debug-macros", INCLUDE*2+"int value;", False, True


def compile_one(directory, args, driver, trace):
    env = dict(PATH="/usr/bin:/bin", LC_ALL="C", SOURCE_DATE_EPOCH="1750000000", TMPDIR=str(directory))
    if trace:
        for name, path in zip(j.CHANNELS, j.native.LOGS, strict=True):
            env[name] = str(directory/path)
    out, dep = directory/"unit.o", directory/"unit.d"
    out.unlink(missing_ok=True)
    dep.unlink(missing_ok=True)
    run = subprocess.run([driver, *args, "-MD", "-MT", out, "-MF", dep, "-o", out, "-c",
                          directory/"unit.cpp"], env=env, cwd=directory, capture_output=True,
                         stdin=subprocess.DEVNULL, timeout=60)
    need(run.returncode in (0, 1) and b"internal compiler error" not in run.stderr
         and not run.stdout and (run.returncode or out.is_file() and dep.is_file()), "compilation failed")
    return (run.returncode, run.stderr, *(read(f)[0] if f.exists() else None for f in (out, dep)))


def run(job, a):
    name, source, candidate, debug = job
    with TemporaryDirectory(dir=a.work) as tmp:
        directory = Path(tmp).resolve()
        config = directory/"config.h"
        config.write_bytes(ORIGINAL)
        (directory/"unit.cpp").write_text(source+"\n")
        args = [("-g3" if debug and x == "-g" else x) for x in h.FIXED]
        traces, controls = [], []
        for header in (ORIGINAL, h.flip(ORIGINAL, K)):
            config.write_bytes(header)
            stat = config.stat()
            for f in j.native.LOGS:
                (directory/f).unlink(missing_ok=True)
            observed = compile_one(directory, args, a.trace, True)
            ordinary = compile_one(directory, args, a.control, False)
            need(observed == ordinary, "instrumentation changed output")
            controls.append(ordinary)
            if ordinary[:2] != (0, b""):
                traces.append(False)
                continue
            logs = {f:read(directory/f)[0] for f in ("events", "features.log")}
            traces.append(K in same_header(logs, (stat.st_dev, stat.st_ino), header, h.definitions(header)))
        allowed = traces[0] and tuple(args) == h.FIXED
        changed = controls[0] != controls[1]
        need(allowed == candidate and (not candidate or (not changed and all(traces))),
             "unexpected reuse decision")
        if debug:
            need(all(traces) and controls[0][2] != controls[1][2], "missing macro-debug counterexample")
        return dict(name=name, allowed=allowed, traces=traces, changed=changed,
                    status=[result[0] for result in controls])


def main():
    cli = ArgumentParser(description=__doc__)
    for field in ("control", "trace", "work"):
        cli.add_argument(field, type=Path)
    cli.add_argument("--jobs", type=int, default=2)
    a = cli.parse_args()
    need(1 <= a.jobs <= 12 and not a.work.exists() and not a.work.is_symlink(), "bad test directory")
    a.control, a.trace = (d.resolve(strict=True) for d in (a.control, a.trace))
    need(a.control != a.trace, "different driver required")
    os.umask(0o077)
    a.work.mkdir(mode=0o700)
    with ThreadPoolExecutor(a.jobs) as pool:
        runs = [(r[0], pool.submit(run, r, a)) for r in cases()]
        checked = []
        for name, future in runs:
            try:
                checked.append(future.result())
            except Exception:
                print("failed", name, file=sys.stderr)
                raise
    report = dict(format=1, code=digest(read(Path(__file__).resolve())[0]), cases=checked)
    with (a.work/"witness.json").open("xb") as out:
        out.write(canonical(report)+b"\n")
    print("cases", len(checked), "hits", sum(r["allowed"] for r in checked),
          "changed", sum(r["changed"] for r in checked), "changed hits",
          sum(r["changed"] and r["allowed"] for r in checked))


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        steps = []
        tb = exc.__traceback__
        while tb:
            if Path(tb.tb_frame.f_code.co_filename).stem in ("witness", "repeated"):
                steps.append(tb.tb_lineno)
            tb = tb.tb_next
        print(type(exc).__name__, steps, file=sys.stderr)
        sys.exit(2)
