#!/usr/bin/python3 -IB
# SPDX-License-Identifier: GPL-3.0-or-later
"""Research launcher for editing one trusted C++ file with a unique include sequence."""
from argparse import ArgumentParser
from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Lock
from time import monotonic_ns

HERE = Path(__file__).resolve().parent
ENGINE = Path("/usr/lib/igcc-lab")
# The command is also usable as one downloaded script with the installed lab2.
# Test code imports the matching repository modules without a Debian image.
if __name__ == "__main__" and (ENGINE/"session.py").is_file():
    sys.path.insert(0, str(ENGINE))
elif HERE.name == "focus" and HERE.parent.name == "experiments" and (HERE.parents[1]/"launch/session.py").is_file():
    sys.path.insert(0, str(HERE.parents[1]/"launch"))
else:
    raise SystemExit("focus needs the Debian 13 amd64 packages igcc 0.5.0 exp2 and igcc-lab 0.5.1 lab2")
import session
import routes
from routes import Index, Task, enabled, need, plan, signature
from workers import Branch, Job, Slot, digest, output_paths, publish, same, stamp
from driver import run

if session.VERSION != "0.5.1~lab2":
    raise SystemExit("focus needs igcc-lab 0.5.1 lab2")

# An offset is only a suggestion. libcpp must actually stop at this byte
# after completing the directive, then validate the prefix on each request.
INCLUDE = re.compile(rb'[ \t]*#[ \t]*include[ \t]+(?:"[a-zA-Z0-9_./+-]+"|<[a-zA-Z0-9_./+-]+>)'
                     rb'[ \t]*(?://[\x20-\x3e\x40-\x5b\x5d-\x7e]*)?\n')
TRIVIA = re.compile(rb'[ \t]*(?://[\x20-\x3e\x40-\x5b\x5d-\x7e]*)?\n')
LIMIT = 65536
DEBUG = frozenset(("-g", "-g1", "-g2", "-g3", "-ggdb", "-gdwarf-4", "-gdwarf-5"))
EXTRA = routes.EXTRA | DEBUG


def boundary(data):
    cut = end = 0
    for line in data[:LIMIT].splitlines(keepends=True):
        if TRIVIA.fullmatch(line):
            end += len(line)
        elif INCLUDE.fullmatch(line):
            end += len(line)
            cut = end
        else:
            break
    need(0 < cut < len(data), "need a complete leading #include block and some code")
    return cut


def choose(rows, folder, src):
    need(isinstance(rows, list) and len(rows) <= 250000, "unexpected database size")
    hits = [r for r in rows if isinstance(r, dict) and r.get("file") == str(src)]
    need(len(hits) == 1, "need exactly one command for the selected source")
    row = hits[0]
    need(sum(isinstance(r, dict) and r.get("output") == row.get("output") for r in rows) == 1,
         "duplicate output")
    need(src.resolve(strict=True) == src, "indirect source")
    return command(row, folder, src)


def command(row, folder, src):
    need(row.get("file") == str(src), "unexpected source")
    out = row.get("output")
    need(row.get("directory") == str(folder) and plan.valid(out) and routes.OBJECT.fullmatch(out)
         and Path(out).name == src.name+".o" and out == str(Path(out))
         and ".." not in Path(out).parts and not Path(out).is_absolute(), "ambiguous build path")
    need(plan.BASENAME.fullmatch(src.name) and src.is_absolute() and len(src.name) <= 255
         and ".." not in src.parts and not src.is_relative_to(folder),
         "please select a regular C++ file outside the build tree")
    if "arguments" in row:
        args = row["arguments"]
        need(isinstance(args, list) and "command" not in row, "ambiguous command")
    else:
        text = row.get("command")
        need(isinstance(text, str) and len(text) <= 1 << 20, "invalid compiler command")
        args = routes.split_command(text)
    need(len(args) >= 5 and all(map(plan.valid, args)) and args[0] in routes.COMPILERS
         and args[-4:] == ["-o", out, "-c", str(src)], "unsupported compiler or suffix")
    flags = tuple(args[1:-4])
    normal = [a for a in args if a not in EXTRA]
    need(plan.flags(normal, str(src)) == tuple(a for a in flags if a not in EXTRA)
         and not any(a in EXTRA and b in plan.OPERANDS for b, a in zip(flags, flags[1:])),
         "unsupported flags")
    return Task(folder, src, out, args[0], flags, "single", b"", None)


class Selection(Index):
    def __init__(self, folder, env, src):
        super().__init__(folder, env, 1)
        self.source = src

    def read(self, refresh=False):
        now = self.fingerprint()
        if not refresh and self.identity == now:
            return self.tasks, True
        data = plan.regular(self.folder/"compile_commands.json", plan.MAX_DB)
        job = choose(json.loads(data), self.folder, self.source)
        need(self.fingerprint() == now, "database changed while reading")
        self.identity = now
        self.tasks = {signature(self.folder, job.command, self.env): job}
        return self.tasks, False


class SingleFile(Branch):
    """Preserve GCC's DWARF selection in the split assembly step for the selected file."""

    def compile(self):
        job = self.job
        if not any(arg in DEBUG for arg in job.flags):
            return super().compile()

        # The checkpoint protocol is the same as Parent.compile in resume/driver.py.
        # Reuse the driver to select the assembler's DWARF mode from the exact
        # ordered debug flags. Do not try to infer it from .file directives.
        flags = [a for a in job.flags if a == "-g0" or a in DEBUG]
        job.reset()
        start = monotonic_ns()
        self.send(b"c")
        code, rss, faults, user, system = self.receive(b"done", 5)
        split = monotonic_ns()
        diagnostics = b""
        if not code:
            proc = run([self.driver, *flags, "-c", job.asm, "-o", job.obj], job.cwd)
            need(not proc.stdout, "unexpected assembler output")
            code = proc.returncode
            diagnostics = proc.stderr
        end = monotonic_ns()
        return job.result(code, self.prefix_diagnostics + self.diagnostics() + diagnostics, end-start,
                          frontend_ns=split-start, assemble_ns=end-split,
                          maxrss_kib=rss, minor_faults=faults, user_us=user, system_us=system)


class Focus(Slot):
    """One parent per source, never a switch to a sibling or a second level."""
    def __init__(self, root, engine=ENGINE):
        super().__init__(root, 0, engine)
        self.lock = Lock()

    @contextmanager
    def reserve(self, task):
        if not self.lock.acquire(blocking=False):
            yield None
        else:
            try:
                yield self
            finally:
                self.lock.release()

    def perform(self, task, check, editing, event):
        old = stamp(task.path)
        data = plan.regular(task.path, plan.MAX_SOURCE, LIMIT+1)
        try:
            cut = boundary(data)
        except ValueError:
            return "no leading includes"
        output_paths(task)
        key = (task, data[:cut])
        if self.group != key:
            self.close()
            job = Job(task.folder, task.path, self.directory, list(task.flags), cut, task.output)
            self.parent = SingleFile(job, self.engine/"cxx").__enter__()
            self.group = key
            event.update(setup_ns=self.parent.setup_ns, tokens=self.parent.tokens,
                         rss_kib=self.parent.rss_kib, search=self.parent.observe(), prefix_bytes=cut)
        p = self.parent
        if p.prefix_diagnostics:
            return "prefix diagnostic"
        value = p.compile()
        event.update(trial_ns=value.elapsed, **value.detail)
        if value.status or value.diagnostics:
            event.update(status=value.status, diagnostic_bytes=len(value.diagnostics),
                         diagnostic_sha256=digest(value.diagnostics))
            if value.status == 125 and b"igcc-resume:" in value.diagnostics:
                if b"include search changed" in value.diagnostics:
                    return "changed search"
                if b"time-dependent macro" in value.diagnostics:
                    return "time macro"
                return "prefix refused"
            return "diagnostic" if value.status in (0, 1) else "compiler failure"
        need(value.obj and value.deps and value.deps.startswith(task.output.encode()+b":")
             and os.fsencode(task.path) in value.deps and b".gch" not in value.deps, "invalid output")
        if check:
            reference = p.job.direct(task.compiler)
            event["check_ns"] = reference.elapsed
            if not same(value, reference):
                event["different"] = [k for k in ("obj", "deps", "status", "diagnostics")
                                      if getattr(value, k) != getattr(reference, k)]
                return "mismatch"
        if old != stamp(task.path):
            return "changed source"
        event["object"] = digest(value.obj)
        publish(task, value, p.job.obj.stat().st_mode)
        return "shared"


def execute(opts):
    folder = opts.directory.resolve(strict=True)
    source = opts.file.absolute()
    need(source.resolve(strict=True) == source and source.is_file(), "expected a regular file")
    need((folder/"build.ninja").is_file() and (folder/"CMakeCache.txt").is_file(), "expected CMake/Ninja")
    need(1 <= opts.jobs <= 64 and all(t and not t.startswith("-") for t in opts.target), "jobs or target")
    need("IGCC_LAB_SESSION" not in os.environ, "already in a session")
    env = session.ENV
    env.clear()
    env.update(os.environ)
    env.setdefault("IGCC_CACHE", "0")
    env.setdefault("IGCC_PIPE", "0")
    need(enabled(env), "expected igcc 16 without a cache, tracing or compiler overrides")
    need((ENGINE/"cxx").is_file(), "install the matching lab2 and igcc exp2 packages")
    report = dict(format=1, mode="focus", version=session.VERSION, jobs=opts.jobs,
                  check=opts.check, interactive=True, steps=[])
    with TemporaryDirectory(prefix="igcc-focus-", dir="/tmp") as temp:
        root = Path(temp)
        endpoint = root/"control"
        slot = Focus(root)
        index = Selection(folder, env, source)
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
            sock.bind(str(endpoint))
            sock.listen(2*opts.jobs)
            try:
                refresh = False
                while True:
                    row = session.step(folder, sock, endpoint, slot, opts, bool(report["steps"]), index, refresh)
                    report["steps"].append(row)
                    if row["results"].get("mismatch"):
                        break
                    print("focus  Enter to rebuild · r to reset · q to finish", file=sys.stderr, flush=True)
                    line = sys.stdin.readline()
                    refresh = line.strip() == "r"
                    if refresh:
                        slot.close()
                    elif line not in ("\n", "\r\n"):
                        break
            finally:
                start = monotonic_ns()
                slot.close()
                report["close_ns"] = monotonic_ns()-start
    return report


def main():
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("directory", type=Path)
    cli.add_argument("--file", type=Path, required=True, help="exact path of the file to keep in memory")
    cli.add_argument("--check", action="store_true", help="compare against an additional direct compile")
    cli.add_argument("--report", type=Path)
    cli.add_argument("-j", "--jobs", type=int, default=2)
    cli.add_argument("--verbose", action="store_true")
    cli.add_argument("--target", action="append", default=[])
    opts = cli.parse_args()
    output = None
    try:
        if opts.report:
            output = os.fdopen(os.open(opts.report, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w")
        report = execute(opts)
        if output:
            json.dump(report, output, sort_keys=True, indent=2)
            output.write("\n")
        return report["steps"][-1]["status"]
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        print(f"focus: {exc}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        return 130
    finally:
        if output:
            output.close()


if __name__ == "__main__":
    sys.exit(main())
