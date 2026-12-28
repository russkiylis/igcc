#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Use the upstream Qt Creator standalone sdktool build, including a link and a smoke test."""
from argparse import ArgumentParser
from collections import defaultdict
import json
import os
from pathlib import Path
import shlex
import shutil
import socket
from statistics import median
import tarfile
from tempfile import TemporaryDirectory
from time import monotonic_ns

from trial import Job, compiler, digest, prefixes, require, scan, unpack
from bench import Parent, stage
from clean import CLIENT, Run, build, query


def extract(base, archive):
    # unpack verifies the pinned, immutable tarball and selects src/.
    unpack(base, archive)
    with tarfile.open(archive, "r|gz") as tar:
        for entry in tar:
            if not entry.isfile() or not entry.name.startswith(prefixes.TREE+"cmake/"):
                continue
            path = base/"ide"/entry.name[len(prefixes.TREE):]
            require(path.resolve().is_relative_to(base/"ide") and not path.exists(), "cmake file")
            path.parent.mkdir(parents=True, exist_ok=True)
            with tar.extractfile(entry) as f, path.open("xb") as out:
                shutil.copyfileobj(f, out)
    return base/"ide/src/tools/sdktool"


def configure(root, src, tool, live):
    args = ["cmake", "-G", "Ninja", "-S", src, "-B", root, "-DCMAKE_CXX_COMPILER="+str(tool),
            "-DCMAKE_CXX_FLAGS=-O0 -g0", "-DCMAKE_AUTOGEN_PARALLEL=2", "-DCMAKE_BUILD_TYPE=",
            "-DCMAKE_UNITY_BUILD=OFF", "-DCMAKE_DISABLE_PRECOMPILE_HEADERS=ON",
            "-DWITH_CCACHE_SUPPORT=OFF", "-DWITH_SCCACHE_SUPPORT=OFF",
            "-DQT_DIR=/usr/lib/x86_64-linux-gnu/cmake/Qt6",
            "-DCMAKE_EXE_LINKER_FLAGS=-fuse-ld=mold", "-DCMAKE_EXPORT_COMPILE_COMMANDS=ON"]
    if live:
        args += ["-DCMAKE_CXX_COMPILER_LAUNCHER="+";".join(CLIENT)]
    query(root.parent, *args)
    commands = {}
    targets = []
    groups = defaultdict(dict)
    lead = CLIENT if live else []
    for row in json.loads((root/"compile_commands.json").read_text()):
        target = row["output"]
        source = Path(row["file"])
        require(".gch" not in row["command"] and "cmake_pch" not in row["command"] and
                "Unity/" not in str(source), "PCH or unity command")
        require(not Path(target).is_absolute() and ".." not in Path(target).parts and target.endswith(".o"),
                "unexpected object path")
        targets.append(target)
        if source.parent != src:
            continue
        private = source.with_suffix(".h")
        if not private.is_file():
            continue
        pair = scan.inspect_file(source.name, source.read_bytes()[:8193], private.read_bytes()[:8193])
        if not pair:
            continue
        banner, header, cut, common = pair
        args = shlex.split(query(root, "ninja", "-t", "commands", target).splitlines()[-1])
        require(args[:len(lead)+1] == [*lead, str(tool)] and args[-9:] == [
            "-MD", "-MT", target, "-MF", target+".d", "-o", target, "-c", str(source)]
            and target.endswith("/"+source.name+".o"), (source.name, args[:5], args[-9:]))
        command = args[len(lead):]
        flags = tuple(command[1:-9])
        require(any("/qt6/QtCore" in arg for arg in flags), ("Qt 6 required", flags))
        require("-O0" in flags and "-g0" in flags and not any(arg.startswith(
            ("-Wa,", "-save-temps", "-fplugin", "-fmodules", "-flto")) for arg in flags), flags)
        groups[banner, header, common, flags][source] = (command, cut)
    group = max(groups, key=lambda k: len(groups[k]))
    selected = groups[group]
    require(len(selected) == 17 and group[2] == b"operation.h" and len(targets) >= 23,
            ("wrong family", len(selected), len(targets)))
    for path, (cmd, _) in selected.items():
        commands[path] = cmd
    require(len(set(targets)) == len(targets), "duplicate target")
    return commands, {p: n for p, (_, n) in selected.items()}, sorted(targets)


class SdkRun(Run):
    def __init__(self, control, folder, commands, cuts):
        super().__init__(control, folder, commands)
        self.cuts = cuts

    def handle(self, pipe):
        with pipe:
            pipe.settimeout(10)
            signature = pipe.recv(64, socket.MSG_WAITALL)
            require(signature in self.commands, "unknown command")
            source, args = self.commands[signature]
            lane = self.free.get(timeout=10)
            try:
                self.receive(lane, source, args)
            finally:
                self.free.put(lane)
            pipe.sendall(b"c")

    def receive(self, lane, source, args):
        target = args[-7]  # -MT value in the nine-argument Ninja suffix
        event = dict(file=source.name, lane=lane.index, target=target)
        if not lane.parent:
            job = Job(self.folder, source, lane.directory, args[1:-9], self.cuts[source], target)
            lane.parent = Parent(job, args[0]).__enter__()
            event.update(setup_ns=lane.parent.setup_ns, rss_kib=lane.parent.rss_kib)
        stage(lane.parent, source)
        product = lane.parent.compile().success()
        require(not product.diagnostics and product.deps.startswith(target.encode()+b":")
                and bytes(source) in product.deps and bytes(source.with_suffix(".h")) in product.deps,
                (target, product.diagnostics[-300:]))
        job = lane.parent.job
        job.dep.replace(self.folder/(target+".d"))
        job.obj.replace(self.folder/target)
        lane.events.append(dict(event, ns=product.elapsed, obj=digest(product.obj), **product.detail))


def outputs(root, targets):
    binaries = [p for p in root.rglob("sdktool") if p.is_file() and os.access(p, os.X_OK)]
    require(len(binaries) == 1, ("expected one executable", binaries))
    exe = binaries[0]
    usage = query(root, exe, "--help")
    require("--help" in usage and "Usage:" in usage and len(usage) > 350, "wrong sdktool output")
    objects = {}
    for target in targets:
        listing = query(root, "ninja", "-t", "deps", target).splitlines()
        deps = [line.strip() for line in listing[1:] if line.strip()]
        require("(VALID)" in listing[0] and deps and not any(p.endswith(".gch") for p in deps), "deps")
        objects[target] = dict(obj=digest((root/target).read_bytes()), count=len(deps),
                               deps=digest("\n".join(deps).encode()))
    libraries = {str(p.relative_to(root)): digest(p.read_bytes()) for p in sorted(root.rglob("*.a"))}
    require(libraries and any("sdktool" in k for k in libraries), "no static library")
    return dict(binary=digest(exe.read_bytes()), help=digest(usage.encode()), objects=objects, archives=libraries)


def once(base, src, tool, side, label):
    root = base/"compile"
    require(not root.exists(), "fresh tree")
    commands, cuts, targets = configure(root, src, tool, side == "family")
    require(not any((root/t).exists() for t in targets), "nonempty build")
    start = monotonic_ns()
    if side == "family":
        with SdkRun(base/(label+"-ipc"), root, commands, cuts) as session:
            build(root, session)
    else:
        build(root)
    elapsed = monotonic_ns() - start
    events = [e for lane in session.lanes for e in lane.events] if side == "family" else []
    data = outputs(root, targets)
    if side == "family":
        require(sorted(e["file"] for e in events) == sorted(p.name for p in commands), "missed source")
        require(all(e["obj"] == data["objects"][e["target"]]["obj"] for e in events), "stale product")
    print(label, side, len(targets), round(elapsed/1e9, 3), data["binary"][:14], flush=True)
    root.rename(base/label)
    return dict(ns=elapsed, events=events, **data), commands


def compare(a, b):
    for k in ("binary", "help", "objects", "archives"):
        if a[k] != b[k] and isinstance(a[k], dict):
            print(k, [t for t, v in a[k].items() if v != b[k].get(t)][:10], flush=True)
        require(a[k] == b[k], k + " mismatch")


def trial(base, archive, tool, ref, rounds):
    src = extract(base, archive)
    result = dict(format=1, compiler=compiler(tool), reference=compiler(ref), archive=prefixes.ARCHIVE_SHA,
                  jobs=2, pch=False, unity=False, rounds=[], eligible=17)
    for i in range(rounds):
        order = ["family", "direct"] if i % 2 else ["direct", "family"]
        row = dict(order=order)
        commands = {}
        for side in order:
            row[side], commands[side] = once(base, src, tool, side, f"run-{i}-{side}")
        require(commands["family"] == commands["direct"], "changed flags")
        compare(row["direct"], row["family"])
        result["rounds"].append(row)
    a, b = (median(r[tag]["ns"] for r in result["rounds"]) for tag in ("direct", "family"))
    print(f"sdktool: {a:.3e} -> {b:.3e} ns, {a/b:.3f}x", flush=True)
    result["released"], _ = once(base, src, ref, "released", "released")
    for row in result["rounds"]:
        compare(result["released"], row["direct"])
    return result


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("tool", type=Path)
    cli.add_argument("ref", type=Path)
    cli.add_argument("archive", type=Path)
    cli.add_argument("out", type=Path)
    cli.add_argument("--rounds", type=int, choices=(1, 2, 4, 6), default=1)
    args = cli.parse_args()
    require(not args.out.exists(), "output exists")
    with TemporaryDirectory() as tmp:
        data = trial(Path(tmp).resolve(), args.archive, args.tool.absolute(), args.ref.absolute(), args.rounds)
        with args.out.open("x") as target:
            json.dump(data, target, indent=2, sort_keys=True)
            target.write("\n")
