#!/usr/bin/env python3
"""Relink one GCC frontend from a trusted Clang build. No changes to its original inputs."""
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
RELEASE_031 = "f644f413d4d7a85b3050b1ced8e1adead603c6a970cfc314f894db778acd9325"
ARCHIVES = {"input": "libcommon.a", "tree": "libbackend.a", "bitmap": "libbackend.a",
            "ggc-page": "libbackend.a", "ggc-common": "libbackend.a",
            "aarch64": "libbackend.a", "attribs": "libbackend.a"}
SOURCES = {"aarch64": "gcc/config/aarch64/aarch64.cc"}
LIBCPP = "../libcpp/libcpp.a"
for member in ("pch", "lex", "files", "macro", "identifiers"):
    ARCHIVES["libcpp/" + member] = LIBCPP


def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def only(lines, match):
    result = [line for line in lines if match(line)]
    if len(result) != 1:
        raise ValueError(f"Expected one command, got {len(result)}")
    return result[0]


def relink(work, out, files, patches, exe="cc1plus", *, review=False, release031=False, rc1=False):
    # Source and log must be from a trusted local tools/build-gcc run.
    gcc = work / "build/gcc"
    src = work / "src/gcc"
    if sum([review, release031, rc1]) > 1:
        raise ValueError("Select one verified source tree")
    if sha(src / (LOOKUP + ".cc")) != (RELEASE_031 if release031 or rc1 else BASE):
        raise ValueError("Unexpected Debian GCC 14.2.0-19 name lookup source")
    if release031 or rc1:
        repo = Path(__file__).resolve().parents[2]
        targets = repo / "patches/gcc14.sha256"
        hashes = {p: h for h,p in (line.split() for line in targets.read_text().splitlines())}
        if rc1:
            import runpy
            hashes.update(runpy.run_path(str(repo/"review/candidate/stage.py"))["DIGESTS"])
        for filename, expected in hashes.items():
            if sha(work / "src" / filename) != expected:
                raise ValueError("GCC patch set mismatch: " + filename)
    lines = (work / "optimize.log").read_text(errors="replace").replace("\\\n", " ").splitlines()
    # Parallel make can interleave a Clang diagnostic's line-number gutter
    # with the beginning of an otherwise complete compile command. Remove
    # only this exact prefix. The command and source checks still apply.
    lines = [re.sub(r"^\s*\d+ \| (?=clang\+\+-19 )", "", s) for s in lines]
    language = {"cc1": "c/c-lang.o", "cc1plus": "cp/cp-lang.o"}[exe]
    link = only(lines, lambda s: s.startswith("/usr/bin/time -v clang++-19 ") and
                " -o "+exe+" " in s)
    profile = re.search(r"-fprofile-use=(\S+)/compiler\.profdata\b", link)
    if review:
        checking = (work/"review.ok").read_text().strip()
        if checking not in ("yes", "release") or profile or "-flto" in link or "-fuse-ld=lld-19" not in link:
            raise ValueError("Expected a review build without PGO or LTO")
        old = str(work)
    else:
        if not profile or "--thinlto-cache-dir=" not in link:
            raise ValueError("Expected a PGO + ThinLTO build")
        old = profile[1]
    env = dict(PATH="/usr/bin:/bin", LC_ALL="C", HOME=os.environ["HOME"])
    out.mkdir(parents=True, exist_ok=False)
    overlay = {"version": 0, "use-external-names": False, "roots": []}
    journal = {"patches": [], "changed": {}, "commands": [],
               "profile": None if review else sha(work/"compiler.profdata")}
    if review:
        journal["review_checking"] = checking
    if len(set(files)) != len(files):
        raise ValueError("Duplicate GCC source")
    for stem in files:
        if not re.fullmatch(r"(?:cp|c|c-family)/[a-z][a-z0-9_-]*", stem) and stem not in ARCHIVES:
            raise ValueError(f"Missing object recipe for {stem}")
        name = SOURCES.get(stem, (stem if stem.startswith("libcpp/") else "gcc/"+stem) + ".cc")
        alt = out / name
        alt.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(work / "src" / name, alt)
        overlay["roots"].append({"type": "file", "name": str(work / "src" / name),
                                 "external-contents": str(alt)})
    for path in patches:
        subprocess.run(["patch", "--batch", "--forward", "--fuzz=0", "-p1", "-i", path],
                       check=True, cwd=out, env=env)
        journal["patches"].append([path.name, sha(path)])
    vfs = out / "overlay.json"
    vfs.write_text(json.dumps(overlay))
    unique = {}

    def run(args, stdout=None, *, cwd=gcc):
        start = time.monotonic()
        print(args[0], args[args.index("-o")+1] if "-o" in args else "", flush=True)
        subprocess.run(args, cwd=cwd, env=env, stdout=stdout, check=True)
        entry = {"args": args, "seconds": round(time.monotonic()-start, 3)}
        if cwd != gcc:
            entry["cwd"] = str(cwd)
        journal["commands"].append(entry)

    def compile_object(stem, generated=False):
        name = stem + ".o"
        cpp = ARCHIVES.get(stem) == LIBCPP
        directory = gcc.parent/"libcpp" if cpp else gcc
        target = Path(name).name if cpp else name
        source_name = SOURCES.get(stem, (stem if cpp else "gcc/"+stem) + ".cc")
        line = only(lines, lambda s: s.startswith("clang++-19 ") and " -o "+target+" " in s
                    and (not cpp or s.endswith(" ../../src/"+source_name)))
        cmd = shlex.split(line.replace(old+"/", str(work)+"/"))
        obj = out / name
        obj.parent.mkdir(exist_ok=True, parents=True)
        cmd[cmd.index("-o")+1] = str(obj)
        cmd[cmd.index("-MF")+1] = str(obj.with_suffix(".d"))
        if generated:
            if cmd[-1] != exe+"-checksum.cc":
                raise ValueError(cmd[-1])
            cmd[-1] = str(out / cmd[-1])
        else:
            if (cmd[-1] != "../../src/"+source_name or
                    not (directory/cmd[-1]).samefile(work/"src"/source_name)):
                raise ValueError(cmd[-1])
            cmd += ["-ivfsoverlay", str(vfs)]
        run(cmd, cwd=directory)
        unique[name] = str(obj)
        journal["changed"][name] = [sha(directory/target), sha(obj)]
        if not generated:
            different = sha(work/"src"/source_name) != sha(out/source_name)
            if different != (sha(directory/target) != sha(obj)):
                raise ValueError("Source/object change inconsistent for "+name)

    for stem in files:
        compile_object(stem)
    # The PCH checksum is computed over complete archives. Substitute a private
    # archive in BOTH invocations, never replace an object in the build tree.
    for archive in sorted({ARCHIVES[s] for s in files if s in ARCHIVES}):
        names = [s+".o" for s in files if ARCHIVES.get(s) == archive]
        members = subprocess.check_output(["llvm-ar-19", "t", archive], text=True,
                                          cwd=gcc, env=env).splitlines()
        if any(members.count(Path(n).name) != 1 for n in names):
            raise ValueError(f"unexpected members in {archive}")
        target = out/Path(archive).name
        shutil.copyfile(gcc/archive, target)
        run(["llvm-ar-19", "rcsD", str(target), *[unique.pop(n) for n in names]])
        digests = [sha(gcc/archive), sha(target)]
        journal["changed"][archive] = digests
        changed = any(len(set(journal["changed"][n])) == 2 for n in names)
        if changed != (digests[0] != digests[1]):
            raise ValueError(f"unexpected archive identity for {archive}")
        unique[archive] = str(target)
    checksum = only(lines, lambda s: "build/genchecksum "+language+" " in s)
    checksum = checksum[checksum.index("build/genchecksum "):].split(">", 1)[0]
    args = shlex.split(checksum)
    if args[-1] != "checksum-options" or not set(unique).issubset(args):
        raise ValueError("Unexpected checksum recipe")
    with (out/(exe+"-checksum.cc")).open("wb") as handle:
        run([unique.get(a, a) for a in args], stdout=handle)
    compile_object(exe+"-checksum", generated=True)
    args = shlex.split(link.replace(old+"/", str(work)+"/"))[2:]
    if args[0] != "clang++-19" or not set(unique).issubset(args):
        raise ValueError("Unexpected link recipe")
    args[args.index("-o")+1] = str(out / exe)
    if any(stem in ARCHIVES for stem in files):
        # ThinLTO identifies an archive member by its archive path. Recreate
        # relative input names without touching the original files or cwd.
        cwd = out/"link"/"gcc"
        cwd.mkdir(parents=True)
        for arg in set(args):
            if not arg.endswith((".a", ".o")):
                continue
            dest = (cwd/arg).absolute()
            if not dest.resolve().is_relative_to(out/"link"):
                raise ValueError(f"unexpected link input {arg}")
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.symlink_to(Path(unique.get(arg, gcc/arg)).resolve(strict=True))
        run(args, cwd=cwd)
    else:
        run([unique.get(a, a) for a in args])
    journal[exe] = [sha(gcc/exe), sha(out/exe)]
    journal["checksum"] = [(root/(exe+"-checksum.cc")).read_text().splitlines()[-1]
                           for root in (gcc, out)]
    for k in (exe, "checksum"):
        if bool(patches) != (journal[k][0] != journal[k][1]):
            raise ValueError(f"Unexpected {k}: {journal[k]}")
    print(exe, journal[exe])
    (out/"build.json").write_text(json.dumps(journal, indent=2) + "\n")


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("work", type=Path, help="trusted local copy of a complete Clang PGO build")
    p.add_argument("out", type=Path, help="fresh compiler directory")
    p.add_argument("patch", nargs="*", type=Path)
    p.add_argument("--stem", action="append", help="e.g. cp/pt, input, tree or libcpp/pch (without .cc)")
    p.add_argument("--exe", choices=("cc1", "cc1plus"), default="cc1plus")
    p.add_argument("--review", action="store_true", help="use an unprofiled tools/build-gcc review build")
    p.add_argument("--release031", action="store_true", help="verify the already patched 0.3.1 base")
    p.add_argument("--rc1", action="store_true", help="verify the amd64 0.3.2~rc1 base")
    args = p.parse_args()
    files = args.stem or (["input"] if args.exe == "cc1" else [LOOKUP])
    relink(args.work.resolve(), args.out.resolve(), files,
           [f.resolve() for f in args.patch], args.exe, review=args.review, release031=args.release031, rc1=args.rc1)
