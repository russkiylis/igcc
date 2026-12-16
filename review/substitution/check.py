#!/usr/bin/env python3
"""Replay the archived count and speed checks without building GCC."""
from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
import json
from math import isclose
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile

from count import HERE, parse, require, sha

sys.path.insert(0, str(HERE.parent))
from screen import PROJECTS, screen
from source import reverse

DATA = HERE / "data"
SOURCE = "gcc/cp/pt.cc"
ORIGINAL = "a878c9669f6b4d2f9b29e240dfcb93925337c0a93ad97603ac97730640d4f770"


def patches(path):
    with tarfile.open(path) as archive:
        source = archive.extractfile(SOURCE).read()
    require(sha256(source).hexdigest() == ORIGINAL, "unexpected Debian source")
    snippets = []
    with tempfile.TemporaryDirectory() as tmp:
        target = Path(tmp) / SOURCE
        target.parent.mkdir(parents=True)
        for name in ("counts.patch", "canonical.patch"):
            patch = HERE / name
            target.write_bytes(source)
            subprocess.run(["patch", "-s", "-F", "0", "-p1", "-i", patch], cwd=tmp, check=True)
            out = target.read_bytes()
            require(out != source and reverse(out, patch.read_bytes()) == source, name)
            start = out.index(b"static bool\ndirect_type_args_p (")
            guard = out.index(b"  const bool direct = (require_all_args", start)
            snippets.append((out[start:out.index(b"\n}\n", start)], out[guard:out.index(b";", guard)]))
    require(snippets[0] == snippets[1], "observer and candidate predicates differ")


def load(name):
    return json.loads((DATA / name).read_text())


def results():
    base = json.loads((HERE.parent / "types/data/build-dev-skip.json").read_text())
    common = [["skip-namespace.patch", sha(HERE.parents[1] / "patches/skip-namespace.patch")]]
    require(base["patches"] == common, "unexpected baseline")
    counts = load("sub-count.json")
    series = load("sub-screen.json")
    require(series["labels"] == ["dev-skip", "dev-sub"], "unexpected order")
    require(series["frontends"]["dev-skip"] == base["cc1plus"][1], "wrong control")
    for name, patch, digest in (("sub-count", "counts.patch", counts["cc1plus"]),
                                ("dev-sub", "canonical.patch", series["frontends"]["dev-sub"])):
        build = load(name + "-build.json")
        require(build["patches"] == common + [[patch, sha(HERE / patch)]], name + " patch")
        require(build["cc1plus"] == [base["cc1plus"][0], digest], name + " compiler")
        require(build["review_checking"] == base["review_checking"] == "release"
                and build["profile"] is None and base["profile"] is None, "review mode")
        require(build["changed"]["cp/name-lookup.o"] == base["changed"]["cp/name-lookup.o"],
                "different scope object")
    require(counts["observer"] == sha(HERE / "counts.patch")
            and counts["candidate"] == sha(HERE / "canonical.patch"), "patch digest")
    require(len(counts["units"]) == len(PROJECTS)
            and {u["name"]: u["source"] for u in counts["units"]}
            == {r["name"]: r["sha256"] for r in series["trials"]}, "different inputs")
    totals = Counter()
    for unit in counts["units"]:
        record = "igcc-substitution-v1 " + " ".join(f"{k}={v}" for k, v in unit["counts"].items())
        totals.update(parse(record))
    decision = screen(series, {(name, "syntax") for name in PROJECTS})
    saved = load("sub-decision.json")
    actual, expected = decision.pop("metrics"), saved.pop("metrics")
    require(decision == saved and actual.keys() == expected.keys(), "screen decision changed")
    for key, value in actual.items():
        require(isclose(value, expected[key]) if isinstance(value, float)
                else value == expected[key], "different " + key)
    print(f"{totals['verified']} predictions checked, {totals['metadata_diffs']} metadata differences")
    print(f"{actual['wins']}/{actual['runs']} wins, advance={decision['advance']}")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    patches(parser.parse_args().archive)
    results()
