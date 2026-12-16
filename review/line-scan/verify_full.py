#!/usr/bin/env python3
"""Check GCC diagnostic output summaries and exact binary identities offline."""
from collections import Counter
import json
from pathlib import Path
import re

from diagnostics import ENDINGS, digest, layouts

HERE = Path(__file__).resolve().parent
DATA = HERE / "data"


def read(key):
    return json.loads((DATA/(key+".json")).read_text())


def require(condition, label):
    if not condition:
        raise ValueError(label)


def builds(lang):
    suffix, exe, stock = {
        "c++": ("", "cc1plus", "83afb477da92b95eced28fc567f1f7f04edf367be37f99ddf32c4ea46cdaa2ed"),
        "c": ("-c", "cc1", "8b4cebfca2ac1ac9edbdac9b335830d8ad27372e930e3c816ea3018b4fdb9fbc")
    }[lang]
    reference = read("build-control"+suffix)
    candidate = read("build-resume"+suffix)
    require(not reference["patches"], "control patch")
    require(candidate["patches"] == [["resume.patch", digest((HERE/"resume.patch").read_bytes())]],
            "resume patch")
    require(reference["profile"] == candidate["profile"], "training profile")
    for key in (exe, "checksum"):
        require(reference[key][0] == reference[key][1] == candidate[key][0] != candidate[key][1], key)
    for name in reference["changed"].keys() - {exe+"-checksum.o"}:
        pair = reference["changed"][name]
        require(pair[0] == pair[1], "non-identical control "+name)
    for name in ("input.o", "libcommon.a"):
        first, last = candidate["changed"][name]
        require(reference["changed"][name][0] == first != last, "changed input "+name)
    require(set(candidate["changed"]) == {"input.o", "libcommon.a", exe+"-checksum.o"},
            "unexpected compiler objects")
    return {"debian": stock, "control"+suffix: reference[exe][1],
            "resume"+suffix: candidate[exe][1]}


def check(report, frontends, repeat, lang="c++"):
    require(report["language"] == lang and report["repeats"] == repeat, "wrong run")
    require({k: info["frontend"] for k, info in report["compilers"].items()} == frontends,
            "compiler identity")
    totals = {k: Counter() for k in frontends}
    rows = report["cases"]
    settings = list(layouts(repeat))
    require(len(rows) == len(settings), "incomplete case list")
    for (fmt, size, before, count), row in zip(settings, rows):
        require([row["format"], row["size"], row["before"]] == [fmt, size, before.hex()],
                "unexpected input")
        oracle = row["oracle"]
        require(oracle["error"] and (oracle["shown"] or fmt == "json") and not oracle["ice"]
                and not oracle["confused"] and oracle["code"] == 1 and oracle["bytes"] > 50
                and re.fullmatch("[0-9a-f]{64}", oracle["stderr"]), "invalid LF control")
        expected = [(ending, n) for ending in ENDINGS
                    for n in range(count if ending in ("none", "cr") else 1)]
        require(expected == [(v["ending"], v["step"]) for v in row["trials"]], "schedule")
        for step in row["trials"]:
            changes = step["differences"]
            require(set(changes) <= set(frontends), "unknown compiler")
            for tag, total in totals.items():
                actual = changes.get(tag, oracle)
                require(set(actual) == set(oracle) and (tag in changes) == (actual != oracle),
                        "bad difference record")
                total["changed" if actual != oracle else "match"] += 1
                total["confused"] += actual["confused"]
                total["ice"] += actual["ice"]
    require(report["counts"] == {k: dict(v) for k, v in totals.items()}, "incorrect totals")
    for k in ("resume", "resume-c", "installed"):
        if k in totals:
            require(totals[k]["changed"] == 0, "regression for "+k)
    return totals


def verify():
    hashes = builds("c++")
    for key, repeat, names in (("baseline", 2, ["debian", "control"]),
                               ("candidate", 4, list(hashes))):
        rows = read(key)
        totals = check(rows, {name: hashes[name] for name in names}, repeat)
        require(totals["debian"]["confused"] and totals["control"]["confused"], "no reproducer")
        print(key, {name: dict(summary) for name, summary in totals.items()})
    require([k["oracle"] for k in read("baseline")["cases"]] ==
            [k["oracle"] for k in read("candidate")["cases"]], "LF controls changed")
    totals = check(read("c"), builds("c"), 4, "c")
    require(totals["debian"]["confused"] and totals["control-c"]["confused"], "no C reproducer")
    print("c", {name: dict(summary) for name, summary in totals.items()})


if __name__ == "__main__":
    verify()
