#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Check the numeric transcript of the eight- and nine-line assembly trials."""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
import sys

from check_sections import HERE, RUNNER_PIN, check, encode, fields, load, unique

PINS = {
    "qt_sections.py": RUNNER_PIN,
    "qt_batch.py": "b929f9dac3b89063ecc8d8ae870cd800d41982963e3a315631522d2d60215b02",
    "qt_primed.py": "19933e42ac785f485b08e5235476164db8968ce472cdf765b540d7578efd9060",
    "qt_many.py": "5669f393c96a0f32f4907949aecb2cb4c44455bccb2f28ed0859eeafdeb9e2f3",
}
PUBLISHED = HERE.parent/"results/qt-many-amd64.json"
PIN = "229719b28681062eaa543b9c8ed83adf9486c2fd1cb4e501c008225132c9e842"
CLOCKS = ("prepare_ns", "assemble_ns", "validation_ns", "update_ns", "layout_ns")
DATA = ("sites", "functions", "references", "object_bytes", "input_bytes", "changed_offsets", "relocation_fields")


def capture(path):
    lines = load(path).splitlines()
    check(len(lines) == 5)
    return dict(format=1, events=[json.loads(line, object_pairs_hook=unique) for line in lines])


def audit(doc):
    check(type(doc) is dict and set(doc) == {"format", "events"} and type(doc["format"]) is int
          and doc["format"] == 1 and type(doc["events"]) is list and len(doc["events"]) == 5)
    first, second, base, earlier, both = doc["events"]
    for observed, kind in ((first, 8), (second, 1)):
        expected = dict(stage=0, kind=kind, start=69, declared=64, hole=72, next=72)
        fields(observed, expected, ("stage",))
        check(observed == expected)
    fields(base, {"stage", "checked", "original_ns", "recording_ns", "index_ns", "full_bytes", "object_bytes"})
    check(base["stage"] == base["checked"] == 1 and abs(base["full_bytes"]-80222819) <= 65536
          and base["object_bytes"] == 28144232 and base["index_ns"] <= base["recording_ns"])
    initial, setup = base["original_ns"], base["recording_ns"]
    full = projected = 0
    clock = initial+setup
    for slot, part in enumerate((earlier, both)):
        check(type(part) is dict and "rows" in part and type(part["rows"]) is list)
        fields({k:v for k, v in part.items() if k != "rows"}, {"stage", "checked", "rounds", "wall_ns"})
        check(part["stage"] == part["checked"] == slot+2 and part["rounds"] == earlier["rounds"]
              and part["rounds"] in (1, 2, 4, 6) and part["rounds"] == len(part["rows"]))
        for i, row in enumerate(part["rows"]):
            fields(row, {*DATA, *CLOCKS, "row", "control_first", "elapsed_ns", "full_ns"},
                   ("row", "control_first"))
            check(row["row"] == i and row["control_first"] == (i+slot) % 2
                  and row["sites"] == 8+slot and row["functions"] == 1+slot
                  and row["references"] == 11152 and row["changed_offsets"] == 52589
                  and row["relocation_fields"] == 16809 and row["object_bytes"] == 28144256-8*slot
                  and all(row[k] == part["rows"][0][k] for k in DATA)
                  and base["full_bytes"]-row["input_bytes"] == 61455172+18*slot
                  and sum(row[key] for key in CLOCKS) <= row["elapsed_ns"])
            full += row["full_ns"]
            projected += row["elapsed_ns"]
            clock += row["full_ns"]+row["elapsed_ns"]
        check(clock <= part["wall_ns"])
        clock = part["wall_ns"]
    return dict(rounds=earlier["rounds"], full_ns=full, projected_ns=projected, first_ns=initial,
                recording_ns=setup, index_ns=base["index_ns"], full_cycle_ns=initial+full,
                projected_cycle_ns=initial+setup+projected, wall_ns=clock)


def published():
    raw = load(PUBLISHED)
    check(sha256(raw).hexdigest() == PIN)
    doc = json.loads(raw, object_pairs_hook=unique)
    check(encode(doc) == raw)
    return doc


def main():
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("--capture", type=Path, help="complete stdout from qt_many.py")
    cli.add_argument("--output", type=Path, help="a new file for the numeric export")
    args = cli.parse_args()
    check(all(sha256((HERE/name).read_bytes()).hexdigest() == pin for name, pin in PINS.items()))
    check(args.capture is not None or args.output is None)
    doc = capture(args.capture) if args.capture is not None else published()
    totals = audit(doc)
    if args.output is not None:
        with args.output.open("xb") as stream:
            stream.write(encode(doc))
    print(json.dumps(totals, sort_keys=True, separators=(",", ":")))


if __name__ == "__main__":
    try:
        main()
    except (OSError, TypeError, ValueError, RecursionError):
        print("declined indexed assembly transcript", file=sys.stderr)
        sys.exit(2)
