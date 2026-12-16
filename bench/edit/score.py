#!/usr/bin/env python3
"""Measure a compiler swap with unchanged TU boundaries. Always replay the data first."""
from argparse import ArgumentParser
import json
from pathlib import Path
from statistics import median
import tempfile
from verify import check, require

FRESH = ("local", "spread", "private", "public")


def compare(doc, baseline="gcc"):
    with tempfile.TemporaryDirectory() as tmp:
        timings = check(doc, root=Path(tmp))
    require(baseline in ("gcc", "gcc-cache") and {baseline, "igcc"} <= set(doc["modes"]),
            "need a direct comparison with gcc or gcc-cache and igcc")
    require(doc["modes"][baseline]["compiler"] == doc["modes"]["igcc"]["compiler"], "compiler version")
    result = {"baseline": baseline, "candidate": "igcc", "package": doc["tools"]["package"],
              "rounds": doc["rounds"], "kind": doc["kind"], "units": doc["units"],
              "config": doc["config"], "linker": doc.get("linker", "mold"), "steps": {}}
    for step in ("clean", *FRESH):
        if step not in timings:
            continue
        paired = [{s["mode"]: s for s in c["samples"]} for c in doc["trials"] if c["step"] == step]
        require(len(paired) == doc["rounds"], "incomplete pair")
        for pair in paired:
            require(pair[baseline]["objects_sha256"] == pair["igcc"]["objects_sha256"], "different work")
            for mode in (baseline, "igcc"):
                row = pair[mode]
                counts = row["cache_delta"]
                require("pch_bytes" not in row and counts["direct_cache_hit"] ==
                        counts["preprocessed_cache_hit"] == 0, "precompiled work")
        def values(key):
            return [p[key]["ms"] for p in paired]
        a, b = values(baseline), values("igcc")
        result["steps"][step] = {
            "objects": paired[0][baseline]["objects"],
            "base_ms": median(a), "igcc_ms": median(b), "ratio": median(a)/median(b),
            "base_range_ms": [min(a), max(a)], "igcc_range_ms": [min(b), max(b)],
            "wins": sum(x > y for x, y in zip(a, b)),
            "base_cpu_ms": median(p[baseline]["cpu_ms"] for p in paired),
            "igcc_cpu_ms": median(p["igcc"]["cpu_ms"] for p in paired),
            "base_rss_kib": median(p[baseline]["max_child_rss_kib"] for p in paired),
            "igcc_rss_kib": median(p["igcc"]["max_child_rss_kib"] for p in paired),
            "base_link_ms": median(p[baseline]["link_ms"] for p in paired),
            "igcc_link_ms": median(p["igcc"]["link_ms"] for p in paired),
        }
    require(result["steps"], "no fresh work")
    selected = [s for s in FRESH if s in result["steps"]]
    if selected:
        a, b = (sum(result["steps"][s][k+"_ms"] for s in selected) for k in ("base", "igcc"))
        result["fresh"] = {"steps": selected, "base_ms": a, "igcc_ms": b, "ratio": a/b}
    return result


def main():
    p = ArgumentParser(description=__doc__)
    p.add_argument("data", type=Path)
    p.add_argument("--base", choices=["gcc", "gcc-cache"], default="gcc")
    p.add_argument("--json", action="store_true")
    args = p.parse_args()
    result = compare(json.loads(args.data.read_text()), args.base)
    if args.json:
        print(json.dumps(result, indent=2))
        return
    print(result["package"].strip(), result["kind"], result["units"], result["config"],
          result["linker"], "rounds", result["rounds"])
    print(f"{'step':10} {args.base:>10} {'igcc':>10}   ratio  wins/total  (wall ms)")
    for step, r in result["steps"].items():
        print(f"{step:10} {r['base_ms']:10.1f} {r['igcc_ms']:10.1f}  "
              f"{r['ratio']:6.3f}  {r['wins']}/{result['rounds']}")
    if "fresh" in result:
        r = result["fresh"]
        print(f"{'edits':10} {r['base_ms']:10.1f} {r['igcc_ms']:10.1f}  "
              f"{r['ratio']:6.3f}  {','.join(r['steps'])}")


if __name__ == "__main__":
    main()
