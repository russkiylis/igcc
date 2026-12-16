#!/usr/bin/env python3
"""Supplemental GCC groups checked after freezing the 0.2.2-1 source archive."""
from collections import Counter
import hashlib
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "tests"))
import compare_runs  # noqa: E402
import selected  # noqa: E402

# These groups are kept separate from the original 12 groups and reports.
EXTRA = {
    "c-vect": ("gcc", "vect.exp", "complex.exp"),
    "c-ubsan": ("gcc", "ubsan.exp"),
    "cxx-ubsan": ("g++", "ubsan.exp"),
    "aarch64-neon": ("gcc", "advsimd-intrinsics.exp"),
    "aarch64": ("gcc", "aarch64.exp"),
    "c-tree-ssa": ("gcc", "tree-ssa.exp"),
    "cxx-gomp": ("g++", "gomp.exp"),
    "c-gomp": ("gcc", "gomp.exp"),
    "c-builtins": ("gcc", "builtins.exp"),
    "cxx-vect": ("g++", "vect.exp"),
    "c-ipa": ("gcc", "ipa.exp"),
    "aarch64-simd": ("gcc", "simd.exp"),
    "aarch64-abi": ("gcc", "aapcs64.exp"),
    # The partial atomic.exp run is deliberately excluded from both sides.
}


def verify(directory):
    baseline = compare_runs.load_records(directory / "debian.tsv.gz")
    tested = compare_runs.load_records(directory / "igcc.tsv.gz")
    total = Counter()
    mismatches = 0
    for name, args in EXTRA.items():
        left, right = baseline[name], tested[name]
        counts = Counter()
        for key, n in right.items():
            counts[key.partition(b":")[0].decode("ascii")] += n
        if not counts["PASS"]:
            raise ValueError(f"missing PASS in {name}")
        total.update(counts)
        digest = hashlib.sha256(b"".join(line + b"\n" for line in sorted(right.elements())))
        print(name, *args)
        print(digest.hexdigest(), " ".join(f"{k}={v}" for k, v in sorted(counts.items())))
        for item in sorted(right):
            if item.startswith((b"FAIL:", b"XPASS:", b"ERROR:", b"UNRESOLVED:")):
                print(f"{right[item]}x", item.decode(errors="replace").rstrip())
        if left != right:
            mismatches += 1
            for label, delta in (("only Debian", left - right), ("only igcc", right - left)):
                for item, n in sorted(delta.items()):
                    print(label, n, item.decode(errors="replace").rstrip())
    print("Combined counts within the supplementary run only")
    print(sum(total.values()), " ".join(f"{k}={v}" for k, v in sorted(total.items())))
    if mismatches:
        raise SystemExit(f"Different outcomes in {mismatches} groups")
    print(f"Identical per-test outcomes including multiplicities in {len(EXTRA)} groups")


if __name__ == "__main__":
    # Reuse the primary runners in this process only, with this release's group list.
    selected.GROUPS = EXTRA
    compare_runs.GROUPS = EXTRA
    action = sys.argv.pop(1) if len(sys.argv) > 1 else "verify"
    if action == "run":
        selected.main()
    elif action == "compare":
        compare_runs.main()
    elif action == "verify" and len(sys.argv) <= 2:
        verify(Path(sys.argv[1]) if len(sys.argv) == 2 else HERE / "records")
    else:
        raise SystemExit("usage: extra_tests.py run ... | compare ... | verify [DIRECTORY]")
