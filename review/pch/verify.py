#!/usr/bin/env python3
"""Verify source identities, traced file lifetimes, leak accounting and PCH timings offline."""
from collections import Counter
from hashlib import sha256
import json
from math import isfinite
from pathlib import Path
import random
import re
import statistics

HERE = Path(__file__).resolve().parent
DATA = HERE/"data"
STOCK = {
    "c": "8b4cebfca2ac1ac9edbdac9b335830d8ad27372e930e3c816ea3018b4fdb9fbc",
    "cxx": "83afb477da92b95eced28fc567f1f7f04edf367be37f99ddf32c4ea46cdaa2ed",
}


def read(name):
    return json.loads((DATA/(name+".json")).read_text())


def require(value, message):
    if not value:
        raise ValueError(message)


def identities(lang):
    exe = "cc1" if lang == "c" else "cc1plus"
    info = (HERE.parents[1]/"releases/0.3.0/build/build-info").read_text()
    current, = [l.split()[0] for l in info.splitlines() if l.endswith("  "+exe)]
    ids = dict(stock=STOCK[lang], installed=current)
    control = read("pch-control-"+lang)
    for i, label in enumerate(("control", "fix", "buffer")):
        doc = read("pch-"+label+"-"+lang)
        patches = ["close.patch", "defns.patch", "buffer.patch"][:(0, 2, 3)[i]]
        require(doc["patches"] == [[p, sha256((HERE/p).read_bytes()).hexdigest()] for p in patches],
                "patch identity")
        require(doc["review_checking"] == "release" and doc["profile"] is None, "test compiler")
        require(set(doc["changed"]) == {"c-family/c-pch.o", "libcpp/pch.o",
                                        "../libcpp/libcpp.a", exe+"-checksum.o"}, "object set")
        for k, v in doc["changed"].items():
            require(control["changed"][k] == [v[0]]*2 and (v[0] != v[1]) == bool(i), k)
        for k in (exe, "checksum"):
            a, b = doc[k]
            require(control[k] == [a, a] and (a != b) == bool(i), k)
        ids[label] = doc[exe][1]
    return ids


def traces(doc, binaries, fixed):
    for i, lang in enumerate(("c", "cxx")):
        ids = binaries[lang]
        require(set(doc) == set(ids), "unexpected variants")
        expected = doc["stock"][i]["include"]["object_sha256"]
        require(re.fullmatch("[0-9a-f]{64}", expected), "object digest")
        for key, rows in doc.items():
            row = rows[i]
            require(len(rows) == 2 and row["frontend"] == ids[key] and
                    row["language"] == ("c" if not i else "c++"), "trace identity")
            for method in ("include", "pragma"):
                data = row[method]
                require(data["object_sha256"] == expected and data["exit"] == 0, "output differs")
                require(data["bad_closes"] == int(key not in fixed and method == "pragma"),
                        "wrong close count")
                require(data["calls"]["close"] == 1 and data["calls"]["read"] > 0, "incomplete trace")
                if key == "buffer":
                    for syscall in ("read", "lseek"):
                        if syscall == "read" or method == "pragma":
                            require(data["calls"][syscall]*10 < doc["fix"][i][method]["calls"][syscall],
                                    "no reduction in "+syscall)


def leaks():
    def entries(mode):
        text = (DATA/("lsan-"+mode+".log")).read_text()
        sizes = Counter(int(n) for n in re.findall(r"leak of (\d+) byte\(s\) in 1 object", text))
        amount, count = re.search(r"SUMMARY: LeakSanitizer: (\d+) byte\(s\) leaked in (\d+)", text).groups()
        require(sum(sizes.values()) == int(count) and
                sum(k*v for k,v in sizes.items()) == int(amount), "allocation count")
        require(("cpp_prepare_state(" in text) == (mode == "control"), "macro allocation stack")
        return sizes
    require(entries("control") == entries("fix") + Counter({4096: 1}), "unexpected residual leaks")


def timings(fronts):
    cases = read("time-buffer")
    require([r["name"] for r in cases] == ["tiny-c", "tiny-cxx", "many", "wide", "qt"], "timing inputs")
    for case in cases:
        name = case["name"]
        lang = "c" if name == "tiny-c" else "cxx"
        require(case["language"] == lang and
                case["frontends"] == {k: fronts[lang][k] for k in ("fix", "buffer")}, "identities")
        require(list(case["series"]) == (["syntax", "object"] if name == "qt" else ["syntax"]), "stages")
        rng = random.Random(44)
        for phase, trial in case["series"].items():
            order = ["fix", "buffer"]
            rows = trial["samples"]
            require(len(rows) == 12, "timing rounds")
            if phase == "object":
                pair, = trial["artifacts"]
                require(len(pair) == 2 and all(re.fullmatch("[0-9a-f]{64}", h) for h in pair), "object/deps")
            for i in range(-1, len(rows)):
                if i % 2:
                    order.reverse()
                else:
                    rng.shuffle(order)
                if i >= 0:
                    require(rows[i]["order"] == order and all(
                        isfinite(rows[i][m][k]) and rows[i][m][k] > 0 for m in order
                        for k in ("wall_ms", "cpu_ms", "max_rss")), "schedule and timing")
            ratios = [r["buffer"]["wall_ms"]/r["fix"]["wall_ms"] for r in rows]
            print(name, phase, f"{sum(r < 1 for r in ratios)}/12, {(statistics.median(ratios)-1)*100:+.3f}%")


def main():
    ids = {lang: identities(lang) for lang in ("c", "cxx")}
    for experiment, keys in (("trace", ("stock", "installed", "control", "fix")),
                             ("buffer", ("stock", "fix", "buffer"))):
        traces(read(experiment), {lang: {k: v[k] for k in keys} for lang, v in ids.items()}, {"fix", "buffer"})
    leaks()
    print("PCH lifecycle, output and leak accounting verified")
    timings(ids)


if __name__ == "__main__":
    main()
