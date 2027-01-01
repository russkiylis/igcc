#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Audit combined runs privately. Export numeric evidence only. --repeat reruns all GCC controls."""
from argparse import ArgumentParser
from contextlib import redirect_stdout
from importlib.util import module_from_spec, spec_from_file_location
import json
import os
from pathlib import Path
import sys
import tarfile
from tempfile import TemporaryDirectory
from time import monotonic_ns as now

import combined as c
from combined import canonical, digest, p, private, r, read, require
from snapshot import load

spec = spec_from_file_location("combined_report", p.HERE/"report.py")
report = module_from_spec(spec)
spec.loader.exec_module(report)


def revisions(archive):
    """Read the single fixture from the pinned archive. No paths from report data."""
    require(r.sha_file(archive) == r.prefixes.ARCHIVE_SHA, "archive pin")
    source = None
    with tarfile.open(archive, "r|gz") as files:
        for item in files:
            if item.name != r.prefixes.TREE+r.INPUT:
                continue
            require(item.isfile() and source is None and 0 < item.size < 1 << 22, "archive member")
            with files.extractfile(item) as handle:
                source = handle.read(item.size+1)
            require(len(source) == item.size, "short source")
    require(source, "missing source")
    data = r.versions(source)
    require({k:digest(v) for k, v in data.items()} == p.s.settings.SOURCES, "source drift")
    return data


def plugin(doc):
    """Recreate the precise source variant used by this private run."""
    raw = c.generate()
    if "sealed_bytes" in doc["baseline"]:
        import sealed
        raw = sealed.generate(raw)
    if "eh_sites" in doc["baseline"]:
        import counter
        raw = counter.generate(raw)
    if doc.get("post_ipa"):
        sys.path.insert(0, str(c.HERE/"late"))
        if doc.get("shared_header"):
            import single as source
        elif doc.get("prefix_probe"):
            import nested as source
        else:
            import late_source as source
        raw = source.generate(raw)
        if "boolean_line" in doc:
            import bool_source
            raw = bool_source.extend(raw)
    return c.pipeline.instrument(raw) if doc.get("overlap") else raw


def check_rows(doc, anchor, sources, first, keep):
    a = doc["baseline"]
    limits = {}
    count = doc.get("boolean_count", 1)
    for i, slot in enumerate(("B", "C"), count):
        limit, mapped = p.probe.predict(anchor.spans, sources["A"], sources[slot])
        require(len(mapped) == i, "different edits")
        through, active = p.warm.window(first, keep, limit, len(anchor.index))
        limits[i] = through, len(active), mapped
    for row in doc["rows"]:
        through, retained, mapped = limits[row["edits"]]
        if count > 1:
            import batch
            batch.check_frames(mapped, row["batch_frames"], count)
        require(row["through"] == through and row["retained"] == retained
                and row["skipped"] == len(anchor.index)-through-retained
                and row["gaps"] == len(anchor.index)-through
                and row["receipt"]["deps"] == a["receipt"]["deps"], "different replay")
    require(len({digest(anchor.assembly), *(v["receipt"]["asm"] for v in doc["rows"])}) == 3,
            "edit lost")


def verify(root, doc, sources, image_hash):
    result = report.summarize(doc)
    require(result["kind"] == 3 and result["fresh"] == 1
            and digest(plugin(doc)) == doc["source"], "unrecognized combined run")
    a = doc["baseline"]
    require(doc["engine"] == a["traced"] == dict(target="x86_64-linux-gnu", cc1plus=image_hash)
            and read(root/"baseline.json", 1 << 20) == canonical(a), "different engine or baseline")
    original = sources["A"]
    anchor = load(root, "A", a["context"], original, None)
    manifest = read(root/"A/manifest.json", 65536)
    require(digest(manifest) == anchor.seal == a["seal"] and
            json.loads(manifest)["receipt"] == dict(a["receipt"], asm=digest(anchor.assembly)),
            "different A")
    blobs = anchor.state, anchor.assembly, anchor.events
    if doc.get("stream_first"):
        require(a["stream_bytes"] == len(anchor.assembly), "different stream")
    witness = read(root/"witness.bin", p.s.trace.LIMIT+1)
    drop = "omitted_reads" in a
    def reproduce(fast):
        if "eh_sites" in a:
            import counter
            stream = read(root/"counter.bin", p.s.trace.CAP*8+1)
            return counter.derive(blobs, original, witness, stream, fast_scan=fast, drop_reads=drop)
        return p.derive(blobs, original, witness, fast_scan=fast, drop_reads=drop)
    first, keep, plan, info = reproduce(True)
    require((first, keep, plan, info) == reproduce(False)
            and all(a[k] == value for k, value in info.items())
            and read(root/"selector.bin", p.PLAN_LIMIT) == plan, "plan drift")
    if "resident_ns" in a:
        require(a["resident_bytes"] == sum(map(len, blobs)), "wrong resident size")
    if "sealed_bytes" in a:
        require(a["sealed_bytes"] == len(anchor.state), "wrong sealed size")
    if "boolean_count" in doc:
        import batch
        sources = batch.versions(sources, doc["boolean_line"], doc["boolean_count"])
    elif "boolean_line" in doc:
        import bool_cases
        sources = bool_cases.versions(sources, doc["boolean_line"])
    check_rows(doc, anchor, sources, first, keep)
    independent = a["controls_ns"] + result["warm_direct_ns"]
    require(result["validation_wall_ns"] >= result["candidate_ns"] + independent
            + report.number(doc["fixture_ns"], 1), "control time omitted")
    result.update(events=info["events"], plan_bytes=len(plan), assembly_bytes=len(anchor.assembly),
                  state_bytes=len(anchor.state), controls=1+len(doc["rows"]))
    return result


def consistent(old, new):
    for key in ("format", "source", "image", "engine", "overlap", "post_ipa", "prefix_probe",
                "boolean_line", "boolean_count", "parallel_checks", "stream_first", "shared_header"):
        require(old.get(key, False) == new.get(key, False), "repeat variant")
    for key in ("seal", "context", "receipt", "frames", "counts", "events", "witness", "plan",
                "retained", "first", "inherited", "fast_scan", "resident_bytes", "sealed_bytes", "omitted_reads",
                "counter_receipt", "counter_bytes", "eh_sites", "omitted_eh"):
        require(old["baseline"].get(key, 0) == new["baseline"].get(key, 0), "repeated A changed")
    fields = ("dirs", "hits", "misses", "path_bytes", "tokens")
    if old.get("post_ipa"):
        fields = ("preamble_bytes", "candidates", "allowed", "foreign", "derived")
        if "boolean_line" in old:
            fields += ("boolean_sites",)
        if old.get("prefix_probe"):
            fields += ("header_tokens",)
            require(("inspector_overlap_ns" in old["parser"]) == ("inspector_overlap_ns" in new["parser"]),
                    "different inspector schedule")
    for key in fields:
        require(old["parser"][key] == new["parser"][key], "parser drift")
    require(old["parser"].get("parked_processes") == new["parser"].get("parked_processes"),
            "other process sample")
    for left, right in zip(old["rows"], new["rows"], strict=True):
        require(left.get("batch_frames") == right.get("batch_frames"), "different batch mapping")
        for key in ("receipt", "control_first", "edits", "through", "skipped", "retained", "gaps"):
            require(left[key] == right[key], "repeated edit changed")


def repeat(root, doc, archive, image, sources, image_hash):
    """The original work directory must be absent. Recreate its spelling to preserve .d and __FILE__."""
    a = doc["baseline"]
    with TemporaryDirectory(prefix=".audit-", dir=root) as tmp, open(os.devnull, "w") as sink:
        where = Path(tmp)/"run"
        start = now()
        with redirect_stdout(sink):
            if doc.get("post_ipa"):
                sys.path.insert(0, str(c.HERE/"late"))
                import trial
                require(Path(trial.__file__).resolve() == c.HERE/"late/trial.py", "other trial")
                fresh = trial.run(archive, image, where, len(doc["rows"])//2, "omitted_reads" in a,
                                  "eh_sites" in a, doc.get("prefix_probe", False), workspace=root,
                                  bool_line=doc.get("boolean_line"), parallel=doc.get("parallel_checks", False),
                                  parallel_setup="inspector_overlap_ns" in doc["parser"],
                                  stream_first=doc.get("stream_first", False), bool_count=doc.get("boolean_count", 1),
                                  shared_header=doc.get("shared_header", False),
                                  parent_memory="parked_processes" in doc["parser"])
                require(fresh is not None, "repeat declined")
            else:
                fresh = c.run(archive, image, where, len(doc["rows"])//2, doc.get("overlap", False),
                              "resident_ns" in a, a.get("fast_scan", False), "sealed_bytes" in a,
                              workspace=root, drop_reads="omitted_reads" in a, eh_counter="eh_sites" in a)
        fresh["wall_ns"] = now()-start
        checked = verify(where, fresh, sources, image_hash)
        consistent(doc, fresh)
        return checked


def audit(archive, image, runs, rerun):
    sources = revisions(archive)
    require(image.is_file() and os.access(image, os.X_OK), "missing compiler")
    image_hash = r.sha_file(image)
    items, seen = [], set()
    for spelling, pin in runs:
        root = Path(spelling).absolute()
        private(root)
        require(report.valid_hash(pin) and root.resolve() not in seen, "duplicate or missing pin")
        seen.add(root.resolve())
        path, = (root/name for name in ("combined.json", "late.json") if os.path.lexists(root/name))
        doc = report.load(path, pin)
        require(doc.get("post_ipa", False) is (path.name == "late.json"), "wrong report kind")
        item = verify(root, doc, sources, image_hash)
        if rerun:
            item["repeat"] = repeat(root, doc, archive, image, sources, image_hash)
        require(report.load(path, pin) == doc and r.sha_file(image) == image_hash, "drift")
        items.append(item)
    return dict(format=1, rerun=int(rerun), reports=items)


def main():
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("archive", type=Path)
    cli.add_argument("cc1plus", type=Path)
    cli.add_argument("--run", nargs=2, action="append", required=True, metavar=("ROOT", "SHA256"))
    cli.add_argument("--repeat", action="store_true", help="rebuild every revision and check fresh GCC outputs")
    cli.add_argument("--out", type=Path, help="new private path for the numeric export")
    cli.add_argument("--compact", action="store_true", help="write the canonical public JSON form")
    a = cli.parse_args()
    os.umask(0o077)
    data = audit(a.archive.absolute(), a.cc1plus.absolute(), a.run, a.repeat)
    raw = canonical(data) if a.compact else (json.dumps(data, sort_keys=True, indent=2)+"\n").encode()
    if a.out:
        p.persist(a.out, raw)
    else:
        sys.stdout.buffer.write(raw)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        t, lines = exc.__traceback__, []
        while t:
            name = Path(t.tb_frame.f_code.co_filename).stem
            if name in ("publish", "combined", "report", "live", "pipeline", "sealed", "frozen",
                        "driver", "anchored", "probe", "snapshot", "scan", "prepare", "boundary"):
                lines.append(f"{name}:{t.tb_lineno}")
            t = t.tb_next
        print("declined", type(exc).__name__, lines, file=sys.stderr)
        sys.exit(2)
