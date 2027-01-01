#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Build, extract and exercise a removable private C++ frontend on Debian."""
from argparse import ArgumentParser
from contextlib import chdir
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from stage import BOLT, DRIVER, ENV, UNITS, digest, need, query, variant_of, verify, wrapper
import smoke

NAME = "igcc-leafpilot"
DEPENDS = "igcc (= 0.5.0~exp2)"
LIB = Path("usr/lib") / NAME
DOC = Path("usr/share/doc") / NAME
ALIAS = LIB / "bin/g++"
DRIVER_PATH = LIB / "bin/ig++"
FRONTEND = LIB / "libexec/cc1plus"
FILES = {DRIVER_PATH: 0o755, FRONTEND: 0o755, DOC / "README.md": 0o644,
         DOC / "copyright": 0o644, DOC / "build-info.json": 0o644}
CONTROL = {Path("DEBIAN/control"): 0o644, Path("DEBIAN/md5sums"): 0o644}
COPYRIGHT = """GNU GCC 16.2.0, Free Software Foundation, Inc. and contributors.
Upstream source: https://gcc.gnu.org/pub/gcc/releases/gcc-16.2.0/
The igcc pilot and GCC compiler are licensed under GPL-3.0-or-later.
See /usr/share/common-licenses/GPL-3 on Debian.
See /usr/share/doc/igcc/copyright and the corresponding source notices.
Other terms, including the GCC Runtime Library Exception, apply only
where explicitly granted. This package is for local experiments.
"""


def version_of(revision):
    need(isinstance(revision, int) and 1 <= revision <= 999999, "bad package revision")
    return "0.5.1~pilot" + str(revision)


def control(version, size):
    return f"""Package: {NAME}
Version: {version}
Architecture: amd64
Section: devel
Priority: optional
Maintainer: igcc local builds <igcc@localhost.invalid>
Depends: {DEPENDS}
Installed-Size: {size}
Homepage: https://github.com/russkiylis/igcc
Description: Private GCC 16.2 C++ frontend for local igcc pilot tests
 Select /usr/lib/{NAME}/bin/ig++ explicitly for a separate test build.
 Uses the installed igcc driver, assembler, standard library and headers.
 No system driver changes, services, alternatives or compiler cache.
"""


def md5sums(root):
    rows = []
    for name in sorted(FILES):
        with (root / name).open("rb") as stream:
            md5 = hashlib.file_digest(stream, "md5").hexdigest()
        rows.append(f"{md5}  {name}\n")
    return "".join(rows)


def contents(root, files):
    dirs = {d for p in files for d in p.parents if d != Path(".")}
    for name in dirs:
        path = root / name
        need(not path.is_symlink() and path.is_dir() and path.stat().st_mode & 0o7777 == 0o755,
             "unexpected directory or mode")
    need({p.relative_to(root) for p in root.rglob("*")} == dirs | set(files),
         "extra or missing package file")
    for name, mode in files.items():
        path = root / name
        if name == ALIAS:
            need(path.is_symlink() and path.readlink() == Path("ig++"), "unexpected alias")
        else:
            need(not path.is_symlink() and path.is_file() and path.stat().st_nlink == 1
                 and path.stat().st_mode & 0o7777 == mode, "unexpected file or mode")


def payload(root, frontend, variant, signature, revision, postlink=None):
    """The build identity is supplied by the caller. No optimizer runs here."""
    version = version_of(revision)
    need(re.fullmatch(r"[a-z][a-z0-9-]{0,39}", variant), "invalid variant name")
    need(digest(frontend, elf=True) == signature, "unexpected selected frontend")
    root.mkdir(mode=0o755)
    for name in (LIB / "bin", LIB / "libexec", DOC, Path("DEBIAN")):
        (root / name).mkdir(mode=0o755, parents=True)
    shutil.copyfile(frontend, root / FRONTEND)
    (root / DRIVER_PATH).write_text(wrapper(signature))
    (root / ALIAS).symlink_to("ig++")
    (root / DOC / "copyright").write_text(COPYRIGHT)
    shutil.copyfile(HERE / "README.md", root / DOC / "README.md")
    info = dict(package=NAME, version=version, variant=variant, gcc="16.2.0",
                arch="amd64", cc1plus=signature, driver=digest(root / DRIVER_PATH))
    if postlink:
        info["postlink"] = postlink
    (root / DOC / "build-info.json").write_text(json.dumps(info, sort_keys=True, indent=2) + "\n")
    size = sum((p.stat().st_size + 1023) // 1024 if p.is_file() and not p.is_symlink()
               else 1 for p in (root / "usr").rglob("*")) + 1
    (root / "DEBIAN/control").write_text(control(version, size))
    (root / "DEBIAN/md5sums").write_text(md5sums(root))
    for name, mode in {**FILES, **CONTROL}.items():
        (root / name).chmod(mode)
    contents(root, {**FILES, **CONTROL, ALIAS: None})
    return info


def tool(*args):
    result = subprocess.run(args, env=ENV, capture_output=True, stdin=subprocess.DEVNULL, timeout=480)
    need(not result.returncode, "failed package tool " + Path(args[0]).name)
    return result.stdout.decode()


def libraries(path):
    text = tool("readelf", "--wide", "-d", path)
    need("(RPATH)" not in text and "(RUNPATH)" not in text, "embedded library path")
    libs = set(re.findall(r"\(NEEDED\).*?\[([^]]+)\]", text))
    need("libc.so.6" in libs and not any("/" in lib for lib in libs), "unexpected library list")
    return libs


def inspect(deb, original, tmp, info):
    extracted, metadata = tmp / "extracted", tmp / "metadata"
    tool("dpkg-deb", "--control", deb, metadata)
    tool("dpkg-deb", "--extract", deb, extracted)
    contents(metadata, {path.relative_to("DEBIAN"): mode for path, mode in CONTROL.items()})
    contents(extracted, {**FILES, ALIAS: None})
    for path in CONTROL:
        need((metadata / path.name).read_bytes() == (original / path).read_bytes(),
             "package metadata mismatch")
    for path in FILES:
        need(digest(extracted / path) == digest(original / path), "package payload mismatch")
    need((metadata / "md5sums").read_text() == md5sums(extracted), "wrong md5sums")
    need(digest(extracted / FRONTEND, elf=True) == info["cc1plus"], "changed frontend")
    for command in (extracted / DRIVER_PATH, extracted / ALIAS):
        need(query(command, "-print-prog-name=cc1plus") == str(extracted / FRONTEND)
             and query(command, "-dumpfullversion") == "16.2.0", "failed driver selection")
    return extracted / DRIVER_PATH


def build(a):
    os.umask(0o022)
    need(os.geteuid() != 0 and tool("dpkg", "--print-architecture").strip() == "amd64",
         "run as an ordinary user on Debian amd64")
    candidate = a.candidate.resolve(strict=True)
    kit = candidate.parent
    drivers, hashes = verify(kit)
    variant = variant_of(hashes)
    need(candidate == kit / "leaf" and (not a.variant or a.variant == variant),
         "unexpected variant or staging path")
    frontend = candidate / "libexec/cc1plus"
    reference = Path(query(DRIVER, "-print-prog-name=cc1plus")).resolve(strict=True)
    need(libraries(frontend) <= libraries(reference), "extra frontend dependency")
    output = a.output.resolve()
    need(not output.is_relative_to(kit), "choose a separate output directory")
    output.mkdir(mode=0o700)
    with TemporaryDirectory(dir=output) as work:
        tmp = Path(work)
        root = tmp / NAME
        postlink = {k: hashes["leaf"][k] for k in BOLT if k in hashes["leaf"]}
        info = payload(root, frontend, variant, hashes["leaf"]["cc1plus"], a.revision, postlink)
        name = NAME + "_" + info["version"] + "_amd64.deb"
        deb = tmp / name
        tool("dpkg-deb", "--root-owner-group", "--threads-max=2", "-Zxz", "-z3",
             "--build", root, deb)
        alias = inspect(deb, root, tmp, info)
        with TemporaryDirectory(dir=tmp) as check, chdir(check):
            result = smoke.check([drivers["base"], alias])
        need(verify(kit)[1] == hashes, "input changed during packaging")
        checksum = digest(deb)
        # Only publish the artifacts into the new private local directory.
        with (tmp / (name + ".sha256")).open("x") as out:
            out.write(checksum + "  " + name + "\n")
        deb.rename(output / name)
        (tmp / (name + ".sha256")).rename(output / (name + ".sha256"))
    print(json.dumps(dict(info, sha256=checksum, checks=result), sort_keys=True))


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("candidate", type=Path, help="candidate directory inside a verified kit")
    parser.add_argument("output", type=Path, help="new local output directory")
    parser.add_argument("--variant", choices=tuple(UNITS))
    parser.add_argument("--revision", type=int, default=1)
    build(parser.parse_args())
