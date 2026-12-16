#!/usr/bin/env python3
"""Recheck saved walker and visibility reports. Print operation counts, never time estimates."""
from argparse import ArgumentParser
import json
from pathlib import Path
import re

from count import FIELDS, GROUPS, HERE, SETS, VIS, parse, parse_vis, sha


def validate(doc, visibility=False):
    patches = ["vis-counts", "vis2-counts"] if visibility else ["counts"]
    if (set(doc) != {"driver", "original", "frontend", "patch", "base", "units"}
            or doc["patch"] not in {sha(HERE/(p+".patch")) for p in patches}
            or doc["base"] not in ("031", "040")
            or not all(re.fullmatch(r"[a-f0-9]{64}", doc[k]) for k in ("driver", "original", "frontend"))
            or doc["original"] == doc["frontend"] or not doc["units"]):
        raise ValueError("unexpected build")
    rows = {}
    layout = VIS if visibility else dict.fromkeys(GROUPS, FIELDS) | {"sets": SETS}
    prefix, parser = ("igcc-vis-v1", parse_vis) if visibility else ("igcc-walk-v1", parse)
    for row in doc["units"]:
        key = row["name"], row["mode"]
        if (set(row) != {"name", "source", "mode", "counts"} or key in rows
                or key[0] not in ("ninja", "fmt", "eigen", "qcustomplot", "channel")
                or key[1] not in ("syntax", "debug")
                or not re.fullmatch(r"[a-f0-9]{64}", row["source"])):
            raise ValueError("unexpected input")
        rows[key] = row
        c = row["counts"]
        lines = []
        for tag, fields in layout.items():
            if not all(type(v) is int for v in c[tag].values()):
                raise ValueError("non-integral counter")
            vals = " ".join(f"{k}={c[tag][k]}" for k in fields)
            lines.append(f"{prefix} {tag} "+vals)
        if parser("\n".join(lines).encode()) != c:
            raise ValueError("inconsistent derived values")
    return rows


def summarize(doc, *visibility):
    rows = validate(doc)
    experiments = []
    for extra in visibility:
        other = validate(extra, visibility=True)
        if (not other.keys() <= rows.keys() or any(extra[k] != doc[k] for k in ("driver", "original", "base"))
                or any(rows[k]["source"] != row["source"] for k, row in other.items())):
            raise ValueError("mismatched input or compiler")
        experiments.append((extra["patch"][:8], other))

    for key, row in rows.items():
        c = row["counts"]
        totals = {k: sum(c[t][k] for t in GROUPS)
                  for k in ("calls", "empty", "attempts", "checks", "duplicates", "callbacks")}
        eligible = sum(c["sets"][k] for k in ("null_contexts", "null_ids", "null_exceptions"))
        print(*key, *[f"{k}={v}" for k, v in totals.items()])
        print("calls by callback", *(f"{t}={c[t]['calls']}" for t in GROUPS))
        print(f"eligible={eligible} of {totals['calls']} entries",
              f"({eligible/totals['calls']:.2%})" if totals["calls"] else "")
        remaining = c["packs"]["callbacks"] - c["sets"]["elements"]
        if remaining < 0:
            raise ValueError("impossible pack root totals")
        print(f"remaining pack callbacks (including expansions)={remaining}")
        previous = None
        for digest, other in experiments:
            if key not in other:
                continue
            vis = other[key]["counts"]
            v, a = vis["visibility"], vis["abi"]
            if v["mode2"] + a["mark_mode2"] + a["find_mode2"] != c["cpp"]["mode2"]:
                raise ValueError("unexplained mode-2 discrepancy")
            stable = (a, *(v[f] for f in ("types", "type_nodes", "expressions", "expr_nodes", "mode2")))
            if previous is not None and previous != stable:
                raise ValueError("instrumentation changed traversal")
            previous = stable
            print(digest, f"direct={v['eligible']}/{v['types']} visits={v['saved']}/{v['type_nodes']}",
                  f"share={v['saved']/totals['callbacks']:.2%}" if totals["callbacks"] else "",
                  f"mismatches={v['mismatches']} ABI singles={a['mark_single']+a['find_single']}")
            if v["mismatches"]:
                raise ValueError("candidate visibility disagrees with GCC")


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("report", type=Path)
    p.add_argument("visibility", nargs="*", type=Path)
    args = p.parse_args()
    summarize(*(json.loads(f.read_text()) for f in [args.report, *args.visibility]))
