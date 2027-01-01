#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Audit the numeric Qt assembly transcript. No source archive is needed for this check."""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
RUNNER = HERE/"qt_sections.py"
RUNNER_PIN = "7b67f5857541c8a02d287ae000fd45f1391a5239756d9466b3439eee802ffdc0"
PUBLISHED = HERE.parent/"results/qt-sections-amd64.json"
PIN = "ae53f7d986c0b3febdebe6e35811cca195a9074f3d5308490bd891cf8da911c7"
MAX = 65536
CLOCKS = ("extract_ns", "assemble_ns", "validate_ns", "update_ns", "layout_ns")
LAYOUT = dict(object_bytes=28144232, text_bytes=496170, sections=79892, frame_bytes=40, table_bytes=110)
MOVES = dict(emitted_bytes=28144224, links=11152, repacked=52589, shifted=10437, addends=5748,
             updated=16185, symbols=5982, text_shrink=2, body_shrink=3, resized=1)


def check(condition):
    if not condition:
        raise ValueError("invalid assembly record")


def unique(items):
    result = dict(items)
    check(len(items) == len(result))
    return result


def load(path):
    check(path.is_file() and not path.is_symlink() and 0 < path.stat().st_size <= MAX)
    raw = path.read_bytes()
    check(0 < len(raw) <= MAX and raw.endswith(b"\n"))
    return raw


def encode(doc):
    return (json.dumps(doc, sort_keys=True, separators=(",", ":"))+"\n").encode("ascii")


def capture(path):
    lines = load(path).splitlines()
    check(len(lines) == 4)
    return dict(format=1, events=[json.loads(line, object_pairs_hook=unique) for line in lines])


def fields(row, keys, zeros=()):
    check(type(row) is dict and set(row) == set(keys))
    for key, value in row.items():
        check(type(value) is int and int(key not in zeros) <= value < 1 << 63)


def audit(doc):
    check(type(doc) is dict and set(doc) == {"format", "events"}
          and type(doc["format"]) is int and doc["format"] == 1 and type(doc["events"]) is list
          and len(doc["events"]) == 4)
    first, second, base, last = doc["events"]
    for observed, kind in ((first, 8), (second, 1)):
        probe = dict(stage=0, kind=kind, start=69, declared=64, hole=72, next=72)
        fields(observed, probe, ("stage",))
        check(observed == probe)
    fields(base, {*LAYOUT, "stage", "checked", "original_ns", "recording_ns", "original_bytes"})
    check(base["stage"] == base["checked"] == 1 and all(base[k] == v for k, v in LAYOUT.items())
          and abs(base["original_bytes"]-80222819) <= 65536)
    check(type(last) is dict and "rows" in last and type(last["rows"]) is list)
    fields({k:v for k, v in last.items() if k != "rows"}, {"stage", "checked", "rounds", "wall_ns"})
    check(last["stage"] == 2 and last["checked"] == 1 and last["rounds"] in (1, 2, 4, 6)
          and last["rounds"] == len(last["rows"]))
    rows = last["rows"]
    for i, row in enumerate(rows):
        fields(row, {*CLOCKS, *MOVES, "input_bytes", "row", "control_first", "elapsed_ns", "full_ns"},
               ("row", "control_first"))
        check(row["row"] == i and row["control_first"] == i % 2 and all(row[k] == v for k, v in MOVES.items()))
        # Directory names may affect both listings. The omitted byte count
        # must still agree. Padding changes the file size by more than .text.
        check(base["original_bytes"]-row["input_bytes"] == 61455310
              and row["updated"] == row["shifted"]+row["addends"]
              and row["emitted_bytes"]+8 == base["object_bytes"]
              and sum(row[k] for k in CLOCKS) <= row["elapsed_ns"])
    before = sum(row["full_ns"] for row in rows)
    after = sum(row["elapsed_ns"] for row in rows)
    initial, setup = base["original_ns"], base["recording_ns"]
    check(initial+setup+before+after <= last["wall_ns"])
    return dict(rounds=len(rows), full_ns=before, projected_ns=after, first_ns=initial, recording_ns=setup,
                full_cycle_ns=initial+before, projected_cycle_ns=initial+setup+after, wall_ns=last["wall_ns"])


def published():
    raw = load(PUBLISHED)
    check(sha256(raw).hexdigest() == PIN)
    doc = json.loads(raw, object_pairs_hook=unique)
    check(encode(doc) == raw)
    return doc


def main():
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("--capture", type=Path, help="stdout from one complete qt_sections.py run")
    cli.add_argument("--output", type=Path, help="write a new, numeric-only export from --capture")
    args = cli.parse_args()
    check(sha256(RUNNER.read_bytes()).hexdigest() == RUNNER_PIN)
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
        print("declined assembly transcript", file=sys.stderr)
        sys.exit(2)
