#!/usr/bin/env python3
"""Verify all 256 input bytes at 64 offsets and 32 alignments in the libcpp patches."""
import argparse
import json
from pathlib import Path
import tempfile
from scan import BOUNDARIES, HERE, LEX, build, digest, require, run

PATCHES = ("dispatch.patch", "dispatch-lut.patch", "dispatch-v2.patch")


def verify(doc):
    require(doc["lex"] == LEX and doc["code"] == digest(HERE/"direct.cc")
            and doc["shared"] == digest(HERE/"scan.cc"), "code mismatch")
    require(list(doc["patches"]) == list(PATCHES), "patch list")
    for name, row in doc["patches"].items():
        require(row["patch"] == digest(HERE/name), "patch changed")
        for cc in ("clang", "gcc"):
            matches = [f"guard {BOUNDARIES}", "dispatch avx2, exhaustive 524288"]
            if not doc["avx2"]:
                matches[1] = "dispatch " + ("sse2" if cc=="clang" else "legacy") + ", exhaustive 524288"
            require(row[cc] == matches, "incorrect dispatch or guard coverage")
            print(name, cc, *matches)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("out", type=Path)
    p.add_argument("--work", type=Path)
    p.add_argument("--check", action="store_true")
    args = p.parse_args()
    if args.check:
        return verify(json.loads(args.out.read_text()))
    doc = dict(lex=LEX, code=digest(HERE/"direct.cc"), shared=digest(HERE/"scan.cc"), patches={})
    for name in PATCHES:
        with tempfile.TemporaryDirectory(dir=args.out.resolve().parent) as td:
            tmp = Path(td)
            binary = build(args.work.resolve(), tmp, tmp, "direct", patch=name)
            gcc = tmp / "direct-gcc"
            row = doc["patches"][name] = dict(patch=digest(HERE/name), clang_sha256=digest(binary),
                                              gcc_sha256=digest(gcc), clang=run(binary).splitlines(),
                                              gcc=run(gcc).splitlines())
            doc.setdefault("avx2", "dispatch avx2," in row["clang"][-1])
    verify(doc)
    args.out.write_text(json.dumps(doc, indent=2)+"\n")


if __name__ == "__main__":
    main()
