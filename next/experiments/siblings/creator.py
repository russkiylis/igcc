#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Object-only replay for two groups of unmodified Qt Creator 16.0.1 sources."""
from argparse import ArgumentParser
from collections import defaultdict
import hashlib
import json
from pathlib import Path
import shutil
from statistics import median
import sys
import tarfile
from tempfile import TemporaryDirectory
from time import monotonic_ns

from bench import HERE, Job, Parent, compiler, digest, require, stage
from driver import run
sys.path.insert(0, str(HERE.parents[1]/"review"))
import prefixes

GROUPS = {
    "lua": ("src/plugins/lua/bindings", b'"../luaengine.h"', 14),
    "lexer": ("src/libs/3rdparty/cplusplus", b'"Lexer.h"', 3),
}


def unpack(root, archive):
    with archive.open("rb") as f:
        require(hashlib.file_digest(f, "sha256").hexdigest() == prefixes.ARCHIVE_SHA, "wrong archive")
    (root/"ide-gcc").mkdir()
    with tarfile.open(archive, "r|gz") as src:
        for member in src:
            if not member.isfile() or not member.name.startswith(prefixes.TREE+"src/"):
                continue
            path = root/"ide"/member.name[len(prefixes.TREE):]
            require(path.resolve().is_relative_to(root/"ide") and not path.exists(), "archive path")
            path.parent.mkdir(parents=True, exist_ok=True)
            with src.extractfile(member) as inp, path.open("xb") as out:
                shutil.copyfileobj(inp, out)


def group(root, name):
    directory, spelling, size = GROUPS[name]
    groups = defaultdict(list)
    for path, args in prefixes.commands()[1]:
        if str(Path(path).parent) != directory:
            continue
        source = root/"ide"/path
        body = source.read_bytes()
        inc = next(prefixes.headers(body), None)
        if inc and inc[0] == spelling:
            groups[args, body[:inc[1]]].append(source)
    options, prefix = max(groups, key=lambda k: len(groups[k]))
    files = sorted(groups[options, prefix])
    require(len(files) == size and options[0] == "/usr/bin/g++", "unexpected group")
    flags = [arg.replace(prefixes.WORK, str(root)+"/") for arg in options[1:]]
    require(not any(f.startswith(("-g", "-Wa,", "-o", "-fplugin", "-save-temps")) for f in flags),
            "unhandled flags")
    meta = dict(files={f.name: digest(f.read_bytes()) for f in files}, prefix=digest(prefix),
                cut=len(prefix), options=digest(b"\0".join(a.encode() for a in options)))
    return [Job(root/"ide-gcc", f, root, flags, len(prefix), "CMakeFiles/sample.dir/"+f.name+".o")
            for f in files], meta


def prepare(jobs):
    """Qt Creator normally builds this include via AUTOMOC before the C++ command."""
    for job in jobs:
        if job.source.name != "texteditor.cpp":
            continue
        moc = Path("/usr/lib/qt6/libexec/moc")
        output = job.cwd/"src/plugins/lua/Lua_autogen/include/texteditor.moc"
        output.parent.mkdir(parents=True)
        flags = []
        args = iter(job.flags)
        for arg in args:
            if arg.startswith(("-I", "-D")):
                flags.append(arg)
            elif arg == "-isystem":
                flags.append("-I" + next(args))
        result = run([moc, *flags, "-i", job.source, "-o", output], job.cwd)
        require(result.returncode == 0 and output.is_file() and output.stat().st_size > 0,
                f"moc failed {result.stderr[-500:]!r}")
        return dict(moc=digest(moc.read_bytes()), include=digest(output.read_bytes()),
                    stderr=digest(result.stderr))
    return None


def product(value, job):
    value.success()
    require(value.deps.startswith(job.target.encode()+b":") and bytes(job.source) in value.deps
            and b".gch" not in value.deps, "dependency list")
    return dict(file=job.source.name, ns=value.elapsed, size=len(value.obj),
                **value.signatures(), **value.detail)


def measure(jobs, tool, mode):
    rows = []
    result = dict(rows=rows)
    start = monotonic_ns()
    if mode == "family":
        with Parent(jobs[0], tool) as parent:
            result.update(setup_ns=parent.setup_ns, rss_kib=parent.rss_kib, tokens=parent.tokens)
            for j in jobs:
                stage(parent, j.source)
                value = parent.compile()
                if value.status == 125:
                    require(value.obj is None and value.deps is None and b"igcc-resume:" in value.diagnostics,
                            "failed compile left an output")
                    fallback = product(j.direct(tool), j)
                    fallback.update(refused_ns=value.elapsed, refusal=digest(value.diagnostics))
                    rows.append(fallback)
                    print("normal compilation after refusal:", j.source.name, flush=True)
                else:
                    rows.append(product(value, j))
    else:
        for j in jobs:
            rows.append(product(j.direct(tool), j))
    result["ns"] = monotonic_ns() - start
    print(f"{mode} {len(rows)} {result['ns']/1e9:.3f} s", flush=True)
    return result


def signatures(block):
    return [{k: row[k] for k in ("file", "obj", "deps", "status", "size", "stderr")} for row in block["rows"]]


def trial(root, tool, ref, name, rounds, limit):
    jobs, meta = group(root, name)
    if limit:
        require(0 < limit <= len(jobs), "limit")
        jobs = jobs[:limit]
    result = dict(format=1, compiler=compiler(tool), reference=compiler(ref), group=name,
                  meta=meta, archive=prefixes.ARCHIVE_SHA, plan=prefixes.PLAN_SHA,
                  jobs=1, pch=False, unity=False, count=len(jobs), rounds=[])
    result["generated"] = prepare(jobs)
    for i in range(rounds):
        order = ["family", "direct"] if i % 2 else ["direct", "family"]
        row = dict(order=order)
        for tag in order:
            row[tag] = measure(jobs, tool, tag)
        require(signatures(row["family"]) == signatures(row["direct"]), "mismatched products")
        result["rounds"].append(row)
    a, b = [median(r[side]["ns"] for r in result["rounds"]) for side in ("direct", "family")]
    print(f"{name}: {a/1e9:.3f} -> {b/1e9:.3f}, {a/b:.3f}x", flush=True)
    result["released"] = measure(jobs, ref, "released")
    for r in result["rounds"]:
        require(signatures(result["released"]) == signatures(r["direct"]), "released products")
    return result


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("tool", type=Path)
    cli.add_argument("ref", type=Path)
    cli.add_argument("archive", type=Path)
    cli.add_argument("out", type=Path)
    cli.add_argument("--group", choices=GROUPS, required=True)
    cli.add_argument("--rounds", type=int, choices=(1, 2, 4, 6), default=1)
    cli.add_argument("--limit", type=int)
    args = cli.parse_args()
    require(not args.out.exists(), "output exists")
    with TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        unpack(root, args.archive)
        data = trial(root, args.tool.absolute(), args.ref.absolute(), args.group, args.rounds, args.limit)
        with args.out.open("x") as out:
            json.dump(data, out, indent=2, sort_keys=True)
            out.write("\n")
