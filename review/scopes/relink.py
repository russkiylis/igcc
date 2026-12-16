#!/usr/bin/env python3
"""Relink one C++ frontend from a trusted Clang build. No changes to its original inputs."""
from argparse import ArgumentParser
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import time

LOOKUP = "cp/name-lookup"
BASE = "015765a0a3816df162644394697bb3799e2a4156a6ca80fc88be0e53369ee9b3"


def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def only(lines, match):
    result = [line for line in lines if match(line)]
    if len(result) != 1:
        raise ValueError(f"Expected one command, got {len(result)}")
    return result[0]


def relink(work, out, files, patches):
    # Source and log must be from a trusted local tools/build-gcc run.
    gcc = work / "build/gcc"
    src = work / "src/gcc"
    if sha(src / (LOOKUP + ".cc")) != BASE:
        raise ValueError("Expected Debian gcc-14-source 14.2.0-19 before the scope patch")
    lines = (work / "optimize.log").read_text(errors="replace").replace("\\\n", " ").splitlines()
    link = only(lines, lambda s: s.startswith("/usr/bin/time -v clang++-19 ") and
                " -o cc1plus " in s)
    profile = re.search(r"-fprofile-use=(\S+)/compiler\.profdata\b", link)
    if not profile or "--thinlto-cache-dir=" not in link:
        raise ValueError("Expected a PGO + ThinLTO build")
    old = profile[1]
    env = dict(PATH="/usr/bin:/bin", LC_ALL="C", HOME=os.environ["HOME"])
    out.mkdir(parents=True, exist_ok=False)
    overlay = {"version": 0, "use-external-names": False, "roots": []}
    journal = {"patches": [], "changed": {}, "commands": [], "profile": sha(work/"compiler.profdata")}
    for stem in files:
        if not re.fullmatch(r"cp/[a-z][a-z0-9_-]*", stem):
            raise ValueError(f"Only direct C++ frontend objects supported, got {stem}")
        name = stem + ".cc"
        alt = out / "gcc" / name
        alt.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src / name, alt)
        overlay["roots"].append({"type": "file", "name": str(src / name),
                                 "external-contents": str(alt)})
    for path in patches:
        subprocess.run(["patch", "--batch", "--forward", "--fuzz=0", "-p1", "-i", path],
                       check=True, cwd=out, env=env)
        journal["patches"].append([path.name, sha(path)])
    vfs = out / "overlay.json"
    vfs.write_text(json.dumps(overlay))
    unique = {}

    def run(args, stdout=None):
        start = time.monotonic()
        print(args[0], args[args.index("-o")+1] if "-o" in args else "", flush=True)
        subprocess.run(args, cwd=gcc, env=env, stdout=stdout, check=True)
        journal["commands"].append({"args": args, "seconds": round(time.monotonic()-start, 3)})

    def compile_object(stem, generated=False):
        name = stem + ".o"
        line = only(lines, lambda s: s.startswith("clang++-19 ") and " -o "+name+" " in s)
        cmd = shlex.split(line.replace(old+"/", str(work)+"/"))
        obj = out / name
        obj.parent.mkdir(exist_ok=True, parents=True)
        cmd[cmd.index("-o")+1] = str(obj)
        cmd[cmd.index("-MF")+1] = str(obj.with_suffix(".d"))
        if generated:
            if cmd[-1] != "cc1plus-checksum.cc":
                raise ValueError(cmd[-1])
            cmd[-1] = str(out / cmd[-1])
        else:
            if cmd[-1] != "../../src/gcc/"+stem+".cc":
                raise ValueError(cmd[-1])
            cmd += ["-ivfsoverlay", str(vfs)]
        run(cmd)
        unique[name] = str(obj)
        journal["changed"][name] = [sha(gcc/name), sha(obj)]
        if not generated:
            different = sha(src/(stem+".cc")) != sha(out/"gcc"/(stem+".cc"))
            if different != (sha(gcc/name) != sha(obj)):
                raise ValueError("Source/object change inconsistent for "+name)

    for stem in files:
        compile_object(stem)
    checksum = only(lines, lambda s: "build/genchecksum cp/cp-lang.o " in s)
    checksum = checksum[checksum.index("build/genchecksum "):].split(">", 1)[0]
    args = shlex.split(checksum)
    if args[-1] != "checksum-options" or not set(unique).issubset(args):
        raise ValueError("Unexpected checksum recipe")
    with (out/"cc1plus-checksum.cc").open("wb") as handle:
        run([unique.get(a, a) for a in args], stdout=handle)
    compile_object("cc1plus-checksum", generated=True)
    args = shlex.split(link.replace(old+"/", str(work)+"/"))[2:]
    if args[0] != "clang++-19" or not set(unique).issubset(args):
        raise ValueError("Unexpected link recipe")
    args[args.index("-o")+1] = str(out / "cc1plus")
    run([unique.get(a, a) for a in args])
    journal["cc1plus"] = [sha(gcc/"cc1plus"), sha(out/"cc1plus")]
    journal["checksum"] = [(root/"cc1plus-checksum.cc").read_text().splitlines()[-1]
                           for root in (gcc, out)]
    for k in ("cc1plus", "checksum"):
        if bool(patches) != (journal[k][0] != journal[k][1]):
            raise ValueError(f"Unexpected {k}: {journal[k]}")
    print("cc1plus", journal["cc1plus"])
    (out/"build.json").write_text(json.dumps(journal, indent=2) + "\n")


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("work", type=Path, help="trusted local copy of a complete Clang PGO build")
    p.add_argument("out", type=Path, help="fresh compiler directory")
    p.add_argument("patch", nargs="*", type=Path)
    p.add_argument("--stem", action="append", help="path under gcc without .cc, e.g. cp/pt")
    args = p.parse_args()
    relink(args.work.resolve(), args.out.resolve(), args.stem or [LOOKUP],
           [f.resolve() for f in args.patch])
