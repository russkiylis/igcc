#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Native Qt feature edits with fresh controls. Supply a new private output directory."""
from argparse import ArgumentParser
from contextlib import chdir
from pathlib import Path

from native import Test, measure, options, prepare, report, save, seed


def run(a):
    prepare(a)
    with chdir(a.work):
        test = Test(a)
        passes = []
        for i, sources in enumerate((test.files, test.files[::-1])):
            bank = Path("bank"+str(i))
            state = seed(test, bank, sources)
            passes.append(measure(test, bank, state, sources, bool(i)))
        save(Path("report.json"), report("run", test.manifest, passes))


if __name__ == "__main__":
    run(options(ArgumentParser(description=__doc__)))
