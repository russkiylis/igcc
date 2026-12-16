"""Structural comparison of little-endian ELF64 ET_REL, independent of host ISA."""
from bisect import bisect_left
from collections import Counter, defaultdict
from hashlib import sha256
import json
from struct import Struct
from typing import NamedTuple


HEADER = Struct("<16sHHIQQQIHHHHHH")
SECTION = Struct("<IIQQQQIIQQ")
SYMBOL = Struct("<IBBHQQ")
RELA = Struct("<QQq")
WORD = Struct("<I")
MACHINES = {62: "x86_64", 183: "aarch64"}
PROGBITS, SYMTAB, STRTAB, SHT_RELA, NOBITS, SHT_REL, GROUP = 1, 2, 3, 4, 8, 9, 17
ALLOC, EXEC, COMPRESSED = 2, 4, 0x800


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def digest(data):
    return sha256(data).hexdigest()


def fingerprint(items):
    return digest(json.dumps(items, separators=(",", ":")).encode())


class Section(NamedTuple):
    name: str
    kind: int
    flags: int
    addr: int
    offset: int
    size: int
    link: int
    info: int
    align: int
    entry_size: int


class Symbol(NamedTuple):
    name: str
    info: int
    other: int
    section: int
    value: int
    size: int


def string(table, offset):
    end = table.find(b"\0", offset)
    require(0 <= offset <= end, "bad ELF string")
    return table[offset:end].decode("utf-8", "surrogateescape")


class Object:
    """Read the subset emitted by GCC here. Fail on unsupported index/relocation formats."""

    def __init__(self, raw):
        self.raw = raw
        require(len(raw) >= HEADER.size, "truncated ELF")
        ident, kind, machine, version, _, _, start, _, hsize, _, _, stride, count, names = HEADER.unpack_from(raw)
        require(ident[:7] == b"\x7fELF\x02\x01\x01" and kind == 1 and version == 1
                and machine in MACHINES, "expected ELF64 LE ET_REL for x86_64 or aarch64")
        self.machine = MACHINES[machine]
        require(hsize == HEADER.size and stride == SECTION.size and 0 < names < count < 0xff00
                and start+count*stride <= len(raw), "invalid or extended section table")
        headers = [Section(*SECTION.unpack_from(raw, start+i*stride)) for i in range(count)]
        self.sections = headers
        require(headers[names].kind == STRTAB, "missing section names")
        table = self.payload(names)
        self.sections = [s._replace(name=string(table, s.name)) for s in headers]
        for s in self.sections:
            require(s.kind == NOBITS or s.offset+s.size <= len(raw), "section outside object")
            require(s.kind != SHT_REL, "implicit REL addend unsupported")
            if s.flags & EXEC:
                require(s.kind == PROGBITS and not s.flags & COMPRESSED and s.addr == 0,
                        "unsupported executable section")
        self.code = [i for i, s in enumerate(self.sections) if s.flags & EXEC and s.size]
        require(self.code, "missing executable payload")
        tabs = [i for i, s in enumerate(self.sections) if s.kind == SYMTAB]
        require(len(tabs) == 1, "expected one symbol table")
        symtab = tabs[0]
        strings = self.sections[symtab].link
        require(0 < strings < count and self.sections[strings].kind == STRTAB, "missing symbol names")
        table = self.payload(strings)
        self.symbols = [Symbol(string(table, name), *fields)
                        for name, *fields in self.entries(symtab, SYMBOL)]
        self.defined = defaultdict(list)
        for sym in self.symbols:
            require(sym.section < count or sym.section in (0xfff1, 0xfff2), "invalid or extended symbol index")
            self.defined[sym.section].append(sym)
        self.groups = {}
        for i, s in enumerate(self.sections):
            if s.kind == GROUP:
                require(s.link == symtab and s.info < len(self.symbols), "bad group signature")
                words = [word for word, in self.entries(i, WORD)]
                require(len(words) > 1, "empty group")
                for j in words[1:]:
                    require(0 < j < count and j not in self.groups, "invalid group member")
                    self.groups[j] = (words[0], self.symbols[s.info].name)
        self._identities()
        self.relocations = defaultdict(list)
        self.ambiguous_references = 0
        for i, s in enumerate(self.sections):
            if s.kind != SHT_RELA:
                continue
            require(s.link == symtab and 0 < s.info < count, "bad relocation section")
            for offset, info, addend in self.entries(i, RELA):
                require(info >> 32 < len(self.symbols) and offset <= self.sections[s.info].size,
                        "invalid relocation")
                target = self.symbols[info >> 32]
                if s.info in self.ambiguous or target.section in self.ambiguous:
                    self.ambiguous_references += 1
                self.relocations[s.info].append((offset, info & 0xffffffff, self.symbol_key(target), addend))

    def payload(self, i):
        s = self.sections[i]
        return b"" if s.kind == NOBITS else self.raw[s.offset:s.offset+s.size]

    def entries(self, i, layout):
        s = self.sections[i]
        require(s.entry_size == layout.size and s.size % layout.size == 0, "invalid ELF entry size")
        return layout.iter_unpack(self.payload(i))

    def _identities(self):
        # A section index is local to one object. Keep duplicate names separate
        # by group and symbol anchors, then payload. Flag unresolved collisions.
        ids = {i: (s.name, self.groups.get(i, ())) for i, s in enumerate(self.sections) if i}
        counts = Counter(ids.values())
        for i, key in ids.items():
            if counts[key] > 1:
                anchors = sorted((sym.name, sym.info, sym.other) for sym in self.defined[i] if sym.name)
                ids[i] = (*key, fingerprint(anchors))
        counts = Counter(ids.values())
        for i, key in ids.items():
            if counts[key] > 1:
                ids[i] = (*key, self.sections[i].size, digest(self.payload(i)))
        counts = Counter(ids.values())
        self.ambiguous = {i for i, key in ids.items() if counts[key] > 1}
        self.ids = {**ids, 0: ("UND",), 0xfff1: ("ABS",), 0xfff2: ("COMMON",)}

    def symbol_key(self, sym):
        return (sym.name, sym.info >> 4, sym.info & 15, sym.other, self.ids[sym.section],
                sym.value, sym.size)

    def collect(self):
        # Tuples are compared as multisets. Keep order as an independent fact.
        rows = {k: [] for k in (
            "exec_payloads", "exec_sections", "exec_symbols", "exec_relocations",
            "exec_relocation_order", "function_bytes", "function_relocations",
            "allocated_data", "all_symbols", "other_relocations")}
        functions = defaultdict(list)
        zero_size = 0
        for i, s in enumerate(self.sections):
            if s.flags & ALLOC and not s.flags & EXEC:
                rows["allocated_data"].append((self.ids[i], s.kind, s.flags, s.align, s.size,
                                               digest(self.payload(i))))
            if not s.flags & EXEC:
                rows["other_relocations"].extend((self.ids[i], *r) for r in self.relocations[i])
        rows["all_symbols"] = [self.symbol_key(sym) for sym in self.symbols]
        for i in self.code:
            s, blob, owner = self.sections[i], self.payload(i), self.ids[i]
            rows["exec_payloads"].append((s.size, digest(blob)))
            rows["exec_sections"].append((owner, s.flags, s.align, s.size, digest(blob)))
            rels = self.relocations[i]
            rows["exec_relocations"].extend((owner, *r) for r in rels)
            if rels:
                rows["exec_relocation_order"].append((owner, fingerprint(rels)))
            ordered = sorted(rels, key=lambda r: r[0])
            offsets = [r[0] for r in ordered]
            for sym in self.defined[i]:
                rows["exec_symbols"].append(self.symbol_key(sym))
                if sym.info & 15 not in (2, 10):  # STT_FUNC or STT_GNU_IFUNC
                    continue
                if not sym.size:
                    zero_size += 1
                    continue
                lo, hi = sym.value, sym.value+sym.size
                require(hi <= s.size, "function outside section")
                key = (sym.name, sym.info, sym.other, s.name, self.groups.get(i, ()))
                body = blob[lo:hi]
                functions[key].append((i, lo, body))
                rows["function_bytes"].append((key, sym.size, digest(body)))
                inside = ordered[bisect_left(offsets, lo):bisect_left(offsets, hi)]
                rows["function_relocations"].extend((key, at-lo, *rest) for at, *rest in inside)
        details = dict(sha256=digest(self.raw), exec_sections=len(self.code),
                       exec_bytes=sum(self.sections[i].size for i in self.code),
                       functions=len(rows["function_bytes"]), zero_size_functions=zero_size,
                       exec_relocations=len(rows["exec_relocations"]),
                       ambiguous_sections=len(self.ambiguous),
                       ambiguous_references=self.ambiguous_references)
        return rows, functions, details


def sample(value):
    """Bound JSON examples. The comparisons use unabridged values."""
    if isinstance(value, tuple):
        return [sample(x) for x in value]
    if isinstance(value, str) and (len(value) > 128 or "/" in value or "\\" in value):
        prefix = "" if "/" in value or "\\" in value else value[:88]
        return prefix+"...#"+fingerprint(value)[:16]
    return value


def delta(left, right, limit):
    a, b = Counter(left), Counter(right)
    result = {}
    for label, excess in (("left", a-b), ("right", b-a)):
        result[label+"_only"] = sum(excess.values())
        if excess and limit:
            result[label+"_examples"] = [dict(count=excess[k], row=sample(k))
                                         for k in sorted(excess, key=repr)[:limit]]
    return result


def function_diffs(left, right, limit):
    # Pair only uniquely identified bodies. Never infer a bijection of aliases.
    details, changed = [], 0
    for key in sorted(left.keys() & right.keys(), key=repr):
        if len(left[key]) != 1 or len(right[key]) != 1:
            continue
        (i, a, x), (j, b, y) = left[key][0], right[key][0]
        if x == y:
            continue
        changed += 1
        if len(details) < limit:
            off = next((p for p, (u, v) in enumerate(zip(x, y)) if u != v), min(len(x), len(y)))
            details.append(dict(function=sample(key), byte_offset=off,
                                left=dict(section=i, start=a, size=len(x), bytes=x[off:off+12].hex()),
                                right=dict(section=j, start=b, size=len(y), bytes=y[off:off+12].hex())))
    return changed, details


def compare(left, right, limit=4):
    """Compare unlinked objects. No claim about post-link or runtime equivalence."""
    require(limit >= 0, "negative example limit")
    a, b = Object(left), Object(right)
    require(a.machine == b.machine, "different architectures")
    x, fx, ax = a.collect()
    y, fy, by = b.collect()
    count, differences = function_diffs(fx, fy, limit)
    return dict(machine=a.machine, left=ax, right=by, object_equal=left == right,
                exec_sequence_equal=x["exec_sections"] == y["exec_sections"],
                changes={k: delta(x[k], y[k], limit) for k in x},
                changed_unique_functions=count, first_differences=differences)
