#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Map only the metadata of the pinned Qt Creator loop that can move after one edit."""
from argparse import ArgumentParser
from dataclasses import dataclass
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from time import monotonic_ns as now
import qt_sections as q
from qt_sections import previous, digest, require, elf, r


@dataclass(frozen=True)
class Plan:
    snapshot: q.Saved
    symbols: tuple
    sizes: tuple
    offsets: tuple
    inside: tuple
    addends: tuple


def prepare(saved):
    """Never consult the new revision. Do not reorder the assembler output or touch instructions."""
    base = saved.entire
    obj, owner = base.obj, base.fn
    require(digest(base.name) == q.PIN and obj.function(base.name) == owner and obj.name(owner.section) == q.CODE,
            "unexpected compiled unit")
    symbols, sizes, offsets, inner, addends = [], [], [], [], []
    end = owner.value+owner.size
    table = obj.sections[obj.tab]
    for i, sym in enumerate(obj.symbols):
        if sym.section != owner.section:
            continue
        pos = table.offset+i*elf.SYMBOL.size
        if sym.value == owner.value and sym.size == owner.size and sym.info & 15 == 2:
            sizes.append((pos+16, sym.size))
        elif sym.value >= end:
            symbols.append((pos+8, sym.value))
        else:
            require(sym.value+sym.size <= owner.value, "overlapping symbol")
    require(sizes and symbols, "missing loop or following symbols")
    for i, section in enumerate(obj.sections):
        if section.kind != elf.SHT_RELA:
            continue
        for ref in obj.reloc(i):
            if section.info == owner.section:
                if ref.offset >= end:
                    offsets.append((ref.position, ref.offset))
                elif ref.offset >= owner.value:
                    inner.append((ref.position, ref.offset-owner.value))
            target = obj.symbols[ref.symbol]
            if target.section == owner.section and target.info & 15 == 3:
                require(not target.value and (ref.addend >= end or ref.addend <= owner.value),
                        "unsupported section reference")
                if ref.addend >= end:
                    addends.append((ref.position+16, ref.addend))
    require(len(inner) == len({v for _, v in inner}) and inner and offsets and addends, "unexpected references")
    return Plan(saved, tuple(symbols), tuple(sizes), tuple(offsets), tuple(inner), tuple(addends))


def update(state, plan, delta, change, moves):
    require(-32 <= delta < 0 and -32 <= change < 0 and len(plan.inside) == len(moves), "invalid loop delta")
    owner = plan.snapshot.entire.fn
    for pos, value in plan.sizes:
        previous.U64.pack_into(state, pos, value+change)
    for sequence in (plan.symbols, plan.offsets):
        for pos, value in sequence:
            previous.U64.pack_into(state, pos, value+delta)
    for pos, relative in plan.inside:
        require(relative in moves, "missing loop reference")
        previous.U64.pack_into(state, pos, owner.value+moves[relative])
    for pos, value in plan.addends:
        previous.S64.pack_into(state, pos, value+delta)


def combine(state, saved, text):
    """Reuse a proven physical layout only if the new size preserves every alignment."""
    base = saved.entire
    delta = len(text)-len(base.text)
    sh, order = saved.order
    if delta % 8 or any(delta % max(1, alignment) for _, _, _, alignment, _ in order):
        return q.layout(saved, state, text)
    section = base.obj.sections[base.fn.section]
    start = section.offset
    end = start+section.size
    previous.U64.pack_into(state, 40, sh+delta)
    previous.U64.pack_into(state, sh+base.fn.section*elf.SECTION.size+32, len(text))
    for old, _, i, _, _ in order:
        previous.U64.pack_into(state, sh+i*elf.SECTION.size+24, old+delta)
    # The complete replacement section, including local PC-relative references,
    # is the newly assembled payload. There is no opcode patching.
    return b"".join((memoryview(state)[:start], text, memoryview(state)[end:])), len(order)


def candidate(plan, listing, assemble):
    start = now()
    saved = plan.snapshot
    name, changed = q.edited(saved.listing, listing)
    reduced = saved.plain[0]+changed+saved.plain[2]
    ready = now()
    bb = assemble(reduced)
    assembled = now()
    base = saved.entire
    unit = q.unit(bb, name)
    delta = len(unit.text)-len(base.text)
    moves = q.reference_moves(base, unit, delta)
    validated = now()
    state = bytearray(base.obj.raw)
    q.metadata(state, saved, unit)
    update(state, plan, delta, unit.fn.size-base.fn.size, moves)
    updated = now()
    result, moved = combine(state, saved, unit.text)
    return result, dict(extract_ns=ready-start, assemble_ns=assembled-ready, validate_ns=validated-assembled,
                        update_ns=updated-validated, layout_ns=now()-updated, emitted_bytes=len(result),
                        input_bytes=len(reduced), links=len(base.links), repacked=moved,
                        body_shrink=base.fn.size-unit.fn.size, text_shrink=-delta,
                        symbols=len(plan.symbols), resized=len(plan.sizes), later_offsets=len(plan.offsets),
                        changed_function_offsets=len(plan.inside), addends=len(plan.addends))


def experiment(archive, directory, rounds):
    whole = now()
    r.unpack(directory, archive)
    jobs, profile = r.group(directory, "lua")
    job, = (j for j in jobs if j.source == directory/"ide"/r.INPUT)
    versions = r.versions(job.source.read_bytes())
    a, b = versions["A"], versions["B"]
    require((digest(a), digest(b)) == q.SOURCE and profile["options"] == q.OPTIONS and "-O0" in job.flags,
            "input pins")
    tool = q.image(job)
    inputs = r.headers(job)

    def build(raw):
        return q.assemble_at(job, raw)

    listing, deps = q.compile_listing(job, a, inputs)
    begin = now()
    original = build(listing)
    assembled = now()
    try:
        saved = q.record(listing, original, build)
        indexed = now()
        plan = prepare(saved)
        staged = now()
    finally:
        require(q.direct(job, a, deps) == original, "different initial object")
    require(q.image(job) == tool and r.headers(job) == inputs, "A inputs")
    q.report(dict(stage=1, original_ns=assembled-begin, recording_ns=staged-assembled, index_ns=staged-indexed,
                original_bytes=len(listing), object_bytes=len(original), text_bytes=len(saved.entire.text),
                sections=len(saved.entire.obj.sections), frame_bytes=len(saved.entire.meta.frame),
                table_bytes=len(saved.entire.meta.table), checked=1))
    edited_listing, deps_b = q.compile_listing(job, b, inputs)
    require(deps_b == deps, "changed dependencies")
    rows = []
    control = None
    try:
        for i in range(rounds):
            def baseline():
                start = now()
                result = build(edited_listing)
                row["full_ns"] = now()-start
                return result

            def attempt():
                start = now()
                data, stages = candidate(plan, edited_listing, build)
                output = directory/"tentative.o"
                with output.open("xb") as stream:
                    stream.write(data)
                frozen = output.read_bytes()
                output.unlink()
                require(frozen == data, "corrupt staging")
                row.update(elapsed_ns=now()-start, **stages)
                return frozen

            row = dict(control_first=i % 2, row=i)
            if i % 2:
                complete, tentative = baseline(), attempt()
            else:
                tentative, complete = attempt(), baseline()
            require(complete == tentative != original and (control is None or control == complete),
                    "different assembler object")
            control = complete
            rows.append(row)
    finally:
        ordinary = q.direct(job, b, deps_b)
    require(control == ordinary and len(rows) == rounds and q.image(job) == tool and r.headers(job) == inputs,
            "direct control")
    q.report(dict(stage=2, checked=1, rounds=rounds, rows=rows, wall_ns=now()-whole))


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("scratch", type=Path)
    parser.add_argument("--rounds", type=int, choices=(1, 2, 4, 6), default=2)
    args = parser.parse_args()
    os.umask(0o077)
    with TemporaryDirectory(prefix="index-", dir=args.scratch.resolve(strict=True)) as folder:
        experiment(args.archive.resolve(strict=True), Path(folder), args.rounds)


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        detail = error.__traceback__
        where = []
        while detail:
            name = Path(detail.tb_frame.f_code.co_filename).stem
            if name in ("qt_sections", "qt_primed", "relayout", "probe", "elf", "isolate", "boundary", "driver", "creator",
                        "run_cache", "rebuild", "compare"):
                where.append(name+"@"+str(detail.tb_lineno))
            detail = detail.tb_next
        print("declined", type(error).__name__, *where, file=sys.stderr)
        sys.exit(2)
