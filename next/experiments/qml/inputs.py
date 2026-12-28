#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Reproduce one complete group of Qt Quick Controls Basic .qml inputs from a bare Git tree."""
from argparse import ArgumentParser
from hashlib import sha256
import json
import lzma
from pathlib import Path
import re
import subprocess

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
PIN = "75534f3e7fff24ed7ccb364e2ed9950a73da879f"
DIRECTORY = "src/quickcontrols/basic/"
START = "QuickControls2Basic_"
END = "_qml.cpp"
REPORT = HERE/"inputs.json"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(data):
    return sha256(data).hexdigest()


def names():
    survey = json.loads((HERE.parents[1]/"review/qt-groups.json").read_text())
    data = lzma.decompress((ROOT/"releases/0.4.0/github/plans/real-gcc/compile_commands.json.xz").read_bytes())
    require(digest(data) == survey["inputs"]["commands"], "unexpected Qt compile database")
    rows = json.loads(data)
    group, = (v for v in survey["blocks"]["qml-plan"]
              if "/qtdeclarative/"+DIRECTORY+".rcc/qmlcache/" in rows[v[0]]["file"])
    result = []
    for index in group:
        obj = Path(rows[index]["file"]).name
        require(re.fullmatch(START+r"[A-Za-z0-9]+"+re.escape(END), obj), obj)
        result.append(obj[len(START):-len(END)]+".qml")
    require(len(set(result)) == len(result) == 64, "expected all 64 controls")
    return result


def read_tree(directory):
    cmd = ["git", "--no-replace-objects", "--git-dir", str(directory)]
    require(subprocess.check_output([*cmd, "rev-parse", "--verify", PIN+"^{commit}"]).strip() == PIN.encode(),
            "qtdeclarative revision")
    output = subprocess.check_output([*cmd, "ls-tree", "-r", "-z", PIN, "--", DIRECTORY])
    files = {}
    for row in output.rstrip(b"\0").split(b"\0"):
        prefix, name = row.split(b"\t", 1)
        mode, kind, key = prefix.split()
        if mode == b"100644" and kind == b"blob":
            files[name.decode()] = key
    result = {}
    for name in names():
        oid = files[DIRECTORY+name]
        data = subprocess.check_output([*cmd, "cat-file", "blob", oid])
        require(0 < len(data) <= 65536, "unexpected input")
        result[name] = data
    return result


def manifest():
    data = json.loads(REPORT.read_text())
    require(data["format"] == 1 and data["qtdeclarative"] == PIN, "source identity")
    result = data["files"]
    require(all(re.fullmatch("[A-Za-z0-9]+[.]qml", name) and re.fullmatch("[a-f0-9]{64}", value)
                for name, value in result.items()) and len(result) == 64, "QML input list")
    return result


def check(folder):
    expected = manifest()
    for name, value in expected.items():
        path = folder/name
        require(path.is_file() and not path.is_symlink() and digest(path.read_bytes()) == value, name)
    return list(expected)


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("--git", type=Path, help="a bare qtdeclarative.git containing the pinned commit")
    cli.add_argument("--extract", type=Path, help="new directory for private benchmark inputs")
    cli.add_argument("--record", action="store_true")
    args = cli.parse_args()
    require(args.git or not (args.record or args.extract), "--git required")
    if args.git:
        data = read_tree(args.git)
        hashes = {k: digest(v) for k, v in data.items()}
        if args.record:
            with REPORT.open("x") as f:
                json.dump(dict(format=1, qtdeclarative=PIN, files=hashes), f, indent=2)
                f.write("\n")
        require(hashes == manifest(), "different source bytes")
        if args.extract:
            args.extract.mkdir()
            for k, blob in data.items():
                (args.extract/k).write_bytes(blob)
            check(args.extract)
    require(list(manifest()) == names(), "different inputs or order")
    print(len(names()), "Qt Quick Controls Basic inputs in compile database order")
