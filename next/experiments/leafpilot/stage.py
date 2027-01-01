#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Check two fresh frontend.inc builds and stage private C++ driver prefixes."""
from argparse import ArgumentParser
from hashlib import sha256
from importlib.util import module_from_spec, spec_from_file_location
from mmap import mmap, ACCESS_READ
from pathlib import Path
import json
import os
import re
import shutil
import subprocess

from generate import UNIT, render

# From igcc_0.5.0~exp2_amd64.deb. The installed driver is the packaged g++ itself.
EXP2 = {"cxx": "2e62b9ecc46f9b11defb5c8aa32aaa11ddfef058d840f1ff02c6532a78bbd3c9",
        "cc1plus": "ab9964d15bd4456932677cda84ece4db71acb7e898d151610fdbc2aab0d1413c"}

DRIVER = Path("/usr/lib/igcc/toolchains/16/bin/g++")
ENV = dict(PATH="/usr/bin:/bin", LC_ALL="C", SOURCE_DATE_EPOCH="1750000000")
SIDES = ("base", "leaf")
UNITS = {"leaf": ("name-lookup",), "foldreuse": ("cp-gimplify",),
         "combined": ("name-lookup", "cp-gimplify"),
         "defer": ("cp-gimplify", "ggc-page", "ggc-common")}
BOLT = {"pre_bolt", "fdata", "prior", "bolt", "training"}
FOLD_ORIGINAL = "579b5c69700abe1f667834457ef18456842237485532da1645227d4a27fc5b44"
FOLD_LEAN = "2483386d6d2e66f2c68d00d5cb35ba647b49af8e4551e18c0e22d2aad0f0a1ef"
FORBIDDEN = (b"IGCC_TEST_", b"igcc-earlytypes-mode=", b"binding-counts ",
             b"IGCC_EXPERIMENT_", b"IGCC_VARASM_LOG", b"igcc-foldreuse-mode=",
             b"igcc-foldreuse-audit ", b"--igcc-pilot-batch")


def need(ok, reason):
    if not ok:
        raise ValueError(reason)


def private(folder):
    info = folder.lstat()
    need(not folder.is_symlink() and folder.is_dir() and info.st_uid == os.getuid()
         and not info.st_mode & 0o077, "expected a private directory")


def digest(path, elf=False):
    need(not path.is_symlink() and path.is_file() and path.stat().st_size, "missing input")
    with path.open("rb") as stream, mmap(stream.fileno(), 0, access=ACCESS_READ) as data:
        if elf:
            need(data[:7] == b"\x7fELF\x02\x01\x01" and data[18:20] == b"\x3e\x00"
                 and data[16:18] in (b"\x02\x00", b"\x03\x00") and os.access(path, os.X_OK),
                 "expected executable x86-64 ELF")
            need(all(data.find(token) < 0 for token in FORBIDDEN), "instrumented frontend")
        return sha256(data).hexdigest()


def sources(variant):
    labels = ["mode"] if variant == "defer" else []
    return labels + [unit + suffix for unit in UNITS[variant] for suffix in (".cc", ".o")]


def variant_of(hashes):
    need(set(hashes) == set(SIDES), "unexpected kit layout")
    extra = BOLT if "pre_bolt" in hashes["base"] else set()
    for name in UNITS:
        keys = set(sources(name)) | {"cc1plus", "cxx", "compiler.profdata"} | extra
        if all(set(hashes[side]) == keys for side in SIDES):
            return name
    raise ValueError("unknown frontend recipe")


def check_source(root, folder, unit, base):
    path = folder / (unit + ".cc")
    if unit == "name-lookup":
        need(path.read_bytes() == render(root / UNIT, base=base), "wrong lookup source")
    else:
        src = root / "gcc/cp/cp-gimplify.cc"
        header, sep, body = path.read_bytes().partition(b"\n")
        need(digest(src) == FOLD_ORIGINAL and sep and header == f'#line 1 "{src}"'.encode()
             and sha256(body).hexdigest() == (FOLD_ORIGINAL if base else FOLD_LEAN),
             "wrong folding source")


def check_defer(root, folder, side):
    # Keep folding identical in the two images. Both reuse the verified lean source.
    check_source(root, folder, "cp-gimplify", False)
    mode = {"base":"base", "leaf":"trial"}[side]
    need((folder/"mode").read_bytes() == (mode+"\n").encode(), "different collector mode")
    file = Path(__file__).resolve().parents[1] / "heap/defer/generate.py"
    spec = spec_from_file_location("defer_source", file)
    generator = module_from_spec(spec)
    spec.loader.exec_module(generator)
    units = generator.render(root,mode)
    need(set(units) == {"ggc-page","ggc-common"}, "unexpected memory sources")
    for name, text in units.items():
        need((folder/(name+".cc")).read_bytes() == text.encode(), "wrong collector source")


def image(work, folder, side, variant):
    private(folder)
    entries = sources(variant) + ["cc1plus", "cxx", str(work / "native/compiler.profdata")]
    manifest = (folder / "binary.sha256").read_text().splitlines()
    need(len(manifest) == len(entries), "wrong manifest size")
    hashes = {}
    for path, row in zip(entries, manifest, strict=True):
        expected, sep, name = row.partition("  ")
        need(sep and name == path and re.fullmatch("[a-f0-9]{64}", expected), "wrong manifest entry")
        need(digest(folder / name, name == "cc1plus") == expected, "build checksum mismatch")
        hashes[Path(name).name] = expected
    if variant == "defer":
        check_defer(work / "src-igcc", folder, side)
    else:
        for unit in UNITS[variant]:
            check_source(work / "src-igcc", folder, unit, side == "base")
    return hashes


def wrapper(signature, *, original=False):
    # Embed only the identity and the fixed driver. Keep the private prefix movable.
    # Accept previously measured kits. New wrappers avoid starting dirname and
    # a command-substitution shell for the absolute paths used by CMake.
    lookup = 'prefix=$(CDPATH= cd -P -- "$(dirname -- "$0")/../libexec" && pwd -P)'
    condition = '[ ! -x "$prefix/cc1plus" ]'
    if not original:
        lookup = '''case $0 in
  /*/bin/ig++|/*/bin/g++) prefix=${0%/bin/*}/libexec ;;
  *) ''' + lookup + ''' ;;
esac'''
        condition = '[ ! -f "$prefix/cc1plus" ] || ' + condition
    return f'''#!/bin/sh
# cc1plus {signature}
set -eu
{lookup}
if {condition}; then
    echo "ig++: missing private cc1plus" >&2
    exit 1
fi
exec {DRIVER} "-B$prefix/" "$@"
'''


def query(driver, flag):
    p = subprocess.run([driver, flag], env=ENV, stdin=subprocess.DEVNULL,
                       capture_output=True, text=True, timeout=30)
    need(p.returncode == 0 and not p.stderr, "driver query failed")
    return p.stdout.strip()


def check_pair(variant, hashes):
    if variant == "defer":
        for side, title in (("base", b"base\n"), ("leaf", b"trial\n")):
            need(hashes[side]["mode"] == sha256(title).hexdigest(), "wrong collector mode")
    for key in (*sources(variant), "cc1plus"):
        if variant == "defer" and key in ("cp-gimplify.cc", "cp-gimplify.o"):
            # Object files may record different build paths, even for the same source.
            if key.endswith(".cc"):
                need(hashes["base"][key] == hashes["leaf"][key], "different folding inputs")
            continue
        need(hashes["base"][key] != hashes["leaf"][key], "identical pilot images")


def verify(kit):
    private(kit)
    hashes = json.loads((kit / "manifest.json").read_text())
    variant = variant_of(hashes)
    for side in SIDES:
        need(all(re.fullmatch("[a-f0-9]{64}", value)
                 for key, value in hashes[side].items() if key != "training"),
             "invalid manifest digest")
    need(hashes["base"]["compiler.profdata"] == hashes["leaf"]["compiler.profdata"],
         "different profiles")
    if "pre_bolt" in hashes["base"]:
        for field in ("prior", "bolt", "training"):
            need(hashes["base"][field] == hashes["leaf"][field], "different BOLT recipes")
        private(kit / "profiles")
        need({p.name for p in (kit / "profiles").iterdir()} == {s + ".fdata" for s in SIDES},
             "unexpected BOLT profiles")
        need(hashes["base"]["pre_bolt"] != hashes["leaf"]["pre_bolt"], "identical BOLT inputs")
        for side in SIDES:
            meta = hashes[side]
            need(meta["training"] in ("shared", "per-image")
                 and meta["pre_bolt"] != meta["cc1plus"]
                 and digest(kit / "profiles" / (side + ".fdata")) == meta["fdata"],
                 "unexpected BOLT metadata")
            if meta["training"] == "shared":
                need(meta["prior"] == meta["fdata"], "wrong shared BOLT profile")
    check_pair(variant, hashes)
    drivers = {}
    for side in SIDES:
        root = kit / side
        private(root)
        prefix, driver = root / "libexec", root / "bin/ig++"
        private(prefix)
        private(driver.parent)
        exe = prefix / "cc1plus"
        need(list(prefix.iterdir()) == [exe], "unexpected -B content")
        signature = digest(exe, elf=True)
        need(signature == hashes[side]["cc1plus"] and not driver.is_symlink()
             and driver.read_text() in (wrapper(signature), wrapper(signature, original=True))
             and driver.with_name("g++").readlink() == Path("ig++"), "wrong driver contents")
        for cmd in (driver, driver.with_name("g++")):
            need(query(cmd, "-dumpmachine") == "x86_64-linux-gnu"
                 and query(cmd, "-dumpfullversion") == "16.2.0"
                 and query(cmd, "-print-prog-name=cc1plus") == str(exe),
                 "wrong frontend selected")
        drivers[side] = driver
    return drivers, hashes


def install_driver(root, signature):
    (root / "bin").mkdir(mode=0o700)
    driver = root / "bin/ig++"
    driver.write_text(wrapper(signature))
    driver.chmod(0o500)
    driver.with_name("g++").symlink_to("ig++")


def stage(a):
    os.umask(0o077)
    work = a.work.resolve(strict=True)
    kit = a.kit.absolute()
    need(kit.resolve() == kit and not kit.is_relative_to(work / "src-igcc")
         and not kit.is_relative_to(work / "native"), "unsupported staging path")
    images = {side: getattr(a, side).absolute() for side in SIDES}
    hashes = {k: image(work, v, k, a.variant) for k, v in images.items()}
    kit.mkdir(mode=0o700)
    try:
        for key, folder in images.items():
            root = kit / key
            root.mkdir()
            (root / "libexec").mkdir()
            exe = root / "libexec/cc1plus"
            shutil.copyfile(folder / "cc1plus", exe)
            exe.chmod(0o500)
            install_driver(root, hashes[key]["cc1plus"])
        (kit / "manifest.json").write_text(json.dumps(hashes, indent=2, sort_keys=True) + "\n")
        verify(kit)
    except BaseException:
        shutil.rmtree(kit)
        raise
    print(json.dumps({k: hashes[k]["cc1plus"] for k in SIDES}))


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    for name in ("work", "base", "leaf", "kit"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--variant", choices=tuple(UNITS), default="leaf")
    stage(parser.parse_args())
