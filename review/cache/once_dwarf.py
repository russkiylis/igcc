#!/usr/bin/env python3
"""Verify the precise direct vs -fdirectives-only ELF difference without executing objects.

Input is an existing private once_partial.py capture. No binutils or external
modules are needed. Reject unknown layouts or additional differences.
"""
import argparse
from collections import Counter
import json
from pathlib import Path
import sys

from once_elf import HEADER, SECTION, RELA, NOBITS, SHT_RELA, Object, digest, require


OPTION = b" -fdirectives-only"
LAST = b" -fasynchronous-unwind-tables"


def entries(data):
    require(data.endswith(b"\0"), "unterminated string table")
    result = []
    position = 0
    for value in data[:-1].split(b"\0"):
        result.append((position, value))
        position += len(value)+1
    return result


def producer(table):
    rows = [i for i, (_, value) in enumerate(table) if value.startswith(b"GNU C++20 ")]
    require(len(rows) == 1, "expected one GNU C++ producer string")
    return rows[0]


def string_map(left, right):
    """Map each string *start*, preserving duplicate strings and their order."""
    a, b = entries(left), entries(right)
    before, after = producer(a), producer(b)
    x, old = a.pop(before)
    y, new = b.pop(after)
    require(old.endswith(LAST) and OPTION not in old and new == old[:-len(LAST)]+OPTION+LAST,
            "unexpected change to producer")
    require(len(a) == len(b), "string count changed")
    mapping = {y: x}
    for (i, u), (j, v) in zip(a, b):
        require(u == v, "another string changed or moved")
        mapping[j] = i
    # Reconstruct using the candidate's own strings. Only undo the producer
    # flag and its position, never delete other appearances of the flag.
    b.insert(before, (x, new[:-len(LAST)-len(OPTION)]+LAST))
    restored = b"".join(value+b"\0" for _, value in b)
    require(restored == left, "non-identical reconstructed string table")
    facts = dict(count=len(mapping), producer_offset=[x, y], producer_length=[len(old), len(new)],
                 section_bytes=[len(left), len(right)])
    return mapping, restored, facts


def layout(obj):
    head = HEADER.unpack_from(obj.raw)
    table = head[6]
    require(head[5] == head[10] == 0 and table+len(obj.sections)*SECTION.size == len(obj.raw),
            "unexpected program headers or trailing data")
    segments = sorted((s.offset, s.size, i) for i, s in enumerate(obj.sections) if s.kind != NOBITS and s.size)
    previous, padding = HEADER.size, 0
    for start, size, _ in segments+[(table, 0, None)]:
        require(start >= previous and not any(obj.raw[previous:start]), "nonzero gap or overlapping sections")
        padding += start-previous
        previous = start+size
    return [i for _, _, i in segments], padding


def section(obj, name):
    matches = [i for i, s in enumerate(obj.sections) if s.name == name]
    require(len(matches) == 1, "missing or duplicate "+name)
    return matches[0]


def aligned_tail(obj, order, strings):
    # The two GAS layouts here have a single padding adjustment downstream of
    # .debug_str. Do not silently normalize unrelated moves in the ELF file.
    table = obj.sections[strings]
    position = order.index(strings)
    line = section(obj, ".debug_line_str")
    require(position+2 < len(order) and order[position+1] == line,
            "unexpected section after .debug_str")
    names, tail = obj.sections[line], obj.sections[order[position+2]]
    end = names.offset+names.size
    require(names.offset == table.offset+table.size and tail.align == 8
            and tail.offset == end+(-end % 8), "unexpected alignment after .debug_line_str")
    return tail.offset


def fix_relocations(a, b, index, string_table, mapping):
    """Undo only the explicit .debug_str addends pointing to paired strings."""
    require(b.sections[index].kind == SHT_RELA and b.sections[index].info == section(b, ".debug_info"),
            "expected .rela.debug_info")
    data = bytearray(b.payload(index))
    shifts = Counter()
    absolute = {"x86_64": 10, "aarch64": 258}[a.machine]
    for position, (offset, info, addend) in enumerate(b.entries(index, RELA)):
        symbol = b.symbols[info >> 32]
        if symbol.section != string_table:
            continue
        require(info & 0xffffffff == absolute and symbol.info & 15 == 3 and symbol.value == 0,
                "unexpected reference to .debug_str")
        require(addend in mapping, "relocation does not point to the start of a string")
        restored = mapping[addend]
        shifts[addend-restored] += 1
        RELA.pack_into(data, position*RELA.size, offset, info, restored)
    # This compares every r_offset, symbol index, type and unmodified addend.
    require(bytes(data) == a.payload(index), "unexplained relocation difference")
    require(sum(shifts.values()) and shifts[0] < sum(shifts.values()), "no changed references")
    return data, dict(references=sum(shifts.values()), shifted=sum(shifts.values())-shifts[0],
                      shifts={str(k): v for k, v in sorted(shifts.items())})


def compare_files(direct, partial):
    a, b = Object(direct), Object(partial)
    require(a.machine == b.machine, "different targets")
    original_order, old_pad = layout(a)
    order, new_pad = layout(b)
    require(original_order == order and len(a.sections) == len(b.sections), "different section order")
    headers = [HEADER.unpack_from(obj.raw) for obj in (a, b)]
    old_table, new_table = (header[6] for header in headers)
    restored = bytearray(len(direct))
    fields = list(headers[1])
    fields[6] = old_table
    HEADER.pack_into(restored, 0, *fields)
    strings = section(b, ".debug_str")
    relocations = section(b, ".rela.debug_info")
    require(a.symbols == b.symbols and strings == section(a, ".debug_str")
            and relocations == section(a, ".rela.debug_info"), "symbols or section indices changed")
    for i, s in enumerate(b.sections):
        if s.kind == SHT_RELA and i != relocations:
            require(not any(b.symbols[info >> 32].section == strings for _, info, _ in b.entries(i, RELA)),
                    "unexpected string references outside .rela.debug_info")
    mapping, text, info = string_map(a.payload(strings), b.payload(strings))
    relocs, statistics = fix_relocations(a, b, relocations, strings, mapping)
    tail = aligned_tail(a, order, strings)
    shift = aligned_tail(b, order, strings)-tail
    require(new_table == old_table+shift, "unexpected change in section table location")
    line = section(a, ".debug_line_str")
    offsets = 0
    for i, source in enumerate(a.sections):
        target = b.sections[i]
        fields = list(SECTION.unpack_from(partial, new_table+i*SECTION.size))
        delta = len(OPTION) if i == line else shift if source.offset >= tail else 0
        require(target.offset == source.offset+delta, "unexplained change in section offset")
        offsets += target.offset != source.offset
        fields[4] -= delta
        if i == strings:
            fields[5] = len(text)
        SECTION.pack_into(restored, old_table+i*SECTION.size, *fields)
        data = text if i == strings else relocs if i == relocations else b.payload(i)
        require(len(data) == (0 if source.kind == NOBITS else source.size), "unexplained section size")
        if data:
            restored[source.offset:source.offset+len(data)] = data
    require(bytes(restored) == direct, "unexplained bytes in restored ELF")
    return dict(machine=a.machine, sections=len(a.sections), moved_section_offsets=offsets,
                bytes=[len(direct), len(partial)], padding=[old_pad, new_pad], strings=info,
                relocations=statistics, restored_sha256=digest(restored))


def verify(root):
    raw = (root/"report.json").read_bytes()
    report = json.loads(raw)
    require(report["schema"] == "igcc-once-partial-1" and not report["errors"]
            and report["unit"] == "channel00007.cpp.o", "incomplete measurement")
    modes = report["runs"]["g"]["modes"]
    files = {name: (root/"g"/(name+".o")).read_bytes() for name in ("direct", "partial")}
    for name, data in files.items():
        require(digest(data) == modes[name]["object"], "object does not match report")
    cached = modes["cache_partial"]
    require(modes["partial"]["object"] == cached["object"] and cached["cache"] == dict(
            miss=True, run_second_cpp=False, preprocessed_input=True, directives_only=[True, True]),
            "unverified ccache mode or different object")
    result = compare_files(files["direct"], files["partial"])
    require(report["machine"] == result["machine"], "wrong ELF target")
    return dict(schema="igcc-dwarf-restoration-1", report_sha256=digest(raw), **result)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path, help="private once_partial directory with report.json and g/*.o")
    try:
        print(json.dumps(verify(parser.parse_args().root), indent=2, sort_keys=True))
    except (OSError, ValueError, KeyError, IndexError, TypeError) as exc:
        print(exc, file=sys.stderr)
        sys.exit(1)
