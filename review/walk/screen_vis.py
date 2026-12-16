#!/usr/bin/env python3
"""Use the unchanged scope screen with an independently verified amd64 QCustomPlot reference."""
from argparse import ArgumentParser
from functools import partial
import gzip
from hashlib import sha256
import json
from pathlib import Path
import sys
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
SCOPES = HERE.parent/"scopes"
sys.path.insert(0, str(SCOPES))
import screen
import verify

ARM_STDERR = "8ff9c570d5b817390ddffe1501414f79c8b297959dfa36cf0bd022cfc2ceeab2"
PC_STDERR = "a1122d20d21a7be32dccdc98e093e202612d841bf623afe3d8f3438f26821d27"


def expected_warnings():
    with gzip.open(SCOPES/"data/qcustomplot.stderr.gz", "rb") as f:
        arm = f.read()
    verify.require(sha256(arm).hexdigest() == ARM_STDERR, "unexpected original warning text")
    amd64 = arm.replace(b"/var/tmp/igcc-review.OavvYVnw", b"/work/vis042")
    amd64 = amd64.replace(b"aarch64-linux-gnu", b"x86_64-linux-gnu")
    verify.require(sha256(amd64).hexdigest() == PC_STDERR, "unexpected amd64 warning text")
    return {("qcustomplot", "syntax"): amd64}


def decide(candidate, same):
    # Bind the inputs as well as the reference text. Do not edit either series.
    baseline = json.loads((HERE/"data/ryzen040-counts.json").read_text())
    inputs = {row["name"]: row for row in verify.read("syntax")["trials"]}
    for row in inputs.values():
        row["flags"] = [v.replace("aarch64-linux-gnu", "x86_64-linux-gnu") for v in row["flags"]]
    for series in (candidate, same):
        verify.require(series["machine"] == "x86_64" and series["rounds"] == 4
                       and len(series["trials"]) == 4, "expected 4 x 4 on amd64")
        verify.require(series["driver_sha256"] == baseline["driver"]
                       and series["frontends"][series["labels"][0]] == baseline["original"],
                       "wrong driver or native040 base")
    expected = {(name, "syntax") for name in verify.PROJECTS}
    checked = partial(verify.check_measurements, inputs=inputs, expected_stderr=expected_warnings())
    # Only supply the existing checker's optional reference parameters.
    # Preserve the ordering, summary, calibration, threshold and result rules.
    with patch.object(screen, "check_measurements", checked):
        return screen.screen(candidate, expected, reference=same)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("series", type=Path)
    p.add_argument("--aa", type=Path, required=True)
    args = p.parse_args()
    result = decide(json.loads(args.series.read_text()), json.loads(args.aa.read_text()))
    print(json.dumps(result, indent=2))
    raise SystemExit(0 if result["advance"] else 3)
