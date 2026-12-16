"""Normalize the known igcc patches in the Debian 14.2.0-19 review corpus."""
from hashlib import sha256
from pathlib import Path
import re

PATCHES = Path(__file__).resolve().parent.parent / "patches"
BASE = {
    "gcc/ggc-common.cc": ("ggc-headroom.patch",
                          "a879b02eda30fa3ce277c65bd1232f77bd769975ecd875575703ba93025b4b2d"),
    "gcc/cp/name-lookup.cc": ("skip-namespace.patch",
                              "015765a0a3816df162644394697bb3799e2a4156a6ca80fc88be0e53369ee9b3"),
    "gcc/input.cc": ("line-resume.patch",
                     "09b27bfb5bac7aa55ac17f2879a5e9d35ed1389e4145a33535af4a4644a64d96"),
    "gcc/c-family/c-pch.cc": ("pch-close.patch",
                              "92046cf6a2862e7ecf7900110e64cf54c3db17ccbab23cbdff995eb510832732"),
    "libcpp/pch.cc": ("pch-defns.patch",
                       "f6e5be5c9379284ffb74787e5267bf887de688b9d1279bbc506489040904cd88"),
}
POST = {path: digest for digest, path in
        (line.split() for line in (PATCHES/"gcc14.sha256").read_text().splitlines())}
HUNK = re.compile(rb"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@$")


def reverse(data, patch):
    """Reverse our zero-context diffs in memory, with no fuzz or path access."""
    lines = data.split(b"\n")
    chunks = patch.rstrip(b"\n").split(b"\n@@ ")[1:]
    for block in reversed(chunks):
        header, *changes = block.split(b"\n")
        match = HUNK.fullmatch(b"@@ " + header)
        if not match:
            raise ValueError("unsupported hunk")
        _, before, start, after = (int(n or 1) for n in match.groups())
        old = [s[1:] for s in changes if s.startswith(b"-")]
        new = [s[1:] for s in changes if s.startswith(b"+")]
        off = start - int(after > 0)
        if (len(old) != before or len(new) != after or len(changes) != before + after
                or not 0 <= off <= len(lines) or lines[off:off+after] != new):
            raise ValueError("expected exact zero-context diff")
        lines[off:off+after] = old
    return b"\n".join(lines)


def original(path, data):
    if path not in BASE:
        return data
    patch, digest = BASE[path]
    actual = sha256(data).hexdigest()
    if actual == digest:
        return data
    if actual != POST[path]:
        raise ValueError(f"Unknown source revision {path} ({actual})")
    clean = reverse(data, (PATCHES / patch).read_bytes())
    if sha256(clean).hexdigest() != digest:
        raise ValueError("Restored Debian source differs for "+path)
    return clean
