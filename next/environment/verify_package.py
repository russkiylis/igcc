#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Inspect the Debian packages offline, without installation or extraction."""
import argparse
import gzip
from hashlib import sha256
from io import BytesIO
from pathlib import Path, PurePosixPath
import subprocess
import tarfile

HERE = Path(__file__).resolve().parent
DEB = "igcc-env_0.5.0.exp2.env1_all.deb"
DOC = "usr/share/doc/igcc-env/"


def require(ok, message):
    if not ok:
        raise ValueError(message)


def member(path, name):
    return subprocess.check_output(["ar", "p", str(path), name])


def files(deb, archive):
    result = {}
    with tarfile.open(mode="r:xz", fileobj=BytesIO(member(deb, archive))) as tar:
        for item in tar:
            key = PurePosixPath(item.name)
            require(not key.is_absolute() and ".." not in key.parts and str(key) not in result, "path")
            require(item.uid == item.gid == 0, "owner")
            if item.isdir():
                require(item.mode == 0o755, "directory mode")
                continue
            require(item.isfile(), "unexpected file type")
            result[str(key)] = (item.mode, tar.extractfile(item).read())
    return result


def verify(deb):
    digest = sha256(deb.read_bytes()).hexdigest()
    require(deb.name == DEB and deb.with_suffix(".deb.sha256").read_text() == digest+"  "+DEB+"\n",
            "checksum or asset name")
    require(subprocess.check_output(["ar", "t", str(deb)]).splitlines() ==
            [b"debian-binary", b"control.tar.xz", b"data.tar.xz"], "members")
    require(member(deb, "debian-binary") == b"2.0\n", "Debian format")
    require(files(deb, "control.tar.xz") == {"control": (0o644, (HERE/"control").read_bytes())},
            "control or maintainer scripts")
    data = files(deb, "data.tar.xz")
    man = data.pop("usr/share/man/man1/igcc-env.1.gz")
    require(man[0] == 0o644 and gzip.decompress(man[1]) == (HERE/"igcc-env.1").read_bytes(), "manual")
    expected = {"usr/bin/igcc-env": (0o755, (HERE/"igcc-env").read_bytes()),
                DOC+"copyright": (0o644, (HERE/"copyright").read_bytes())}
    for key in ("igcc-env", "control", "package", "copyright", "igcc-env.1"):
        expected[DOC+"source/"+key] = (0o644, (HERE/key).read_bytes())
    require(data == expected, "launcher, paths or corresponding source")
    print(deb.name, "verified", digest)


def check_base(path):
    """Only inspect the required paths. Run smoke on each relevant native host separately."""
    aliases = {"usr/lib/igcc/bin/"+s for s in ("gcc", "g++", "cc", "c++")}
    names = ("gcc g++ cpp gcc-ar gcc-nm gcc-ranlib gcov gcov-dump gcov-tool lto-dump").split()
    needed = {"usr/lib/igcc/toolchains/16/bin/"+s for s in names}
    needed |= aliases | {"usr/bin/igcc", "usr/bin/ig++", "usr/bin/igcc-run"}
    with tarfile.open(mode="r|xz", fileobj=BytesIO(member(path, "data.tar.xz"))) as tar:
        for item in tar:
            key = str(PurePosixPath(item.name))
            if key in aliases:
                require(item.issym() and item.linkname == "../../../bin/igcc", "compiler aliases")
            if key in needed:
                require(item.issym() or item.islnk() or (item.isfile() and item.mode & 0o111), key)
                needed.remove(key)
    require(not needed, "missing "+str(needed))
    print(path.name, "required paths present")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", type=Path, action="append", default=[])
    parser.add_argument("companion", type=Path, nargs="?")
    args = parser.parse_args()
    if not args.base and not args.companion:
        parser.error("pass a companion package and/or --base igcc.deb")
    for asset in args.base:
        check_base(asset)
    if args.companion:
        verify(args.companion)
