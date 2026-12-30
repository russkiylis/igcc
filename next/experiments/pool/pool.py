#!/usr/bin/python3 -IB
# SPDX-License-Identifier: GPL-3.0-or-later
"""Keep extra C++ parsers between edits, without increasing Ninja parallelism."""
from pathlib import Path
import subprocess
import sys

LIB = Path("/usr/lib/igcc-lab")
VERSION = "0.5.1~lab5"


def extend(editor, count):
    """Adapt only the resident slots. The installed scheduler owns all requests."""
    if type(count) is not int or not 0 <= count <= 8:
        raise ValueError("expected between 0 and 8 extra parsers")

    class Pool(editor.Slots):
        def __init__(self, root, jobs, engine, *, overlap=False):
            super().__init__(root, jobs, engine, overlap=overlap)
            self.build_jobs = jobs
            self.where = root, engine

        def begin(self):
            # The session calls begin() before any worker for the next build.
            # Preserve the initial clean-build policy, including --keep.
            super().begin()
            if self.rounds == 2:
                root, engine = self.where
                # The optional --keep slot has index build_jobs.
                for i in range(self.build_jobs + 1, self.build_jobs + 1 + count):
                    self.all.append(editor.Lane(root, i, engine))
            # A header invalidation still has the original budget for setting
            # up new individual parses. Jobs and overlap use the original -j.
            self.remaining = self.build_jobs

    return Pool


def run(lib, argv):
    if not argv or argv[0] in ("--help", "-h"):
        print("Usage: python3 -IB pool.py EXTRA BUILD_DIR [igcc-lab edit options]\n"
              "EXTRA is 0 to 8 additional idle parser slots after the first build.\n"
              "This can increase RAM use. For passthrough options run with 0 --help.")
        return 0
    if argv[0] not in tuple("012345678"):
        raise ValueError("EXTRA must be an integer from 0 through 8")
    if not (lib/"session.py").is_file():
        raise ValueError("install igcc-lab "+VERSION+" first")
    sys.path.insert(0, str(lib))
    import session
    import editor
    if (session.VERSION != VERSION or
            any(Path(m.__file__).parent != lib for m in (session, editor))):
        raise ValueError("this experiment requires the packaged "+VERSION+" runtime")
    previous = editor.Slots
    try:
        editor.Slots = extend(editor, int(argv[0]))
        return session.main(argv[1:], edit=True)
    finally:
        editor.Slots = previous


if __name__ == "__main__":
    try:
        sys.exit(run(LIB, sys.argv[1:]))
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
        print(f"igcc-pool: {exc}", file=sys.stderr)
        sys.exit(2)
