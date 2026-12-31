#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Differential checks on standalone template cases, independent of DejaGNU."""
from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory

from compare import cc


def selected(source):
    template = source / "gcc/testsuite/g++.dg/template"
    for path in sorted(template.glob("*.C")):
        text = path.read_bytes()
        if re.search(rb"template\s*<", text) and not re.search(rb"#|dg-(additional-)?options|dg-ice", text):
            yield path.name, text


def compare(source, images, root):
    root = Path(root)
    src = root / "case.cc"
    asm = root / "case.s"
    env = dict(LC_ALL="C", PATH="/usr/bin:/bin", SOURCE_DATE_EPOCH="1750000000", TMPDIR=str(root))

    def run(image):
        asm.unlink(missing_ok=True)
        process = subprocess.run([image, *cc.options(None, None), src.name, "-o", asm.name],
                                 capture_output=True, cwd=root, env=env, timeout=30)
        if (process.stdout or process.returncode not in (0, 1)
                or b"internal compiler error" in process.stderr
                or (process.returncode and b"error:" not in process.stderr)):
            raise ValueError((name, process.returncode, process.stderr[:256]))
        return process.returncode, process.stderr, asm.read_bytes() if asm.exists() else b""

    counts, evidence = Counter(), sha256()
    for name, data in selected(source):
        src.write_bytes(data)
        left, right = (run(image) for image in images)
        if left != right:
            raise ValueError("different products " + name)
        code, diagnostics, assembly = left
        if not code and not assembly:
            raise ValueError("missing assembly " + name)
        counts["rejected" if code else "accepted"] += 1
        evidence.update(f"{name} {code}\n".encode())
        for blob in (data, diagnostics, assembly):
            evidence.update(sha256(blob).digest())
    if not counts["accepted"] or not counts["rejected"]:
        raise ValueError("expected both accepted and rejected inputs")
    return dict(counts=dict(counts), evidence=evidence.hexdigest())


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    for name in ("control", "trial", "source", "temp"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    images = [x.resolve(strict=True) for x in (args.control, args.trial)]
    hashes = [cc.digest(x) for x in images]
    if len(set(hashes)) != 2:
        parser.error("need distinct images")
    with TemporaryDirectory(dir=args.temp.resolve()) as folder:
        result = compare(args.source, images, folder)
    if [cc.digest(x) for x in images] != hashes:
        raise ValueError("compiler changed")
    print(json.dumps(dict(images=hashes, **result), indent=2))
