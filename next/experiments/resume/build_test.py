#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""CMake + Ninja + Qt5. Only one designated, fixed command can be resumed."""
from argparse import ArgumentParser
from contextlib import ExitStack
import json
import os
from pathlib import Path
import re
import select
import shlex
import signal
import socket
from statistics import median
import subprocess
import sys
from tempfile import TemporaryDirectory, TemporaryFile
from time import monotonic, monotonic_ns

from cases import ROOT
from driver import ENV, Job, Parent, compiler, digest, require, run
from launch import identity

sys.path.insert(0, str(ROOT/"bench/edit"))
import fixture

HERE = Path(__file__).resolve().parent
LAUNCH = ["/usr/bin/python3", "-B", str(HERE/"launch.py")]
JOBS = "2"


def stable_inputs(project, source, cut):
    # Only the generated flat Qt fixture, with a read-only system toolchain.
    # Include file names and metadata, not just last run's positive deps.
    entries = []
    for path in sorted(project.iterdir()):
        require(path.is_file() and not path.is_symlink(), "unexpected test input")
        if path == source:
            entries.append((path.name, digest(path.read_bytes()[:cut])))
        else:
            st = path.stat()
            entries.append((path.name, st.st_dev, st.st_ino, st.st_mtime_ns, digest(path.read_bytes())))
    return entries


def query(cwd, *args):
    proc = run(list(args), cwd)
    require(proc.returncode == 0, (args[:3], proc.stderr[-800:], proc.stdout[-800:]))
    return proc.stdout.decode()


def ninja_command(cwd, tool, source, target, launched):
    lines = query(cwd, "ninja", "-t", "commands", target).splitlines()
    args = shlex.split(lines[-1])
    prefix = LAUNCH if launched else []
    require(args[:len(prefix) + 1] == prefix + [str(tool)], ("tool", args[:6]))
    args = args[len(prefix):]
    require(args[-9:] == ["-MD", "-MT", target, "-MF", target + ".d",
                          "-o", target, "-c", str(source)], args[-10:])
    flags = args[1:-9]
    require(all(f.startswith(("-D", "-I", "-isystem", "/usr/include/",
                              "/usr/lib/x86_64-linux-gnu/qt5/mkspecs/linux-g++",
                              "/usr/lib/aarch64-linux-gnu/qt5/mkspecs/linux-g++", "-O", "-g",
                              "-std=", "-fPIC", "-fPIE", "-fno-omit-frame-pointer")) for f in flags),
            ("unexpected flag", flags))
    require(not any("pch" in f.lower() or "unity" in f.lower() for f in args), "PCH or unity")
    return args, flags


class Session:
    def __init__(self, base, cwd, tool, target, source, args, flags):
        self.source = source
        self.tool = tool
        cut = source.read_bytes().index(b"\n\n") + 1
        self.job = Job(cwd, source, base, flags, cut, target)
        self.signature = identity(str(cwd), args)
        self.parent = None
        self.state = None
        self.events = []
        self.path = str(base/"control")
        self.env = ENV | dict(RESUME_PIPE=self.path, RESUME_SOURCE=str(source),
                              RESUME_COMMAND=self.signature)

    def __enter__(self):
        self.listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.listener.bind(self.path)
        self.listener.listen(1)
        return self

    def discard(self):
        if self.parent:
            self.parent.close()
            self.parent = None

    def __exit__(self, *exc):
        self.listener.close()
        self.discard()

    def request(self):
        with self.listener.accept()[0] as pipe:
            pipe.settimeout(5)
            signature = pipe.recv(64, socket.MSG_WAITALL)
            require(signature == self.signature.encode("ascii"), "unexpected compiler invocation")
            self.build_one(pipe)

    def build_one(self, pipe):
        job = self.job
        before = stable_inputs(self.source.parent, self.source, job.cut)
        event = {}
        if self.state != before:
            event["action"] = "replace" if self.state else "start"
            self.discard()
            self.parent = Parent(job, self.tool).__enter__()
            event["setup_ns"] = self.parent.setup_ns
            event["rss_kib"] = self.parent.rss_kib
            self.state = before
        else:
            event["action"] = "reuse"
        p = self.parent.compile()
        require(before == stable_inputs(self.source.parent, self.source, job.cut), "fixture changed")
        if p.status or p.diagnostics or not p.obj or not p.deps:
            # Preserve the normal driver's diagnostics and status.
            self.discard()
            self.state = None
            event["action"] = "fallback"
            self.events.append(event)
            pipe.sendall(b"d")
            return
        event.update(compile_ns=p.elapsed, obj=digest(p.obj), **p.detail)
        self.events.append(event)
        job.dep.replace(job.cwd/(job.target + ".d"))
        job.obj.replace(job.cwd/job.target)
        pipe.sendall(b"c")


def build(folder, session=None):
    # A pidfd lets the single controller wait for either CMake or the
    # hard-coded compile request. The protocol never accepts a command line.
    cmd = ["cmake", "--build", folder, "--parallel", JOBS]
    env = session.env if session else ENV
    with TemporaryFile() as log:
        begin = monotonic_ns()
        p = subprocess.Popen(cmd, cwd=folder, env=env, start_new_session=True,
                             stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT)
        try:
            with ExitStack() as stack:
                pidfd = os.pidfd_open(p.pid)
                stack.callback(os.close, pidfd)
                watch = [pidfd, session.listener] if session else [pidfd]
                deadline = monotonic() + 300
                while True:
                    readable = select.select(watch, [], [], max(0, deadline - monotonic()))[0]
                    require(readable, "CMake build timed out")
                    if pidfd in readable:
                        break
                    session.request()
                status = p.wait()
                elapsed = monotonic_ns() - begin
        finally:
            if p.poll() is None:
                try:
                    os.killpg(p.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                p.wait()
        if status:
            log.seek(max(0, log.tell() - 2000))
            raise ValueError(log.read().decode(errors="replace"))
    return elapsed


def configure(base, src, tool, launched):
    folder = base/("resume" if launched else "direct")
    args = ["cmake", "-S", src, "-B", folder, "-G", "Ninja",
            f"-DCMAKE_CXX_COMPILER={tool}", "-DCMAKE_CXX_FLAGS=-O0 -g0",
            "-DEDIT_PCH=OFF", "-DEDIT_BATCH=1", "-DCMAKE_EXE_LINKER_FLAGS=-fuse-ld=mold",
            "-DCMAKE_AUTOGEN_PARALLEL=2"]
    if launched:
        args.append("-DCMAKE_CXX_COMPILER_LAUNCHER=" + ";".join(LAUNCH))
    query(base, *args)
    return folder


def phases(rounds):
    return ["initial", "idle", *(["local"] * rounds), "private", "local", "undo", "idle"]


def check_build(folder, target, expected):
    data = query(folder, "ninja", "-t", "deps", target)
    require("VALID" in data and "stable.hpp" in data and "pipeline.hpp" in data and "local1.hpp" in data,
            data[:400])
    deps = [s.strip() for s in data.splitlines()[1:] if s.strip()]
    require(not any(s.endswith(".gch") for s in deps), "precompiled header")
    result = query(folder, folder/"edit").strip()
    require(result == str(expected), (result, expected))
    return dict(obj=digest((folder/target).read_bytes()), result=result,
                dependencies=len(deps), dependency_hash=digest("\n".join(deps).encode()))


def exercise(base, tool, units, rounds):
    project = fixture.Project(base/"project", "qt", units)
    fixture_sha = project.create()
    source = project.path/f"channel{project.local:05}.cpp"
    target = "CMakeFiles/channels.dir/" + source.name + ".o"
    paths = {tag: configure(base, project.path, tool, tag == "resume") for tag in ("direct", "resume")}
    args, flags = ninja_command(paths["resume"], tool, source, target, True)
    control, _ = ninja_command(paths["direct"], tool, source, target, False)
    require(control == args, "control and experiment commands differ")
    doc = dict(format=1, tool=compiler(tool), units=units, jobs=int(JOBS), pch=False, unity=False,
               fixture=fixture_sha, rounds=rounds, steps=[])
    with Session(base, paths["resume"], tool, target, source, args, flags) as session:
        serial = 0
        for i, action in enumerate(phases(rounds)):
            serial += 1
            project.edit(action, serial)
            order = ["direct", "resume"] if i % 2 == 0 else ["resume", "direct"]
            row = dict(action=action, order=order, serial=serial)
            for side in order:
                folder = paths[side]
                ns = build(folder, session if side == "resume" else None)
                row[side] = dict(ns=ns, **check_build(folder, target, project.expected()))
            require({k: v for k, v in row["direct"].items() if k != "ns"} ==
                    {k: v for k, v in row["resume"].items() if k != "ns"}, row)
            events = session.events
            session.events = []
            expected = {"initial": ["start"], "idle": [], "private": ["replace"]}.get(action, ["reuse"])
            require([event["action"] for event in events] == expected, (action, events))
            if events:
                require(row["resume"]["obj"] == events[0]["obj"], "product mismatch")
            row["events"] = events
            doc["steps"].append(row)
            print(action, i, *(f"{row[tag]['ns']/1e6:.1f}" for tag in ("direct", "resume")),
                  "ms", row["direct"]["result"], flush=True)
    edits = doc["steps"][2:2+rounds]
    medians = [median(r[tag]["ns"] for r in edits) for tag in ("direct", "resume")]
    print("local", *[round(m / 1e6, 1) for m in medians], "ms", round(medians[0]/medians[1], 3), "x")
    return doc


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("tool", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument("--units", type=int, choices=(9, 17, 33), default=9)
    cli.add_argument("--rounds", type=int, choices=(2, 4, 6, 8, 12), default=6)
    options = cli.parse_args()
    require(not options.output.exists(), "use new result path")
    with TemporaryDirectory() as d:
        doc = exercise(Path(d).resolve(), options.tool.absolute(), options.units, options.rounds)
        with options.output.open("x") as f:
            json.dump(doc, f, sort_keys=True, indent=2)
            f.write("\n")
