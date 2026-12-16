#!/usr/bin/env python3
"""Verify a full three-mode bench/edit scale run, optionally archiving the exact input."""
from argparse import ArgumentParser
from hashlib import sha256
import json
import lzma
from math import ceil
from pathlib import Path
import re
from statistics import median
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"edit"))
from reuse import MODES
from run import STEPS, expected_objects
from verify import check, require

COUNTERS = ("cache_miss", "direct_cache_hit", "preprocessed_cache_hit")
FRESH = ("local", "spread", "private", "public")
HEX = re.compile(r"[0-9a-f]{64}")


def unique(items):
    data = dict(items)
    require(len(data) == len(items), "duplicate JSON key")
    return data


def check_objects(doc):
    """Check actual contents within each build directory. Debug paths can differ between modes."""
    full = expected_objects("clean", (), doc["units"]-1, 0, False)
    previous, clean = {}, {}
    for case in doc["trials"]:
        step = case["step"]
        for row in case["samples"]:
            mode = row["mode"]
            label = f"round {case['round']} {mode} {step}"
            hashes = row.get("object_bytes")
            require(isinstance(hashes, dict) and hashes.keys() == full
                    and all(isinstance(h, str) and HEX.fullmatch(h) for h in hashes.values()),
                    label+": need all object SHA-256 values (--hash-objects)")
            stats = row["cache_delta"]
            require(set(stats) == set(COUNTERS)
                    and all(type(n) is int and n >= 0 for n in [row["cache_kib"], *stats.values()]),
                    label+": bad cache counters")
            if step in FRESH or step == "undo":
                changed = sorted(name for name in full if hashes[name] != previous[mode][name])
                require(len(changed) == row["objects"] and
                        sha256("\n".join(changed).encode()).hexdigest() == row["objects_sha256"],
                        label+": changed bytes do not match rebuilt object names")
                if step == "undo":
                    require(hashes == clean[mode], label+": did not recover this round's clean build")
            else:
                # warm rebuilds public, idle preserves warm, the next clean
                # clears the build and cache but does not reset the source.
                if mode in previous:
                    require(hashes == previous[mode], label+": changed objects without a source edit")
                if step == "clean":
                    clean[mode] = hashes
            previous[mode] = hashes


def break_even(extra, saved):
    """Additional repeated edits needed to offset higher initial cost at constant medians."""
    if extra <= 0:
        return 0
    return ceil(extra/saved) if saved > 0 else None


def analyze(doc):
    require(doc["kind"] == "scale" and doc["schema"] == 2 and doc["linker"] == "mold" and
            tuple(doc["steps"]) == tuple(STEPS) and set(doc["modes"]) == set(MODES), "wrong scale protocol")
    require(len({r["compiler"] for r in doc["modes"].values()}) == 1, "different compiler versions")
    for mode, config in doc["modes"].items():
        launchers = [s for s in config["options"] if "_COMPILER_LAUNCHER" in s]
        expected = ["-DCMAKE_CXX_COMPILER_LAUNCHER=/usr/bin/ccache;depend_mode=true"]
        require(launchers == (expected if mode == "gcc-cache" else []), "wrong ccache launcher")
    with tempfile.TemporaryDirectory(prefix="scale-replay-") as tmp:
        wall = check(doc, root=Path(tmp))
    check_objects(doc)
    result = {key: doc[key] for key in ("kind", "units", "machine", "config", "jobs", "rounds", "linker")}
    result["package"] = doc["tools"]["package"]
    result["configure_ms"] = {mode: doc["modes"][mode]["configure_ms"] for mode in MODES}
    result["steps"] = {}
    for step in STEPS:
        group = result["steps"][step] = {}
        for mode in MODES:
            rows = [r for case in doc["trials"] if case["step"] == step
                    for r in case["samples"] if r["mode"] == mode]
            group[mode] = dict(wall_ms=wall[step][mode], objects=rows[0]["objects"],
                cpu_ms=median(r["cpu_ms"] for r in rows), cache_kib=median(r["cache_kib"] for r in rows),
                link_ms=None if step == "idle" else median(r["link_ms"] for r in rows),
                counters_total={k: sum(r["cache_delta"][k] for r in rows) for k in COUNTERS})
    startup = {mode: result["configure_ms"][mode]+wall["clean"][mode] for mode in MODES}
    comparison = result["amortization"] = {}
    for base in ("gcc", "gcc-cache"):
        extra = startup["igcc"]-startup[base]
        comparison[base] = dict(extra_start_ms=extra, edits={})
        for step in FRESH:
            saved = wall[step][base]-wall[step]["igcc"]
            comparison[base]["edits"][step] = dict(saved_ms=saved, break_even=break_even(extra, saved))
    return result


def process(source, archive=None, expected=None):
    packed = source.suffix == ".xz"
    raw = lzma.decompress(source.read_bytes()) if packed else source.read_bytes()
    digest = sha256(raw).hexdigest()
    require(expected is None or expected == digest, "source SHA-256 mismatch")
    summary = analyze(json.loads(raw, object_pairs_hook=unique))
    summary["source_sha256"] = digest
    if archive is not None:
        require(not packed and archive.suffix == ".xz", "archive .json to a new .json.xz file")
        compressed = lzma.compress(raw, format=lzma.FORMAT_XZ, preset=6)
        require(lzma.decompress(compressed) == raw, "XZ round trip failed")
        with archive.open("xb") as f:
            f.write(compressed)
    return summary


def main():
    p = ArgumentParser(description=__doc__)
    p.add_argument("source", type=Path, help="raw .json or lossless .json.xz")
    p.add_argument("--archive", type=Path, help="new .json.xz, after full validation")
    p.add_argument("--sha256", help="expected SHA-256 of the original JSON bytes")
    p.add_argument("--json", action="store_true", help="include link, CPU, cache and amortization data")
    args = p.parse_args()
    report = process(args.source, args.archive, args.sha256)
    if args.json:
        print(json.dumps(report, indent=2, allow_nan=False))
        return
    print("raw SHA-256", report["source_sha256"])
    print(report["package"], report["config"], report["units"], "units,", report["rounds"], "rounds")
    print("step       objects     GCC ms   GCC+cache ms     igcc ms    misses/hits (GCC+cache, igcc)")
    for step, row in report["steps"].items():
        parts = []
        for mode in MODES[1:]:
            data = row[mode]["counters_total"]
            hits = data["direct_cache_hit"]+data["preprocessed_cache_hit"]
            parts.append(f"{data['cache_miss']}/{hits}")
        print(f"{step:10} {row['gcc']['objects']:7}", *(f"{row[m]['wall_ms']:12.2f}" for m in MODES),
              *parts)


if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError, ValueError, KeyError, TypeError, lzma.LZMAError) as exc:
        print("scale:", exc, file=sys.stderr)
        sys.exit(1)
