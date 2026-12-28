#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""A clean build followed by 16 fresh edits and 16 links in the original sdktool CMake project."""
from argparse import ArgumentParser
import gzip
import json
from pathlib import Path
import re
import shutil
import socket
from statistics import median
import sys
from tempfile import TemporaryDirectory
from threading import Lock
from time import monotonic_ns

from branch import Branch, HERE, Job, compiler, digest, require
from source_edits import EDITS, identity, sequence
sys.path.insert(0, str(HERE.parents[1]/"lab"))
from build_app import ORDER, RELEASE, baseline, normalized
from sdktool import SdkRun, build, compare, configure, extract, outputs, prefixes


def boundary(source):
    # Only the controlled fixture. Do not pass arbitrary source text to
    # this heuristic. GCC independently requires a legal parser boundary.
    n, count, conditional = 0, 0, False
    for line in source.splitlines(keepends=True):
        if line == b"\n" or (line.startswith(b"//") and b"\\" not in line):
            pass
        elif re.fullmatch(rb'#include (?:"[a-zA-Z_0-9.]+"|<[a-zA-Z_0-9.]+>)\n', line):
            count += 1
        elif line == b"#ifdef WITH_TESTS\n" and not conditional:
            conditional = True
        elif line == b"#endif\n" and conditional:
            conditional = False
        else:
            break
        n += len(line)
    require(count and not conditional and source[n:].startswith(b"Q_LOGGING_CATEGORY("), "unexpected preamble")
    return n


class EditRun(SdkRun):
    editing = False

    def __enter__(self):
        self.lock = Lock()
        return super().__enter__()

    def handle(self, pipe):
        if not self.editing:
            return super().handle(pipe)
        # Our fixed edit sequence changes one object per build. Use one
        # branch for these edits. Keep the other cold-build slot unmodified.
        with pipe, self.lock:
            pipe.settimeout(10)
            key = pipe.recv(64, socket.MSG_WAITALL)
            require(key in self.commands, "unregistered invocation")
            self.receive(self.lanes[0], *self.commands[key])
            pipe.sendall(b"c")

    def receive(self, lane, source, args):
        target = args[-7]
        event = dict(file=source.name, lane=lane.index, target=target)
        if not lane.parent:
            job = Job(self.folder, source, lane.directory, args[1:-9], self.cuts[source], target)
            lane.parent = Branch(job, args[0]).__enter__()
            event.update(setup_ns=lane.parent.setup_ns, rss_kib=lane.parent.rss_kib,
                         search=lane.parent.observe())
        parent = lane.parent
        job = parent.job
        if self.editing:
            if parent.active != source:
                if parent.active:
                    event["leave_ns"] = parent.leave()
                cut = boundary(source.read_bytes())
                event["promotion"] = parent.promote(source, cut)
                require(event["promotion"]["status"] == 0, (source.name, event["promotion"]))
            product = parent.edit(source)
        else:
            product = parent.sibling(source)
        product.success()
        require(not product.diagnostics and product.deps.startswith(target.encode()+b":")
                and bytes(source) in product.deps and bytes(source.with_suffix(".h")) in product.deps,
                (target, product.diagnostics[-300:]))
        job.dep.replace(self.folder/(target+".d"))
        job.obj.replace(self.folder/target)
        lane.events.append(dict(event, ns=product.elapsed, obj=digest(product.obj), **product.detail))


def cold_events(session):
    if not session:
        return []
    for future in session.work:
        future.result()
    return [item for lane in session.lanes for item in lane.events]


def check_step(previous, now, target):
    changed = set()
    require(set(previous["objects"]) == set(now["objects"]), "changed plan")
    for t, obj in now["objects"].items():
        a = previous["objects"][t]
        require(obj["deps"] == a["deps"] and obj["count"] == a["count"], "dependency drift")
        if obj["obj"] != a["obj"]:
            changed.add(t)
    require(changed == {target}, (target, changed))
    require(previous["binary"] != now["binary"] and previous["archives"] != now["archives"], "no relink")


def steps(folder, targets, session, files):
    start = monotonic_ns()
    if session:
        session.__enter__()
    result = dict(edits=[])
    try:
        build(folder, session)
        elapsed = monotonic_ns()-start
        cold = cold_events(session)
        previous = outputs(folder, targets)
        result["cold"] = dict(ns=elapsed, events=cold, **previous)
        if session:
            require(len(cold) == 17 and all(lane.parent for lane in session.lanes), "cold coverage")
            session.editing = True
        for source, original in files.items():
            cut, versions = sequence(original, source.name)
            require(cut == boundary(original), "unexpected cut")
            target, = [t for t in targets if t.endswith("/"+source.name+".o")]
            for key, body in versions.items():
                source.write_bytes(body)
                # Source edits and output verification are outside the timer.
                n = len(session.lanes[0].events) if session else 0
                ns = build(folder, session)
                now = outputs(folder, targets)
                check_step(previous, now, target)
                item = dict(file=source.name, change=key, source=digest(body), ns=ns, target=target, **now)
                if session:
                    for future in session.work:
                        future.result()
                    event, = session.lanes[0].events[n:]
                    require(event["target"] == target and event["obj"] == now["objects"][target]["obj"],
                            "wrong build request")
                    item["event"] = event
                result["edits"].append(item)
                previous = now
    finally:
        start = monotonic_ns()
        if session:
            session.__exit__(*sys.exc_info())
        result["close_ns"] = monotonic_ns()-start if session else 0
    return result


def same(a, b):
    compare(a["cold"], b["cold"])
    require(len(a["edits"]) == len(b["edits"]) == 16, "different edit counts")
    for x, y in zip(a["edits"], b["edits"]):
        require(all(x[k] == y[k] for k in ("file", "change", "source", "target")), "edit sequence")
        compare(x, y)


def totals(r):
    cold = r["cold"]["ns"]
    edits = sum(item["ns"] for item in r["edits"])
    return cold, edits, cold+edits+r["close_ns"]


def show(doc):
    for name in doc["variants"]:
        t = [totals(row[name]) for row in doc["rounds"]]
        print(name, "cold, 16 edits, complete", [round(median(xs)/1e9, 3) for xs in zip(*t)], flush=True)


def run(root, archive, plain, watch, pilot):
    src = extract(root, archive)
    sources = {src/file: (src/file).read_bytes() for file in EDITS}
    variants = dict(shared=watch)
    if not pilot:
        variants.update(plain=baseline(root, plain), release=RELEASE, direct=watch)
    doc = dict(format=1, jobs=2, pch=False, unity=False, archive=prefixes.ARCHIVE_SHA,
               variants={k: compiler(v) for k, v in variants.items()}, rounds=[],
               sources={p.name: identity(p) for p in sources},
               scripts={k: digest((HERE/k).read_bytes()) for k in ("app.py", "branch.py", "source_edits.py")})
    control = None
    opts = None
    for i, order in enumerate([["shared"]] if pilot else ORDER):
        row = dict(order=order)
        for name in order:
            for p, original in sources.items():
                p.write_bytes(original)
            folder = root/"compile"
            require(not folder.exists(), "existing build")
            commands, cuts, targets = configure(folder, src, variants[name], name == "shared")
            flags = normalized(folder)
            if opts is None:
                opts = flags
            require(opts == flags and all(not (folder/t).exists() for t in targets), "flags or outputs")
            session = EditRun(root/f"ipc-{i}", folder, commands, cuts) if name == "shared" else None
            r = steps(folder, targets, session, sources)
            if control is None:
                control = r
            same(control, r)
            print(i, name, [round(v/1e9, 3) for v in totals(r)], flush=True)
            row[name] = r
            shutil.rmtree(folder)
        doc["rounds"].append(row)
    doc["options"] = digest(json.dumps(opts, sort_keys=True).replace(str(root), "<ROOT>").encode())
    show(doc)
    return doc


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("tool", type=Path)
    cli.add_argument("archive", type=Path)
    cli.add_argument("output", type=Path)
    mode = cli.add_mutually_exclusive_group(required=True)
    mode.add_argument("--plain", type=Path)
    mode.add_argument("--pilot", action="store_true")
    args = cli.parse_args()
    require(not args.output.exists(), "output already exists")
    with TemporaryDirectory() as tmp:
        doc = run(Path(tmp).resolve(), args.archive.absolute(), args.plain, args.tool.absolute(), args.pilot)
    with args.output.open("xb") as stream:
        stream.write(gzip.compress((json.dumps(doc, sort_keys=True, indent=2)+"\n").encode(), mtime=0))
