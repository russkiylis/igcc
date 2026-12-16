#!/usr/bin/env python3
"""Compare two complete DejaGNU .sum files, including repeated outcomes."""
import argparse
from collections import Counter
import hashlib
from pathlib import Path
import re

OUTCOME = re.compile(rb"^(PASS|FAIL|UNSUPPORTED|UNRESOLVED|UNTESTED|XFAIL|XPASS|ERROR|KFAIL|KPASS):")
TOTAL = re.compile(rb"^# of expected passes\s+(\d+)\s*$", re.M)


def read(path):
    data = path.read_bytes()
    entries = [line for line in data.splitlines() if OUTCOME.match(line)]
    totals = TOTAL.findall(data)
    passes = sum(x.startswith(b"PASS:") for x in entries)
    if len(totals) != 1 or not passes or passes != int(totals[0]):
        raise ValueError(f"{path.name}: expected one complete DejaGNU .sum file")
    digest = hashlib.sha256(b"".join(x + b"\n" for x in sorted(entries))).hexdigest()
    counts = Counter(x.partition(b":")[0].decode("ascii") for x in entries)
    print(digest, path.parent.name + "/" + path.name)
    print(" ".join(f"{key}={value}" for key, value in sorted(counts.items())))
    return Counter(entries)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baseline", type=Path)
    parser.add_argument("candidate", type=Path)
    args = parser.parse_args()
    base, candidate = read(args.baseline), read(args.candidate)
    if base == candidate:
        print("Identical outcome records, including any failures and unsupported cases.")
        return
    for title, diff in [("Only in baseline", base - candidate),
                        ("Only in candidate", candidate - base)]:
        print(title, sum(diff.values()))
        for outcome, count in sorted(diff.items())[:30]:
            print(f"{count}x", outcome.decode("utf-8", errors="replace"))
    raise SystemExit(1)


if __name__ == "__main__":
    main()
