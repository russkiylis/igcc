#!/usr/bin/python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Shared interface to the packaged benchmark and the CMake build session."""
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
if not (ROOT/"main.py").is_file():
    sys.path.append(str(ROOT.parent/"lab"))


def run():
    if sys.argv[1:2] in (["build"], ["edit"]):
        import session
        return session.main(sys.argv[2:], edit=sys.argv[1] == "edit")
    if sys.argv[1:] in ([], ["--help"], ["-h"]):
        print("""usage: igcc-lab {scan,bench,demo,build,edit} ...
       igcc-lab --version

  scan    find repeated headers in a compilation database
  bench   time one group in an isolated directory
  demo    check six small C++ files without a project
  build   build an opted-in CMake/Ninja project with shared parsing
  edit    keep parsers for groups and individual files until q or EOF

Use igcc-lab COMMAND --help for command options.""")
        return 0
    import main
    from session import VERSION
    main.VERSION = VERSION
    return main.main()


if __name__ == "__main__":
    try:
        sys.exit(run())
    except (OSError, TimeoutError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
        print(f"igcc-lab: {exc}", file=sys.stderr)
        sys.exit(2)
