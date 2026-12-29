#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Use the same pinned Git blobs and Qt include settings as the strict guard test."""
from argparse import ArgumentParser
from pathlib import Path
import sys
from unittest.mock import patch

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/"guarded"))
import qt_inputs as qt

SOURCE="ae69e80764f2af7200ac4a2eca26201ebff6198a92d0139234eae91106126c27"
PANE=("qquickframe","qquickpage","qquickscrollview","qquicktoolbar")
CONTAINER=("qquickmenubar","qquicksplitview","qquickswipeview","qquicktabbar")
UNITS=PANE+CONTAINER


def selection():
    # Scope the extra file list to one extraction or CMake-equivalent setup.
    return patch.multiple(qt,SOURCE=SOURCE,UNITS=UNITS,CPP={k+".cpp" for k in UNITS})


if __name__=="__main__":
    p=ArgumentParser(description=__doc__)
    p.add_argument("git",type=Path)
    p.add_argument("output",type=Path)
    args=p.parse_args()
    with selection():
        qt.stage(args.git,args.output)
