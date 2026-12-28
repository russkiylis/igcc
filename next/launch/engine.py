#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Do not reuse a process when date, time or per-file timestamp macros are evaluated."""
from argparse import ArgumentParser
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent/"experiments/qml"))
import patch


def generate(source, output, base=None):
    with TemporaryDirectory() as tmp:
        dest = Path(tmp)
        patch.transform(source, dest, base)
        for src in sorted(dest.glob("*.cc")):
            data = src.read_text()
            if src.name == "macro.cc":
                for label in ("BT_TIMESTAMP", "BT_TIME"):
                    marker = "    case "+label+":\n"
                    data = patch.generate.change(data, marker, marker+r"""      if (getenv ("IGCC_EXPERIMENT_CUT"))
        {
          fputs ("igcc-resume: time-dependent macro\n", stderr);
          fflush (stderr);
          _exit (125);
        }
""")
            with (output/src.name).open("x") as stream:
                stream.write(data)


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("source", type=Path)
    cli.add_argument("base", type=Path)
    cli.add_argument("output", type=Path)
    args = cli.parse_args()
    generate(args.source, args.output, args.base)
