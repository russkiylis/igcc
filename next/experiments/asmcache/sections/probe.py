#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Inspect every gap between skipped functions, including section directives."""
from argparse import ArgumentParser
from collections import Counter
import json
import os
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
MODES = {"observe": "", "forget": "in_section = nullptr;", "text": "in_section = text_section;"}


def generate(mode):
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
    add("void end() {", r'''    if (skip) {
        long pos = ftell(asm_out_file);
        check(pos >= 0 && fprintf(positions, "%u %ld\n", index_, pos) > 0, "missing position");
        ''' + MODES[mode] + r'''
    }''')
    add("void finish(void *, void *) {",
        '    check(!ferror(positions) && !fclose(positions), "closing positions");')
    return code.encode()


def build(work, mode):
    root = work / "variant"
    root.mkdir()
    data = generate(mode)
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
    count = Counter()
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
        if a != b and earliest is None:
            earliest = dict(after=j, expected=digest(a), actual=digest(b), kind=kind,
                            expected_bytes=len(a), actual_bytes=len(b))
    require(earliest is not None or stats["discarded"]["equal"], "inconsistent tail check")
    return dict(counts=dict(count), first=earliest, positions=digest(marks))


def run(archive, root, docs, mode):
    private(root)
    work = root / "work"
    work.mkdir(mode=0o700)
    try:
        # Check the producer identity independently of the experimental reader.
        producer = r.build(work)
        plugin, reader_source = build(work, mode)
        r.unpack(work, archive)
        jobs, meta = r.group(work, "lua")
        job, = (x for x in jobs if x.source == work / "ide" / r.INPUT)
        inputs = r.versions(job.source.read_bytes())
        profile = r.profile(job, meta, producer)
        require([d["step"] for d in docs] == list("ABC")
                and all(d["profile"] == profile for d in docs), "producer profile")
        prior = [d["rows"][d["step"]] for d in docs]
        job.write(inputs["C"])
        t0 = now()
        paths, headers = r.headers(job)
        context = digest(canonical(dict(profile=profile, headers=headers)))
        require(all(d["context"] == context for d in prior), "changed input tree")
        base = load(root, "A", context, inputs["A"], None)
        require(base.seal == prior[0]["seal"], "wrong A")
        through, mapped = predict(base.spans, inputs["A"], inputs["C"])
        require(len(mapped) == 2, "expected two edits")
        candidate, joined, stats = anchored.replay(job, plugin, base, root / "A/state.bin", through)
        t1 = now()
        require(len(stats["changes"]) == 2 and all(c["index"] in hits
                for c, hits in zip(stats["changes"], mapped.values(), strict=True)), "edit mapping")
        partial = read(job.out / "poisoned.bin")
        gaps = compare(base, partial, read(job.out / "events.positions", 1 << 24), stats)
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
                    direct_ns=control.elapsed, replay_and_scan_ns=t1-t0, stats=stats, gaps=gaps,
                    accepted=gaps["first"] is None and stats["discarded"]["equal"])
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
