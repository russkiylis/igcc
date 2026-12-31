#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Check both vector contents and error messages for explicit template parameters."""
from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from compare import cc
from diagnostics import AFTER, probes

# A declaration following an error marker has index 1 in upstream GCC
# even after two valid predecessors. Preserve that behavior exactly.
RECOVERY = {
    "marker_first": ("Missing N, class B", "! B@1"),
    "marker_mid": ("class A, int Z, Missing N, class B", "A@0 Z@1 ! B@1"),
    "marker_last": ("class A, int Z, Missing N", "A@0 Z@1 !"),
    "two_markers": ("class A, Missing M, Unknown U, class B", "A@0 ! ! B@1"),
    "hole": ("class A, , class B", "A@0 _@1 B@2"),
}
PREFIX = b"parmtail-vector "


def call(image, path, opts, work, good):
    env = dict(LC_ALL="C", PATH="/usr/bin:/bin", SOURCE_DATE_EPOCH="1750000000", TMPDIR=str(work))
    p = subprocess.run([image, *opts, path, "-o", "/dev/null"], cwd=work, env=env,
                       capture_output=True, timeout=90)
    if (p.returncode != int(not good) or p.stdout or b"internal compiler error" in p.stderr
            or not good and b"error:" not in p.stderr):
        raise ValueError((path.name, p.returncode, p.stderr[:200]))
    return p.stderr


def inspect(images, path, opts, work, good):
    control, trial = [call(img, path, opts, work, good) for img in images]
    if control != trial:
        raise ValueError("different vectors or diagnostics: " + path.name)
    result = []
    for line in trial.splitlines():
        if line.startswith(PREFIX):
            length, *fields = line[len(PREFIX):].decode().split()
            if int(length) != len(fields):
                raise ValueError((path.name, length, fields))
            result.append(fields)
    if not result:
        raise ValueError("missing trace " + path.name)
    return result


def exercise(images, work, source, sysroot, private):
    data = dict(images=[cc.digest(img) for img in images], recovery={}, checks={}, qt={})
    if len(set(data["images"])) != 2:
        raise ValueError("need two distinct trace images")
    plain = cc.options(None, None)
    for key, (params, expected) in RECOVERY.items():
        path = work / (key + ".cc")
        path.write_text(f"template<{params}> struct Bad {{}};\n{AFTER}\n")
        vectors = inspect(images, path, plain, work, False)
        if vectors != [expected.split(), ["U@0", "N@1"]]:
            raise ValueError((key, vectors))
        data["recovery"][key] = vectors
    for key, std, text, good in probes():
        path = work / (key + ".cc")
        path.write_text(text)
        opts = [x for x in plain if not x.startswith("-std=")] + ["-std=c++" + std]
        vectors = inspect(images, path, opts, work, good)
        data["checks"][key] = sha256(json.dumps(vectors).encode()).hexdigest()
    if source:
        opts = cc.options(sysroot, source, private)
        for name, relative in cc.QT.items():
            path = source / relative
            vectors = inspect(images, path, opts, work, True)
            hist = Counter(map(len, vectors))
            data["qt"][name] = dict(input=cc.digest(path), counts=dict(sorted(hist.items())),
                                    lists=len(vectors), parameters=sum(map(len, vectors)),
                                    avoided_edges=sum(n*(k-1)*(k-2)//2 for k,n in hist.items()))
    return data


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    for name in ("control", "trial", "temp"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--source", type=Path)
    parser.add_argument("--private", type=Path)
    parser.add_argument("--sysroot", type=Path, default=Path("/"))
    args = parser.parse_args()
    images = [img.resolve(strict=True) for img in (args.control, args.trial)]
    with TemporaryDirectory(dir=args.temp.resolve()) as tmp:
        print(json.dumps(exercise(images, Path(tmp), args.source.resolve() if args.source else None,
                                  args.sysroot.resolve(), args.private.resolve() if args.private else None),
                         indent=2))
