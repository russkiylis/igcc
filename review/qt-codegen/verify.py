#!/usr/bin/env python3
"""Validate the recorded digest comparisons. Does not recompile objects."""
import json
from pathlib import Path


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def compare(rows, arch):
    ref = rows["gcc"]
    for driver, row in rows.items():
        changed = driver in ("pilot", "control")
        for lang in ("c", "cpp"):
            require(set(row[lang]) == set(ref[lang]) == {"-Og", "-O1", "-O2", "-O3", "-Os"}, lang)
            diff = {m for m, value in row[lang].items() if value != ref[lang][m]}
            require(diff == ({"-Og", "-O1"} if changed else set()), (arch, driver, lang))
            key = lang + "_tree"
            require(row[key].keys() == ref[key].keys(), "dump inventory")
            first = next((k for k in sorted(row[key]) if row[key][k] != ref[key][k]), None)
            expected = lang + (".c" if lang == "c" else ".cc") + ".231t.objsz2"
            require(first == (expected if changed else None), "first different pass")
        if arch == "ryzen":
            expected = ("6f9cf505b51ae639baa511aa5c33b5910edba16235f01af02b8cbebc877c9aa2" if changed
                        else "5efc40a271af9b5fb378ea20e65d059c5996dd308f355c707aeaf642e72d2501")
            require(row["preprocessed"] == ref["preprocessed"], "different inputs")
            require(row["hb"] == row["frozen"] == expected, "HarfBuzz replay")
    if arch == "ryzen":
        for a, b in (("pilot", "control"), ("gcc", "ordered")):
            require(rows[a].keys() == rows[b].keys(), b)
            require(all(rows[a][k] == rows[b][k] for k in rows[a] if k not in ("cc1", "cc1plus")), b)
        for c in ("cc1", "cc1plus"):
            require(rows["control"][c] != rows["ordered"][c], "identical compiler")


for arch in ("intel", "ryzen"):
    data = json.loads((Path(__file__).parent / "data" / (arch + ".json")).read_text())
    require(set(data) == ({"gcc", "pilot"} if arch == "intel" else {"gcc", "pilot", "control", "ordered"}), arch)
    compare(data, arch)
    print(arch, "recorded digest comparisons OK")
