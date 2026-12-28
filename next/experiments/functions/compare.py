#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""How much emitted assembly is byte-identical across real C++ edits? Offline analysis only."""
from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from time import monotonic_ns

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent/"siblings"))
from creator import compiler, digest, group, prefixes, require, run, unpack

CHANGES = {
    "loop": (403, b"i <= options.size()", b"i < options.size()"),
    "value": (512, b"return TriState::Default;", b"return TriState::Enabled;"),
    "branch": (512, b"return TriState::Default;", b"return l.isEmpty() ? TriState::Disabled : TriState::Default;"),
    "string": (520, b'return "default";', b'return "fallback";'),
}


def edit(original, key):
    number, before, after = CHANGES[key]
    lines = original.splitlines(keepends=True)
    require(lines[number-1].count(before) == 1, key)
    lines[number-1] = lines[number-1].replace(before, after)
    return b"".join(lines)


def asm_blocks(stream):
    """Preserve every byte, including local label numbers, register choices and comments."""
    chunks = {}
    other = sha256()
    all_bytes = sha256()
    size = outside = 0
    active = None
    current = None
    for line in stream:
        size += len(line)
        all_bytes.update(line)
        if line.startswith(b"\t.type\t") and line.rstrip().endswith(b", @function"):
            require(active is None, "nested function label")
            active = line.split(b"\t", 2)[2].rsplit(b",", 1)[0]
            require(active and active not in chunks, "duplicate assembler symbol")
            current = sha256()
            count = 0
        if active is not None:
            current.update(line)
            count += len(line)
            if line.startswith(b"\t.size\t"):
                leaf = line.split(b"\t", 2)[2].split(b",", 1)[0]
                require(leaf == active, "unpaired .size")
                chunks[active] = count, current.hexdigest()
                current = active = None
        else:
            other.update(line)
            outside += len(line)
    require(chunks and active is None and sum(n for n, _ in chunks.values()) + outside == size,
            "incomplete assembly")
    return chunks, dict(assembly=all_bytes.hexdigest(), outside=other.hexdigest(),
                        bytes=size, outside_bytes=outside, count=len(chunks))


def gimple_blocks(stream):
    """Retain raw GCC dump headers, identity numbers, locations and statement numbering."""
    chunks = {}
    key = None
    h = None
    for line in stream:
        if line.startswith(b";; Function "):
            if key:
                chunks[key] = (count, h.hexdigest())
            # The suffix contains the assembler name and function identities.
            left, mark, _ = line.partition(b", funcdef_no=")
            require(mark, "unexpected dump header")
            key = left.rsplit(b" (", 1)[-1]
            require(key and key not in chunks, "repeated GIMPLE function")
            count = 0
            h = sha256()
        if key is not None:
            h.update(line)
            count += len(line)
        else:
            require(not line.strip(), "unrecognized dump preamble")
    require(key, "no GIMPLE dump")
    chunks[key] = count, h.hexdigest()
    return chunks


def delta(original, edited):
    old = set(original)
    new = set(edited)
    both = old & new
    same = {f for f in both if original[f] == edited[f]}
    return dict(unchanged=len(same), different=len(both-same), inserted=len(new-old), removed=len(old-new),
                same_bytes=sum(edited[f][0] for f in same), total_bytes=sum(x[0] for x in edited.values()),
                same_order=list(original) == list(edited))


def profile(job, tool, content, dump):
    job.write(content)
    control = job.direct(tool).success()
    require(not control.diagnostics, "unexpected baseline diagnostics")
    job.reset()
    options = job.command(tool, assembly=True)
    options.insert(1, "-fdump-tree-optimized="+str(dump))
    start = monotonic_ns()
    result = run(options, job.cwd)
    end = monotonic_ns()
    require(result.returncode == 0 and not result.stderr and not result.stdout and dump.is_file(),
            result.stderr[-500:])
    begin = monotonic_ns()
    assembled = run([tool, "-c", job.asm, "-o", job.obj], job.cwd)
    finish = monotonic_ns()
    require(not assembled.stdout, "assembler output")
    recovered = job.result(assembled.returncode, assembled.stderr, finish-begin)
    control.check(recovered)
    with job.asm.open("rb") as stream:
        assembly, data = asm_blocks(stream)
    with dump.open("rb") as stream:
        bodies = gimple_blocks(stream)
    data.update(source=digest(content), object_size=len(control.obj), direct=control.signatures(),
                split=recovered.signatures(), direct_ns=control.elapsed, dump_ns=end-start,
                assemble_ns=finish-begin, gimple_count=len(bodies))
    return data, assembly, bodies


def sample(root, archive, tool, names):
    unpack(root, archive)
    jobs, recipe = group(root, "lua")
    job, = [j for j in jobs if j.source.name == "settings.cpp"]
    initial = job.source.read_bytes()
    require(digest(initial) == recipe["files"]["settings.cpp"], "input")
    report = dict(format=1, file=job.source.name, tool=compiler(tool), archive=prefixes.ARCHIVE_SHA,
                  options=recipe["options"], script=digest(Path(__file__).read_bytes()), changes={})
    before, base_asm, base_ir = profile(job, tool, initial, root/"base.dump")
    report["base"] = before
    print("base:", before["count"], before["gimple_count"], before["bytes"], flush=True)
    for name in names:
        version = edit(initial, name)
        after, code, ir = profile(job, tool, version, root/(name+".dump"))
        require(before["direct"]["obj"] != after["direct"]["obj"], "edit had no effect")
        comparison = dict(asm=delta(base_asm, code), ir=delta(base_ir, ir))
        both = set(base_ir) & set(ir) & set(base_asm) & set(code)
        counts = Counter((base_ir[k] == ir[k], base_asm[k] == code[k]) for k in both)
        for same_ir in (True, False):
            for same_asm in (True, False):
                comparison[f"ir{int(same_ir)}_asm{int(same_asm)}"] = counts[same_ir, same_asm]
        comparison["overlap"] = len(both)
        comparison["outside_unchanged"] = before["outside"] == after["outside"]
        report["changes"][name] = dict(after=after, compare=comparison)
        print(name, "changed:", comparison["asm"]["different"], comparison["ir"]["different"],
              "overlap:", len(both), comparison["ir1_asm0"], "rest same:",
              comparison["outside_unchanged"], flush=True)
        del code, ir
    return report


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("tool", type=Path)
    cli.add_argument("archive", type=Path)
    cli.add_argument("out", type=Path)
    cli.add_argument("--cases", choices=CHANGES, nargs="+", default=list(CHANGES))
    args = cli.parse_args()
    require(not args.out.exists() and len(set(args.cases)) == len(args.cases), "duplicate case or output")
    with TemporaryDirectory() as tmp:
        report = sample(Path(tmp).resolve(), args.archive, args.tool.absolute(), args.cases)
    with args.out.open("x") as out:
        json.dump(report, out, indent=2, sort_keys=True)
        out.write("\n")
