#!/usr/bin/env python3
"""Assemble the two test inputs from the pinned 0.4.0 tree, never from dist/."""
import argparse
import copy
from hashlib import sha256
import io
from pathlib import Path
import subprocess
import tarfile

ROOT = Path(__file__).resolve().parents[1]
BASE = "6134bef5ebf50369254ad5a9243700d1fa3ab44c"
SOURCE = "gcc/cp/decl2.cc"
INPUTS = {
    "tools/build-gcc": "a7f45206e220eb4dd872a2330bcbe60460743f7e333a624e20483a4c1724e49a",
    "review/backtrace/smoke.py": "a37b220a6e755c8945146ad5b9790b3f01e863eb94f813b601b8270d4f9ab9a4",
    "review/walk/visibility2.patch": "15e5f7ed38c8d1e292ea52c3a05e3666cbb4282ea8f1fb496c369ca275c25f37",
    SOURCE: "c3a7b3d225a4e694093e0992778ee56b9c2b6d38901bd284ff784d3791d75b64"
}


def verified(name, data):
    if sha256(data).hexdigest() != INPUTS[name]:
        raise ValueError(f"unexpected content for {name}")
    return data


def replace(data, old, new):
    if data.count(old) != 1:
        raise ValueError(f"expected exactly one occurrence of {old!r}")
    return data.replace(old, new)


def patched_digest(snapshot, change):
    # The two hunks only insert lines. Independently compute the expected
    # source hash without relying on the host patch program or extracting tar.
    with tarfile.open(snapshot) as source:
        content = verified(SOURCE, source.extractfile(SOURCE).read())
    lines = content.splitlines(keepends=True)
    diff = verified("review/walk/visibility2.patch", change).splitlines(keepends=True)
    for pos, start, count in [(2755, 75, 3), (2749, 3, 71)]:
        block = diff[start:start + count]
        if len(block) != count or any(not ln.startswith(b"+") for ln in block):
            raise ValueError("unexpected diff hunk")
        lines[pos:pos] = [ln[1:] for ln in block]
    return sha256(b"".join(lines)).hexdigest()


def assemble(destination, snapshot, variant):
    data = subprocess.check_output(["git", "archive", "--format=tar", BASE], cwd=ROOT)
    edits = {p: verified(p, (ROOT / p).read_bytes())
             for p in ("tools/build-gcc", "review/backtrace/smoke.py")}
    edits["VERSION"] = f"0.4.1~exp{variant}\n".encode()
    new_file = None
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:") as archive:
        if variant == 2:
            change = (ROOT / "review/walk/visibility2.patch").read_bytes()
            digest = patched_digest(snapshot, change)
            new_file = "patches/simple-type-visibility.patch"
            edits[new_file] = change
            for suffix in ("", "-amd64"):
                path = f"patches/gcc14{suffix}.sha256"
                entries = archive.extractfile(path).read().splitlines()
                if any(SOURCE.encode() in row for row in entries):
                    raise ValueError("manifest already includes decl2.cc")
                entries.append(f"{digest}  {SOURCE}".encode())
                edits[path] = b"\n".join(sorted(entries, key=lambda r: r[66:])) + b"\n"
            script = replace(edits["tools/build-gcc"], b"line-resume pch-close pch-defns; do",
                             b"line-resume pch-close pch-defns simple-type-visibility; do")
            script = replace(script, b"! -e stamps/igcc-pch-defns &&",
                             b"! -e stamps/igcc-simple-type-visibility &&")
            edits["tools/build-gcc"] = replace(script, b"the diagnostics and PCH fixes",
                                                b"the visibility experiment")
        items = archive.getmembers()
        names = {item.name for item in items}
        additions = ["review/backtrace/smoke.py"] + ([new_file] if new_file else [])
        if set(edits) - names != set(additions):
            raise ValueError("unexpected git tree layout")
        for path in additions:
            added = copy.copy(archive.getmember("patches/pch-defns.patch"))
            added.name = path
            items.append(added)
        with tarfile.open(destination, mode="x:", format=tarfile.GNU_FORMAT) as target:
            for item in items:
                entry = copy.copy(item)
                if entry.name in edits:
                    body = edits[entry.name]
                    entry.size = len(body)
                    target.addfile(entry, io.BytesIO(body))
                else:
                    target.addfile(entry, archive.extractfile(item) if item.isfile() else None)
    print(sha256(destination.read_bytes()).hexdigest(), destination)
    print(sha256(edits["tools/build-gcc"]).hexdigest(), "tools/build-gcc")
    if new_file:
        print(digest, SOURCE)


if __name__ == "__main__":
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("destination", type=Path)
    args.add_argument("--snapshot", type=Path, default=ROOT / "build/compiler-review.tar")
    args.add_argument("--variant", type=int, choices=(1, 2), default=2)
    options = args.parse_args()
    assemble(options.destination, options.snapshot, options.variant)
