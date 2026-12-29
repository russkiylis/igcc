#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Test driver for a private lab4 tree."""
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parent))
from edit_subfolders import run

if __name__=="__main__":
    sys.exit(run(Path(sys.argv[1]),sys.argv[2:]))
