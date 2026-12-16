#!/usr/bin/env python3
"""Compare ordinary builds and true hits, replaying per-file hashes from each directory."""
import argparse
import json
from pathlib import Path
import re
from statistics import median
import tempfile

from run import expected_objects
from verify import check, require

MODES = ("gcc", "gcc-cache", "igcc")
STEPS = ("clean", "local", "undo", "warm", "idle")


def summary(doc):
    with tempfile.TemporaryDirectory() as tmp:
        check(doc, root=Path(tmp))
    require(doc["schema"] == 2 and doc["linker"] == "mold" and
            set(doc["modes"]) == set(MODES) and tuple(doc["steps"]) == STEPS and
            doc["rounds"] >= 2 and doc["rounds"] % 2 == 0, "expected paired cache comparison")
    require(len({v["compiler"] for v in doc["modes"].values()}) == 1, "different GCC versions")
    for mode, options in doc["modes"].items():
        launchers = [o for o in options["options"] if "_COMPILER_LAUNCHER" in o]
        expected = ["-DCMAKE_CXX_COMPILER_LAUNCHER=/usr/bin/ccache;depend_mode=true"]
        require(launchers == (expected if mode == "gcc-cache" else []), "compiler launcher")
    full = expected_objects("clean", (), doc["units"]-1, 0, doc["kind"] == "qt")
    samples = {s: {m: [] for m in MODES} for s in STEPS}
    baseline = {}
    revisions = {m: set() for m in MODES}
    for case in doc["trials"]:
        step = case["step"]
        for row in case["samples"]:
            mode = row["mode"]
            hashes = row.get("object_bytes")
            require(isinstance(hashes, dict) and set(hashes) == full and
                    all(isinstance(h, str) and re.fullmatch("[a-f0-9]{64}", h)
                        for h in hashes.values()), "missing object bytes")
            if step == "clean":
                baseline[mode] = hashes
            elif step == "local":
                changed = {k for k in full if baseline[mode][k] != hashes[k]}
                require(changed == {case["sources"][0]+".o"}, "local object did not change alone")
                revision = hashes[next(iter(changed))]
                require(revision not in revisions[mode], "reused edit output")
                revisions[mode].add(revision)
            else:
                require(hashes == baseline[mode], mode+" "+step+" did not restore the clean objects")
            require(type(row["cache_kib"]) is int and row["cache_kib"] >= 0, "invalid cache size")
            require(all(type(v) is int and v >= 0 for v in row["cache_delta"].values()), "invalid counts")
            samples[step][mode].append(row)
    result = dict(package=doc["tools"]["package"], kind=doc["kind"], units=doc["units"],
                  jobs=doc["jobs"], rounds=doc["rounds"], config=doc["config"], linker=doc["linker"],
                  steps={})
    for step, modes in samples.items():
        result["steps"][step] = entries = {}
        for mode, rows in modes.items():
            require(len(rows) == doc["rounds"], "incomplete "+step)
            entry = dict(ms=median(r["ms"] for r in rows), objects=rows[0]["objects"],
                         link_ms=None if step == "idle" else median(r["link_ms"] for r in rows),
                         cache_kib=median(r["cache_kib"] for r in rows))
            for counter in ("cache_miss", "direct_cache_hit", "preprocessed_cache_hit"):
                entry[counter] = sum(r["cache_delta"][counter] for r in rows)
            entries[mode] = entry
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("data", type=Path)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    report = summary(json.loads(args.data.read_text()))
    if args.json:
        print(json.dumps(report, indent=2, allow_nan=False))
        return
    print("step     gcc_ms   gcc_cache_ms   igcc_ms   gcc/igcc   gcc_cache/igcc   igcc_hits")
    for step, data in report["steps"].items():
        plain, cached, igcc = (data[k]["ms"] for k in MODES)
        hits = data["igcc"]["direct_cache_hit"]+data["igcc"]["preprocessed_cache_hit"]
        total = hits+data["igcc"]["cache_miss"]
        fraction = str(hits)+"/"+str(total) if total else "-"
        print(f"{step:6} {plain:9.2f} {cached:11.2f} {igcc:10.2f} {plain/igcc:10.3f} "
              f"{cached/igcc:13.3f} {fraction:>12}")


if __name__ == "__main__":
    main()
