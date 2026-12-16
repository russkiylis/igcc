#!/usr/bin/env python3
"""Replay the trusted Clang build into a fresh cc1plus with a private ThinLTO cache."""
import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import re
import resource
import shutil
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
JOBS = range(1, 5)
BASE = {
    "src/gcc/tree.cc": "c7e2d091cf2a0f9a002d41311fd01491e41b3b910797cf7d9694b761a4924721",
    "src/gcc/cp/pt.cc": "a878c9669f6b4d2f9b29e240dfcb93925337c0a93ad97603ac97730640d4f770",
    "src/gcc/cp/tree.cc": "770267802d544ff9c32a2acbf552a59216be6b53a0600ffd2cae5eabc9c0f9dd",
}
VIS = {
    "src/gcc/cp/decl2.cc": "c3a7b3d225a4e694093e0992778ee56b9c2b6d38901bd284ff784d3791d75b64",
    "src/gcc/cp/class.cc": "675aed2faee98b1d690521875e81a46ea80dd8d873e03d5d251cd88d2ade6b07",
}
MANIFEST = {
    "031": ("gcc14.sha256", "b52c3431fb7a907ade590911f2daa2368e5af0a4720f10bc627004d86e7b46e9"),
    "040": ("gcc14-amd64.sha256", "a975610d8dfbd2a50f56b49ec9ec72bcb67ff18c7ad7b1aee8a5d351c03a26c1"),
}
SENTINELS = [*BASE, "compiler.profdata", "optimize.log",
             *("build/gcc/"+s for s in ("cc1plus", "tree.o", "libbackend.a", "cp/pt.o",
                                        "cc1plus-checksum.o", "cc1plus-checksum.cc"))]


def sha(path):
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def limit():
    """Linux per-process ceiling. Run clang, ar and LLD serially."""
    soft, hard = resource.getrlimit(resource.RLIMIT_AS)
    cap = 10 << 30
    if soft == resource.RLIM_INFINITY or soft > cap:
        resource.setrlimit(resource.RLIMIT_AS, (cap, hard))


def redirect(args, cache, jobs=1):
    """LLD sees the same object names. Only its private cache and worker counts change."""
    if type(jobs) is not int or jobs not in JOBS:
        raise ValueError("Use 1 to 4 LLD workers")
    if args[0] != "clang++-19" or "-c" in args:
        return
    found = 0
    for i, arg in enumerate(args):
        if not arg.startswith("-Wl,"):
            continue
        arg, n = re.subn(r"(?<=,)--thinlto-cache-dir=[^,]+",
                         lambda m: "--thinlto-cache-dir="+str(cache), arg)
        found += n
        args[i] = re.sub(r"(?<=,)(--threads|--thinlto-jobs)=[^,]+", rf"\1={jobs}", arg)
    if found != 1 or sum(x.count("--thinlto-cache-dir=") for x in args) != 1:
        raise ValueError("Unexpected ThinLTO cache option")
    for option in ("--threads", "--thinlto-jobs"):
        values = [v for arg in args for v in arg.split(",")
                  if v == option or v.startswith(option+"=")]
        if not values:
            args.append(f"-Wl,{option}={jobs}")
        elif values != [f"{option}={jobs}"]:
            raise ValueError("Unexpected LLD option "+option)


def load(project, manifest, private, jobs=1):
    # The existing recipe resolves patches/gcc14.sha256 relative to __file__.
    # Give an unmodified copy of it the manifest for the exact source revision.
    local = private/"review/scopes/relink.py"
    local.parent.mkdir(parents=True)
    shutil.copyfile(project/"review/scopes/relink.py", local)
    (private/"patches").mkdir()
    shutil.copyfile(manifest, private/"patches/gcc14.sha256")
    spec = importlib.util.spec_from_file_location("walk_relink", local)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    class Commands:
        check_output = staticmethod(subprocess.check_output)

        @staticmethod
        def run(args, **kwargs):
            redirect(args, private/"cache", jobs)
            kwargs["env"] = kwargs["env"] | {"HOME": str(private), "TMPDIR": str(private)}
            return subprocess.run(args, **kwargs)

    module.subprocess = Commands
    return module


def build(project, work, out, variant, release, jobs=1):
    if type(jobs) is not int or jobs not in JOBS:
        raise ValueError("Use 1 to 4 LLD workers")
    if any(out.is_relative_to(p) for p in (project, work)) or out.exists():
        raise ValueError("Need a fresh output directory outside the build and project trees")
    if "," in str(out) or any(c.isspace() for c in str(out)):
        raise ValueError("Use a plain output path without spaces or commas")
    name, expected = MANIFEST[release]
    manifest = project/"patches"/name
    if sha(manifest) != expected:
        raise ValueError("Unexpected release manifest")
    visibility = variant in ("vis-counts", "visibility", "vis2-counts", "visibility2")
    files = ["tree", "cp/pt"]
    expected_sources = BASE.copy()
    sentinels = SENTINELS.copy()
    if visibility:
        files = ["tree", "cp/decl2"]
        if variant in ("vis-counts", "vis2-counts"):
            files.append("cp/class")
        expected_sources.update(VIS)
        sentinels.extend([*VIS, "build/gcc/cp/decl2.o", "build/gcc/cp/class.o"])
    before = {s: sha(work/s) for s in sentinels}
    if not expected_sources.items() <= before.items():
        raise ValueError("Unexpected GCC walker or template source")
    out.parent.mkdir(exist_ok=True, parents=True)
    patches = [] if variant == "control" else [HERE/(variant+".patch")]
    with tempfile.TemporaryDirectory(prefix="walk-", dir=out.parent) as tmp:
        private = Path(tmp)
        recipe = load(project, manifest, private, jobs)
        cache = work/"thin-cache"
        if cache.is_dir():
            # Copy regular cache entries only. Never link back to the original cache.
            (private/"cache").mkdir()
            for item in cache.glob("llvmcache-*"):
                if not item.is_symlink() and item.is_file():
                    shutil.copyfile(item, private/"cache"/item.name)
        try:
            recipe.relink(work, out, files, patches, release031=True)
        finally:
            if any(sha(work/s) != h for s, h in before.items()):
                raise RuntimeError("An input changed during the isolated build")
        meta = dict(base=release, variant=variant, inputs=before, manifest=expected, jobs=jobs,
                    max_child_rss_kib=resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss,
                    recipe=sha(Path(recipe.__file__)), address_space_limit=resource.getrlimit(
                        resource.RLIMIT_AS)[0])
        (out/"verified.json").write_text(json.dumps(meta, indent=2)+"\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path)
    parser.add_argument("work", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("variant", choices=("control", "counts", "empty", "vis-counts", "visibility",
                                            "vis2-counts", "visibility2"))
    parser.add_argument("--jobs", type=int, choices=JOBS, default=1,
                        help="workers for LLD and ThinLTO (default 1), no parallel builds")
    release = parser.add_mutually_exclusive_group(required=True)
    for tag in MANIFEST:
        release.add_argument("--release"+tag, action="store_const", const=tag, dest="release")
    args = parser.parse_args()
    limit()
    build(args.project.resolve(strict=True), args.work.resolve(strict=True),
          args.out.resolve(), args.variant, args.release, args.jobs)
