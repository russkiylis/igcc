#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Correlate the I/O model and the refused no-refresh replay with the original chain."""
import json

import audit as a
from boundary import POISON, digest, require

HERE = a.CHAIN.parent


def unpack(name):
    path = HERE / (name + ".json")
    raw = path.read_bytes()
    require(digest(raw) == a.saved_pin(path.with_suffix(".sha256")), "report changed")
    return json.loads(raw, object_pairs_hook=a.unique)


def changes(rows):
    first, second = (rows[k]["replay"]["changes"][0] for k in "BC")
    shift = first["end"] - first["trial_end"]
    later = dict(second, start=second["start"]+shift, end=second["end"]+shift)
    return [first, later]


def check_stats(stats, rows):
    b, c = (rows[k]["replay"] for k in "BC")
    require(stats["changes"] == changes(rows) and stats["old_cut"] == b["old_cut"]
            and all(stats[k] == c[k] for k in ("checked_gap", "through", "first_skipped",
                                               "omitted", "new_cut")), "two edits or boundary")
    require(all(a.number(stats[k]) for k in a.CLOCK)
            and stats["ns"] == sum(stats[k] for k in a.CLOCK - {"ns"}), "process times")
    d = stats["discarded"]
    require(d["actual_bytes"] == d["before_guard"] + d["after_guard"] > 0
            and stats["partial_bytes"] == stats["new_cut"] + d["actual_bytes"] + len(POISON)
            and 0 < d["pieces"] <= stats["omitted"], "guard position")
    require(a.sha(d["actual"]) and a.sha(d["expected"]) and
            d["equal"] is (d["actual"] == d["expected"] and d["actual_bytes"] == d["expected_bytes"])
            and d["equal"] is (d["first_difference"] is None), "unverified tail")
    if not d["equal"]:
        diff = d["first_difference"]
        require(stats["first_skipped"] <= diff["after_function"] <= stats["through"] + stats["omitted"]
                and 0 <= diff["projected_offset"] <= min(d["actual_bytes"], d["expected_bytes"])
                and stats["old_cut"] < diff["anchor_offset"] < rows["A"]["bytes"],
                "invalid mismatch")


def check(docs, replay, model):
    rows = a.verify(docs)
    origin, final = rows["A"], rows["C"]
    require(replay["format"] == 1 and replay["mode"] == "A-to-C" and replay["compared_previous_C"] is True
            and replay["profile"] == docs[0]["profile"] and replay["anchor_seal"] == origin["seal"]
            and replay["anchor_source"] == origin["source"]
            and all(replay[k] == final[k] for k in ("headers", "context", "source", "candidate", "joined_asm"))
            and replay["control"] == {**final["control"], "asm": final["joined_asm"]}, "different inputs or C")
    check_stats(replay["replay"], rows)
    times = ("scan_ns", "replay_ns", "validation_ns")
    require(all(a.number(replay[k]) for k in times)
            and replay["replay"]["ns"] <= replay["replay_ns"]
            and 0 < replay["direct_ns"] < replay["validation_ns"]
            and replay["total_ns"] == sum(replay[k] for k in times), "replay timing")
    require(replay["accepted"] is replay["replay"]["discarded"]["equal"] is False, "expected refusal")
    require(model["model"] == "full-record fragments only" and set(model["bytes"]) == {"B","C"}, "model")
    for key in "BC":
        rec = model["bytes"][key]
        ch = rows[key]["replay"]["changes"][0]
        asm, state = rec["assembly"], rec["state"]
        require(asm["fresh_body"] == ch["size_new"] and asm["reused"] > 0
                and state["derived_fields"] >= 0 and state["fresh_dump"] > 0
                and state["reused"] > 0 and rec["events"]["reused"] > 0
                and rows[key]["bytes"] == sum(sum(x.values()) for x in rec.values()), "refresh byte counts")
    return rows


if __name__ == "__main__":
    data = check([*unpack("chain")], unpack("anchored"), unpack("refresh"))
    print("Verified full-record projections and the A-to-C refusal for", len(data), "source versions")
