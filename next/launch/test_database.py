#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Check that the optimized command split agrees with POSIX shlex for the archived Qt database."""
import json
import lzma
from pathlib import Path
import shlex
from time import monotonic_ns

from routes import need, split_command

PATH = Path(__file__).resolve().parents[2]/"releases/0.4.0/github/plans/real-gcc/compile_commands.json.xz"


def check():
    texts = [r["command"] for r in json.loads(lzma.decompress(PATH.read_bytes()))]
    need(len(texts) == 8691, "Qt database")
    t = monotonic_ns()
    fast = [split_command(x) for x in texts]
    t1 = monotonic_ns()
    reference = [shlex.split(x) for x in texts]
    t2 = monotonic_ns()
    need(fast == reference, "argument drift")
    print(len(fast), "identical commands,", sum(map(len, fast)), "arguments",
          round((t2-t1)/1e9, 3), "s with shlex,", round((t1-t)/1e9, 3), "s with fast split")


if __name__ == "__main__":
    check()
