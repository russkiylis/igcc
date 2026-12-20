#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Measure growth of the initial C++ token buffer. Time builds without counters."""
from argparse import ArgumentParser
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent/"members"))
from count import quick, require
from observe import load, run_pair

KEYS = "width prefix initial length slots growth copied".split()
SOURCE = "fded0196d43094e6af0992abbcd0dd10ea734ed030f8a48d1afc12fec1592e9c"


def parse(data):
    lines = [s for s in data.splitlines(keepends=True) if s.startswith(b"igcc-token-v1 ")]
    require(len(lines) == 1, "missing buffer report")
    return dict(zip(KEYS, map(int, lines[0].split()[1:]), strict=True)), data.replace(lines[0], b"")


def build(control, obj, name):
    require(control == load(HERE.parent/"members/result.json")["builds"]["control"], "wrong control")
    require(name in ("tokenmeter", "token8", "token32") and name == obj["variant"]
            and obj["patch"] == quick.digest(HERE/(name+".patch"))
            and obj["cc1plus"] != control["cc1plus"] and obj["manifest"] == control["manifest"]
            and obj["jobs"] == control["jobs"], "wrong variant")
    require(all(obj["base"][k] == v for k, v in control["base"].items()) and
            obj["base"]["src/gcc/cp/parser.cc"] == SOURCE, "different input")


def check(data):
    build(data["control"], data["tokenmeter"], "tokenmeter")
    expected = {c["id"]: c["object_sha256"] for c in load(quick.LIST)["cases"]}
    require(data["rows"].keys() == expected.keys() and
            data["archive_sha256"] == load(quick.BASE/"quick.json")["archive_sha256"], "archive")
    copied = tokens = 0
    for label, item in data["rows"].items():
        require(item["control"] == item["tokenmeter"] == expected[label], "object mismatch")
        c = item["counters"]
        require(set(c) == set(KEYS) and all(type(v) is int and v >= 0 for v in c.values()), label)
        require((c["width"], c["prefix"], c["initial"]) == (16, 8, 32767) and c["growth"] < 20,
                "unexpected vector layout")
        # Check GCC's measured sizes against the power-of-two allocation classes on this target.
        first = 512 * 1024
        final = first << c["growth"]
        require(c["slots"] == (final-8)//16 and 0 < c["length"] <= c["slots"] and
                (c["growth"] == 0 or c["length"] > (final//2-8)//16)
                and c["copied"] == final-first, "unexpected growth " + label)
        tokens += c["length"]
        copied += c["copied"]
        print(label, c["length"], c["growth"], c["copied"])
    print(tokens, "tokens,", copied, "bytes copied")


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("result", type=Path)
    p.add_argument("--run", type=Path)
    p.add_argument("--archive", type=Path)
    p.add_argument("--screen", nargs="+", choices=["token8", "token32"])
    args = p.parse_args()
    if args.run:
        require(args.archive, "missing Qt input")
        run_pair(args, "tokenmeter", "IGCC_TOKEN_BUFFER", build, parse)
    data = load(args.result)
    check(data)
    if args.screen:
        from check_filter import check_screen
        same = load(HERE.parent/"fold/data/again-syntax.json")
        for name in args.screen:
            obj, series, qt = [load(args.result.parent/(name+"-"+kind+".json"))
                               for kind in ("build", "syntax", "screen")]
            build(data["control"], obj, name)
            score, real = check_screen(data["control"], data["tokenmeter"], name, obj, series, same, qt)
            print(name, score["metrics"], real["median_seconds"], real["speedup"])
