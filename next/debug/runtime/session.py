#!/usr/bin/python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Build a trusted local CMake/Ninja tree. The launcher defaults to the original compiler."""
from argparse import ArgumentParser
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import select
import signal
import socket
import struct
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic_ns

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from routes import Index, enabled, need
from workers import Slots
from driver import ENV

VERSION = "0.5.1~lab4"


def peer(pipe):
    _, uid, _ = struct.unpack("3i", pipe.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
    return uid == os.geteuid()


def handle(conn, slots, tasks, check, editing):
    with conn:
        start = monotonic_ns()
        conn.settimeout(10)
        key = conn.recv(32, socket.MSG_WAITALL) if peer(conn) else None
        task = tasks.get(key)
        if not task:
            conn.sendall(b"D")
            return None
        event = dict(id=key.hex()[:16], mode=task.mode)
        with slots.reserve(task) as slot:
            if slot is None:
                event["result"] = "busy"
            else:
                event["slot"] = slot.index
                event["result"] = slot.compile(task, check, editing, event)
        event["ns"] = monotonic_ns()-start
        conn.sendall(b"C" if event["result"] == "shared" else b"D")
        return event


def build(folder, sock, endpoint, slots, tasks, jobs, target, check, editing):
    cmd = ["/usr/bin/cmake", "--build", str(folder), "--parallel", str(jobs)]
    if target:
        cmd += ["--target", *target]
    env = dict(ENV, IGCC_LAB_SESSION=str(endpoint))
    pending = []
    events = []
    # pidfd is Linux-specific. There is no background service and no TCP port.
    with ThreadPoolExecutor(max_workers=jobs) as pool:
        child = subprocess.Popen(cmd, cwd=folder, env=env, start_new_session=True, stdin=subprocess.DEVNULL)
        fd = None
        try:
            fd = os.pidfd_open(child.pid)
            while True:
                ready = select.select([fd, sock], [], [])[0]
                if fd in ready:
                    break
                pipe, _ = sock.accept()
                pending.append(pool.submit(handle, pipe, slots, tasks, check, editing))
                if len(pending) >= 4*jobs:
                    keep = []
                    for future in pending:
                        if future.done():
                            events.append(future.result())
                        else:
                            keep.append(future)
                    pending = keep
            status = child.wait()
            events.extend(f.result() for f in pending)
        finally:
            if fd is not None:
                os.close(fd)
            if child.poll() is None:
                try:
                    os.killpg(child.pid, signal.SIGTERM)
                    child.wait(timeout=3)
                except ProcessLookupError:
                    child.wait()
                except subprocess.TimeoutExpired:
                    os.killpg(child.pid, signal.SIGKILL)
                    child.wait()
    return status, events


def step(folder, sock, endpoint, slots, opts, editing, index, refresh):
    start = monotonic_ns()
    tasks, kept = index.read(refresh)
    if not kept or not hasattr(index, "group_count"):
        index.group_count = len({t if t.mode == "single" else t.group for t in tasks.values()})
    groups = index.group_count
    plan_ns = monotonic_ns()-start
    status, events = build(folder, sock, endpoint, slots, tasks, opts.jobs, opts.target, opts.check, editing)
    elapsed = monotonic_ns()-start
    handled = [e for e in events if e]
    counts = Counter(e["result"] for e in handled)
    shared = counts["shared"]
    checks = sum("check_ns" in e and e["result"] == "shared" for e in handled)
    reused = sum(e["result"] == "shared" and "setup_ns" not in e for e in handled)
    direct = len(events)-shared
    print(f"igcc-lab  {elapsed/1e9:.3f} s   {len(tasks)} candidates in {groups} groups   "
          f"{shared} served ({reused} reused)   {checks} verified   {direct} direct", file=sys.stderr, flush=True)
    if not events and not editing:
        print("igcc-lab: no compile requests observed. If you expected work, check the CMake launcher.",
              file=sys.stderr)
    if counts["mismatch"]:
        print("igcc-lab: output mismatch, used the original compiler. Review the local report.", file=sys.stderr)
        status = status or 1
    if opts.verbose:
        for name, n in sorted(counts.items()):
            if name != "shared":
                print(f"  {name}  {n}", file=sys.stderr)
    return dict(ns=elapsed, plan_ns=plan_ns, reused_plan=kept, status=status, groups=groups, candidates=len(tasks),
                launched=len(events), served=shared, reused=reused, verified=checks, direct=direct,
                results=dict(counts), events=handled)


def execute(opts, engine=HERE, *, edit=False, output=None):
    folder = opts.directory.resolve(strict=True)
    need((folder/"build.ninja").is_file() and (folder/"CMakeCache.txt").is_file(), "expected a Ninja build tree")
    need(opts.minimum >= 2 and 1 <= opts.jobs <= 64, "expected 1 to 64 jobs and groups of at least 2")
    need(all(t and not t.startswith("-") for t in opts.target), "invalid CMake target")
    need("IGCC_LAB_SESSION" not in os.environ, "already within an igcc-lab session")
    report = dict(format=1, version=VERSION, jobs=opts.jobs, check=opts.check, minimum=opts.minimum,
                  interactive=opts.interactive, steps=[])
    # Unlike the isolated benchmark, a real project keeps its locale, include
    # paths and SOURCE_DATE_EPOCH. Never invent a build timestamp.
    ENV.clear()
    ENV.update(os.environ)
    if "IGCC_CACHE" not in ENV:
        ENV["IGCC_CACHE"] = "0"
    if "IGCC_PIPE" not in ENV:
        ENV["IGCC_PIPE"] = "0"
    if not enabled(ENV):
        print("igcc-lab: incompatible environment, forwarding commands to the configured compiler", file=sys.stderr)
    with TemporaryDirectory(prefix="igcc-live-", dir="/tmp") as name:
        root = Path(name)
        endpoint = root/"control"
        if edit:
            import editor
            report["mode"] = "edit"
            report["overlap"] = opts.overlap and opts.jobs > 1
            slots = editor.Slots(root, opts.jobs, engine, overlap=report["overlap"])
            index = editor.Index(folder, ENV, opts.minimum, slots)
        else:
            slots = Slots(root, opts.jobs, engine)
            index = Index(folder, ENV, opts.minimum)
        refresh = False
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
            sock.bind(str(endpoint))
            sock.listen(2*opts.jobs)
            try:
                while True:
                    result = step(folder, sock, endpoint, slots, opts, bool(report["steps"]), index, refresh)
                    report["steps"].append(result)
                    if output is not None and opts.interactive:
                        # Preserve completed steps while the session is still alive.
                        # Only update the descriptor opened with O_EXCL.
                        output.save(report)
                    if not opts.interactive or result["results"].get("mismatch"):
                        break
                    print("igcc-lab  Enter to rebuild · r to refresh · q to finish", file=sys.stderr, flush=True)
                    line = sys.stdin.readline()
                    refresh = line.strip() == "r"
                    if refresh:
                        slots.close()
                    elif line not in ("\n", "\r\n"):
                        break
            finally:
                start = monotonic_ns()
                slots.close()
                report["close_ns"] = monotonic_ns()-start
    return report


def main(argv=None, engine=HERE, *, edit=False):
    cli = ArgumentParser(prog="igcc-lab edit" if edit else "igcc-lab build",
                         description=("Press Enter after saving an edit. Use r to reset, q to quit."
                                      if edit else __doc__))
    cli.add_argument("directory", type=Path, help="trusted Ninja build directory with compile_commands.json")
    cli.add_argument("-j", "--jobs", type=int, default=2, help="CMake jobs and maximum parser processes (default 2)")
    cli.add_argument("--minimum", type=int, default=3, help="minimum files per group (default 3)")
    cli.add_argument("--target", action="append", default=[], help="CMake target, repeat to build several")
    cli.add_argument("--check", action="store_true", help="also compare each trial product with a fresh compile")
    if edit:
        cli.add_argument("--overlap", action="store_true",
                         help="start the assembler early on individual edits when another slot is free (-j2 or above)")
    else:
        cli.add_argument("--interactive", action="store_true", help="keep parsers until q or EOF, Enter rebuilds")
    cli.add_argument("--report", type=Path, help="new private JSON report without command or path strings")
    cli.add_argument("--verbose", action="store_true", help="list counts by reason for an ordinary retry")
    opts = cli.parse_args(argv)
    if edit:
        opts.interactive = True
    output = None
    try:
        if opts.report:
            output = os.fdopen(os.open(opts.report, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w")
        from record import Progress
        progress = Progress(output) if output else None
        report = execute(opts, engine, edit=edit, output=progress)
        if progress:
            progress.save(report)
        return report["steps"][-1]["status"]
    except (OSError, ValueError, TimeoutError, subprocess.SubprocessError) as err:
        print(f"igcc-lab: {err}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        return 130
    finally:
        if output:
            output.close()


if __name__ == "__main__":
    sys.exit(main())
