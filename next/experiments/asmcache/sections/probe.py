#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Inspect every gap between skipped functions, including section directives."""
from argparse import ArgumentParser
from collections import Counter
import json
import os
import re
from pathlib import Path
import shutil
from subprocess import SubprocessError
import sys
from time import monotonic_ns as now

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import anchored
import run_cache as r
from boundary import POISON, TOOL, digest, predict, require, source
from snapshot import canonical, checked, load, private, read

PRODUCER = "8ae7aeb97c7f87af4cdda2486bfaddc3443816d576bbe2fd340600eaa5fc06a8"
MODES = {"pool": "", "observe": "", "forget": "in_section = nullptr;", "text": "in_section = text_section;"}


def constants(base, through):
    """Select encapsulated constant definitions, never names mentioned only by users."""
    frames = set()
    for i, (start, stop) in enumerate(base.index, 1):
        if i > through and re.search(rb"^\.LC[0-9]+:", base.assembly[start:stop], re.M):
            frames.add(i)
    require(frames and through+1 not in frames, "unsupported constant boundary")
    return frames


def retain(code, frames):
    """Run the entire backend for the selected functions, using normal GCC state."""
    require(frames and all(type(i) is int and 1 <= i <= 1000000 for i in frames),
            "bad function number")
    cases = "\n".join(f"        case {i}:" for i in sorted(frames))
    marker = "        if (!changed || index_ <= through) return;"
    place = "void begin() {"
    require(code.count(marker) == code.count(place) == 1, "pool entry")
    code = code.replace(place, "long pool_start = -1;\n" + place)
    return code.replace(marker, marker + r'''
        check(pool_start < 0, "unfinished constant frame");
        switch (index_) {
''' + cases + r'''
            pool_start = here;
            return;
        default: break;
        }''')


def project(base, partial, marks, stats, frames):
    """Validate every recompiled body before excluding it from the gap comparison."""
    marker = partial.find(POISON)
    require(marker >= 0 and partial.count(POISON) == 1, "pool guard")
    rows = marks.splitlines()
    first = stats["first_skipped"]
    require(len(rows) == stats["omitted"] == len(base.index)-first+1,
            "pool positions count")
    cursor = removed = 0
    fresh, gaps = [], []
    seen = set()
    differences = Counter()
    first_bad = None
    for j, row in enumerate(rows, first):
        fields = row.split()
        require(len(fields) == 3 and fields[0] == str(j).encode() and
                all(s.isdigit() for s in fields[1:]), "pool position")
        a, b = map(int, fields[1:])
        require(cursor <= a <= b <= marker and (a < b) == (j in frames),
                "pool overlap or wrong selection")
        if j == first:
            require(a == stats["new_cut"] and a == b, "pool cut")
        gaps.append(f"{j} {a-removed}\n".encode())
        if j in frames:
            p, q = base.index[j-1]
            expected = base.assembly[p:q]
            actual = partial[a:b]
            if expected != actual:
                differences[category(expected,actual)] += 1
                if first_bad is None:
                    first_bad = dict(index=j, expected=digest(expected), actual=digest(actual),
                                     expected_bytes=len(expected), actual_bytes=len(actual))
            seen.add(j)
            fresh.append(partial[cursor:a])
            removed += b-a
            cursor = b
        else:
            require(a >= cursor, "nonmonotonic pool mark")
        if j > first:
            require(a >= previous, "unordered pool positions")
        previous = b
    require(seen == frames, "missing constant frame")
    fresh.append(partial[cursor:])
    data = b"".join(fresh)
    require(len(data)+removed == len(partial), "pool accounting")
    return data, b"".join(gaps), dict(compiled=len(frames), skipped=len(rows)-len(frames),
                                    bytes=removed, positions=digest(marks),
                                    first=first_bad, differences=dict(differences))


def generate(mode, frames=None):
    data = source()
    require(digest(data) == PRODUCER and mode in MODES, "different plugin")
    code = data.decode()

    def add(marker, extra):
        nonlocal code
        require(code.count(marker) == 1, "ambiguous injection point")
        code = code.replace(marker, marker + "\n" + extra)

    add("FILE *state, *events;", "FILE *positions;")
    add("    if (!state || !events) return 1;", r'''    char name[4096];
    int n = snprintf(name, sizeof(name), "%s.positions", info->argv[1].value);
    if (n < 0 || n >= (int)sizeof(name)) return 1;
    positions = fopen(name, "wx");
    if (!positions) return 1;''')
    if mode == "pool":
        code = retain(code, frames)
        add("void end() {", r'''    if (skip || pool_start >= 0) {
        long pos = ftell(asm_out_file);
        long from = skip ? pos : pool_start;
        check(pos >= from && from >= 0 && (skip == (pool_start < 0))
              && fprintf(positions, "%u %ld %ld\n", index_, from, pos) > 0, "pool position");
        if (skip) in_section = nullptr;
        pool_start = -1;
    }''')
    else:
        add("void end() {", r'''    if (skip) {
        long pos = ftell(asm_out_file);
        check(pos >= 0 && fprintf(positions, "%u %ld\n", index_, pos) > 0, "missing position");
        ''' + MODES[mode] + r'''
    }''')
    add("void finish(void *, void *) {",
        '    check(!ferror(positions) && !fclose(positions), "closing positions");')
    return code.encode()


def build(work, mode, frames=None):
    root = work / "variant"
    root.mkdir()
    data = generate(mode, frames)
    (root / "delta.cc").write_bytes(data)
    shutil.copyfile(r.HERE.parent / "functions/build", root / "build")
    plugin = root / "delta.so"
    p = r.run(["bash", root / "build", TOOL, plugin], root)
    require(not p.returncode and not p.stderr and plugin.is_file(), ("plugin build", p.stderr[:400]))
    return plugin, digest(data)


def classify(a, b):
    # These labels are diagnostic only. Any difference refuses the replay.
    if a == b:
        return "same" if a else "empty"
    for left, right, kind in ((a, b, "missing"), (b, a, "extra")):
        for prefix, name in ((b"\t.section\t.rodata\n", "rodata"), (b"\t.text\n", "text")):
            if left == prefix + right:
                return kind + "_" + name
        if left.startswith(b"\t.section\t") and b"\n" in left and left.partition(b"\n")[2] == right:
            return kind + "_section"
    return "other"


def category(a,b):
    """Describe the differing bytes without disclosing any source or constant text."""
    i = next((i for i,(x,y) in enumerate(zip(a,b)) if x != y), min(len(a),len(b)))
    def kind(data):
        if i >= len(data):
            return "end"
        line_start = data.rfind(b"\n",0,i)+1
        line = data[line_start:data.find(b"\n",i) if b"\n" in data[i:] else len(data)]
        for m in re.finditer(rb"\.(LC|LFB|LFE|LLSDA|L|LVL|LHOTB|LEHB|LEHE|LFSB|LF|LBB|LBE|LASF|LFBH|LFEH|LANCHOR)([0-9]+)\b",line):
            if m.start() <= i-line_start < m.end():
                return m.group(1).decode()
        for key in ("cfi","section","align","type","text","byte","long","string","quad","size"):
            if line.lstrip().startswith(b"."+key.encode()):
                return key
        return "other"
    return f"{kind(a)}-{kind(b)}"


def compare(base, partial, marks, stats):
    first = stats["first_skipped"]
    require(partial.count(POISON) == 1, "missing guard")
    marker = partial.index(POISON)
    rows = [line.split() for line in marks.splitlines()]
    require(len(rows) == stats["omitted"] == len(base.index) - first + 1, "positions count")
    points = []
    for j, row in enumerate(rows, first):
        require(len(row) == 2 and row[0] == str(j).encode() and row[1].isdigit(), "invalid index")
        point = int(row[1])
        require((point >= points[-1] if points else point == stats["new_cut"])
                and point <= marker, "position outside partial output")
        points.append(point)
    points.append(len(partial))
    count, delta = Counter(), Counter()
    earliest = None
    for j, (p, q) in enumerate(zip(points, points[1:]), first):
        start = base.index[j - 1][1]
        end = base.index[j][0] if j < len(base.index) else len(base.assembly)
        a = base.assembly[start:end]
        b = partial[p:q]
        if j == len(base.index):
            b = b.replace(POISON, b"")
        kind = classify(a, b)
        count[kind] += 1
        if a != b:
            delta[category(a,b)] += 1
        if a != b and earliest is None:
            earliest = dict(after=j, expected=digest(a), actual=digest(b), kind=kind,
                            expected_bytes=len(a), actual_bytes=len(b))
    require(earliest is not None or stats["discarded"]["equal"], "inconsistent tail check")
    return dict(counts=dict(count), differences=dict(delta), first=earliest, positions=digest(marks))


def accepted(stats,gaps):
    # Diagnostics, even an isolated label number change, never relax this check.
    return (gaps["first"] is None and not gaps["differences"] and stats["discarded"]["equal"]
            and ("pool" not in stats or (stats["pool"]["first"] is None
                                        and not stats["pool"]["differences"])))


def run(archive, root, docs, mode):
    private(root)
    work = root / "work"
    work.mkdir(mode=0o700)
    try:
        # Check the producer identity independently of the experimental reader.
        producer = r.build(work)
        r.unpack(work, archive)
        jobs, meta = r.group(work, "lua")
        job, = (x for x in jobs if x.source == work / "ide" / r.INPUT)
        inputs = r.versions(job.source.read_bytes())
        profile = r.profile(job, meta, producer)
        require([d["step"] for d in docs] == list("ABC")
                and all(d["profile"] == profile for d in docs), "producer profile")
        prior = [d["rows"][d["step"]] for d in docs]
        job.write(inputs["C"])
        start_scan = now()
        paths, headers = r.headers(job)
        context = digest(canonical(dict(profile=profile, headers=headers)))
        require(all(d["context"] == context for d in prior), "changed input tree")
        base = load(root, "A", context, inputs["A"], None)
        require(base.seal == prior[0]["seal"], "wrong A")
        through, mapped = predict(base.spans, inputs["A"], inputs["C"])
        require(len(mapped) == 2, "expected two edits")
        frames = constants(base, through) if mode == "pool" else None
        scan = now() - start_scan
        plugin, reader_source = build(work, mode, frames)
        t0 = now()
        candidate, joined, stats = anchored.replay(job, plugin, base, root / "A/state.bin", through)
        t1 = now()
        require(len(stats["changes"]) == 2 and all(c["index"] in hits
                for c, hits in zip(stats["changes"], mapped.values(), strict=True)), "edit mapping")
        partial = read(job.out / "poisoned.bin")
        marks = read(job.out / "events.positions", 1 << 24)
        if frames:
            partial, marks, details = project(base, partial, marks, stats, frames)
            stats["pool"] = details
            stats["discarded"] = anchored.tail(base, partial, stats)
        gaps = compare(base, partial, marks, stats)
        control, assembly = r.ordinary(job)
        receipt = checked(control, assembly, candidate, joined)
        require(job.source.read_bytes() == inputs["C"] and r.headers(job) == (paths, headers)
                and r.include_paths(job, control.deps) == paths, "input changed")
        require(load(root, "A", context, inputs["A"], None).seal == base.seal, "base changed")
        final = prior[2]
        require(receipt == {**final["control"], "asm": final["control_asm"]}
                and final["source"] == digest(inputs["C"]), "different C control")
        return dict(schema=1, mode=mode, anchor=base.seal, context=context,
                    source=digest(inputs["C"]), producer_source=PRODUCER, reader_source=reader_source,
                    producer=profile["plugin"], reader=r.sha_file(plugin), control=receipt,
                    direct_ns=control.elapsed, replay_and_scan_ns=scan+t1-t0, stats=stats, gaps=gaps,
                    accepted=accepted(stats,gaps))
    finally:
        shutil.rmtree(work)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("archive", type=Path)
    p.add_argument("cache", type=Path)
    p.add_argument("reports", nargs=3, type=Path)
    p.add_argument("--mode", choices=MODES, required=True)
    args = p.parse_args()
    os.umask(0o077)
    try:
        result = run(args.archive, args.cache.absolute(),
                     [json.loads(f.read_bytes()) for f in args.reports], args.mode)
    except (OSError, ValueError, TypeError, KeyError, IndexError, SubprocessError) as e:
        p.exit(2, f"section test refused: {e}\n")
    print(canonical(result).decode(), end="")
    if not result["accepted"]:
        p.exit(2, "section test refused: unequal gaps\n")
