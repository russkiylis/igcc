#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Private Qt Creator 16.0.1 loop experiment. No binary, source or assembly arguments."""
from argparse import ArgumentParser
from dataclasses import dataclass
import json
import os
from pathlib import Path
import re
import shutil
import sys
from tempfile import TemporaryDirectory
from time import monotonic_ns as now

HERE = Path(__file__).resolve().parent
CACHE = HERE.parents[2]
sys.path.insert(0, str(CACHE/"objects"))
import relayout as previous
import elf
import run_cache as r
from boundary import require, digest

PIN = "f249e3ce55c660e7c90d7ddeae13f7254b9188deb5a06e60dba2e33b7988e9b4"
SOURCE = ("725c276ca2f20767c2edccedd8eae1d066e92c00de7da34b8c5e0a7ea9706570",
          "382a458e222d839a6fa2daec39af2c56df976fb71882e5b87af615eba9ea62c2")
OPTIONS = "806a5e74970bd2c2c64cab33fb410c6b48008e7a8470247f07fc9770a9be1de9"
SECTION = re.compile(rb"\n\t\.(section|text|data|bss|previous|pushsection|popsection|subsection)\b[^\n]*")
COMMON = re.compile(rb"(?m)^\t\.(?:local|comm)\t[^\n]+\n")
CODE, EH, EXCEPT = b".text", b".eh_frame", b".gcc_except_table"
LIMIT = 1 << 27


def sections(data):
    """Read the GCC spelling only. Attribute and section-stack changes require a complete assembly."""
    require(type(data) is bytes and 0 < len(data) < LIMIT and data.startswith(b"\t.file")
            and b"\n\t.loc\t" not in data and b"\n\t.loc " not in data, "unexpected listing")
    start, name = 0, CODE
    for match in SECTION.finditer(data):
        require(match[1] in (b"section", b"text", b"data", b"bss"), "section stack")
        at = match.start()+1
        yield name, start, at
        start = at
        if match[1] == b"section":
            name = match[0].strip().split(maxsplit=1)[1].split(b",", 1)[0]
        else:
            name = b"."+match[1]
    yield name, start, len(data)


def shared_text(data):
    """Keep ordinary code and data, including common storage declared between discarded functions."""
    ordinary, result = True, []
    for name, start, end in sections(data):
        independent = name.startswith((b".text.", b".gnu.linkonce.t."))
        if independent or name == CODE:
            ordinary = not independent
        if independent or name.startswith(EXCEPT+b".") or (name == EXCEPT and not ordinary):
            if data.find(b"\t.comm\t", start, end) >= 0:
                result.extend(COMMON.findall(data, start, end))
            continue
        result.append(data[start:end])
    output = b"".join(result)
    require(0 < len(output) < len(data) and output.count(b".cfi_startproc") ==
            output.count(b".cfi_endproc") > 1, "unexpected common text")
    return output


def extent(data, name):
    first = b"\t.type\t"+name+b", @function\n"
    last = b"\t.size\t"+name+b", .-"+name+b"\n"
    start = data.find(first)
    end = data.find(last)
    require(0 < start < end and data.find(first, start+1) < 0 and data.find(last, end+1) < 0,
            "missing or ambiguous function")
    end += len(last)
    return data[:start], data[start:end], data[end:]


def edited(parts, data):
    prefix, before, suffix = parts
    require(type(data) is bytes and len(data)+18 == len(prefix)+len(before)+len(suffix)
            and data.startswith(prefix) and data.endswith(suffix), "different assembly outside loop")
    after = data[len(prefix):len(data)-len(suffix)]
    old, new = previous.p.one_body(before), previous.p.one_body(after)
    name, detail = previous.iso.fragments(before, after, dict(symbol=PIN, old=digest(old[2]), new=digest(new[2])))
    changes = [(op, a, b) for op, _, _, _, _, a, b in detail["line_changes"]]
    require(changes == [("replace", ["movq", "movq"], ["movq"]), ("replace", ["setnb"], ["setb"])],
            "unexpected comparison change")
    return name, after


def unique(obj, name):
    found = [i for i, s in enumerate(obj.sections) if obj.name(i) == name]
    require(len(found) == 1, "missing section")
    return found[0]


def key(obj, relocation):
    sym = obj.symbols[relocation.symbol]
    if sym.name:
        return sym.name, b""
    require(sym.info & 15 == 3 and not sym.value and 0 < sym.section < len(obj.sections),
            "unknown relocation target")
    return b"", obj.name(sym.section)


def code_links(obj, section):
    return [(v.offset, key(obj, v), v.kind, v.addend) for v in previous.iso.ordered(obj, section)]


@dataclass(frozen=True)
class Unwind:
    fde: int
    lsda: int
    frame: bytes
    cie: bytes
    table: bytes
    links: tuple


def unwind(obj, symbol, eh, table):
    """Limit the metadata to one frame and one local exception table with unchanged relocations."""
    fd = obj.payload(eh)
    ex = obj.payload(table)
    refs = previous.iso.ordered(obj, eh)
    starts = []
    owners = []
    for ref in refs:
        target = obj.symbols[ref.symbol]
        if target.section == table:
            starts.append(target.value+ref.addend)
        elif target.section == symbol.section and target.value+ref.addend == symbol.value:
            owners.append(ref)
    require(len(owners) == 1 and owners[0].kind == 2, "ambiguous unwind entry")
    begin = owners[0].offset-8
    require(0 < begin < len(fd)-16, "frame start")
    end = begin+4+elf.U32.unpack_from(fd, begin)[0]
    cie = begin+4-elf.U32.unpack_from(fd, begin+4)[0]
    require(0 <= cie < begin <= end-16 < len(fd) and end <= len(fd)
            and elf.U32.unpack_from(fd, begin+12)[0] == symbol.size, "unwind length")
    limit = cie+4+elf.U32.unpack_from(fd, cie)[0]
    require(cie+8 <= limit <= begin and fd[cie+4:cie+8] == bytes(4), "CIE offset")
    # Validate both offsets against the boundary walk, including every skipped record.
    cursor, seen = 0, False
    while cursor < begin:
        seen |= cursor == cie
        require(cursor+4 <= begin, "short frame table")
        width = elf.U32.unpack_from(fd, cursor)[0]
        require(4 <= width <= begin-cursor-4, "invalid frame table")
        cursor += width+4
    require(seen and cursor == begin, "unrecognized frame boundary")
    slots = [v for v in refs if begin <= v.offset < end]
    require(len(slots) == 2 and slots[0] == owners[0] and slots[1].kind == 2, "LSDA field")
    target = obj.symbols[slots[1].symbol]
    offset = target.value+slots[1].addend
    stop = min((entry for entry in starts if entry > offset), default=len(ex))
    require(target.section == table and starts.count(offset) == 1 and 0 <= offset < stop <= len(ex)
            and stop-offset < 4096, "exception interval")
    links = []
    for block, start, finish, items in ((0, cie, limit, refs), (1, begin, end, slots),
                                        (2, offset, stop, previous.iso.ordered(obj, table))):
        for v in items:
            if start <= v.offset < finish:
                adj = offset if block == 1 and v == slots[1] else 0
                links.append((block, v.offset-start, key(obj, v), v.kind, v.addend-adj))
    return Unwind(begin, offset, fd[begin:end], fd[cie:limit], ex[offset:stop], tuple(links))


@dataclass(frozen=True)
class Unit:
    obj: object
    name: bytes
    fn: object
    text: bytes
    links: list
    eh: int
    table: int
    meta: Unwind


def unit(blob, name):
    require(type(blob) is bytes and 0 < len(blob) < LIMIT, "assembly result")
    obj = elf.Object(blob)
    fn = obj.function(name)
    require(obj.name(fn.section) == CODE and digest(name) == PIN, "different owner")
    text = obj.payload(fn.section)
    links = code_links(obj, fn.section)
    eh, table = unique(obj, EH), unique(obj, EXCEPT)
    return Unit(obj, name, fn, text, links, eh, table, unwind(obj, fn, eh, table))


def compatible(a, b):
    return a.cie == b.cie and a.links == b.links and len(a.frame) == len(b.frame) and len(a.table) == len(b.table)


def placement(assemble):
    """Measure the assembler's alignment policy on nonempty data following an empty section."""
    result = []
    caps = {8, 16, 32, 64}
    for kind, directive in ((elf.NOBITS, b'@nobits\n.balign 64\n.zero 16\n'),
                            (elf.PROGBITS, b'@progbits\n.balign 64\n')):
        source = (b'.text\n.byte 1,2,3,4,5\n.section .igcc_hole,"aw",'+directive+
                  b'.section .igcc_bytes,"aw",@progbits\n.globl igcc_layout\nigcc_layout:\n.byte 2,3,4\n'
                  b'.section .note.GNU-stack,"",@progbits\n')
        obj = elf.Object(assemble(source))
        a, b, c = [obj.sections[unique(obj, n)] for n in (CODE, b".igcc_hole", b".igcc_bytes")]
        end = a.offset+a.size
        caps = {k for k in caps if previous.aligned(end, k) == b.offset}
        report(dict(stage=0, kind=kind, start=end, declared=b.align, hole=b.offset, next=c.offset))
        require(caps and b.kind == kind and b.align == 64 and end < b.offset
                and c.size == 3 and c.offset in (end, b.offset), "unsupported empty-section placement")
        result.append(c.offset == b.offset)
    require(len(caps) == 1, "ambiguous file alignment")
    cap = caps.pop()
    return (*result, cap if cap < 64 else 0)


def layout_order(base, policy):
    obj = base.obj
    data = obj.raw
    sh = elf.HEADER.unpack_from(data)[6]
    text = obj.sections[base.fn.section]
    cut = text.offset+text.size
    require(sh >= cut and sh+len(obj.sections)*elf.SECTION.size == len(data), "section table location")
    linear = []
    deferred = []
    for i, section in enumerate(obj.sections[1:], 1):
        if i == base.fn.section:
            continue
        size = 0 if section.kind == elf.NOBITS else section.size
        if section.offset < cut:
            require(section.offset+size <= text.offset, "overlapping text")
            continue
        advance = bool(size) or policy[int(section.kind != elf.NOBITS)]
        dest = deferred if section.kind in (elf.STRTAB, elf.SYMTAB, elf.SHNDX, elf.SHT_RELA) else linear
        # BFD can align positions in a relocatable object less than the
        # eventual memory alignment. The declared sh_addralign must stay unchanged.
        align = min(section.align, policy[2]) if policy[2] else section.align
        dest.append((section.offset, size, i, align, advance))

    # A virtual NOBITS offset need not respect the physical order, since a following
    # payload can occupy the same file position or even an earlier one.
    best = dict(stage=0, position=-1)
    for active in (linear+sorted(deferred), sorted(linear+deferred, key=lambda x: x[2]), sorted(linear+deferred)):
        cursor = cut
        for position, (off, size, i, align, advance) in enumerate(active):
            if off != previous.aligned(cursor, align) or off+size > sh:
                break
            if advance:
                if any(data[cursor:off]):
                    break
                cursor = off+size
        else:
            if sh == previous.aligned(cursor, 8) and not any(data[cursor:sh]):
                return sh, active
        if position > best["position"]:
            best = dict(stage=0, position=position, expected=previous.aligned(cursor, align),
                        actual=off, kind=obj.sections[i].kind, cursor=cursor, align=align, size=size)
    report(best)
    raise ValueError("nonstandard ordering")



@dataclass(frozen=True)
class Saved:
    listing: tuple
    plain: tuple
    entire: Unit
    subset: Unit
    order: tuple


def record(original, blob, assemble):
    """Prepare the original output without knowing the next revision's source or object."""
    names = re.findall(rb"(?m)^\t\.type\t([^\n,]+), @function$", original)
    names = [n for n in names if digest(n) == PIN]
    require(len(names) == 1, "fixed owner")
    name, = names
    listing = extent(original, name)
    reduced = shared_text(original)
    plain = extent(reduced, name)
    require(plain[1] == listing[1], "filter changed function")
    projected = assemble(reduced)
    base, small = unit(blob, name), unit(projected, name)
    require((base.fn.value, base.fn.size) == (small.fn.value, small.fn.size)
            and base.text == small.text, "ordinary instructions changed")
    require(base.links == small.links, "ordinary references changed")
    require(compatible(base.meta, small.meta) and base.meta.frame[8:] == small.meta.frame[8:]
            and base.meta.table == small.meta.table, "ordinary unwind data changed")
    return Saved(listing, plain, base, small, layout_order(base, placement(assemble)))


def layout(saved, data, replacement):
    """Use the complete section produced by the assembler, including calls across the changed function."""
    base = saved.entire
    text = base.obj.sections[base.fn.section]
    sh, following = saved.order
    cursor = text.offset+text.size
    result = data[:text.offset]+replacement
    previous.U64.pack_into(data, sh+base.fn.section*elf.SECTION.size+32, len(replacement))
    moved = 0
    for off, size, index, align, advance in following:
        if cursor == len(result):
            result.extend(data[cursor:])
            return bytes(result), moved
        dest = previous.aligned(len(result), align)
        if off != dest:
            previous.U64.pack_into(data, sh+index*elf.SECTION.size+24, dest)
            moved += 1
        if size or advance:
            result.extend(bytes(dest-len(result)))
            result.extend(data[off:off+size])
            cursor = off+size
    new = previous.aligned(len(result), 8)
    previous.U64.pack_into(result, 40, new)
    result.extend(bytes(new-len(result)))
    result.extend(data[sh:])
    return bytes(result), moved


def reference_moves(base, update, delta):
    """Verify every text relocation against the newly assembled section before projection."""
    f = base.fn
    require(f.value == update.fn.value and len(base.links) == len(update.links), "different section layout")
    require(-32 <= delta < 0 and -32 <= update.fn.size-f.size < 0, "unexpected size change")
    moves = {}
    for (i, symbol, kind, addend), (j, target, newkind, newaddend) in zip(base.links, update.links, strict=True):
        require(symbol == target and kind == newkind, "different symbol")
        expected = previous.symbol_position(addend, f, delta) if symbol == (b"", CODE) else addend
        require(newaddend == expected, "unexpected addend")
        if i < f.value:
            require(i == j, "earlier offset")
        elif i >= f.value+f.size:
            require(i+delta == j, "later offset")
        else:
            require(update.fn.value <= j < update.fn.value+update.fn.size and i-f.value not in moves,
                    "unmapped relocation in loop")
            moves[i-f.value] = j-f.value
    return moves


def metadata(data, saved, update):
    a, b, large = saved.subset, update, saved.entire
    require(compatible(a.meta, b.meta) and a.meta.fde == b.meta.fde
            and a.meta.lsda == b.meta.lsda and a.meta.frame[:8] == b.meta.frame[:8], "metadata layout")
    for part, keyname, field, skip in (("eh", "fde", "frame", 8), ("table", "lsda", "table", 0)):
        old, new = [u.obj.payload(getattr(u, part)) for u in (a, b)]
        body = getattr(b.meta, field)
        start = getattr(b.meta, keyname)
        end = start+len(body)
        require(len(old) == len(new) and old[:start+skip] == new[:start+skip] and old[end:] == new[end:],
                "unrelated metadata")
        at = large.obj.sections[getattr(large, part)].offset+getattr(large.meta, keyname)
        require(data[at+skip:at+len(body)] == old[start+skip:end], "stale metadata")
        data[at+skip:at+len(body)] = body[skip:]


def candidate(saved, assembly, assemble):
    """The changed listing must be independent of any full object control."""
    start = now()
    name, changed = edited(saved.listing, assembly)
    reduced = saved.plain[0]+changed+saved.plain[2]
    ready = now()
    small = assemble(reduced)
    done = now()
    base = saved.entire
    current = unit(small, name)
    delta = len(current.text)-len(base.text)
    moves = reference_moves(base, current, delta)
    checked = now()
    data = bytearray(base.obj.raw)
    metadata(data, saved, current)
    symbols = previous.symbols(data, base.obj, base.fn, delta, current.fn.size-base.fn.size)
    refs = previous.relocations(data, base.obj, base.fn, delta, moves)
    shifted = now()
    output, moved = layout(saved, data, current.text)
    measured = dict(extract_ns=ready-start, assemble_ns=done-ready, validate_ns=checked-done,
                    update_ns=shifted-checked, layout_ns=now()-shifted, emitted_bytes=len(output),
                    input_bytes=len(reduced), links=len(base.links), repacked=moved,
                    shifted=refs["offset"], addends=refs["addend"], updated=refs["entries"],
                    symbols=symbols["moved"], resized=symbols["resized"],
                    body_shrink=base.fn.size-current.fn.size, text_shrink=-delta)
    return output, measured


def image(job):
    identity = r.compiler(r.TOOL)
    require(identity["target"] == "x86_64-linux-gnu", "compiler target")
    asm = r.run([r.TOOL, "-print-prog-name=as"], job.cwd)
    require(not asm.returncode and not asm.stderr, "assembler program")
    path = shutil.which(asm.stdout.decode().strip(), path=r.ENV["PATH"])
    require(path, "assembler identity")
    return identity, r.sha_file(Path(r.TOOL)), r.sha_file(Path(path))


def compile_listing(job, source, inputs):
    r.reset(job)
    job.write(source)
    proc = r.run(job.command(r.TOOL, assembly=True), job.cwd)
    require(not proc.returncode and not proc.stderr and not proc.stdout, "ordinary -S")
    assembly = job.asm.read_bytes()
    deps = job.dep.read_bytes()
    require(job.source.read_bytes() == source and r.include_paths(job, deps) == inputs[0]
            and not job.obj.exists() and 0 < len(assembly) < LIMIT, "unexpected listing")
    return assembly, deps


def direct(job, source, deps):
    """Independent complete -c control, including diagnostics, status and dependencies."""
    r.reset(job)
    require(job.source.read_bytes() == source, "source changed")
    control = job.direct(r.TOOL).success()
    require(not control.diagnostics and control.deps == deps and b".gch" not in deps
            and job.source.read_bytes() == source and control.obj, "ordinary control")
    return control.obj


def assemble_at(job, assembly):
    """Time includes writing the listing and reading the resulting object."""
    require(type(assembly) is bytes and 0 < len(assembly) < LIMIT, "listing bytes")
    with TemporaryDirectory(dir=job.out) as folder:
        listing = Path(folder)/"sample.s"
        obj = Path(folder)/"sample.o"
        listing.write_bytes(assembly)
        proc = r.run([r.TOOL, "-c", listing, "-o", obj], job.cwd)
        require(not proc.returncode and not proc.stderr and not proc.stdout and 0 < obj.stat().st_size < LIMIT,
                "assembler declined")
        return obj.read_bytes()


def report(item):
    print(json.dumps(item, sort_keys=True, separators=(",", ":")), flush=True)


def experiment(archive, directory, rounds):
    whole = now()
    r.unpack(directory, archive)
    jobs, profile = r.group(directory, "lua")
    job, = (j for j in jobs if j.source == directory/"ide"/r.INPUT)
    versions = r.versions(job.source.read_bytes())
    a, b = versions["A"], versions["B"]
    require((digest(a), digest(b)) == SOURCE and profile["options"] == OPTIONS and "-O0" in job.flags,
            "input pins")
    tool = image(job)
    inputs = r.headers(job)

    def build(raw):
        return assemble_at(job, raw)

    listing, deps = compile_listing(job, a, inputs)
    begin = now()
    original = build(listing)
    assembled = now()
    try:
        saved = record(listing, original, build)
        staged = now()
    finally:
        require(direct(job, a, deps) == original, "different initial object")
    require(image(job) == tool and r.headers(job) == inputs, "A inputs")
    report(dict(stage=1, original_ns=assembled-begin, recording_ns=staged-assembled,
                original_bytes=len(listing), object_bytes=len(original), text_bytes=len(saved.entire.text),
                sections=len(saved.entire.obj.sections), frame_bytes=len(saved.entire.meta.frame),
                table_bytes=len(saved.entire.meta.table), checked=1))
    edited_listing, deps_b = compile_listing(job, b, inputs)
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
                data, stages = candidate(saved, edited_listing, build)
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
        ordinary = direct(job, b, deps_b)
    require(control == ordinary and len(rows) == rounds and image(job) == tool and r.headers(job) == inputs,
            "direct control")
    report(dict(stage=2, checked=1, rounds=rounds, rows=rows, wall_ns=now()-whole))


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("scratch", type=Path)
    parser.add_argument("--rounds", type=int, choices=(1, 2, 4, 6), default=2)
    args = parser.parse_args()
    os.umask(0o077)
    with TemporaryDirectory(prefix="sections-", dir=args.scratch.resolve(strict=True)) as folder:
        experiment(args.archive.resolve(strict=True), Path(folder), args.rounds)


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        detail = error.__traceback__
        where = []
        while detail:
            name = Path(detail.tb_frame.f_code.co_filename).stem
            if name in ("qt_sections", "relayout", "probe", "elf", "isolate", "boundary", "driver", "creator",
                        "run_cache", "rebuild", "compare"):
                where.append(name+"@"+str(detail.tb_lineno))
            detail = detail.tb_next
        print("declined", type(error).__name__, *where, file=sys.stderr)
        sys.exit(2)
