#!/usr/bin/env python3
"""Count possible fold spellings by token neighbours on trusted, preprocessed C++."""
from argparse import ArgumentParser
from collections import Counter, deque
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

OPS = set("""plus minus star slash percent caret amp pipe lessless greatergreater
    plusequal minusequal starequal slashequal percentequal caretequal ampequal pipeequal
    lesslessequal greatergreaterequal equal equalequal exclaimequal less greater lessequal
    greaterequal ampamp pipepipe comma periodstar arrowstar""".split())


def classify(tokens):
    counts = Counter(ellipsis=0, left=0, right=0, binary=0, comma_ambiguous=0, tokens=0)
    window = deque(["start"], maxlen=3)
    for token in tokens:
        window.append(token)
        counts["tokens"] += token != "eof"
        if len(window) < 3 or window[1] != "ellipsis":
            continue
        counts["ellipsis"] += 1
        a, _, b = window
        if a == "comma" and b == "r_paren":
            # Both a unary comma fold and a C-style variadic declaration end here.
            counts["comma_ambiguous"] += 1
        elif a == "l_paren" and b in OPS:
            counts["left"] += 1
        elif a in OPS and b == "r_paren":
            counts["right"] += 1
        elif a in OPS and a == b:
            counts["binary"] += 1
    return counts


def tokens(stream):
    for line in stream:
        match = re.match(rb"^([a-z0-9_]+) '", line)
        if match:
            kind = match[1].decode("ascii")
            yield kind
            if kind == "eof":
                return
    raise ValueError("truncated token stream")


def report(source, standard):
    with tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parent) as tmp:
        with source.open("rb") as f:
            digest = hashlib.file_digest(f, "sha256").hexdigest()
        command = ["clang++", "-x", "c++-cpp-output", "-std="+standard, "-fsyntax-only",
                   "-Xclang", "-dump-tokens", str(source.resolve())]
        with subprocess.Popen(command, stderr=subprocess.PIPE, stdout=subprocess.DEVNULL,
                              cwd=tmp, env=os.environ | {"TMPDIR": tmp}) as p:
            counts = classify(tokens(p.stderr))
            if p.wait() != 0:
                raise ValueError("tokenization failed")
    return dict(source=digest, standard=standard, counts=dict(counts))


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("source", type=Path)
    p.add_argument("--standard", default="c++17", choices=("c++17", "c++20"))
    args = p.parse_args()
    print(json.dumps(report(args.source, args.standard), indent=2))
