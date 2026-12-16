#!/usr/bin/env python3
"""Recompute counter totals and timing results without a compiler or VM."""
from collections import Counter
import json
from pathlib import Path
import tempfile

from experiment import HERE, PATCHES, compare, generated, sha
import verify as scopes
from verify import require
import screen


def read(name):
    return json.loads((HERE/"data"/(name+".json")).read_text())


def builds():
    expected = {"audit": ["audit.patch"], "direct": ["direct.patch"],
                "auditnew": ["direct.patch", "audit-direct.patch"]}
    skip = scopes.read("build-skip")
    compilers = {"skip": scopes.check_builds()["skip"]}
    for tag, patches in expected.items():
        report = read("build-"+tag)
        require(report["patches"] == skip["patches"]+[[name, sha(HERE/name)] for name in patches],
                tag+" patch order")
        require(report["profile"] == skip["profile"] and
                report["cc1plus"][0] == skip["cc1plus"][0], tag+" original build")
        require(set(report["changed"]) == {"cp/name-lookup.o", "cc1plus-checksum.o"},
                tag+" objects")
        compilers[tag] = report["cc1plus"][1]
    require(len(set(compilers.values())) == 4, "binary identities")
    return compilers


def verify():
    compilers = builds()
    counts = read("counts")
    require({k: compilers[k] for k in ("audit", "auditnew")} == counts["frontends"], "counter binaries")
    require(counts["patches"] == {p: sha(HERE/p) for p in PATCHES}, "instrumentation")
    base = scopes.check_counts(scopes.read("counts"), scopes.check_builds())
    hashes = {k: base[k]["sha256"] for k in (*scopes.PROJECTS, "shadow")}
    hashes["collisions"] = sha(HERE/"collisions.cc")
    with tempfile.TemporaryDirectory() as tmp:
        hashes.update({u.name: sha(u.source) for u in generated(Path(tmp))})
    rows = {u["name"]: u for u in counts["units"]}
    require(len(rows) == len(counts["units"]) and hashes == {n: u["sha256"] for n, u in rows.items()},
            "wrong or missing tests")
    totals = [Counter(), Counter()]
    for key, row in rows.items():
        a, b = row["audit"], row["auditnew"]
        compare(a, b)
        require(a["local_repeat"] == a["class_repeat"] == a["premarked"] == 0, key+" repeat")
        for i, values in enumerate((a, b)):
            require(all(type(v) is int and v >= 0 for v in values.values()), key+" negative count")
            require(values["previous_items"] == values["previous_saved"]
                    and values["previous_other"] == 0, key+" inactive level")
            if key in scopes.PROJECTS:
                totals[i].update(values)
        if key in base:
            require(a["accepted"] == base[key]["counts"]["total_saved"], key+" missing saves")
    times = read("time")
    require(times["rounds"] == 8, "round count")
    checked = scopes.check_measurements(times, "skip", "direct", frontend_digests=compilers, inputs=rows)
    require(checked == {(name, "syntax") for name in rows}, "timing coverage")
    for row in times["trials"]:
        require(row["outputs"]["stderr"] == rows[row["name"]]["stderr"], "instrumentation diagnostics")
    real = [t for t in times["trials"] if t["role"] == "project"]
    assessment = screen.screen(times, {(n, "syntax") for n in scopes.PROJECTS})
    require(not assessment["advance"], "update the conclusions")
    print("projects", scopes.overview(real))
    print("counts", totals[0], "new growth", totals[1]["grows"])
    diff = read("diff-3000")
    require(not diff["differences"] and not diff["upstream_crashes"] and
            diff["cases_sha256"] == "315a051b61ada3e64104c7928676c841dfd8160b9f27ad167249f6ad466135ae" and
            diff["results"] == {"gcc": {"same_object": 1469, "same_rejection": 31},
                                "g++": {"same_object": 1034, "same_rejection": 465, "assembler_temp_name": 1}},
            "differential results")
    print("checked", len(checked), "timings and counter records")


if __name__ == "__main__":
    verify()
