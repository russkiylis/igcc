#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Check that finishing the same compilation is reserved for pre-omission failures."""
import json
from statistics import median
from verify_rebuild import BAD, HERE, INPUTS, digest, positive, raw, require, sha, successful, EMPTY

SHA = "248ab2fe529ea93bc96847c557f15dc16982a9a2c13c90c1cda282e4f7f7421d"


def verify(doc):
    base = json.loads(raw(HERE/"results", "backend"))
    require(doc["format"] == doc["jobs"] == 1 and doc["pch"] is False
            and sha(doc["plugin"]) and doc["plugin"] != base["plugin"]
            and doc["inputs"] == {k: digest((HERE/k).read_bytes()) for k in (*INPUTS, "retry.py")}
            and all(doc[k] == base[k] for k in ("tool", "file", "archive", "options")), "inputs")
    symbols = {}

    def check(k, row, first, asm):
        require(row["order"] == (["direct", "trial"] if first else ["trial", "direct"])
                and positive(row["direct_ns"]) and row["candidate"] == row["direct"]
                and row["direct"]["stderr"] == EMPTY and sha(row["source"])
                and row["direct"]["deps"] == doc["base"]["direct"]["deps"]
                and symbols.setdefault(k, row["direct"]["obj"]) == row["direct"]["obj"], "control")
        successful(row["direct"])
        require((asm and sha(row["assembly"])) or (not asm and "assembly" not in row), "assembly")
        t = row["trial"]
        require(positive(t["ns"]), "timing")
        if k == "both":
            require(t["reason"] == "more than one GIMPLE difference" and positive(t["refused_ns"])
                    and positive(t["retry_ns"]) and t["ns"] >= t["refused_ns"]+t["retry_ns"]
                    and "continued" not in t and "change" not in t
                    and t["at"] > base["rounds"][0]["loop"]["trial"]["change"]["index"], "late refusal")
            return
        old = base["base"] if k == "base" else (
            base["rounds"][0]["loop"] if k == "loop" else base["fallback"][k])
        require(old["source"] == row["source"] and "retry_ns" not in t, "input differs")
        parts = [t[key] for key in ("frontend_ns", "prepare_ns", "assemble_ns")]
        require(all(positive(v) for v in parts) and sum(parts) == t["ns"], "incomplete time")
        if k in BAD:
            require(t["continued"] is True and "change" not in t
                    and t["reason"] == old["trial"]["reason"] and t["at"] == old["trial"]["at"], "early exit")
        else:
            require(t["functions"] == old["trial"]["functions"] and "reason" not in t, "invalid replay")
            if k == "loop":
                require(t["change"] == old["trial"]["change"], "recovery")
            else:
                require(all(t[x] == old["trial"][x] for x in ("saved_bytes", "state_bytes")), "cache size")

    require(len(doc["rounds"]) == 2, "pair count")
    check("base", doc["base"], True, True)
    for i, r in enumerate(doc["rounds"]):
        require(r["order"] == list(BAD if i == 0 else BAD[::-1]), "order")
        for j, k in enumerate(BAD):
            check(k, r[k], i == j, i == 0)
    check("both", doc["late"], True, False)
    check("loop", doc["recovery"], False, True)
    require(len(set(symbols.values())) == 5, "same object")
    for k in BAD:
        a = median(r[k]["direct_ns"] for r in doc["rounds"])/1e9
        b = median(r[k]["trial"]["ns"] for r in doc["rounds"])/1e9
        print(f"{k}: ordinary {a:.3f}, continued {b:.3f} s")
    print("late refusal, s:", doc["late"]["trial"]["ns"]/1e9)


if __name__ == "__main__":
    payload = raw(HERE/"results", "retry")
    require(digest(payload) == SHA, "changed report")
    verify(json.loads(payload))
