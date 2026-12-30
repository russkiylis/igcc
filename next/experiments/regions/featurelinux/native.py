#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""A private, single-header experiment. Do not call from a production build."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from time import monotonic_ns as clock

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT/"featuretrace"))
from check import TRACE, events, gate, history, parse
from measure import direct, trial
from store import HEX, canonical, digest, need, private, read, dependencies, parse as regions

KEY = b"QT_FEATURE_permissions"
DEP = Path("file.d")
LOGS = ("events", "search", str(TRACE))
QT = Path("usr/include")/trial.TRIPLE/"qt6"
PINS = json.loads((ROOT/"featuretrace/real.json").read_bytes())["results"]


def options(cli):
    for name in ("control", "trace", "source", "work"):
        cli.add_argument(name, type=Path)
    group = cli.add_mutually_exclusive_group()
    group.add_argument("--private", type=Path)
    group.add_argument("--sysroot", type=Path, help="assembly-only Mac harness check")
    cli.add_argument("--frozen", action="store_true", required=True)
    a = cli.parse_args()
    for name in ("control", "trace", "source", "sysroot", "private"):
        value = getattr(a, name)
        if value is not None:
            setattr(a, name, value.resolve(strict=True))
    need(not a.work.is_symlink(), "symlink workspace")
    a.work = a.work.resolve()
    need(not a.work.is_relative_to(a.source), "workspace within sources")
    return a


def prepare(a):
    os.umask(0o077)
    need(not a.work.exists() and not a.work.is_symlink(), "new workspace required")
    qt = (a.sysroot or Path("/"))/QT
    need(not a.work.is_relative_to(qt.resolve()), "workspace within Qt")
    a.work.mkdir(mode=0o700)
    shutil.copytree(qt, a.work/"qt6", symlinks=True)
    path = a.work/"qt6/QtCore/qtcore-config.h"
    need(path.resolve() == path and path.stat().st_nlink == 1 and
         digest(read(path)[0]) == PINS["header"], "expected private Qt 6.8.2 configuration")


def assembler(driver, env):
    def query(flag):
        p = subprocess.run([driver, flag], capture_output=True, text=True, env=env, timeout=30)
        need(not p.returncode and not p.stderr, "unsupported toolchain")
        return p.stdout.strip()
    need(query("-dumpmachine") == trial.TRIPLE and query("-dumpfullversion") == "16.2.0",
         "expected native x86-64 GCC 16.2.0")
    exe = shutil.which(query("-print-prog-name=as"), path=env["PATH"])
    need(exe, "assembler not found")
    return digest(read(Path(exe).resolve(), 512 << 20)[0])


def relocate(flag, qt, dest, source):
    prefix = "-isystem" + str(qt)
    if flag == prefix or flag.startswith(prefix + "/"):
        return "-isystem" + str(dest) + flag[len(prefix):]
    if flag.startswith("-I../src/"):
        return "-I" + str(source / flag.removeprefix("-I../src/"))
    return flag


class Test:
    def __init__(self, a):
        private(Path.cwd())
        need(Path.cwd() == a.work and a.frozen, "unstable workspace")
        self.header = a.work/"qt6/QtCore/qtcore-config.h"
        need(self.header.resolve() == self.header and self.header.stat().st_nlink == 1, "private copy")
        self.tool = t = trial.Tool(a.control, a.trace, a.sysroot, a.private, True)
        need(t.identities["base"] != t.identities["trace"], "independent images")
        t.env["TMPDIR"] = str(Path.cwd())
        if not t.cross:
            first, second = (assembler(d, t.env) for d in (t.ref, t.trial))
            need(first == second, "different assemblers")
            t.identities["assembler"] = first
        qt = (a.sysroot or Path("/"))/QT
        self.flags = tuple(relocate(s, qt, a.work/"qt6", a.source) for s in t.flags)
        # Only this exact -g, -O0 command is supported. There is no user flag input.
        expected = ("-std=gnu++20", "-O0", "-g", "-fPIC", "-frandom-seed=regions",
                    "-Werror=date-time", "-DQT_CORE_LIB", "-DQT_GUI_LIB", "-fdiagnostics-color=never")
        need(self.flags[:len(expected)] == expected and
             (gate.options(self.flags) if t.cross else all(s.startswith(("-I/", "-isystem/"))
                 for s in self.flags[len(expected):])), "unsupported command")
        self.output = t.output
        self.files = [a.source/f for f in trial.FILES]
        self.inputs = {src.name: digest(read(src)[0]) for src in self.files}
        need(self.inputs == {k: v["source"] for k,v in PINS["units"].items()}, "four original inputs")
        self.manifest = dict(kind="assembly" if t.cross else "object", images=t.identities,
                             sources=self.inputs, actions={s.name: self.action(s) for s in self.files})

    def command(self, src, instrument):
        t = self.tool
        flags = ["-MD", "file.d"] if t.cross else ["-c", "-MD", "-MF", "file.d"]
        driver = t.trial if instrument else t.ref
        return [str(driver), *self.flags, *flags, "-MT", "file.o", str(src), "-o", str(self.output)]

    def action(self, src):
        return digest(canonical([self.command(src, True), self.command(src, False), self.tool.env,
                                 self.tool.identities, str(Path.cwd()), str(self.header), KEY.decode()]))

    def invoke(self, src, instrument):
        env = self.tool.env.copy()
        if instrument:
            env.update(IGCC_EXPERIMENT_REGIONS="events", IGCC_EXPERIMENT_SEARCH="search",
                       IGCC_EXPERIMENT_FEATURES=str(TRACE))
            for p in LOGS:
                Path(p).unlink(missing_ok=True)
        run = subprocess.run(self.command(src, instrument), env=env, stdin=subprocess.DEVNULL,
                             capture_output=True, timeout=300)
        need(not run.returncode and not run.stdout and not run.stderr,
             (src.name, run.returncode, run.stderr[:360]))

    def clear(self):
        self.output.unlink(missing_ok=True)
        DEP.unlink(missing_ok=True)

    def outputs(self):
        obj, dep = read(self.output, 512 << 20)[0], read(DEP)[0]
        need(len(obj) > 100 and (self.tool.cross or obj.startswith(b"\x7fELF")), "product type")
        return obj, dep

    def edit(self):
        old = read(self.header)[0]
        new = gate.switch(old, KEY)
        need(new and PINS["header"] in (digest(old), digest(new)), "unsupported edit")
        need(self.header.resolve() == self.header and self.header.stat().st_nlink == 1, "private header")
        self.header.write_bytes(new)
        return [digest(old), digest(new)]


def proof(data, selected, logs):
    raw, _, feature = logs
    regions(raw)
    prefix = b"f %d %d " % selected
    visits = [r for r in raw.splitlines() if r.startswith(prefix)]
    stream = parse(feature)
    reason = history(stream, KEY, selected)
    if visits != [prefix + str(len(data)).encode()]:
        reason = "visit-count"
    need(gate.switch(data, KEY), "header syntax")
    return dict(sequence=events(stream, KEY), visits=len(visits), reason=reason or "candidate")


def publish(test, src, bank):
    private(bank)
    key = test.action(src)
    product, dep = test.outputs()
    need(dependencies(dep)[0].resolve() == src.resolve(), "wrong translation unit")
    logs = [read(Path(p))[0] for p in LOGS]
    data, stamp, selected = direct.inspect(direct.queries(logs[1]), dep, test.header)
    decision = proof(data, selected, logs)
    folder = bank/key
    folder.mkdir(mode=0o700)
    parts = dict(zip(LOGS, logs), selected=data, dep=dep, product=product)
    fields = {p:digest(value) for p, value in parts.items()}
    meta = canonical(dict(format=1, action=key, selected=list(selected), fields=fields,
                          stamp=stamp, **decision))
    for path, value in parts.items():
        (folder/path).write_bytes(value)
    (folder/"meta").write_bytes(meta)
    return digest(meta), decision


def load_part(folder, meta, name):
    need(name in (*LOGS, "selected", "dep", "product"), "unknown cache part")
    value = read(folder/name, (512 if name=="product" else 64) << 20)[0]
    need(digest(value) == meta["fields"][name], "invalid cache part")
    return value


def lookup(test, src, bank, index):
    private(bank)
    key = test.action(src)
    folder = bank/key
    private(folder)
    raw = read(folder/"meta")[0]
    need(digest(raw) == index[key], "invalid manifest")
    meta = json.loads(raw)
    need(meta["format"] == 1 and meta["action"] == key, "different action")
    def get(name):
        return load_part(folder, meta, name)
    old = get("selected")
    logs = [get(name) for name in LOGS]
    selected = tuple(meta["selected"])
    reason = proof(old, selected, logs)
    need(all(meta[k] == v for k,v in reason.items()), "stored decision")
    if reason["reason"] != "candidate":
        return reason["reason"], None
    dep = get("dep")
    need(dependencies(dep)[0].resolve() == src.resolve(), "wrong source")
    data, stamp, actual = direct.inspect(direct.queries(logs[1]), dep, test.header)
    if selected != actual or stamp != meta["stamp"] or data != gate.switch(old, KEY):
        return "inputs", None
    return "candidate", (folder, meta, dep)


def restore(test, payload):
    folder, meta, dep = payload
    product = load_part(folder, meta, "product")
    test.output.write_bytes(product)
    DEP.write_bytes(dep)


def signatures(pair):
    return [digest(item) for item in pair]


def seed(test, bank, sources):
    bank.mkdir(mode=0o700)
    index, rows = {}, {}
    for src in sources:
        test.clear()
        start = clock()
        test.invoke(src, True)
        compiled = clock()
        pin, trace = publish(test, src, bank)
        index[test.action(src)] = pin
        end = clock()
        original = test.outputs()
        test.clear()
        test.invoke(src, False)
        need(test.outputs() == original, "seed disagreement")
        need(trace == (dict(sequence="ddu", visits=2, reason="visit-count") if src.name=="imagecontainer.cpp"
                       else dict(sequence="d", visits=1, reason="candidate")), (src.name, trace))
        rows[src.name] = dict(compile_ns=compiled-start, store_ns=end-compiled,
                              before=signatures(original), **trace)
    return dict(index=index, rows=rows, context=test.manifest, header=digest(read(test.header)[0]))


def candidate(test, src, bank, index, replacement):
    start = clock()
    reason, payload = lookup(test, src, bank, index)
    found = clock()
    if reason == "candidate":
        restore(test, payload)
        end = clock()
        return dict(decision=reason, lookup_ns=found-start, restore_ns=end-found,
                    rebuild_ns=0, store_ns=0, total_ns=end-start)
    test.invoke(src, True)
    compiled = clock()
    publish(test, src, replacement)
    end = clock()
    return dict(decision=reason, lookup_ns=found-start, restore_ns=0,
                rebuild_ns=compiled-found, store_ns=end-compiled, total_ns=end-start)


def measure(test, bank, state, sources, reverse):
    need(state["context"] == test.manifest and state["header"] == digest(read(test.header)[0]),
         "action, toolchain or header changed between processes")
    order = ["trial", "base"] if reverse else ["base", "trial"]
    rows = state["rows"]
    saved = {}
    replacement = bank/"replacement"
    replacement.mkdir(mode=0o700)
    transition = test.edit()
    for mode in order:
        for src in sources:
            test.clear()
            row = rows[src.name]
            if mode == "base":
                start = clock()
                test.invoke(src, False)
                row["base_ns"] = clock()-start
            else:
                row["trial"] = candidate(test, src, bank, state["index"], replacement)
            current = test.outputs()
            if mode == order[0]:
                saved[src.name] = current
            else:
                need(saved[src.name] == current, "object or depfile disagreement")
            row[mode+"_result"] = signatures(current)
    # The Mac frontend emits different assembly for ImageContainer. On the
    # pinned native Debian build the assembled ELF bytes stay unchanged.
    # This observation never authorizes a hit. The two visits require a miss.
    effects = {name:dict(sequence=row["sequence"], visits=row["visits"],
                        decision=row["trial"]["decision"],
                        product_changed=row["before"][0] != row["base_result"][0],
                        deps_changed=row["before"][1] != row["base_result"][1],
                        control_matched=row["base_result"] == row["trial_result"])
               for name,row in rows.items()}
    print("verified-effects", json.dumps(effects,sort_keys=True), flush=True)
    save(bank/"effects.json", effects)
    for name, row in rows.items():
        changed = row["before"][0] != row["base_result"][0]
        image = name == "imagecontainer.cpp"
        need(changed == (test.tool.cross and image) and row["before"][1] == row["base_result"][1],
             (name, "unexpected effect"))
        need(row["trial"]["decision"] == row["reason"], "unexpected lookup")
        need((row["sequence"],row["trial"]["decision"],row["trial"]["rebuild_ns"]>0)
             == (("ddu","visit-count",True) if image else ("d","candidate",False)),
             "wrong feature history or rebuild")
    totals = {n:sum(row["trial"][n] for row in rows.values()) for n in
              ("lookup_ns", "restore_ns", "rebuild_ns", "store_ns", "total_ns")}
    totals["base_ns"] = sum(row["base_ns"] for row in rows.values())
    print(order, {k:round(v/1e9, 6) for k,v in totals.items()}, flush=True)
    return dict(order=order, sources=[s.name for s in sources], rows=rows, totals=totals, header=transition)


def report(mode, context, passes):
    need(len(passes) == 2 and passes[0]["header"] == passes[1]["header"][::-1], "round trip")
    for key, first in passes[0]["rows"].items():
        second = passes[1]["rows"][key]
        need(first["before"] == second["base_result"] and first["base_result"] == second["before"],
             "independent passes disagree")
    names = ("native.py", mode+".py")
    scripts = {n:digest((HERE/n).read_bytes()) for n in names}
    return dict(format=1, mode=mode, context=context, passes=passes, scripts=scripts)


def save(path, data):
    with path.open("x") as f:
        json.dump(data, f, sort_keys=True, indent=2)
        f.write("\n")
