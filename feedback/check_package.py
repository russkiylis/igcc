#!/usr/bin/env python3
"""Verify a trusted local igcc-log package by unpacking it. Never invoke dpkg -i."""
import argparse
import gzip
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile

HERE = Path(__file__).resolve().parent
MACHINES = {"amd64": 62, "arm64": 183}
COMMAND = "usr/bin/igcc-log"
WRITER = "usr/libexec/igcc-log/igcc-log.py"
DOC = "usr/share/doc/igcc-log/"
MAN = "usr/share/man/man1/igcc-log.1.gz"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def check_files(root, arch):
    payload = {COMMAND, WRITER, MAN, DOC + "copyright", DOC + "README.md", DOC + "source.tar.gz"}
    control = {"DEBIAN/control", "DEBIAN/md5sums", "DEBIAN/preinst"}
    actual = set()
    for path in root.rglob("*"):
        require(not path.is_symlink(), "unexpected symlink")
        if path.is_dir():
            continue
        rel = path.relative_to(root).as_posix()
        mode = 0o755 if rel in (COMMAND, "DEBIAN/preinst") else 0o644
        require(path.is_file() and path.stat().st_mode & 0o7777 == mode, "invalid file or mode " + rel)
        actual.add(rel)
    require(actual == payload | control, "unexpected package contents")
    expected = "".join(f"{hashlib.md5((root / f).read_bytes()).hexdigest()}  {f}\n"
                       for f in sorted(payload))
    require((root / "DEBIAN/md5sums").read_text() == expected, "md5sums mismatch")
    elf = (root / COMMAND).read_bytes()
    require(elf[:6] == b"\x7fELF\x02\x01" and int.from_bytes(elf[18:20], "little") == MACHINES[arch],
            "expected native 64-bit little-endian ELF")
    for target, source in ((WRITER, "igcc-log"), ("DEBIAN/preinst", "preinst"),
                           (DOC + "README.md", "README.md")):
        require((root / target).read_bytes() == (HERE / source).read_bytes(), target + " changed")
    require(gzip.decompress((root / MAN).read_bytes()) == (HERE / "igcc-log.1").read_bytes(),
            "manual changed")
    source_files = {"COPYING"} | {"feedback/" + f for f in (
        "Makefile", "README.md", "benchmark.py", "check_package.py", "cmake-check", "igcc-log",
        "igcc-log.1", "launcher.c", "package", "preinst", "test.py")}
    with tarfile.open(root / DOC / "source.tar.gz") as archive:
        require(sorted(archive.getnames()) == sorted(source_files), "unexpected source archive")
        for member in archive:
            require(member.isfile() and archive.extractfile(member).read() ==
                    (HERE.parent / member.name).read_bytes(), "wrong source " + member.name)


def check(archive, cmake=False):
    arch = subprocess.check_output(["dpkg", "--print-architecture"], text=True).strip()
    require(arch in MACHINES, "run on native Debian amd64 or arm64")
    with tempfile.TemporaryDirectory(prefix="igcc-log-check-") as name:
        tmp = Path(name).resolve()
        root = tmp / "unpacked package"
        subprocess.run(["dpkg-deb", "--raw-extract", archive, root], check=True)
        fields = {}
        for line in (root / "DEBIAN/control").read_text().splitlines():
            if not line.startswith(" "):
                key, value = line.split(":", 1)
                require(key not in fields, "repeated control field")
                fields[key] = value.strip()
        require((fields["Package"], fields["Version"], fields["Architecture"]) ==
                ("igcc-log", "0.3.1", arch), "unexpected package identity")
        require(not {"Breaks", "Conflicts", "Replaces"} & fields.keys(), "unsafe package migration")
        require(fields["Depends"].startswith("python3 (>= 3.9), libc6") and
                not any(s in fields["Depends"].lower() for s in ("igcc", "rust", "qt")),
                "unexpected runtime dependencies")
        check_files(root, arch)
        launcher = root / COMMAND
        env = dict(os.environ, IGCC_LOG_BIN=str(launcher), IGCC_LOG_DIR=str(tmp / "events"),
                   HOME=str(tmp), TMPDIR=str(tmp), LC_ALL="C")
        alias = tmp / "launcher"
        alias.symlink_to(launcher)
        query = ["--summary", "--json"]
        result = subprocess.run([alias, *query], cwd=tmp, env=env, stdout=subprocess.PIPE,
                                check=True, timeout=15)
        require(json.loads(result.stdout)["events"] == 0, "unexpected initial log")
        # A misplaced binary must not quietly use an older host writer.
        detached = tmp / "separate/usr/bin/igcc-log"
        detached.parent.mkdir(parents=True)
        shutil.copy2(launcher, detached)
        result = subprocess.run([detached, *query], cwd=tmp, env=env, capture_output=True, timeout=15)
        require(result.returncode != 0, "this binary depends on an installed writer")
        subprocess.run([sys.executable, "-B", HERE / "test.py"], cwd=tmp, env=env, check=True)
        if cmake:
            subprocess.run(["bash", HERE / "cmake-check", "--system"], cwd=tmp, env=env, check=True)
        print("PASS igcc-log 0.3.1", arch, "native package and relocated launcher")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("archive", type=Path)
    p.add_argument("--cmake", action="store_true", help="also exercise GCC and G++ with CMake/Ninja")
    args = p.parse_args()
    check(args.archive.resolve(strict=True), args.cmake)
