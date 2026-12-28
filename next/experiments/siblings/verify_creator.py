#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify the paired Qt Creator results, including optional fallback work."""
from argparse import ArgumentParser
from contextlib import nullcontext
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from verify_family import (EMPTY, HERE, RESULTS, compare_tool, digest, order, positive, raw,
                           require, sha, successful, times, verify_guard, verify_units)
import creator


def verify_group(doc, name, n, pairs, *, nested=False):
    require(doc["format"] == 1 and doc["archive"] == creator.prefixes.ARCHIVE_SHA
            and doc["plan"] == creator.prefixes.PLAN_SHA and doc["jobs"] == 1
            and doc["group"] == name and doc["count"] == n and len(doc["rounds"]) == pairs
            and doc["pch"] is doc["unity"] is False, "group settings")
    meta = doc["meta"]
    require(sha(meta["options"]) and sha(meta["prefix"]), "input identity")
    if nested:
        files = [x["file"] for x in meta["files"]]
        require(positive(meta["inner_cut"]) and all(sha(x["source"]) and sha(x["header"])
                and positive(x["cut"]) for x in meta["files"]), "private headers")
    else:
        files = sorted(meta["files"])
        require(all(sha(k) for k in meta["files"].values()) and positive(meta["cut"]), "source identity")
        if name == "lua":
            require(set(doc["generated"]) == {"moc", "include", "stderr"}
                    and all(sha(v) for v in doc["generated"].values())
                    and doc["generated"]["stderr"] == EMPTY and "texteditor.cpp" in files, "moc")
        else:
            require(doc["generated"] is None, "unexpected generated dependencies")
    require(len(set(files)) == n and [r["file"] for r in doc["released"]["rows"]] == files, "inputs")
    ref = creator.signatures(doc["released"])
    require(len({t["obj"] for t in ref}) == len({t["deps"] for t in ref}) == n, "repeated products")
    for item in ref:
        successful(item)
        require(positive(item["size"]), "object size")

    def check(group, live):
        require(creator.signatures(group) == ref and positive(group["ns"]), "different products")
        total = 0
        if live:
            require(all(positive(group[k]) for k in ("setup_ns", "rss_kib", "tokens")), "setup")
            total = group["setup_ns"]
        else:
            require("setup_ns" not in group, "unexpected setup")
        count = 0
        for row in group["rows"]:
            require(positive(row["ns"]), "object time")
            total += row["ns"]
            if "refused_ns" in row:
                require(live and sha(row["refusal"]) and row["refusal"] != EMPTY
                        and positive(row["refused_ns"]), "refusal")
                total += row["refused_ns"]
                count += 1
            elif live:
                require(positive(row["frontend_ns"]) and positive(row["assemble_ns"])
                        and row["frontend_ns"] + row["assemble_ns"] == row["ns"], "split timing")
        require(total <= group["ns"], "omitted work")
        return count

    check(doc["released"], False)
    refused = 0
    for i, row in enumerate(doc["rounds"]):
        order(row, i)
        check(row["direct"], False)
        refused += check(row["family"], True)
    a, b = times(doc)
    print(f"{name}, {n} objects: {a:.3f} -> {b:.3f} s, {a/b:.3f}x, {refused} ordinary fallbacks")
    return refused


def costs(data, lua):
    require(data["format"] == 1 and data["tool"] == lua["reference"]
            and data["options"] == lua["meta"]["options"]
            and set(data["files"]) == {"messagemanager.cpp", "settings.cpp"} and data["rounds"] == 2,
            "cost inputs")
    for name, file in data["files"].items():
        require(file["source"] == lua["meta"]["files"][name] and sha(file["obj"]) and sha(file["deps"])
                and len(file["sections"]) == 3 and positive(file["sections"][0])
                and all(positive(n) for n in file["symbols"].values()), "symbols")
        values = file["values"]
        require(len(values) == data["rounds"], "measurement count")
        names = ["phase parsing", "phase lang. deferred", "phase opt and generate"]
        for sample in values:
            require(positive(sample["TOTAL"]) and all(positive(sample[k]) for k in names)
                    and abs(sum(sample[k] for k in names) - sample["TOTAL"]) <= max(100, sample["TOTAL"]*0.03),
                    "phase times")
        cols = [sum(x[k] for x in values)/len(values)/1000 for k in ["TOTAL", *names]]
        print(name, "total / parse / deferred / opt+gen:", *(f"{t:.3f}" for t in cols))


def verify(root=RESULTS, source=None, archive=None):
    idx = json.loads((root/"creator.json").read_text())
    require(idx["format"] == 1 and idx["bolt"] is False and idx["cpus_allowed"] == 2, "host")
    require(idx["scripts"] == {k+".py": digest((HERE/(k+".py")).read_bytes())
                               for k in ("guard", "bench", "creator", "costs")}, "scripts")
    require(idx["reports"] == {k+".json.gz": digest(raw(root, k))
                               for k in ("lua", "lexer", "creator-guard", "costs")}, "reports")
    verify_units(idx, source, banner=True, large=True)
    docs = {key: json.loads(raw(root, key)) for key in ("lua", "lexer", "creator-guard")}
    for data in docs.values():
        compare_tool(data, idx["build"]["cc1plus"])
    verify_guard(docs["creator-guard"])
    costs(json.loads(raw(root, "costs")), docs["lua"])
    with TemporaryDirectory() if archive else nullcontext() as tmp:
        if archive:
            creator.unpack(Path(tmp).resolve(), archive)
        for name, n, pairs in (("lua", 14, 2), ("lexer", 3, 4)):
            doc = docs[name]
            verify_group(doc, name, n, pairs)
            if archive:
                _, expected = creator.group(Path(tmp).resolve(), name)
                require(doc["meta"] == expected, "changed sample")
    return docs


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("--source", type=Path)
    cli.add_argument("--archive", type=Path)
    args = cli.parse_args()
    verify(source=args.source, archive=args.archive)
