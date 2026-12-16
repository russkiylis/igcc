#!/usr/bin/env python3
"""Check a Ninja scale plan on Debian before spending time on a large build."""
from argparse import ArgumentParser
import os
from pathlib import Path
import shlex
import sys
import tempfile
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"edit"))
from run import Build, Project, run
from reuse import MODES
from verify import require


def inspect(text, units, mode, shell_limit):
    lines = text.splitlines()
    require(len(lines) == units+1, "unexpected number of commands")
    for line in lines[:-1]:
        argv = shlex.split(line)
        require({"-c", "-MF", "-MD"} <= set(argv) and "-MMD" not in argv, "missing full dependency flags")
        require(not any(s.startswith("@") for s in argv), "response file during compilation")
        require(("depend_mode=true" in argv) == (mode == "gcc-cache"), "unexpected cache launcher")
        require(("/usr/bin/ig++" if mode == "igcc" else "/usr/bin/g++") in argv, "unexpected driver")
    link = lines[-1]
    length = len(os.fsencode(link))+1
    require("-fuse-ld=mold" in link, "missing mold in link command")
    require(length <= shell_limit, f"link line too long for a single shell argument ({length} bytes)")
    return length, any(arg.startswith("@") for arg in shlex.split(link))


def preflight(units):
    with tempfile.TemporaryDirectory(prefix="igcc-scale-plan-") as work:
        root = Path(work)
        case = Project(root/"source", "scale", units)
        case.create()
        spec = SimpleNamespace(config="Debug", jobs=1, linker="mold", batch=4)
        for mode in MODES:
            build = Build(root, case, mode, spec, None)
            commands = run("ninja", "-t", "commands", "edit", read=True, env=build.env, cwd=build.out)
            length, response = inspect(commands, units, mode, 32*os.sysconf("SC_PAGE_SIZE"))
            print(mode, units, "compile commands, link bytes", length, "response file", response)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--units", type=int, default=9000)
    args = parser.parse_args()
    try:
        require(sys.platform == "linux", "use this preflight with the target Linux CMake and Ninja")
        preflight(args.units)
    except (OSError, RuntimeError, ValueError) as exc:
        print(exc, file=sys.stderr)
        sys.exit(1)
