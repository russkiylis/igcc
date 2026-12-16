#!/usr/bin/env python3
"""Isolated libcpp/files.cc replay of a trusted Debian / Clang 19 ThinLTO build."""
import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import shutil
import tempfile

HERE = Path(__file__).resolve().parent
BASE = "d9ff08dcb1e7999807552399096ddd2bcaabbf1c2a4c6d4b75ce911ee306b169"
NEW = "38a70ac7d90903aab4812ab39fa40a02d7aebd60edd52987ebbe4607c835f737"
PATCH = "e63b261437aaffd356f4b1ac3a4d5611e482b7257d5834c6a80dcf6fb1a21fa4"
COUNTS = "c5a91f937843125bd8e430c3814258edd3aff113cfd029b390eb89a9729f3db6"
METER = "d23f3895d353550b999957606d0abde519eb4a75dc57c90369a9a15aeb0bec35"
ONCE = "1765cde2d89e77807eb9f48b0119ea19e6ebee6687aafedc6d3b90a768e1974c"
ONCE_PATCH = "a2e5006268589048ff904a3f5ef9d3997c53636ac16befb9f1d7ed823378c44c"
MANIFEST = "a975610d8dfbd2a50f56b49ec9ec72bcb67ff18c7ad7b1aee8a5d351c03a26c1"


def require(ok, message):
    if not ok:
        raise ValueError(message)


def cache_state(cache):
    # mtime and ctime catch changes to existing entries as well as replacements.
    def item(path):
        s = path.lstat()
        return path.name, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns
    return hashlib.sha256(repr(sorted(item(p) for p in [cache, *cache.iterdir()])).encode()).hexdigest()


def verify(args, cache, work, root, jobs=1):
    if args[0] != "clang++-19":
        return
    require("-flto=thin" in args and "-fprofile-use="+str(work/"compiler.profdata") in args,
            "expected ThinLTO and the original profile")
    def output(flag):
        require(args.count(flag) == 1, "unexpected "+flag)
        p = Path(args[args.index(flag)+1]).resolve()
        require(p.is_relative_to(root), "output outside isolated directory")
        return p
    target = output("-o")
    if "-c" in args:
        require(output("-MF") == target.with_suffix(".d"), "unexpected dependency output")
        if target.name == "files.o":
            require(args[-3:] == ["../../src/libcpp/files.cc", "-ivfsoverlay",
                                  str(target.parents[1]/"overlay.json")], "expected VFS overlay")
        return
    opts = [flag for a in args if a.startswith("-Wl,") for flag in a.split(",")]
    require("-fuse-ld=lld-19" in args and f"--threads={jobs}" in opts
            and f"--thinlto-jobs={jobs}" in opts
            and opts.count("--thinlto-cache-dir="+str(cache)) == 1
            and "../libcpp/libcpp.a" in args, "unsafe or unexpected link command")


def build(walk, project, work, out, tools, variant, jobs=1):
    require(type(jobs) is int and jobs in walk.JOBS, "expected 1 to 4 LLD workers")
    sha = walk.sha
    require(not out.exists() and not any(out.is_relative_to(p) for p in (project, work))
            and not any(c.isspace() or c == "," for c in str(out)), "need a fresh external output")
    manifest = project/"patches/gcc14-amd64.sha256"
    patch = HERE/(variant+".patch")
    expected, checksum = {"control": (BASE, None), "counts": (COUNTS, METER),
                          "deferred": (NEW, PATCH), "once-list": (ONCE, ONCE_PATCH)}[variant]
    require(sha(manifest) == MANIFEST and (not checksum or sha(patch) == checksum),
            "unexpected release or patch")
    files = ["src/libcpp/files.cc", "compiler.profdata", "optimize.log", "build/libcpp/libcpp.a",
             "build/libcpp/files.o", "build/gcc/checksum-options", "build/gcc/build/genchecksum"]
    files += ["build/gcc/"+exe+suffix for exe in tools for suffix in ("", "-checksum.o", "-checksum.cc")]
    def snapshot():
        return {s: sha(work/s) for s in files} | {"thin-cache": cache_state(work/"thin-cache")}
    require(not (work/"thin-cache").is_symlink(), "expected a local cache directory")
    before = snapshot()
    require(before["src/libcpp/files.cc"] == BASE, "unexpected libcpp revision")
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out.parent, prefix="deferred-") as tmp:
        private = Path(tmp)
        cache, ready = private/"cache", private/"ready"
        cache.mkdir()
        ready.mkdir()
        for item in (work/"thin-cache").glob("llvmcache-*"):
            if not item.is_symlink() and item.is_file():
                shutil.copyfile(item, cache/item.name)
        # load() runs redirect() before each subprocess, with private HOME and TMPDIR.
        original = walk.redirect
        def checked(args, dest, requested=1):
            require(dest == cache and requested == jobs, "wrong cache destination or worker count")
            original(args, dest, requested)
            verify(args, cache, work, private, requested)
        walk.redirect = checked
        recipe = walk.load(project, manifest, private, jobs)
        try:
            for exe in tools:
                stage = private/(exe+"-build")
                recipe.relink(work, stage, ["libcpp/files"], [patch] if checksum else [], exe,
                              release031=True)
                require(sha(stage/"libcpp/files.cc") == expected, "patch mismatch")
                journal = (stage/"build.json").read_text()
                require(sha(stage/exe) == json.loads(journal)[exe][1], "binary hash mismatch")
                (stage/exe).rename(ready/exe)
                (ready/(exe+".json")).write_text(journal.replace(tmp, "$TMP").replace(str(work), "$WORK"))
        finally:
            walk.redirect = original
            require(snapshot() == before, "original build inputs or cache changed")
        meta = dict(jobs=jobs, inputs=before, manifest=MANIFEST, patch=checksum, variant=variant,
                    relink=sha(Path(recipe.__file__)), walk=sha(Path(walk.__file__)),
                    outputs={exe: sha(ready/exe) for exe in tools})
        (ready/"verified.json").write_text(json.dumps(meta, indent=2)+"\n")
        ready.rename(out)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path, help="0.4.0 tree with patches and review/scopes/relink.py")
    parser.add_argument("work", type=Path, help="original 0.4.0 amd64 build")
    parser.add_argument("out", type=Path, help="new directory outside project and build trees")
    parser.add_argument("--walk", type=Path, default=HERE.parent/"walk/build.py")
    variant = parser.add_mutually_exclusive_group()
    parser.set_defaults(variant="deferred")
    variant.add_argument("--control", dest="variant", action="store_const", const="control",
                         help="require bit-identical, unpatched replay")
    variant.add_argument("--counters", dest="variant", action="store_const", const="counts")
    variant.add_argument("--once-list", dest="variant", action="store_const", const="once-list")
    parser.add_argument("--cc1plus-only", action="store_true")
    parser.add_argument("--jobs", type=int, choices=range(1, 5), default=1, help="LLD and ThinLTO workers")
    args = parser.parse_args()
    spec = importlib.util.spec_from_file_location("walk_adapter", args.walk.resolve(strict=True))
    adapter = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(adapter)
    adapter.limit()
    build(adapter, args.project.resolve(strict=True), args.work.resolve(strict=True), args.out.resolve(),
          ["cc1plus"] if args.cc1plus_only else ["cc1plus", "cc1"], args.variant, args.jobs)
