#!/usr/bin/env python3
"""Verify the frozen 0.2.2-1 files against the local Git history, without installing them."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from archive_checks import ROOT, compare_snapshot, digest, require  # noqa: E402

VERSION = "0.2.2-1"
# The release verification directory was added only after building the source archive.
SNAPSHOT = "cb26168f21594fe9f770e26a7dddfd3e8ac865fa"
DIGESTS = {
    "arm64.deb": "4510a837ed3eb8f2175ee4fa82b47cd3c6fa327fbcbf03dd7fb106eeb3e708b0",
    "source.tar.gz": "252578179254e447816d63382427f7245adeabe041dde2313ce009281da58cc3",
    "report.html": "a14a2ea5ea8f384cd96ca27a4207e701c3bcc5413b8d364217bc09575fb16ca9",
}


def compare_results():
    data = ROOT / "docs/results" / VERSION
    objects = (HERE / "objects.sha256").read_bytes()
    require(len(objects.splitlines()) == 732 and hashlib.sha256(objects).hexdigest() ==
            "78525d9ec8affa57b81e47f386dc6c2c5abf56e1a5281f889f60107ae5b4432d",
            "Different GCC object manifest")
    for size in (800, 3000):
        original = json.loads((data / f"diff-{size}.json").read_text())
        second = json.loads((HERE / f"retrained-{size}.json").read_text())
        for key in ("seed", "cases_sha256", "groups", "results", "differences"):
            require(original[key] == second[key], f"{size}: different {key}")
        counts = sum((Counter(group) for group in second["results"].values()), Counter())
        require(not second["differences"] and sum(counts.values()) == size, f"Unexpected {size}")
        print(f"Retrained compiler, {size} cases:", dict(counts))
    cache = (HERE / "cache-swap.log").read_text()
    first, second, third = re.findall(r"^cache key ([0-9a-f]{32})$", cache, re.M)
    require(first == third != second, "Unexpected cache keys")
    require(f"cache key {first}" in (data / "installed-package.log").read_text()
            and f"cache key {second}" in (HERE / "retrained-tests.log").read_text(),
            "Cache keys do not match the two builds under test")
    for name, expected in {"cache_miss": [1, 1, 0], "direct_cache_hit": [1, 1, 2],
                           "preprocessed_cache_hit": [0, 0, 0]}.items():
        values = [int(x) for x in re.findall(rf"^{name}\s+(\d+)$", cache, re.M)]
        require(values == expected, f"Unexpected cache history for {name}")
    results = re.findall(r"^([0-9a-f]{64})  computed.o$", cache, re.M)
    require(len(results) == 3 and len(set(results)) == 1, "Different cache test objects")
    report = subprocess.check_output([sys.executable, HERE / "extra_tests.py", "verify"])
    require(report == (HERE / "extra-verification.txt").read_bytes(), "Additional outcomes differ")
    print("Cache transition and supplementary DejaGNU records match")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dist", type=Path, nargs="?", default=ROOT / "dist/archive" / VERSION)
    args = parser.parse_args()
    for suffix, expected_digest in DIGESTS.items():
        file = args.dist / f"igcc_{VERSION}_{suffix}"
        with file.open("rb") as stream:
            require(digest(stream) == expected_digest, f"Unexpected SHA-256: {file}")
        print(file.name, "OK")
    compare_snapshot(args.dist / f"igcc_{VERSION}_source.tar.gz", SNAPSHOT, VERSION, 289)
    compare_results()
