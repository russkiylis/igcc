#!/usr/bin/env python3
"""Replay one trusted 0.4.0 ThinLTO build with an isolated GCC macro.cc change."""
import argparse
import importlib.util
import json
from pathlib import Path
import shutil
import sys
import tempfile

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
BASE = "db3ae481611cc8ee44d88aa190e00f1ff5b2287230982a4cb8dcfb98fd970f80"
PACKED = "2306ef87a1a1687556f38e13f46bd68bfdcc0678fe39a6e440aa8d4218709dae"
PATCH = "e23127c7a7ea29176121a063be32e5bff528e0f198b3db9d8141b35f09a3fae5"
SIZED = "5a036d545ffa175e3814ebe5cc2b492d50df0d7f869eac4ecf85a96a71feabc8"
SIZED_PATCH = "99aa700c775f2c4faffa19971c0a3d0ec388743393a31c4ec984b2389a9af789"
FUSED = "fc8cd0d7aa592034b045eeaa4316d9bde1c232b94a19f1d1b0b41df3f294fd60"
FUSED_PATCH = "f5429372c5cc31b93b3cf9cfc77474e340e9063a50a0831f13b988ce34c0ce00"
VARIANTS = {"control": (BASE, None), "packed": (PACKED, PATCH),
            "sized": (SIZED, SIZED_PATCH), "fused": (FUSED, FUSED_PATCH)}
MANIFEST = "a975610d8dfbd2a50f56b49ec9ec72bcb67ff18c7ad7b1aee8a5d351c03a26c1"


def load(name):
    spec = importlib.util.spec_from_file_location(name+"_build", HERE.parent/name/"build.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def verify(inc, cmd, cache, work, private, jobs):
    inc.verify(cmd, cache, work, private, jobs)
    if cmd[0] == "clang++-19" and "-c" in cmd:
        obj = Path(cmd[cmd.index("-o")+1])
        if obj.name == "macro.o":
            inc.require(cmd[-3:] == ["../../src/libcpp/macro.cc", "-ivfsoverlay",
                                     str(obj.parents[1]/"overlay.json")], "unexpected macro VFS command")
        else:
            inc.require(obj.name in ("cc1-checksum.o", "cc1plus-checksum.o"),
                        "unexpected compilation")


def build(project, work, out, jobs, variant, tools):
    inc, walk = load("includes"), load("walk")
    require, sha = inc.require, walk.sha
    require(type(jobs) is int and jobs in walk.JOBS, "expected 1 to 4 LLD workers")
    require(not out.exists() and not any(out.is_relative_to(d) for d in (project, work))
            and not any(c.isspace() or c == "," for c in str(out)), "need a new external output")
    manifest = project/"patches/gcc14-amd64.sha256"
    expected, checksum = VARIANTS[variant]
    patch = HERE/(variant+".patch")
    require(sha(manifest) == MANIFEST and (not checksum or sha(patch) == checksum),
            "unexpected release or patch")
    files = ["src/libcpp/macro.cc", "compiler.profdata", "optimize.log", "build/libcpp/libcpp.a",
             "build/libcpp/macro.o", "build/gcc/checksum-options", "build/gcc/build/genchecksum"]
    files += ["build/gcc/"+exe+suffix for exe in tools for suffix in ("", "-checksum.o", "-checksum.cc")]
    cache = work/"thin-cache"
    require(cache.is_dir() and not cache.is_symlink(), "expected a local cache directory")

    def snapshot():
        return {s: sha(work/s) for s in files} | {"thin-cache": inc.cache_state(cache)}

    walk.limit()
    before = snapshot()
    require(before["src/libcpp/macro.cc"] == BASE, "unexpected macro.cc revision")
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="macro-", dir=out.parent) as td:
        private = Path(td)
        ready = private/"ready"
        ready.mkdir()
        dest = private/"cache"
        dest.mkdir()
        for item in cache.glob("llvmcache-*"):
            if not item.is_symlink() and item.is_file():
                shutil.copyfile(item, dest/item.name)
        redirect = walk.redirect

        def checked(cmd, target, requested=1):
            require(target == dest and requested == jobs, "unexpected cache destination or workers")
            redirect(cmd, target, requested)
            verify(inc, cmd, target, work, private, requested)

        walk.redirect = checked
        recipe = walk.load(project, manifest, private, jobs)
        require(recipe.ARCHIVES.get("libcpp/macro") == "../libcpp/libcpp.a", "missing macro recipe")
        try:
            for exe in tools:
                stage = private/(exe+"-build")
                recipe.relink(work, stage, ["libcpp/macro"], [patch] if checksum else [], exe,
                              release031=True)
                require(sha(stage/"libcpp/macro.cc") == expected, "patch mismatch")
                journal = (stage/"build.json").read_text()
                require(sha(stage/exe) == json.loads(journal)[exe][1], "binary hash mismatch")
                (stage/exe).rename(ready/exe)
                (ready/(exe+".json")).write_text(journal.replace(td, "$TMP").replace(str(work), "$WORK"))
        finally:
            walk.redirect = redirect
            require(snapshot() == before, "original build inputs or cache changed")
        meta = dict(jobs=jobs, inputs=before, manifest=MANIFEST, patch=checksum,
                    variant=variant,
                    recipe=sha(Path(recipe.__file__)), walk=sha(Path(walk.__file__)),
                    includes=sha(Path(inc.__file__)), adapter=sha(Path(__file__)),
                    outputs={exe: sha(ready/exe) for exe in tools})
        (ready/"verified.json").write_text(json.dumps(meta, indent=2)+"\n")
        ready.rename(out)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path)
    parser.add_argument("work", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--jobs", type=int, choices=range(1, 5), default=1)
    variant = parser.add_mutually_exclusive_group()
    parser.set_defaults(variant="packed")
    variant.add_argument("--control", dest="variant", action="store_const", const="control",
                         help="require a bit-identical unpatched replay")
    variant.add_argument("--sized", dest="variant", action="store_const", const="sized",
                         help="only correct the element count in XNEWVEC")
    variant.add_argument("--fused", dest="variant", action="store_const", const="fused",
                         help="only combine the tracked cursor with its macro context")
    parser.add_argument("--with-cc1", action="store_true", help="also build the C frontend")
    args = parser.parse_args()
    build(args.project.resolve(strict=True), args.work.resolve(strict=True), args.out.resolve(),
          args.jobs, args.variant, ["cc1plus", "cc1"] if args.with_cc1 else ["cc1plus"])
