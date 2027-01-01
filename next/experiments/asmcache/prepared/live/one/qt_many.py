#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Index the two fixed Qt Creator owners once. Measure fresh eight- and nine-site assembly."""
from argparse import ArgumentParser
from dataclasses import dataclass
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from time import monotonic_ns as now

import qt_sections as q
import qt_batch as batch
import qt_primed as index
from qt_sections import previous, elf, r, require, digest


@dataclass(frozen=True)
class Plan:
    pair: batch.Pair
    symbols: tuple
    sizes: tuple
    offsets: tuple
    inside: tuple
    addends: tuple


def prepare(saved):
    pair = batch.prepare(saved)
    unit = pair.first
    obj = unit.obj
    earlier, later = unit.fn, saved.entire.fn
    require(digest(unit.name) == batch.FIRST and digest(saved.entire.name) == q.PIN
            and unit.fn.section == later.section and earlier.value+earlier.size <= later.value,
            "unexpected owners")
    start1, end1 = earlier.value, earlier.value+earlier.size
    start2, end2 = later.value, later.value+later.size
    sizes, symbols, offsets, inside, addends = (([], []) for _ in range(5))
    symtab = obj.sections[obj.tab]
    for i, sym in enumerate(obj.symbols):
        if sym.section != earlier.section:
            continue
        pos = symtab.offset+i*elf.SYMBOL.size
        if sym.value == start1 and sym.size == earlier.size and sym.info & 15 == 2:
            sizes[0].append((pos+16, sym.size))
        elif sym.value == start2 and sym.size == later.size and sym.info & 15 == 2:
            sizes[1].append((pos+16, sym.size))
            symbols[0].append((pos+8, sym.value))
        elif sym.value >= end2:
            symbols[1].append((pos+8, sym.value))
        elif sym.value >= end1 and sym.value+sym.size <= start2:
            symbols[0].append((pos+8, sym.value))
        else:
            require(sym.value+sym.size <= start1, "overlapping symbol")
    for i, section in enumerate(obj.sections):
        if section.kind != elf.SHT_RELA:
            continue
        for ref in obj.reloc(i):
            if section.info == earlier.section:
                if ref.offset >= end2:
                    offsets[1].append((ref.position, ref.offset))
                elif ref.offset >= start2:
                    inside[1].append((ref.position, ref.offset-start2))
                elif ref.offset >= end1:
                    offsets[0].append((ref.position, ref.offset))
                elif ref.offset >= start1:
                    inside[0].append((ref.position, ref.offset-start1))
            target = obj.symbols[ref.symbol]
            if target.section == earlier.section and target.info & 15 == 3:
                require(not target.value, "nonzero section")
                if ref.addend >= end2:
                    addends[1].append((ref.position+16, ref.addend))
                elif end1 <= ref.addend <= start2:
                    addends[0].append((ref.position+16, ref.addend))
                else:
                    require(ref.addend <= start1, "reference inside an owner")
    for side in (0, 1):
        require(sizes[side] and symbols[side] and offsets[side] and inside[side] and addends[side]
                and len(inside[side]) == len({offset for _, offset in inside[side]}), "unexpected coverage")

    def frozen(parts):
        return tuple(tuple(part) for part in parts)

    return Plan(pair, *(frozen(parts) for parts in (symbols, sizes, offsets, inside, addends)))


def update(plan, shifts, state):
    require(len(shifts) in (1, 2), "owner count")
    accumulated = 0
    changed = 0
    for slot, fn in enumerate((plan.pair.first.fn, plan.pair.saved.entire.fn)):
        if slot < len(shifts):
            old, new, delta, positions = shifts[slot]
            require(old == fn and old.value+accumulated == new.value and len(plan.inside[slot]) == len(positions),
                    "unexpected interval or reference count")
            for at, size in plan.sizes[slot]:
                require(size == old.size, "stale symbol")
                previous.U64.pack_into(state, at, new.size)
            for at, offset in plan.inside[slot]:
                require(offset in positions and 0 <= positions[offset] < new.size, "operand outside owner")
                position = new.value+positions[offset]
                if position != old.value+offset:
                    previous.U64.pack_into(state, at, position)
                    changed += 1
            accumulated += delta
        else:
            for at, offset in plan.inside[slot]:
                previous.U64.pack_into(state, at, fn.value+accumulated+offset)
                changed += 1
        for fields in (plan.symbols, plan.offsets):
            for at, value in fields[slot]:
                previous.U64.pack_into(state, at, value+accumulated)
        for at, value in plan.addends[slot]:
            previous.S64.pack_into(state, at, value+accumulated)
        changed += len(plan.offsets[slot])+len(plan.addends[slot])
    return changed


def candidate(plan, edited, both, assemble):
    t0 = now()
    pair = plan.pair
    partial = batch.reduced(pair, edited, both)
    t1 = now()
    blob = assemble(partial)
    t2 = now()
    second = q.unit(blob, pair.saved.entire.name)
    first = batch.earlier(second, pair.first.name)
    shifts = batch.moves(pair, first, second, both)
    t3 = now()
    state = bytearray(pair.first.obj.raw)
    batch.update_metadata(pair, first, second, state)
    writes = update(plan, shifts, state)
    t4 = now()
    result, moved = index.combine(state, pair.saved, first.text)
    return result, dict(sites=8+int(both), functions=len(shifts), references=len(first.links),
                        prepare_ns=t1-t0, assemble_ns=t2-t1, validation_ns=t3-t2,
                        update_ns=t4-t3, layout_ns=now()-t4, object_bytes=len(result),
                        input_bytes=len(partial), changed_offsets=moved, relocation_fields=writes)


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
        saved = q.record(a, original, build)
        recorded = now()
        pair = prepare(saved)
        captured = now()
    finally:
        require(q.direct(job, versions["A"], deps) == original, "different initial object")
    unchanged()
    q.report(dict(stage=1, checked=1, original_ns=start-begin, recording_ns=captured-start, index_ns=captured-recorded,
                  full_bytes=len(a), object_bytes=len(original)))
    del a
    previously_seen = {digest(original)}
    for slot, name in enumerate("AB"):
        source = batch.invert(versions[name])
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
    with TemporaryDirectory(prefix="batch-index-", dir=args.scratch.resolve(strict=True)) as folder:
        experiment(args.archive.resolve(strict=True), Path(folder), args.rounds)


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        detail = error.__traceback__
        where = []
        while detail:
            name = Path(detail.tb_frame.f_code.co_filename).stem
            if name in ("qt_many", "qt_primed", "qt_batch", "qt_sections", "relayout", "probe", "elf", "isolate", "boundary",
                        "driver", "creator", "run_cache", "rebuild", "compare"):
                where.append(name+"@"+str(detail.tb_lineno))
            detail = detail.tb_next
        print("declined", type(error).__name__, *where, file=sys.stderr)
        sys.exit(2)
