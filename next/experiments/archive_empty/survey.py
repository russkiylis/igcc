#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Compare two private archive writers against pinned, already packaged libraries."""
from argparse import ArgumentParser
from collections import Counter
from hashlib import file_digest, sha256
import io
import json
import os
from pathlib import Path
import re
import struct
import subprocess
import tarfile
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
CODE = HERE.parents[2] / "compiler/experimental/archive.cc"
PATCH = HERE / "empty.patch"
REPORT = HERE / "report.json"
CHECKSUM = HERE / "report.sha256"
BASE = "b0923df48e1fba6dfdfbab9dd23286c8785939a19a0657a507e94178e266a969"
PACKAGES = {
    "igcc_0.5.0~exp2_amd64.deb": "3276a5caf2c77f86de671d166981e54e6a76cd0fdd3e1271eb021c858610e8b5",
    "igcc_0.5.0~exp2_arm64.deb": "4ae3157e3fd75b3356b550ba173aa48a3bb3f081b208cdded1cbf70a3bcdc2a7",
    "libssl-dev_3.5.10-1~deb13u1_amd64.deb": "52ffcd5422192b8b351012cda12825e64eac316041cae498a3f7ece5687ef557",
}
FLAGS = ["-std=c++17", "-O3", "-Wall", "-Wextra", "-Werror", "-pedantic"]


def need(condition, message):
    if not condition:
        raise ValueError(message)


def sha(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def build(root):
    need(sha(CODE) == BASE, "changed control")
    source = root / "archive.cc"
    source.write_bytes(CODE.read_bytes())
    subprocess.run(["patch", "-s", "-f", "-F", "0", source.name], cwd=root,
                   input=PATCH.read_bytes(), check=True, timeout=30)
    for name, src in (("base", CODE), ("trial", source)):
        subprocess.run([os.environ.get("CXX", "c++"), *FLAGS, src, "-o", name],
                       cwd=root, check=True, timeout=180)
    return sha(source)


def members(data):
    """GNU members, preserving order, repeated basenames and header offsets."""
    need(data.startswith(b"!<arch>\n"), "archive signature")
    pos, extended = 8, b""
    while pos < len(data):
        h = data[pos:pos + 60]
        need(h[58:60] == b"`\n", "archive header")
        size = int(h[48:58])
        name = h[:16].rstrip().decode("ascii")
        body = data[pos + 60:pos + 60 + size]
        need(len(body) == size, "member size")
        if name == "//":
            extended = body
        elif name.startswith("/") and name[1:].isdigit():
            start = int(name[1:])
            name = extended[start:extended.index(b"/\n", start)].decode("ascii")
        elif name != "/":
            name = name.removesuffix("/")
        yield name, pos, body
        pos += 60 + size + size % 2
    need(pos == len(data), "archive padding")


def index(raw):
    count = int.from_bytes(raw[:4], "big")
    end = 4 + 4 * count
    offsets = struct.unpack(f">{count}I", raw[4:end])
    names = raw[end:].split(b"\0")
    need(count and len(names) > count and all(names[:count]) and not any(names[count:]),
         "symbol list")
    return list(zip(offsets, names[:count], strict=True))


def has_symbols(data, machine):
    need(data[:7] == b"\x7fELF\x02\x01\x01" and
         struct.unpack_from("<HH", data, 16) == (1, machine), "ELF object")
    start = struct.unpack_from("<Q", data, 40)[0]
    stride, count = struct.unpack_from("<HH", data, 58)
    need(stride == 64 and 1 < count < 0xff00, "section encoding")
    return any(struct.unpack_from("<I", data, start + i * stride + 4)[0] == 2
               for i in range(1, count))


def replay(root, data, machine):
    entries = list(members(data))
    need(entries[0][0] == "/", "missing GNU index")
    refs = index(entries[0][2])
    objects = [e for e in entries if e[0] not in ("/", "//")]
    owners = {pos for _, pos, body in objects if has_symbols(body, machine)}
    need(all(pos in owners for pos, _ in refs), "unexpected index owner")
    empty = len(objects) - len(owners)
    hashes = {}
    with TemporaryDirectory(dir=root) as tmp:
        where = Path(tmp)
        inputs = []
        for i, (name, _, body) in enumerate(objects):
            need(name and name not in (".", "..") and "/" not in name, "unsafe basename")
            path = Path(str(i)) / name
            (where / path.parent).mkdir()
            (where / path).write_bytes(body)
            inputs.append(path)
        for variant in ("base", "trial"):
            output = where / (variant + ".a")
            job = subprocess.run([root / variant, "--native", output.name, *inputs],
                                 cwd=where, capture_output=True, timeout=120)
            if variant == "base" and empty:
                need(job.returncode == 125 and not output.exists() and
                     job.stderr == b"igcc-archive: unsupported: symbol table\n",
                     "unexpected control refusal")
                hashes[variant] = None
            else:
                need(job.returncode == 0 and not job.stderr and output.read_bytes() == data,
                     "different archive")
                hashes[variant] = sha(output)
    return dict(reference=sha256(data).hexdigest(), **hashes, size=len(data),
                objects=len(objects), missing=empty, symbols=len(refs),
                long_names=sum(len(e[0]) > 15 for e in objects))


def extract(root, paths):
    packages = {sha(p): p for p in paths}
    need(len(paths) == len(PACKAGES) and set(packages) == set(PACKAGES.values()), "package hashes")
    result = {}
    for title, checksum in PACKAGES.items():
        data, = [body for name, _, body in members(packages[checksum].read_bytes())
                 if name == "data.tar.xz"]
        machine = 183 if title.endswith("_arm64.deb") else 62
        rows = result[title] = {}
        with tarfile.open(fileobj=io.BytesIO(data), mode="r|xz") as tar:
            for entry in tar:
                if entry.isfile() and entry.name.endswith(".a"):
                    key = Path(entry.name).name
                    need(key not in rows, "duplicate library")
                    rows[key] = replay(root, tar.extractfile(entry).read(), machine)
        print(title, len(rows), "archives checked", flush=True)
    return result


def summary(groups):
    need(set(groups) == set(PACKAGES), "package set")
    total = Counter()
    for title, rows in groups.items():
        need(rows, "empty package")
        for name, row in rows.items():
            need(re.fullmatch(r"lib[a-z+0-9_]+\.a", name) and
                 set(row) == {"base", "trial", "reference", "size", "objects", "missing",
                              "symbols", "long_names"}, "report fields")
            reference = row["reference"]
            need(re.fullmatch("[0-9a-f]{64}", reference) and row["trial"] == reference and
                 row["base"] == (None if row["missing"] else reference), "archive equality")
            for key in ("size", "objects", "missing", "symbols", "long_names"):
                need(type(row[key]) is int and row[key] >= 0, "invalid count")
                total[key] += row[key]
            need(0 <= row["missing"] < row["objects"] <= 4096 and
                 row["long_names"] <= row["objects"] and row["symbols"] and row["size"],
                 "archive counts")
            total.update(archives=1, baseline=int(row["base"] is not None))
    return dict(total)


def report(paths=None):
    need(sha(CODE) == BASE, "source identity")
    if paths:
        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            patched = build(root)
            groups = extract(root, paths)
    else:
        saved = json.loads(REPORT.read_bytes())
        groups, patched = saved["archives"], saved["patched"]
    need(re.fullmatch("[0-9a-f]{64}", patched) and patched != BASE, "trial identity")
    return dict(format=1, source=BASE, patched=patched, patch=sha(PATCH),
                script=sha(Path(__file__)), flags=FLAGS, packages=PACKAGES,
                archives=groups, summary=summary(groups))


def check(data):
    need(CHECKSUM.read_text() == sha(REPORT) + "  report.json\n", "report checksum")
    need(json.loads(REPORT.read_bytes()) == data, "different evidence")


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("--debs", nargs=3, type=Path, metavar="DEB")
    cli.add_argument("--record", action="store_true")
    opts = cli.parse_args()
    if opts.record:
        need(opts.debs and not (REPORT.exists() or CHECKSUM.exists()), "new report and local inputs")
    result = report(opts.debs)
    if opts.record:
        with REPORT.open("x") as f:
            f.write(json.dumps(result, sort_keys=True, indent=2) + "\n")
        with CHECKSUM.open("x") as f:
            f.write(sha(REPORT) + "  report.json\n")
    check(result)
    print(result["summary"])
