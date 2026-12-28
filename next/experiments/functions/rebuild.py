#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""A controlled GCC backend experiment for two specific edits to Qt Creator, never a build launcher."""
from argparse import ArgumentParser
from dataclasses import dataclass
from io import BytesIO
import json
from pathlib import Path
import re
import shutil
from statistics import median
from tempfile import TemporaryDirectory
from time import monotonic_ns

from compare import CHANGES, HERE, asm_blocks, compiler, digest, edit, group, prefixes, require, run, unpack

TOOL = Path("/usr/lib/igcc/toolchains/16/bin/g++")
GOOD = ("loop", "value")
BAD = ("branch", "string")
POISON = b'\n\t.error "incomplete igcc experiment output"\n'
LIMIT = 128 << 20


def build(root, tool):
    out = root/"delta.so"
    args = ["bash", HERE/"build", tool, out]
    p = run(args, root)
    require(p.returncode == 0 and not p.stderr and out.is_file(), p.stderr[:900])
    return out


def one_body(data):
    blocks, meta = asm_blocks(BytesIO(data))
    require(len(blocks) == 1, "one function per changed range")
    name, = blocks
    start = data.index(b"\t.type\t"+name+b", @function")
    size, _ = blocks[name]
    require(len(data) == size + meta["outside_bytes"], "assembly size")
    return name, data[:start], data[start:start+size], data[start+size:]


def split_ranges(before, partial, event, expected):
    i, a, b, c, d = event
    require(1 <= i < expected and a == c and 0 <= a < b <= len(before)
            and a < d < len(partial) and POISON in partial[d:]
            and POISON not in before and POISON not in partial[:d], "unsafe edit range")
    require(before[:a] == partial[:a], "changed assembly before function")
    old = one_body(before[a:b])
    new = one_body(partial[a:d])
    require(old[:2] == new[:2] and old[3] == new[3] and old[2] != new[2],
            "changed symbol, preamble or trailer")
    return dict(index=i, old_bytes=len(old[2]), new_bytes=len(new[2]), prefix=a, end_before=b,
                end_after=d, symbol=digest(old[0]), old=digest(old[2]), new=digest(new[2]))


def join(saved, scratch, dest, event, n):
    _, _, tail, _, keep = event
    total = saved.stat().st_size
    require(0 < total < LIMIT and 0 < scratch.stat().st_size < LIMIT, "assembly bound")
    with saved.open("rb") as f, scratch.open("rb") as part, dest.open("xb") as out:
        original = f.read(tail)
        new = part.read()
        info = split_ranges(original, new, event, n)
        out.write(new[:keep])
        shutil.copyfileobj(f, out, 1 << 20)
    require(dest.stat().st_size == total+keep-tail, "incomplete join")
    return info


@dataclass
class Session:
    tool: Path
    plugin: Path
    job: object
    functions: int = 0
    allow_continue: bool = False

    def invoke(self, action, variant):
        j = self.job
        require(action in ("probe", "record"), "action")
        root = j.out
        state, saved, notes = root/"state", root/"original.s", root/"events"
        replay = action == "probe"
        require((self.functions > 0) == replay and state.exists() == saved.exists() == replay, "state")
        j.write(variant)
        j.reset()
        for p in (j.asm, notes, root/"partial.s"):
            p.unlink(missing_ok=True)
        opt = j.command(self.tool, assembly=True)
        verb = "continue" if replay and self.allow_continue else action
        opt[1:1] = [f"-fplugin={self.plugin}", f"-fplugin-arg-delta-{verb}={state}",
                    f"-fplugin-arg-delta-events={notes}"]
        start = monotonic_ns()
        proc = run(opt, j.cwd)
        stage = monotonic_ns()
        if proc.returncode:
            rejection = re.fullmatch(rb"igcc experiment refused at ([0-9]+): ([A-Za-z0-9 ]+)\n", proc.stderr)
            require(replay and rejection and not proc.stdout, proc.stderr[:700])
            ordinary = j.direct(self.tool).success()
            return ordinary, dict(ns=monotonic_ns()-start, refused_ns=stage-start, retry_ns=ordinary.elapsed,
                                  reason=rejection[2].decode(), at=int(rejection[1]))
        require(not proc.stdout and not proc.stderr and j.dep.is_file(), proc.stderr[:500])
        lines = notes.read_text().splitlines()
        r = dict(frontend_ns=stage-start)
        if replay and self.allow_continue and len(lines) == 1 and lines[0].startswith("continued "):
            _, num, why = lines[0].split(" ", 2)
            require(0 < int(num) <= self.functions and why, "early continuation")
            r.update(at=int(num), reason=why, continued=True)
        else:
            require(len(lines) == int(replay)+1, "incomplete plugin report")
            done, n, count = lines[-1].split()
            require(done == "done" and int(count) == int(replay) and int(n) > 0, "missing function count")
            r["functions"] = int(n)
            if replay:
                require(self.functions == int(n), "different function set")
                event = tuple(map(int, lines[0].split()))
                temp = root/"partial.s"
                j.asm.rename(temp)
                r["change"] = join(saved, temp, j.asm, event, self.functions)
            else:
                self.functions = int(n)
                j.asm.rename(saved)
                r["state_bytes"] = state.stat().st_size
                r["saved_bytes"] = saved.stat().st_size
        asm = j.asm if replay else saved
        begin = monotonic_ns()
        p = run([self.tool, "-c", asm, "-o", j.obj], j.cwd)
        finish = monotonic_ns()
        require(not p.stdout and not p.stderr, p.stderr[:500])
        r.update(prepare_ns=begin-stage, assemble_ns=finish-begin, ns=finish-start)
        return j.result(p.returncode, p.stderr, r["ns"]).success(), r


def ordinary_assembly(session, target):
    j = session.job
    cmd = j.command(session.tool, assembly=True)
    direct = j.out/"ordinary.s"
    cmd[-1] = direct
    p = run(cmd, j.cwd)
    require(not p.returncode and not p.stdout and not p.stderr, p.stderr[:500])
    require(direct.read_bytes() == target.read_bytes(), "ordinary -S differs")
    signature = digest(direct.read_bytes())
    direct.unlink()
    return signature


def paired(session, key, content, first, check_asm, *, expect_refusal=None):
    record = key == "base"
    j = session.job
    j.write(content)
    order = ["direct", "trial"] if first else ["trial", "direct"]
    for side in order:
        if side == "direct":
            normal = j.direct(session.tool).success()
        else:
            candidate, stats = session.invoke("record" if record else "probe", content)
    normal.check(candidate)
    require(not normal.diagnostics, "unexpected diagnostic")
    row = dict(order=order, source=digest(content), direct_ns=normal.elapsed, trial=stats,
               direct=normal.signatures(), candidate=candidate.signatures())
    refused = (key in BAD) if expect_refusal is None else expect_refusal
    require(("reason" in stats) == refused, f"unexpected gate for {key}: {stats}")
    if check_asm and (not refused or stats.get("continued")):
        row["assembly"] = ordinary_assembly(session, j.out/"original.s" if record else j.asm)
    print(key, f"{normal.elapsed/1e9:.3f} -> {stats['ns']/1e9:.3f} s",
          stats.get("reason", "matched"), flush=True)
    return row


def trial(root, archive, tool, rounds):
    plugin = build(root, tool)
    unpack(root, archive)
    jobs, meta = group(root, "lua")
    job, = (j for j in jobs if j.source.name == "settings.cpp")
    original = job.source.read_bytes()
    s = Session(tool, plugin, job)
    data = dict(format=1, tool=compiler(tool), archive=prefixes.ARCHIVE_SHA, file=job.source.name,
                options=meta["options"], jobs=1, pch=False, plugin=digest(plugin.read_bytes()),
                inputs={f: digest((HERE/f).read_bytes()) for f in ("rebuild.py", "compare.py", "build", "delta.cc")})
    data["base"] = paired(s, "base", original, True, True)
    data["rounds"] = []
    for i in range(rounds):
        tags = GOOD if not i % 2 else GOOD[::-1]
        row = dict(order=list(tags))
        for k in tags:
            row[k] = paired(s, k, edit(original, k), (i + GOOD.index(k)) % 2 == 0, i == 0)
        data["rounds"].append(row)
    data["fallback"] = {k: paired(s, k, edit(original, k), True, False) for k in BAD}
    rows = [r[k] for r in data["rounds"] for k in GOOD]
    a = median(r["direct_ns"] for r in rows)/1e9
    b = median(r["trial"]["ns"] for r in rows)/1e9
    print(f"{len(rows)} supported: {a:.3f} -> {b:.3f} s, {a/b:.3f}x", flush=True)
    return data


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("archive", type=Path)
    cli.add_argument("out", type=Path)
    cli.add_argument("--rounds", type=int, choices=(1, 2, 4, 6), default=2)
    args = cli.parse_args()
    require(not args.out.exists() and set(CHANGES) == set(GOOD+BAD), "inputs")
    with TemporaryDirectory() as tmp:
        result = trial(Path(tmp).resolve(), args.archive.absolute(), TOOL, args.rounds)
    with args.out.open("x") as f:
        json.dump(result, f, sort_keys=True, indent=2)
        f.write("\n")
