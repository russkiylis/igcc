#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Pair each observed DWARF counter movement with both labels in the same assembly frame."""
from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path
import re
from struct import Struct
from types import SimpleNamespace

PIN = "90ef6fe4750300cb1985cb1df0af450cc0d806dad85874f631bfd8e411e0e5f0"
MAGIC = 0x32504749  # IGP2
ROW = Struct("<III")
INT_MAX = (1 << 31)-1
INDIRECT = re.compile(rb"DW\.ref\.[A-Za-z0-9_.$@]+")


def require(ok, why):
    if not ok:
        raise ValueError(why)


def indirect_origins(base, sites):
    """Keep the initial materialization of each entry in GCC's deferred DWARF pool."""
    text = base.assembly
    origins, seen = set(), set()
    for i in sorted(sites):
        start, end = base.index[i-1]
        # Local non-COMDAT names use a second counter. We do not model it.
        if text.find(b".LDFCM", start, end) >= 0:
            origins.add(i)
        cursor = start
        while (pos := text.find(b"DW.ref.", cursor, end)) >= 0:
            match = INDIRECT.match(text, pos, end)
            if match is None or match.end() == end or text[match.end()] not in b"\t \n,-:+":
                # Keep ambiguous spellings too. An unknown reference never
                # discharges a subsequent obligation for an ordinary one.
                origins.add(i)
                cursor = pos+7
                continue
            cursor = match.end()
            if match[0] not in seen:
                seen.add(match[0])
                origins.add(i)
    return origins


def render(root):
    data = (root/"gcc/except.cc").read_bytes()
    require(sha256(data).hexdigest() == PIN, "different exception implementation")
    return data+b"\n"+Path(__file__).with_suffix(".inc").read_bytes()


def generate(raw):
    def swap(old, new):
        nonlocal raw
        require(raw.count(old) == 1, "counter template")
        raw = raw.replace(old, new)

    swap(b"int plugin_is_GPL_compatible;", b"""int plugin_is_GPL_compatible;
extern "C" int igcc_eh_counter_16(int, unsigned int);
static int igcc_eh_at;""")
    swap(b"    unsigned number;\n    unsigned action;",
         b"    unsigned number;\n    unsigned sites;\n    unsigned action;")
    swap(b"sizeof(IgccSelection) == 8", b"sizeof(IgccSelection) == 12")
    swap(b"header[0] == 0x31504749u", b"header[0] == 0x32504749u")
    swap(b"row.number == ~0u", b"row.number == ~0u || row.sites >= (1u<<20)")
    swap(b"    ++index_;", b"""    ++index_;
    check(igcc_eh_counter_16(-1, 0) == igcc_eh_at, "exception base");""")
    swap(b"void end() {", b"""void end() {
    unsigned count = replay ? igcc_selection[index_ - 1].sites : 0;
    int cursor = skip ? igcc_eh_counter_16(igcc_eh_at, count) : igcc_eh_counter_16(-1, 0);
    check(cursor >= igcc_eh_at && cursor - igcc_eh_at < (1<<20), "exception movement");
    unsigned movement = cursor - igcc_eh_at;
    if (replay)
        check(count == movement, "exception count");
    else
        check(fwrite(&movement, sizeof(movement), 1, positions) == 1, "exception record");
    igcc_eh_at = cursor;""")
    return raw


def table(ordinary, recorded, sites):
    from prepare import PAIR, MAGIC as OLD, PLAN_LIMIT
    (magic, count), *rows = PAIR.iter_unpack(ordinary)
    require(magic == OLD and len(rows) == count and len(recorded) == count*PAIR.size
            and PAIR.size + count*ROW.size < PLAN_LIMIT
            and all(0 < i <= count for i in sites), "bad table length")
    plan = bytearray(PAIR.pack(MAGIC, count))
    total = 0
    for i, ((number, action), (actual, delta)) in enumerate(zip(rows, PAIR.iter_unpack(recorded),
                                                               strict=True), 1):
        total += delta
        require(number == actual and delta == sites.get(i, 0) and delta < 1 << 20
                and total <= INT_MAX, "unconfirmed call sites")
        plan.extend(ROW.pack(number, delta, action))
    return bytes(plan)


def derive(blobs, original, witness, recorded, *, fast_scan, drop_reads):
    import impact
    import prepare as p
    import scan
    index, _ = p.inspect(blobs, original)
    base = SimpleNamespace(index=index, assembly=blobs[1])
    rows = p.s.trace.decode(witness)
    counts, numbers, old, prefix, _ = (scan.select if fast_scan else scan.reference)(rows, base)
    observed, effects, hits, sites, labels, bad = impact.groups(base, rows, require_emitted=True)
    previous = old | set(range(1, prefix+1))
    require(numbers == observed and not bad and labels == 2*sum(sites.values())
            and previous == effects | hits | set(sites), "unexplained side effects")
    # dw2_force_const_mem registers global type references during expansion.
    # dw2_output_indirect_constants emits them only at the end of the unit.
    # Advancing call_site_base alone would lose a reference if all its users
    # were skipped. Preserve the first consumer, even for a known read.
    effects |= indirect_origins(base, sites)
    hits -= effects
    eh_only = set(sites) - effects - hits
    require(eh_only, "no exception-only groups")
    keep = effects if drop_reads else effects | hits
    first = 0
    while first+1 in keep:
        first += 1
        keep.remove(first)
    candidates = p.s.text_after(base, first, keep, entry=True)
    inherited = (scan.previous if fast_scan else p.s.previous_text)(base, candidates)
    plan = table(p.encode(numbers, keep, inherited), recorded, sites)
    info = dict(frames=len(numbers), retained=len(keep), inherited=len(inherited), first=first,
                events=len(rows), counts=counts, witness=p.digest(witness), plan=p.digest(plan),
                counter_receipt=p.digest(recorded), counter_bytes=len(recorded),
                eh_sites=labels//2, omitted_eh=len(eh_only))
    if drop_reads:
        require(hits, "no confirmed read-only functions")
        info["omitted_reads"] = len(hits)
    return first, keep, plan, info


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("root", type=Path)
    cli.add_argument("out", type=Path)
    a = cli.parse_args()
    payload = render(a.root)
    with a.out.open("xb") as fp:
        fp.write(payload)
