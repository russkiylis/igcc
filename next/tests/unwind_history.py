#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify the execution-test regression fixed by restoring GCC's link spec."""
from collections import Counter
import gzip
from hashlib import sha256
import json
from pathlib import Path
import sys

from evidence import programs, require


def compare(root):
    old, new = root/"before-unwind", root/"upstream"
    a, b = programs(old/"build-info"), programs(root/"build-info")
    require(a.keys() == b.keys() and {k for k in a if a[k] != b[k]} == {"specs"},
            "other compiler components changed")
    reports = [json.loads((d/"report.json").read_bytes()) for d in (old, new)]
    for item in ("version", "groups", "target", "tools"):
        require(reports[0][item] == reports[1][item], item)

    def records(i, variant):
        f = (old, new)[i]/(variant+".tsv.gz")
        raw = f.read_bytes()
        require(sha256(raw).hexdigest() == reports[i]["files"][variant], "damaged table")
        return Counter(gzip.decompress(raw).splitlines())

    source = records(0, "reference")
    after = records(1, "candidate")
    before = records(0, "candidate")
    require(source == records(1, "reference") == after, "different control or regressions remain")
    removed, added = before - after, after - before
    by_group = Counter()
    for key, count in removed.items():
        group, name = key.split(b"\t", 1)
        require(name.startswith(b"FAIL: ") and name.endswith(b" execution test"),
                "unrelated result change")
        passed = key.replace(b"\tFAIL: ", b"\tPASS: ", 1)
        require(added.pop(passed, 0) == count, "unmatched failure")
        by_group[group.decode()] += count
    require(by_group and not added, "no failures or unrelated new results")
    print(root.name, "matched", after.total(), "recovered", by_group.total(), dict(by_group))


if __name__ == "__main__":
    for path in sys.argv[1:]:
        compare(Path(path))
