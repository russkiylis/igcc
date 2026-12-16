#!/usr/bin/env python3
"""Compare all groups from selected.py and export just the individual outcomes."""
import argparse
from collections import Counter
import gzip
from pathlib import Path

from compare_sums import OUTCOME, read
from selected import GROUPS


def export(directory, output):
    """Keep order, duplicate records and trailing spaces, omit usernames and timestamps."""
    groups = {}
    with output.open("xb") as file, gzip.GzipFile(filename="", mode="wb", fileobj=file,
                                                  mtime=0) as stream:
        for group, (tool, *_) in GROUPS.items():
            src = directory / group / (tool + ".sum")
            groups[group] = read(src)
            for line in src.read_bytes().splitlines():
                if OUTCOME.match(line):
                    stream.write(group.encode("ascii") + b"\t" + line + b"\n")
    return groups


def load_records(path):
    groups = {name: Counter() for name in GROUPS}
    with gzip.open(path, "rb") as stream:
        for raw in stream:
            name, _, record = raw.removesuffix(b"\n").partition(b"\t")
            group = name.decode("ascii")
            if group not in groups or not OUTCOME.match(record):
                raise ValueError(f"{path}: invalid group or test outcome")
            groups[group][record] += 1
    if not all(groups.values()):
        raise ValueError(f"{path}: incomplete run")
    return groups


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("debian", type=Path, help="selected.py --baseline result directory")
    parser.add_argument("igcc", type=Path, help="selected.py result directory")
    parser.add_argument("output", type=Path, help="a new directory for two .tsv.gz files")
    args = parser.parse_args()
    if args.debian.samefile(args.igcc):
        parser.error("supply two independent runs")
    args.output.mkdir(parents=True, exist_ok=False)
    runs = {}
    for mode in ("debian", "igcc"):
        file = args.output / (mode + ".tsv.gz")
        print("Exporting", mode)
        objects = export(getattr(args, mode), file)
        runs[mode] = load_records(file)
        if objects != runs[mode]:
            raise ValueError(f"{mode}: export lost data")
    differences = 0
    for name in GROUPS:
        left, right = runs["debian"][name], runs["igcc"][name]
        if left == right:
            print(name, sum(left.values()), "identical outcome records")
        else:
            differences += 1
            print(name, "differing outcomes, use tests/compare_sums.py for details")
    if differences:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
