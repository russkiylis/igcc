#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""CMake clean builds of the frozen Qt fixture with one parent per busy job slot."""
from argparse import ArgumentParser
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
from queue import Queue
import shlex
import socket
from statistics import median
from tempfile import TemporaryDirectory
from time import monotonic_ns

from bench import HERE, PREFIX, build_test, compiler, digest, Job, Parent, require, stage
from build_test import build, fixture, identity, query
from driver import ENV

CLIENT = ["/usr/bin/python3", "-B", str(HERE/"client.py")]


def target(src):
    return "CMakeFiles/channels.dir/" + src.name + ".o"


def configure(base, src, tool, launched):
    base.mkdir()
    args = ["cmake", "-S", src, "-B", base, "-G", "Ninja", f"-DCMAKE_CXX_COMPILER={tool}",
            "-DCMAKE_CXX_FLAGS=-O0 -g0", "-DEDIT_PCH=OFF", "-DEDIT_BATCH=1",
            "-DCMAKE_EXE_LINKER_FLAGS=-fuse-ld=mold", "-DCMAKE_AUTOGEN_PARALLEL=2"]
    if launched:
        args.append("-DCMAKE_CXX_COMPILER_LAUNCHER=" + ";".join(CLIENT))
    query(base, *args)
    commands = {}
    for p in sorted(src.glob("channel*.cpp")):
        leaf = target(p)
        args = shlex.split(query(base, "ninja", "-t", "commands", leaf).splitlines()[-1])
        lead = CLIENT if launched else []
        require(args[:len(lead)+1] == [*lead, str(tool)] and
                args[-9:] == ["-MD", "-MT", leaf, "-MF", leaf + ".d", "-o", leaf, "-c", str(p)],
                "unexpected Ninja command")
        commands[p] = args[len(lead):]
    require(len({tuple(cmd[1:-9]) for cmd in commands.values()}) == 1, "compiler flags differ")
    return commands


class Lane:
    def __init__(self, directory, index):
        self.directory = directory/str(index)
        self.directory.mkdir()
        self.index = index
        self.parent = None
        self.events = []

    def create(self, source, args, cwd):
        # Start lazily, inside the very first CMake invocation in this slot.
        job = Job(cwd, source, self.directory, args[1:-9], len(PREFIX), target(source))
        self.parent = Parent(job, args[0]).__enter__()

    def compile(self, source, args, cwd):
        event = dict(file=source.name, lane=self.index)
        if not self.parent:
            self.create(source, args, cwd)
            event.update(setup_ns=self.parent.setup_ns, rss_kib=self.parent.rss_kib)
        stage(self.parent, source)
        obj = self.parent.compile().success()
        require(not obj.diagnostics, f"unexpected compiler diagnostics: {obj.diagnostics[:250]!r}")
        leaf = target(source)
        require(obj.deps.startswith(leaf.encode() + b":") and bytes(source) in obj.deps,
                "wrong dependency target or source")
        job = self.parent.job
        job.dep.replace(cwd/(leaf + ".d"))
        job.obj.replace(cwd/leaf)
        event.update(compile_ns=obj.elapsed, obj=digest(obj.obj), **obj.detail)
        self.events.append(event)

    def close(self):
        if self.parent:
            self.parent.close()


class Run:
    """Compiler requests are signatures only. No command or path comes from a client."""
    def __init__(self, root, folder, commands):
        self.folder = folder
        self.commands = {identity(str(folder), args).encode(): (p, args) for p, args in commands.items()}
        require(len(commands) == len(self.commands), "ambiguous commands")
        self.root = root
        self.path = str(root/"request")
        self.env = ENV | dict(RESUME_PIPE=self.path, FAMILY_ROOT=str(next(iter(commands)).parent)+"/",
                              FAMILY_COMMANDS=",".join(k.decode() for k in self.commands))

    def __enter__(self):
        self.root.mkdir(mode=0o700)
        self.lanes = [Lane(self.root, i) for i in range(2)]
        self.free = Queue()
        for lane in self.lanes:
            self.free.put(lane)
        self.listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.listener.bind(self.path)
        self.listener.listen(2)
        self.pool = ThreadPoolExecutor(max_workers=len(self.lanes))
        self.work = []
        return self

    def request(self):
        pipe, _ = self.listener.accept()
        self.work.append(self.pool.submit(self.handle, pipe))

    def handle(self, pipe):
        with pipe:
            pipe.settimeout(10)
            signature = pipe.recv(64, socket.MSG_WAITALL)
            require(signature in self.commands, "unknown invocation")
            source, args = self.commands[signature]
            lane = self.free.get(timeout=10)
            try:
                lane.compile(source, args, self.folder)
            finally:
                self.free.put(lane)
            pipe.sendall(b"c")

    def __exit__(self, *exc):
        self.listener.close()
        self.pool.shutdown(wait=True)
        try:
            for future in self.work:
                future.result()
        finally:
            for lane in self.lanes:
                lane.close()


def outputs(folder, commands, answer):
    binary = folder/"edit"
    require(query(folder, binary).strip() == str(answer), "wrong application result")
    products = {}
    for source in commands:
        leaf = target(source)
        deps = query(folder, "ninja", "-t", "deps", leaf).splitlines()
        entries = [line.strip() for line in deps[1:] if line.strip()]
        require("(VALID)" in deps[0] and str(source) in entries and len(entries) > 100
                and not any(s.endswith(".gch") for s in entries), "wrong dependency set")
        products[source.name] = dict(obj=digest((folder/leaf).read_bytes()), count=len(entries),
                                     deps=digest("\n".join(entries).encode()))
    extra = {str(p.relative_to(folder)): digest(p.read_bytes()) for p in sorted(folder.rglob("*.o"))
             if "edit.dir" in p.relative_to(folder).parts}
    require(sorted(Path(p).name for p in extra) == ["main.cpp.o", "mocs_compilation.cpp.o"],
            "expected main and moc objects")
    return dict(products=products, result=answer, binary=digest(binary.read_bytes()), extra=extra)


def cold(base, project, tool, side, limit=None):
    folder = base/side
    group = side == "family"
    commands = configure(folder, project.path, tool, group)
    sources = list(commands)
    require(len(sources) == project.n and all(p.read_bytes().startswith(PREFIX) for p in sources),
            "source shape")
    require(not any((folder/target(p)).exists() for p in sources) and not (folder/"edit").exists(),
            "not a clean build")
    start = monotonic_ns()
    if group:
        selected = {p: commands[p] for p in sources[:limit]}
        with Run(base/"control", folder, selected) as session:
            build(folder, session)
        events = [e for lane in session.lanes for e in lane.events]
    else:
        build(folder)
        events = []
    elapsed = monotonic_ns() - start
    result = outputs(folder, commands, project.expected())
    if group:
        require(sorted(e["file"] for e in events) == sorted(p.name for p in selected), "missed work")
        require(all(e["obj"] == result["products"][e["file"]]["obj"] for e in events), "stale object")
    return dict(ns=elapsed, events=events, **result), commands


def measure(root, tool, units, rounds, ref, limit=None):
    require(limit is None or 0 < limit < units, "bad whitelist size")
    project = fixture.Project(root/"project", "qt", units)
    source = project.create()
    doc = dict(format=1, tool=compiler(tool), reference=compiler(ref), units=units, jobs=2, eligible=limit or units-1,
               pch=False, unity=False, fixture=source, rounds=[])
    for i in range(rounds):
        run_dir = root/str(i)
        run_dir.mkdir()
        order = ["direct", "family"] if i % 2 == 0 else ["family", "direct"]
        row = dict(order=order)
        commands = {}
        for side in order:
            row[side], commands[side] = cold(run_dir, project, tool, side, limit)
            print(i, side, round(row[side]["ns"]/1e9, 3), row[side]["binary"][:12], flush=True)
        require(commands["direct"] == commands["family"], "different base flags")
        for k in ("products", "extra", "result", "binary"):
            require(row["family"][k] == row["direct"][k], f"{k} differ")
        require(fixture.digest_tree(project.path) == source, "changed source")
        doc["rounds"].append(row)
    direct, family = (median(r[tag]["ns"] for r in doc["rounds"]) for tag in ("direct", "family"))
    print(f"{units} units, {direct/1e9:.3f} -> {family/1e9:.3f} s, {direct/family:.3f}x", flush=True)
    doc["released"], _ = cold(root, project, ref, "released")
    for k in ("products", "extra", "result", "binary"):
        require(doc["released"][k] == row["direct"][k], f"released {k} differ")
    return doc


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("tool", type=Path)
    cli.add_argument("ref", type=Path)
    cli.add_argument("out", type=Path)
    cli.add_argument("--units", type=int, choices=(9, 17, 33), default=9)
    cli.add_argument("--rounds", type=int, choices=(1, 2, 4, 6), default=1)
    cli.add_argument("--limit", type=int, help="allow only the first N channel commands")
    args = cli.parse_args()
    require(not args.out.exists(), "output exists")
    with TemporaryDirectory() as tmp:
        result = measure(Path(tmp).resolve(), args.tool.absolute(), args.units, args.rounds,
                         args.ref.absolute(), args.limit)
        with args.out.open("x") as f:
            json.dump(result, f, indent=2, sort_keys=True)
            f.write("\n")
