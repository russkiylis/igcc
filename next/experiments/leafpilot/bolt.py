#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Build a separate, stripped LLVM BOLT pair from a verified native kit."""
from argparse import ArgumentParser
from contextlib import chdir
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory

from stage import DRIVER, ENV, SIDES, digest, install_driver, need, verify

HERE = Path(__file__).resolve().parent
LLVM = Path("/usr/lib/llvm-19/bin/llvm-bolt")
PRIOR = "de7c2ef34182d7cf4643ae33687acf679ab739e9d0f561ac0156c434e36156d6"
STANDARD = "d7490a12524ee8dd9e49684e1c227bc52d844c6e5c191d174030af98836400d2"
JSONCPP = "4bf46bad942268b8a868779c209c511da175321b37e016b429d817e0adc7de46"
COMMON = ["--thread-count=2", "--lite"]
LAYOUT = ["--reorder-blocks=ext-tsp", "--reorder-functions=cdsort",
          "--split-functions", "--split-all-cold", "--dyno-stats"]


def run(*args, clean=False, out=None):
    p = subprocess.run(args, stdin=subprocess.DEVNULL, stdout=out or subprocess.PIPE,
                       stderr=subprocess.PIPE, timeout=360, env=dict(ENV, TMPDIR=str(Path.cwd())))
    need(not p.returncode, "failed " + Path(args[0]).name + " " + str(p.returncode))
    if clean:
        need(not p.stdout and not p.stderr, "unexpected training diagnostic")
    return p.stdout


def fixture(source, standard):
    # Copy precisely the files used in this experiment. No dependency on an
    # installed JsonCpp, generated configuration, PCH or source tarball.
    files = [source / "src/lib_json" / name for name in ("json_reader.cpp", "json_tool.h")]
    files += sorted((source / "include/json").glob("*.h"))
    pins = []
    for path in files:
        rel = path.relative_to(source)
        dst = Path("json") / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, dst)
        pins.append(str(rel) + " " + digest(dst) + "\n")
    need(sha256("".join(sorted(pins)).encode()).hexdigest() == JSONCPP, "expected JsonCpp 1.9.6")
    shutil.copyfile(standard, "standard.cc")
    need(digest(Path("standard.cc")) == STANDARD, "unexpected standard.cc")


def train(a):
    fixture(a.train, a.standard)
    Path("instrument").mkdir()
    Path("profiles").mkdir()
    prefix = Path.cwd() / "instrument"
    dump = Path.cwd() / "profiles/cc1plus.fdata"
    run(LLVM, "original", "-o", "instrument/cc1plus", *COMMON, "--data=prior.fdata",
        "--instrument-hot-only", "--instrument", "--instrumentation-file=" + str(dump),
        "--instrumentation-file-append-pid")
    driver = [DRIVER, "-B" + str(prefix) + "/"]
    chosen = run(*driver, "-print-prog-name=cc1plus").decode().strip()
    need(Path(chosen) == prefix / "cc1plus", "wrong instrumented compiler")
    for level in ("-O0", "-O2"):
        for source in ("json/src/lib_json/json_reader.cpp", "standard.cc"):
            flags = ["-std=c++20", "-Ijson/include", "-fPIC", "-frandom-seed=leafpilot",
                     level, "-c", source, "-o", "test.o"]
            outputs = []
            for command in ([DRIVER], driver):
                Path("test.o").unlink(missing_ok=True)
                run(*command, *flags, clean=True)
                outputs.append(digest(Path("test.o")))
            need(outputs[0] == outputs[1], "instrumented object mismatch")
    profiles = sorted(Path("profiles").glob("cc1plus.fdata*"))
    need(len(profiles) == 4 and all(p.stat().st_size for p in profiles), "missing profile")
    with Path("cpp.fdata").open("xb") as stream:
        run("merge-fdata-19", *profiles, out=stream)


def optimize(a, side, meta, prior, llvm):
    image = a.kit / side / "libexec/cc1plus"
    root = a.out / side
    (root / "libexec").mkdir(parents=True)
    target = root / "libexec/cc1plus"
    profile = a.out / "profiles" / (side + ".fdata")
    with TemporaryDirectory(dir=a.out) as tmp, chdir(tmp):
        # Stable relative spellings keep host paths out of the final BOLT note.
        Path("original").symlink_to(image)
        Path("prior.fdata").symlink_to(a.profile)
        sections = run("readelf", "-SW", image)
        need(b".rela.text" in sections and b".symtab" in sections and b".note.bolt_info" not in sections,
             "expected original image with relocations")
        if a.replay:
            print(side, "replaying", flush=True)
            shutil.copyfile(a.replay / (side + ".fdata"), "cpp.fdata")
        elif a.train:
            print(side, "training", flush=True)
            train(a)
        else:
            shutil.copyfile(a.profile, "cpp.fdata")
        signature = digest(Path("cpp.fdata"))
        print(side, "optimizing", flush=True)
        run(LLVM, "original", "-o", "optimized", *COMMON, "--data=cpp.fdata", *LAYOUT)
        run("strip", "--strip-all", "-o", target, "optimized")
        target.chmod(0o500)
        need(b".note.bolt_info" in run("readelf", "-SW", target), "missing BOLT note")
        Path("cpp.fdata").rename(profile)
    result = digest(target, elf=True)
    install_driver(root, result)
    return dict(meta, pre_bolt=meta["cc1plus"], cc1plus=result, fdata=signature, prior=prior,
                bolt=llvm, training="per-image" if a.train or a.replay else "shared")


def main(a):
    os.umask(0o077)
    need(os.geteuid() != 0, "use a private, unprivileged build environment")
    a.kit = a.kit.resolve(strict=True)
    a.profile = a.profile.resolve(strict=True)
    a.out = a.out.absolute()
    need(a.out.resolve() == a.out and not a.out.is_relative_to(a.kit), "use a separate path")
    drivers, hashes = verify(a.kit)
    need("pre_bolt" not in hashes["base"], "already optimized")
    prior = digest(a.profile)
    llvm = digest(LLVM.resolve(strict=True))
    if a.replay:
        a.replay = a.replay.resolve(strict=True)
        need(prior == PRIOR and not a.out.is_relative_to(a.replay), "bad profile replay")
    if a.train:
        need(prior == PRIOR, "training requires the released exp2 profile")
        a.train = a.train.resolve(strict=True)
        a.standard = a.standard.resolve(strict=True)
        need(not a.out.is_relative_to(a.train), "choose a separate output directory")
    a.out.mkdir()
    try:
        (a.out / "profiles").mkdir()
        new = {side: optimize(a, side, hashes[side], prior, llvm) for side in SIDES}
        need(verify(a.kit) == (drivers, hashes) and digest(a.profile) == prior and
             digest(LLVM.resolve()) == llvm, "input changed during BOLT")
        (a.out / "manifest.json").write_text(json.dumps(new, sort_keys=True, indent=2) + "\n")
        verify(a.out)
    except BaseException:
        shutil.rmtree(a.out)
        raise
    print(json.dumps({side: new[side]["cc1plus"] for side in SIDES}))


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("kit", type=Path)
    parser.add_argument("profile", type=Path)
    parser.add_argument("out", type=Path)
    profiles = parser.add_mutually_exclusive_group()
    profiles.add_argument("--train", type=Path, help="extracted JsonCpp 1.9.6 tree")
    profiles.add_argument("--replay", type=Path, help="verified per-image profile directory")
    parser.add_argument("--standard", type=Path, default=HERE.parents[1] / "tools/standard.cc")
    main(parser.parse_args())
