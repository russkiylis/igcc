#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Check timings, guard decisions and identities without a compiler."""
import json
from statistics import median

from verify_changes import HERE, digest, positive, raw, recorded, require, sha, successful, EMPTY
from rebuild import GOOD, BAD

SHA = "61c5ec3cb9a756014de0d94276a8992f9f8bd569f0953c290e192d9684aeb537"
INPUTS = ("build", "compare.py", "delta.cc", "rebuild.py")
# The baseline predates --continue. These exact sources live at a0e403a.
ORIGINAL = {
    "delta.cc": "36fb7b01a169f6f5097bd6d2565918be3cf66dbb19ce749c50748bf1daa00629",
    "rebuild.py": "3561390025fe872383354a0b61ed03c1a0a62d168f5146af95c4a976e5e6bbf2",
}


def verify(d, pairs=4):
    prior = recorded()
    n = prior["base"]["count"]
    require(d["format"] == d["jobs"] == 1 and d["pch"] is False and sha(d["plugin"])
            and d["inputs"] == ({k: digest((HERE/k).read_bytes()) for k in INPUTS} | ORIGINAL)
            and all(d[k] == prior[k] for k in ("file", "archive", "tool", "options")), "wrong setup")
    require(len(d["rounds"]) == pairs and set(d["fallback"]) == set(BAD), "incomplete trials")
    controls = {}
    changes = {}

    def check(key, row, first, check_asm):
        expected = prior["base"] if key == "base" else prior["changes"][key]["after"]
        require(row["source"] == expected["source"]
                and row["order"] == (["direct", "trial"] if first else ["trial", "direct"])
                and row["direct"] == row["candidate"] and row["direct"]["stderr"] == EMPTY
                and row["direct"] == controls.setdefault(key, row["direct"])
                and positive(row["direct_ns"]), "input or output mismatch")
        successful(row["direct"])
        require(row["direct"]["deps"] == d["base"]["direct"]["deps"], "dependencies changed")
        t = row["trial"]
        require(positive(t["ns"]), "elapsed time")
        if key in BAD:
            require(positive(t["refused_ns"]) and positive(t["retry_ns"])
                    and t["ns"] >= t["refused_ns"] + t["retry_ns"]
                    and positive(t["at"]) and t["at"] <= n and t["reason"]
                    and "change" not in t and "assembly" not in row, "retry cost")
            return
        require("reason" not in t and t["functions"] == n, "unexpected refusal")
        parts = [t[k] for k in ("frontend_ns", "prepare_ns", "assemble_ns")]
        require(all(positive(x) for x in parts) and sum(parts) == t["ns"], "incomplete trial time")
        require((check_asm and sha(row["assembly"])) or (not check_asm and "assembly" not in row),
                "control assembly")
        if key == "base":
            require(positive(t["state_bytes"]) and positive(t["saved_bytes"]) and "change" not in t,
                    "missing state creation cost")
            return
        c = t["change"]
        require(c == changes.setdefault(key, c) and positive(c["index"]) and c["index"] < n
                and all(sha(c[k]) for k in ("old", "new", "symbol")) and c["old"] != c["new"]
                and 0 < c["prefix"] < c["end_before"] < d["base"]["trial"]["saved_bytes"]
                and 0 < c["old_bytes"] <= c["end_before"]-c["prefix"]
                and 0 < c["new_bytes"] <= c["end_after"]-c["prefix"]
                and c["end_after"]-c["end_before"] == c["new_bytes"]-c["old_bytes"]
                == expected["bytes"]-prior["base"]["bytes"], "function boundaries")

    check("base", d["base"], True, True)
    for i, pair in enumerate(d["rounds"]):
        require(pair["order"] == list(GOOD if not i % 2 else GOOD[::-1]), "edit order")
        for j, k in enumerate(GOOD):
            check(k, pair[k], (i+j) % 2 == 0, i == 0)
    for k in BAD:
        check(k, d["fallback"][k], True, False)
    require(len({v["obj"] for v in controls.values()}) == 5 and len({v["symbol"] for v in changes.values()}) == 2,
            "repeated edit")
    require(len({d["base"]["assembly"], *(d["rounds"][0][k]["assembly"] for k in GOOD)}) == 3, "same assembly")
    timings = [r[k] for r in d["rounds"] for k in GOOD]
    for label, rows in [("first", [d["base"]]), ("supported", timings),
                        *((k, [d["fallback"][k]]) for k in BAD)]:
        a, b = median(r["direct_ns"] for r in rows)/1e9, median(r["trial"]["ns"] for r in rows)/1e9
        print(f"{label}: {a:.3f} -> {b:.3f} s, {a/b:.3f}x")
    print("stored bytes:", sum(d["base"]["trial"][k] for k in ("saved_bytes", "state_bytes")))


if __name__ == "__main__":
    doc = raw(HERE/"results", "backend")
    require(digest(doc) == SHA, "changed file")
    verify(json.loads(doc))
