#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Re-assemble a fixed batch of eight edits, with or without the separate loop change."""
from argparse import ArgumentParser
from dataclasses import dataclass, replace
from difflib import SequenceMatcher
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from time import monotonic_ns as now

import qt_sections as q
from qt_sections import previous, elf, r, require, digest

LINES = (101, 103, 105, 107, 109, 114, 120, 122)
FIRST = "aaa846f6ee2cef1bd47498d6caab56e54a5c2a434bcbc1d032515498377fa80f"
INVERSION = b"\txorl\t$1, %eax\n"


def invert(source):
    require(digest(source) in q.SOURCE, "benchmark source")
    rows = source.splitlines(True)
    for line in LINES:
        require(rows[line-1].count(b'key == "') == 1, "different comparisons")
        rows[line-1] = rows[line-1].replace(b'key == "', b'key != "')
    return b"".join(rows)


def earlier(unit, name):
    fn = unit.obj.function(name)
    require(digest(name) == FIRST and unit.fn.section == fn.section
            and fn.value+fn.size <= unit.fn.value, "unrecognized functions")
    meta = q.unwind(unit.obj, fn, unit.eh, unit.table)
    return replace(unit, name=name, fn=fn, meta=meta)


@dataclass(frozen=True)
class Pair:
    saved: q.Saved
    first: q.Unit
    subset: q.Unit
    listing: tuple
    plain: tuple


def prepare(saved):
    names = [s.name for s in saved.entire.obj.symbols if s.info & 15 == 2 and digest(s.name) == FIRST]
    require(len(names) == 1, "first owner")
    name, = names
    large, small = earlier(saved.entire, name), earlier(saved.subset, name)
    require((large.fn.value, large.fn.size) == (small.fn.value, small.fn.size)
            and q.compatible(large.meta, small.meta) and large.meta.frame[8:] == small.meta.frame[8:]
            and large.meta.table == small.meta.table, "different earlier metadata")
    listing = q.extent(saved.listing[0], name)
    plain = q.extent(saved.plain[0], name)
    require(plain[1] == listing[1], "missing comparison")
    return Pair(saved, large, small, listing, plain)


def verify_changes(original, current):
    old, new = original.splitlines(True), current.splitlines(True)
    changes = [row for row in SequenceMatcher(None, old, new, autojunk=False).get_opcodes()
               if row[0] != "equal"]
    require(len(changes) == 8 and all(k == "insert" and i == j and new[lo:hi] == [INVERSION]
                                      for k, i, j, lo, hi in changes), "unknown comparison or changed labels")


def reduced(pair, edited, both):
    prefix, owner, between = pair.listing
    _, loop, suffix = pair.saved.listing
    require(type(both) is bool and type(edited) is bytes and len(edited) < q.LIMIT
            and edited.startswith(prefix), "unrelated prefix")
    end = len(prefix)+len(owner)+8*len(INVERSION)
    new_owner = edited[len(prefix):end]
    verify_changes(owner, new_owner)
    if both:
        _, loop = q.edited((between, loop, suffix), edited[end:])
    else:
        require(edited.startswith(between, end) and edited.startswith(loop, end+len(between))
                and len(edited) == end+len(between)+len(loop)+len(suffix) and edited.endswith(suffix),
                "different trailing text")
    return b"".join((pair.plain[0], new_owner, pair.plain[2], loop, pair.saved.plain[2]))


def normalized(meta, shift):
    fields = []
    for part, index, target, kind, addend in meta.links:
        if part == 1 and index == 8:
            require(target == (b"", q.CODE), "expected section-relative unwind entry")
            addend -= shift
        fields.append((part, index, target, kind, addend))
    return replace(meta, links=tuple(fields))


def update_metadata(pair, first, second, state):
    """Two disjoint unwind records. All other bytes of both projected tables must agree."""
    shift = second.fn.value-pair.saved.subset.fn.value
    units = ((pair.first, pair.subset, first, 0), (pair.saved.entire, pair.saved.subset, second, shift))
    for large, old, new, adjustment in units:
        require(q.compatible(old.meta, normalized(new.meta, adjustment))
                and old.meta.frame[:8] == new.meta.frame[:8]
                and old.meta.fde == new.meta.fde and old.meta.lsda == new.meta.lsda,
                "changed unwind boundaries")
    for part, key, field, skip in (("eh", "fde", "frame", 8), ("table", "lsda", "table", 0)):
        before = bytearray(pair.subset.obj.payload(getattr(pair.subset, part)))
        after = first.obj.payload(getattr(first, part))
        previous_end = 0
        for large, old, new, _ in units:
            source = getattr(old.meta, key)
            start = large.obj.sections[getattr(large, part)].offset+getattr(large.meta, key)
            item = getattr(new.meta, field)
            require(previous_end <= source and state[start+skip:start+len(item)] ==
                    before[source+skip:source+len(item)], "unknown metadata bytes")
            state[start+skip:start+len(item)] = item[skip:]
            before[source+skip:source+len(item)] = item[skip:]
            previous_end = source+len(item)
        require(before == after, "metadata outside selected functions changed")


def moves(pair, first, second, both):
    earlier, later = pair.first.fn, pair.saved.entire.fn
    one = second.fn.value-later.value
    two = len(second.text)-len(pair.first.text)-one
    require(earlier.value == first.fn.value and 0 < one <= 64 and 0 < first.fn.size-earlier.size <= 64,
            "unexpected batch length")
    if both:
        require(-32 <= two < 0 and -32 <= second.fn.size-later.size < 0, "unexpected loop length")
    else:
        require(two == 0 and second.fn.size == later.size, "loop changed")
    shifts = [(earlier, first.fn, one, {})]
    if both:
        shifts.append((later, second.fn, two, {}))
    for old, new in zip(pair.first.links, first.links, strict=True):
        old_at, link, kind, addend = old
        new_at, label, mode, updated = new
        require(link == label and mode == kind, "different reference")
        shift = 0
        for before, after, delta, altered in shifts:
            if old_at < before.value:
                break
            if old_at < before.value+before.size:
                require(after.value <= new_at < after.value+after.size and old_at-before.value not in altered,
                        "unknown relocated operand")
                altered[old_at-before.value] = new_at-after.value
                break
            shift += delta
        else:
            require(new_at == old_at+shift, "different tail offset")
        if not any(x.value <= old_at < x.value+x.size for x, _, _, _ in shifts):
            require(new_at == old_at+shift, "different gap offset")
        expected = addend
        if link == (b"", q.CODE):
            for before, _, delta, _ in reversed(shifts):
                expected = previous.symbol_position(expected, before, delta)
        require(updated == expected, "different section-relative target")
    return shifts


def candidate(pair, edited, both, assemble):
    t0 = now()
    partial = reduced(pair, edited, both)
    t1 = now()
    blob = assemble(partial)
    t2 = now()
    second = q.unit(blob, pair.saved.entire.name)
    first = earlier(second, pair.first.name)
    shifts = moves(pair, first, second, both)
    t3 = now()
    obj = pair.first.obj
    state = bytearray(obj.raw)
    update_metadata(pair, first, second, state)
    writes = 0
    # The second (shrinking) function comes first. Its changes never move
    # the earlier function, whose source and physical ranges stay valid.
    for i, (old, new, delta, offsets) in enumerate(reversed(shifts)):
        if i:
            obj = elf.Object(bytes(state))
        previous.symbols(state, obj, old, delta, new.size-old.size)
        fields = previous.relocations(state, obj, old, delta, offsets)
        writes += fields["entries"]
    t4 = now()
    result, moved = q.layout(pair.saved, state, first.text)
    return result, dict(sites=8+int(both), functions=len(shifts), references=len(first.links),
                        prepare_ns=t1-t0, assemble_ns=t2-t1, validation_ns=t3-t2,
                        update_ns=t4-t3, layout_ns=now()-t4, object_bytes=len(result),
                        input_bytes=len(partial), changed_offsets=moved, relocation_writes=writes)



def experiment(archive, directory, rounds):
    whole = now()
    r.unpack(directory, archive)
    jobs, profile = r.group(directory, "lua")
    job, = (j for j in jobs if j.source == directory/"ide"/r.INPUT)
    versions = r.versions(job.source.read_bytes())
    require(tuple(digest(versions[key]) for key in "AB") == q.SOURCE
            and profile["options"] == q.OPTIONS and "-O0" in job.flags, "input pins")
    tool = q.image(job)
    inputs = r.headers(job)

    def build(raw):
        return q.assemble_at(job, raw)

    def unchanged():
        require(q.image(job) == tool and r.headers(job) == inputs, "changed input or compiler")

    a, deps = q.compile_listing(job, versions["A"], inputs)
    begin = now()
    original = build(a)
    start = now()
    try:
        pair = prepare(q.record(a, original, build))
        captured = now()
    finally:
        require(q.direct(job, versions["A"], deps) == original, "different initial object")
    unchanged()
    q.report(dict(stage=1, checked=1, original_ns=start-begin, recording_ns=captured-start,
                  full_bytes=len(a), object_bytes=len(original)))
    del a
    previously_seen = {digest(original)}
    for slot, name in enumerate("AB"):
        source = invert(versions[name])
        listing, changed = q.compile_listing(job, source, inputs)
        require(deps == changed, "dependencies")
        rows = []
        control = None
        try:
            for i in range(rounds):
                def baseline():
                    begin = now()
                    full = build(listing)
                    row["full_ns"] = now()-begin
                    return full

                def proposal():
                    begin = now()
                    data, fields = candidate(pair, listing, bool(slot), build)
                    output = directory/"tentative.o"
                    with output.open("xb") as stream:
                        stream.write(data)
                    result = output.read_bytes()
                    output.unlink()
                    require(result == data, "changed output")
                    row.update(elapsed_ns=now()-begin, **fields)
                    return result

                row = dict(control_first=(i+slot) % 2, row=i)
                if row["control_first"]:
                    complete, tentative = baseline(), proposal()
                else:
                    tentative, complete = proposal(), baseline()
                require(complete == tentative and (control is None or complete == control),
                        "different assembly result")
                control = complete
                rows.append(row)
        finally:
            fresh = q.direct(job, source, deps)
        require(control == fresh and digest(fresh) not in previously_seen and len(rows) == rounds,
                "direct control")
        previously_seen.add(digest(fresh))
        unchanged()
        q.report(dict(stage=2+slot, checked=len(previously_seen), rounds=rounds, rows=rows,
                      wall_ns=now()-whole))
        del listing, complete, tentative, fresh


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("scratch", type=Path)
    parser.add_argument("--rounds", type=int, choices=(1, 2, 4, 6), default=2)
    args = parser.parse_args()
    os.umask(0o077)
    with TemporaryDirectory(prefix="batch-", dir=args.scratch.resolve(strict=True)) as folder:
        experiment(args.archive.resolve(strict=True), Path(folder), args.rounds)


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        detail = error.__traceback__
        where = []
        while detail:
            name = Path(detail.tb_frame.f_code.co_filename).stem
            if name in ("qt_batch", "qt_sections", "relayout", "probe", "elf", "isolate", "boundary",
                        "driver", "creator", "run_cache", "rebuild", "compare"):
                where.append(name+"@"+str(detail.tb_lineno))
            detail = detail.tb_next
        print("declined", type(error).__name__, *where, file=sys.stderr)
        sys.exit(2)
