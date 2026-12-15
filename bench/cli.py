#!/usr/bin/env python3
"""Measure short invocations separately, including launcher overhead."""
import argparse
from functools import partial
from pathlib import Path
import tempfile

from common import measure, save, timed

p = argparse.ArgumentParser()
p.add_argument("output")
p.add_argument("--rounds", type=int, default=15)
args = p.parse_args()
trials = []
with tempfile.TemporaryDirectory() as tmp:
    d = Path(tmp)
    (d / "tiny.c").write_text("int main(void) { return 0; }\n")
    for name, command, batch in [
        ("version", ["-dumpfullversion"], 20),
        ("tiny C compile", ["-c", "tiny.c"], 1),
        ("tiny C compile + link", ["tiny.c", "-o", "app"], 1),
    ]:
        def trial(cc):
            return sum(timed(cc, *command, cwd=d) for _ in range(batch)) / batch
        trials.append(measure(name, {"gcc": partial(trial, "gcc"),
                                     "igcc": partial(trial, "igcc")}, args.rounds))
save(args.output, trials)
