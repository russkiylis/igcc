#!/usr/bin/env python3
"""C++ name lookup and template regressions, using GCC's original DejaGNU rules."""
from collections import Counter
from pathlib import Path
import sys

import selected
import compare_runs

FOCUS = ("lookup", "overload", "inherit", "concepts", "template", "parse", "init", "cpp1y", "cpp1z")
SCOPE = {name: ("g++", f"dg.exp={name}/*.C") for name in FOCUS}


def use_groups():
    selected.GROUPS = SCOPE
    compare_runs.GROUPS = SCOPE


def verify(directory):
    left, right = [compare_runs.load_records(directory / (key+".tsv.gz"))
                   for key in ("debian", "igcc")]
    counts = Counter()
    for name in FOCUS:
        a, b = left[name], right[name]
        if a != b:
            raise ValueError(f"different outcomes in {name}: {len(a-b)} vs {len(b-a)}")
        if not all(b"g++.dg/"+name.encode()+b"/" in k for k in a):
            raise ValueError("unexpected test family "+name)
        stats = Counter()
        for key, n in a.items():
            stats[key.partition(b":")[0].decode("ascii")] += n
        if not stats["PASS"]:
            raise ValueError(f"no pass in {name}")
        counts.update(stats)
        print(name, sum(stats.values()), dict(sorted(stats.items())))
    print("Total", sum(counts.values()), dict(sorted(counts.items())))


if __name__ == "__main__":
    use_groups()
    cmd = sys.argv.pop(1) if len(sys.argv) > 1 else "help"
    if cmd == "run":
        selected.main()
    elif cmd == "compare":
        compare_runs.main()
    elif cmd == "verify" and len(sys.argv) == 2:
        verify(Path(sys.argv[1]))
    else:
        raise SystemExit("usage: scope_suites.py run ... | compare ... | verify DIRECTORY")
