#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""One Qt permissions edit across the entire Unix library. No project commands."""
from argparse import ArgumentParser
from collections import Counter
from contextlib import chdir
import gzip
import json
from pathlib import Path
import re
import subprocess
import sys
from time import monotonic_ns as clock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent/"featurelinux"))
import native
from native import (DEP, LOGS, TRACE, KEY, QT, Test, canonical, digest, events, lookup,
                    need, options, parse, prepare, publish, read, restore, trial)
from measure import FEATURE

CMAKE = "add269d96f9ec936d626ce695fd2314f85b5e2c53088d938c5ed59458ed4f392"
HEADERS = ("QtCore/qconfig.h", "QtCore/qtcore-config.h",
           "QtGui/qtgui-config.h", "QtTest/qttestlib-config.h")
MOC = "mocs_compilation.cpp"
COUNT = 47
PERM = "permissions"


def inventory(src):
    cmake = read(src/"QmlPuppetCommunication.cmake")[0]
    need(digest(cmake) == CMAKE, "expected original Qt Creator configuration")
    result = []
    for block in cmake.split(b"extend_qtc_library(")[1:]:
        prefix = re.search(rb"SOURCES_PREFIX \$\{CMAKE_CURRENT_LIST_DIR\}/([a-z]+)", block)
        if prefix is None or b"CONDITION NOT UNIX" in block:
            continue
        result += [src/prefix[1].decode()/s.decode() for s in re.findall(rb"\b(\w+\.cpp)\b",block)]
    need(len(result) == COUNT-1 and len({s.name for s in result}) == COUNT-1
         and "sharedmemory_unix.cpp" in {s.name for s in result}
         and "sharedmemory_qt.cpp" not in {s.name for s in result}, "Unix target")
    return sorted(result, key=lambda p:p.name)


def definitions(qt):
    inventory, files = {}, {}
    for rel in HEADERS:
        path = qt/rel
        data = read(path)[0]
        files[path.name] = digest(data)
        for key, value in FEATURE.findall(data):
            name = key.decode().removeprefix("QT_FEATURE_")
            need(name not in inventory, "duplicate definition in configuration")
            inventory[name] = [path.name, int(value)]
    need(len(inventory)==129 and inventory[PERM]==["qtcore-config.h",1], "configuration")
    return inventory, files


def platform(test, a):
    default = (a.sysroot or Path("/"))/"usr/lib"/trial.TRIPLE/"qt6/mkspecs/linux-g++"
    path = (a.mkspec or default).resolve()
    if a.mkspec or (path/"qplatformdefs.h").is_file():
        need((path/"qplatformdefs.h").is_file() and path.name == "linux-g++", "Linux mkspec")
        test.flags += ("-isystem"+str(path),)
        return digest(read((path/"qplatformdefs.h").resolve())[0])
    return None


def generated(a):
    if a.autogen is None:
        return None
    root = a.autogen.resolve(strict=True)
    top = root/MOC
    block = read(top)[0]
    includes = re.findall(rb'(?m)^#include "([\w.-]+/moc_nodeinstanceserverinterface\.cpp)"',block)
    need(block.count(b"#include") == 1 and len(includes) == 1, "single generated moc file")
    actual = read(root/includes[0].decode())[0]
    need(b"Q_MOC_OUTPUT_REVISION != 68" in actual, "incompatible moc revision")
    return top


def compile_one(test, src, trace):
    t = test.tool
    env = t.env.copy()
    if trace:
        env.update(IGCC_EXPERIMENT_REGIONS="events", IGCC_EXPERIMENT_SEARCH="search",
                   IGCC_EXPERIMENT_FEATURES=str(TRACE))
        for p in LOGS:
            Path(p).unlink(missing_ok=True)
    run = subprocess.run(test.command(src, trace), env=env, stdin=subprocess.DEVNULL,
                         capture_output=True, timeout=300)
    need(run.returncode in (0,1) and not run.stdout and b"internal compiler error" not in run.stderr,
         (src.name, "unexpected compiler failure"))
    return run.returncode, run.stderr


def collect(test, status):
    def maybe(p):
        return read(p, 512 << 20)[0] if p.exists() else None
    obj, dep = maybe(test.output), maybe(DEP)
    if not status[0]:
        need(obj and dep and (test.tool.cross or obj.startswith(b"\x7fELF")), "missing product")
    return *status, obj, dep


def identity(result):
    status, err, obj, dep = result
    return dict(status=status, diagnostics=digest(err), output=digest(obj) if obj else None,
                deps=digest(dep) if dep else None)


def reason(status):
    if status[0]:
        if b"qplatformdefs.h" in status[1]:
            return "missing-linux-mkspec"
        if b"No such file or directory" in status[1]:
            return "missing-header"
        return "compile-error"
    return "diagnostic" if status[1] else None


def stream():
    log = read(TRACE)[0] if TRACE.exists() else None
    if not log:
        return {}
    parsed = parse(log)
    return {k.decode().removeprefix("QT_FEATURE_"):events(parsed,k) for k in sorted(parsed)}


def seed(test, src, bank, index):
    test.clear()
    start = clock()
    status = compile_one(test, src, True)
    compiled = clock()
    why = reason(status)
    seq = stream()
    if not why:
        if not seq.get(PERM):
            why = "no-definition"
        else:
            try:
                pin, proof = publish(test, src, bank)
            except (ValueError, OSError):
                why = "unsupported-input"
            else:
                why = proof["reason"]
                need(seq[PERM] == proof["sequence"], "wrong macro")
                index[test.action(src)] = pin
    stored = clock()
    old = collect(test,status)
    test.clear()
    fresh = collect(test, compile_one(test,src,False))
    need(old == fresh, (src.name,"seed mismatch"))
    return dict(source=digest(read(src)[0]), seed_ns=compiled-start, fill_ns=stored-compiled,
                initial=identity(old), baseline=reason(status) or "clean", rule=why,
                action=test.action(src), features=seq)


def edit(test, src, bank, index, replacement, row, base_first):
    def reference():
        test.clear()
        start = clock()
        status = compile_one(test, src, False)
        elapsed = clock()-start
        return elapsed, collect(test,status)
    if base_first:
        control_ns, control = reference()
    test.clear()
    start = clock()
    key = test.action(src)
    if key in index:
        verdict, payload = lookup(test, src, bank, index)
        need(verdict == row["rule"], (src.name,"inconsistent lookup"))
    else:
        verdict, payload = row["rule"], None
    looked = clock()
    if verdict == "candidate":
        restore(test,payload)
        status = (0,b"")
        end = clock()
        restored, rebuilt, filled = end-looked, 0, 0
    else:
        status = compile_one(test,src,True)
        compiled = clock()
        if key in index and not reason(status):
            publish(test,src,replacement)
        end = clock()
        restored, rebuilt, filled = 0, compiled-looked, end-compiled
    result = collect(test,status)
    if not base_first:
        control_ns, control = reference()
    need(result == control,(src.name,"edited status, diagnostics, product or depfile mismatch"))
    row.update(decision=verdict, final=identity(result), reference=identity(control), first=base_first,
               lookup_ns=looked-start, restore_ns=restored, rebuild_ns=rebuilt, store_ns=filled,
               total_ns=end-start, control_ns=control_ns)


def stats(rows, inventory):
    clean = [r for r in rows.values() if r["baseline"] == "clean"]
    known = set(inventory)
    all_keys = known.union(*(r["features"] for r in clean))
    result = {}
    for key in sorted(all_keys):
        seq = [r["features"].get(key,"") for r in clean]
        result[key] = dict(visible=sum("d" in s for s in seq), read=sum("u" in s for s in seq),
                           repeated=sum(s.count("d") > 1 for s in seq),
                           read_and_repeated=sum("u" in s and s.count("d")>1 for s in seq),
                           absent_query=sum("n" in s for s in seq), mutation=sum("x" in s for s in seq),
                           single_unused=seq.count("d"))
    return result


def summary(rows):
    clean = [r for r in rows.values() if r["baseline"]=="clean" and r["final"]["status"] == 0
             and r["final"]["diagnostics"] == digest(b"")]
    return dict(attempted=len(rows), baseline=dict(Counter(r["baseline"] for r in rows.values())),
                clean=len(clean), rules=dict(Counter(r["decision"] for r in clean)),
                changed=sum(r["initial"]["output"]!=r["final"]["output"] for r in clean),
                deps_changed=sum(r["initial"]["deps"]!=r["final"]["deps"] for r in clean),
                times={k:sum(r[k] for r in clean) for k in
                    ("control_ns","lookup_ns","restore_ns","rebuild_ns","store_ns","total_ns",
                     "seed_ns","fill_ns")})


def run(a):
    prepare(a)
    files = inventory(a.source)
    moc = generated(a)
    skipped = {} if moc else {MOC:"no-compatible-autogen"}
    if moc:
        files.append(moc)
    with chdir(a.work):
        test = Test(a)
        mkspec = platform(test,a)
        flags, inputs = definitions(a.work/"qt6")
        bank = Path("previous")
        new = Path("next")
        bank.mkdir(mode=0o700)
        new.mkdir(mode=0o700)
        rows, index, active = {}, {}, []
        for src in files:
            if not src.is_file() or src.is_symlink():
                skipped[src.name] = "missing-source"
                continue
            row = rows[src.name] = seed(test,src,bank,index)
            active.append(src)
            print("seed",src.name,row["rule"],row["features"].get(PERM),flush=True)
        header = test.edit()
        for i,src in enumerate(active):
            row = rows[src.name]
            edit(test,src,bank,index,new,row,i%2 == 0)
            print("edit",src.name,row["decision"],flush=True)
        need(len(rows)+len(skipped)==COUNT, "target denominator")
        report = dict(format=1, kind=test.manifest["kind"], images=test.tool.identities,
                      target=COUNT, cmake=CMAKE, skipped=skipped, mkspec=mkspec, header=header,
                      config=inputs, inventory=flags, rows=rows, features=stats(rows,flags),
                      summary=summary(rows), script=digest(Path(__file__).resolve().read_bytes()),
                      native=digest(Path(native.__file__).read_bytes()))
        with Path("report.json.gz").open("xb") as f:
            f.write(gzip.compress(canonical(report)+b"\n",mtime=0))
        print(report["summary"],report["features"][PERM],flush=True)


if __name__=="__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--mkspec", type=Path, help="optional Qt 6.8.2 mkspecs/linux-g++")
    parser.add_argument("--autogen", type=Path, help="optional matching commands_autogen directory")
    args = options(parser)
    if args.mkspec:
        args.mkspec = args.mkspec.resolve(strict=True)
    run(args)
