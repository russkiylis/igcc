#!/usr/bin/env python3
"""Identify which bytes fail the ccache single-preprocessor comparison on a real CMake target."""
import argparse
from collections import Counter
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import tempfile
import experiment as e
from qt import Case, call, configure, digest, require

ONLY = ("none", "cpp", "once")
FLAGS = ("normal", "no-record", "no-debug")


def elf(out, env, file):
    records = call(out, env, "readelf", "-WS", file)
    sections = {}
    raw = file.read_bytes()
    for line in records.splitlines():
        result = re.match(r"^\s*\[\s*(\d+)\]\s+(\.\S+)\s+(\S+)\s+\w+\s+(\w+)\s+(\w+)", line)
        if result:
            i, name, kind, off, length = result.groups()
            if kind != "NOBITS":
                start = int(off, 16)
                sections[i+" "+name] = digest(raw[start:start+int(length, 16)])
    require(any(" .text" in k for k in sections), "no text")
    return sections


def build(out, env, tokens, mode, flags):
    with tempfile.TemporaryDirectory(dir=out.parent) as td:
        local = e.fresh_cache(env, td)
        local["IGCC_CACHE"] = "0" if mode=="none" else "cpp"
        if mode == "once":
            local["CCACHE_NOCPP2"] = "1"
        cachelog = Path(td)/"cache.log"
        local["CCACHE_LOGFILE"] = str(cachelog)
        if flags != "normal":
            tokens = [*tokens, "-g0" if flags=="no-debug" else "-gno-record-gcc-switches"]
        obj = out/tokens[tokens.index("-o")+1]
        dep = out/tokens[tokens.index("-MF")+1]
        obj.parent.mkdir(exist_ok=True, parents=True)
        obj.unlink(missing_ok=True)
        dep.unlink(missing_ok=True)
        diagnostics = call(out, local, *tokens)
        require(obj.is_file() and dep.is_file(), "missing compiler output")
        stripped = Path(td)/"stripped.o"
        call(out, env, "objcopy", "--strip-debug", obj, stripped)
        text = call(out, env, "readelf", "-wi", obj) if flags!="no-debug" else ""
        producer = next((s.split("DW_AT_producer", 1)[1].split("GNU C++", 1)[-1].strip()
                         for s in text.splitlines() if "DW_AT_producer" in s), "")
        require("/" not in producer and len(producer)<500, "check producer before publication")
        if mode != "none":
            log = cachelog.read_text()
            require("Result: cache_miss" in log, "not a cold miss")
            expected = "false" if mode == "once" else "true"
            require("run_second_cpp = "+expected in log, "second pass selection")
            executed = [line for line in log.splitlines() if re.search(r"\] Executing:? ", line) and " -c " in line]
            require(bool(executed), "no compiler command")
            used_output = bool(re.search(r"\.ii(?:\s|$)| -fpreprocessed(?:\s|$)", executed[-1]))
            require(used_output == (mode=="once"), "preprocessed input selection")
        return dict(object=digest(obj.read_bytes()), stripped=digest(stripped.read_bytes()),
                    dependencies=digest(dep.read_bytes()), producer=producer,
                    diagnostic=digest(diagnostics.encode())), elf(out, local, obj)


def run(tmp, plot, names):
    env = e.private_env(tmp) | {"IGCC_PIPE": "0"}
    tool, compiler = e.build_driver(tmp, env)
    cxx = tool.with_name("ig++")
    compiler["cc1plus"] = digest(Path(call(tmp, env, cxx, "-print-prog-name=cc1plus")).read_bytes())
    case = Case(tmp/"source", 11, 1)
    initial = case.create()
    out = tmp/"build"
    (tmp/"plot").mkdir()
    shutil.copyfile(plot/"qcustomplot.h", tmp/"plot/qcustomplot.h")
    configure(tmp, case, out, cxx, env, "Debug", tmp/"plot")
    call(out, env, "ninja", "-j2", "edit_autogen")
    commands = call(out, env, "ninja", "-t", "commands", "edit")
    results = dict(machine=os.uname().machine, initial=initial, compiler=compiler,
                   script=digest(Path(__file__).read_bytes()), units={})
    for name in names:
        tokens, = [c for c in map(shlex.split, commands.splitlines()) if "-c" in c
                   and Path(c[c.index("-o")+1]).name == name]
        unit = results["units"][name] = {}
        for flags in FLAGS:
            row = unit[flags] = {}
            for mode in ONLY:
                doc, sections = build(out, env, tokens, mode, flags)
                if mode == "none":
                    normal = sections
                changes = Counter(k.split()[1].split(".")[1] for k in set(sections)|set(normal)
                                  if sections.get(k) != normal.get(k))
                row[mode] = dict(**doc, changed=dict(sorted(changes.items())))
            require(row["none"] == row["cpp"], "baseline cpp differs")
            print(name, flags, "mismatch:",
                  [k for k in row["none"] if row["none"][k] != row["once"][k]],
                  row["once"]["changed"], flush=True)
    return results


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("out", type=Path)
    p.add_argument("plot", type=Path)
    p.add_argument("--name", action="append")
    args = p.parse_args()
    with tempfile.TemporaryDirectory(prefix="once-check-") as d:
        data = run(Path(d), args.plot.resolve(), args.name or ["channel00007.cpp.o", "mocs_compilation.cpp.o", "main.cpp.o"])
    args.out.write_text(json.dumps(data, indent=2)+"\n")
