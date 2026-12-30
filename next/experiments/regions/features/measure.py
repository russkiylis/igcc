#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Measure feature uses and check selected edits against fresh compilers."""
from argparse import ArgumentParser
from collections import Counter
from contextlib import chdir
from pathlib import Path
import json
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import direct
import store
import trial
from store import digest, need

FEATURE = re.compile(rb"^#define (QT_FEATURE_\w+) (-?1)$", re.M)
DEF = re.compile(rb"^#define (QT_FEATURE_\w+)\b", re.M)
EDITS = {"sharedmemory": range(4), "version_tagging": (0,), "permissions": (0, 3), "zstd": (0,)}


def invoke(tool, image, src, mode=None, trace=False):
    for file in ("events", "search", "file.s", "file.d"):
        Path(file).unlink(missing_ok=True)
    opts = ["-E", mode] if mode else []
    env = dict(tool.env, TMPDIR=str(Path.cwd()))
    if trace:
        env.update(IGCC_EXPERIMENT_REGIONS="events", IGCC_EXPERIMENT_SEARCH="search")
    p = subprocess.run([image, *tool.flags, *opts, "-MD", "file.d", "-MT", "file.o", src, "-o", "file.s"],
                       capture_output=True, env=env, timeout=180)
    need(not p.stdout and p.returncode in (0, 1) and b"internal compiler error" not in p.stderr,
         (src.name, mode, p.returncode, p.stderr[:220]))
    return p.returncode, p.stderr, *(Path(f).read_bytes() if Path(f).exists() else None
                                     for f in ("file.s", "file.d"))


def pair(tool, src):
    base = invoke(tool, tool.ref, src)
    exp = invoke(tool, tool.trial, src, trace=True)
    need(base == exp, "disagreement on status, diagnostics, assembly or dependencies")
    events, search = (Path(n).read_bytes() for n in ("events", "search"))
    store.parse(events)
    direct.queries(search)
    return (*base, events, search)


def run(ref, traced, root, creator):
    real = root / "usr/include" / trial.TRIPLE / "qt6"
    tool = trial.Tool(ref, traced, root, None, True)
    need(tool.identities["base"] != tool.identities["trace"], "independent compiler")
    report = dict(format=1, images=tool.identities, units={}, edits={}, files={})
    with TemporaryDirectory(dir=HERE) as tmp, chdir(tmp):
        qt = Path.cwd() / "qt6"
        shutil.copytree(real, qt, symlinks=True)
        tool.flags = [s.replace(str(real), str(qt)).replace("../src/", str(creator) + "/") for s in tool.flags]
        macros = {}
        for path in sorted(qt.glob("Qt*/*.h")):
            if path.is_symlink() or not path.is_file():
                continue
            data = path.read_bytes()
            for name, val in FEATURE.findall(data):
                need(name not in macros, "duplicate flag")
                macros[name] = path, val
                report["files"][path.name] = digest(data)
        need(len(macros) == 129, "Qt 6.8.2 config inventory")
        before = {}
        for i, filename in enumerate(trial.FILES):
            src = creator / filename
            orig = before[i] = pair(tool, src)
            need(not orig[0] and not orig[1] and orig[2], "baseline failed")
            deps = {p.resolve() for p in store.dependencies(orig[3])}
            visible = {k for k, (path, _) in macros.items() if path in deps}
            counts = {}
            for mode in ("-dU", "-dM", "-dD"):
                rc, err, data, dep = invoke(tool, tool.ref, src, mode)
                need(not rc and not err and dep == orig[3], "preprocessor mismatch")
                counts[mode] = Counter(DEF.findall(data))
            used = set(counts["-dU"]) & visible
            need(set(counts["-dM"]) & set(macros) == visible, "final defines")
            names = lambda keys: sorted(x.decode().removeprefix("QT_FEATURE_") for x in keys)
            report["units"][src.name] = dict(source=digest(src.read_bytes()), visible=names(visible),
                observed=names(used), repeated=names(k for k in visible if counts["-dD"][k]!=1))
            print(src.name, len(visible),len(used), flush=True)
        for flag, indices in EDITS.items():
            key = ("QT_FEATURE_" + flag).encode()
            path, value = macros[key]
            need(path.resolve().is_relative_to(qt), "copy only")
            d = path.read_bytes()
            new, n = re.subn(rb"(?m)^(#define "+key+rb" )-?1$", rb"\g<1>"+(b"-1" if value==b"1" else b"1"), d)
            need(n == 1, "edit")
            path.write_bytes(new)
            tests = report["edits"][flag] = {}
            for i in indices:
                src = creator / trial.FILES[i]
                rc, err, asm, dep, events, search = pair(tool, src)
                prev = before[i]
                obs = dict(status=rc,diagnostics=bool(err),assembly_equal=asm==prev[2],
                           dependencies_equal=dep==prev[3],events_equal=events==prev[4],
                           search_equal=search==prev[5])
                tests[src.name] = obs
                print(flag,src.name,obs,flush=True)
            path.write_bytes(d)
    return report


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    for name in ("ref","trace","sysroot","creator","out"):
        p.add_argument(name,type=Path)
    a = p.parse_args()
    need(not a.out.exists(),"new report")
    data=run(*(x.resolve(strict=True) for x in (a.ref,a.trace,a.sysroot,a.creator)))
    data["script"]=digest(Path(__file__).read_bytes())
    with a.out.open("x") as f:
        json.dump(data,f,indent=2,sort_keys=True)
        f.write("\n")
