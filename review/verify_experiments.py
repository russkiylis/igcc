#!/usr/bin/env python3
"""Recheck CPU observations, microbenchmarks, build identities and paired timing records offline."""
import argparse
from contextlib import redirect_stdout
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
import re
import subprocess as sp
import sys

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE/v) for v in ("gc","simd","options")]
import audit
import measure
import semantics
from options import count as option_counts
import direct
import scan
import shuffle

BUILDS = {
    "avx": ("simd", "build"),
    "lut": ("simd", "lut-build"),
    "mix": ("gc", "mix-build"),
    "adaptive": ("gc", "adaptive-build"),
    "budget": ("gc", "budget-build"),
    "dev-drop": ("gc", "drop-build"),
    "dev-optdefault": ("options", "dev-optdefault-build"),
    "dev-pragma": ("options", "dev-pragma-build"),
}
# A complete balanced sample, independent of the recorded sample count.
SERIES = [
    ("gc","memory-guard",6,"plain032 limited032","eigen channel","debug"),
    ("bolt","bolt-effect",6,"plain032 bolt032","ninja fmt eigen channel","syntax debug opt"),
    ("simd","simd-fast",6,"base avx","ninja fmt eigen channel","syntax debug"),
    ("simd","simd-table",8,"base avx lut","ninja fmt eigen channel","syntax debug"),
    ("gc","simd-memory",6,"base avx avx@192 avx@320 avx@384 avx@448","eigen channel","debug"),
    ("gc","simd-mix",8,"base avx avx@320 mix mix@320 mix@384","channel","debug opt"),
    ("gc","simd-adaptive",6,"base mix@320 adaptive adaptive@256","channel","debug opt"),
    ("gc","simd-budget",6,"base budget","eigen channel","debug opt"),
    ("gc","gc-short",6,"dev-skip dev-drop","channel","debug syntax"),
    ("options","opt-short",8,"dev-skip dev-optdefault","eigen channel","syntax debug"),
    ("options","pragma-screen",8,"dev-skip dev-pragma","eigen channel","syntax debug"),
    ("options","pragma-repeat",12,"dev-skip dev-pragma","eigen channel","debug opt"),
]


def read(area, name):
    return json.loads((HERE/area/"data"/(name+".json")).read_bytes())


def require(ok, message):
    if not ok:
        raise ValueError(message)


def digest(p):
    return sha256(p.read_bytes()).hexdigest()


def build(area, name, exe="cc1plus"):
    doc = read(area, name)
    for fn, h in doc["patches"]:
        path = HERE.parent/"patches" if fn=="skip-namespace.patch" else (
            HERE/"simd" if fn.startswith("dispatch") else HERE/area)
        require(digest(path/fn) == h, str(path/fn))
    require(doc["patches"] and doc[exe][0] != doc[exe][1] and doc["checksum"][0]!=doc["checksum"][1],
            "unchanged core "+name)
    return doc


def check_scan():
    doc = read("simd","shuffle-fast")
    require(all(digest(HERE/"simd"/f)==h for f,h in doc["sources"].items()),"shuffle inputs")
    shuffle.verify(doc)
    for cpu,avx2 in (("ryzen", True), ("intel", False)):
        bench = read("simd","scan-"+cpu)
        checks = read("simd","direct-"+cpu)
        require(bench["avx2"] is avx2 and checks["avx2"] is avx2, cpu+" dispatch")
        scan.verify(bench)
        direct.verify(checks)
    for patch in direct.PATCHES:
        arm = read("simd", Path(patch).stem)
        require(arm["host"]=="aarch64" and arm["source"]==scan.LEX and
                arm["patch"]==digest(HERE/"simd"/patch) and arm["harness"]==digest(HERE/"lexer/scan.cc")
                and set(arm["compilers"])=={"g++-14","clang++-19"}, "ARM sources")
        for pair in arm["compilers"].values():
            a,b=pair["original"],pair["modified"]
            require(a["cases"]==b["cases"]==62400 and a["test_binary"]==b["test_binary"] and
                    a["lex_object"]!=b["lex_object"] and pair["changed_line_numbers"]==11
                    and pair["line_delta"]==(70 if patch=="dispatch-lut.patch" else 64),"ARM guard")
    case=read("simd","diff-simd")
    stock=json.loads((HERE.parent/"releases/0.3.1/amd64/diff-3000.json").read_text())
    require(case.pop("candidate") == "/work/dispatch02/combined" and stock.pop("candidate")=="installed"
            and case==stock, "3000-case compiler comparison")
    info = (HERE/"simd/data/intel-portable.log").read_text().splitlines()
    intel = read("simd","scan-intel")
    require(intel["scan"] == read("simd","scan-ryzen")["scan"] and
            intel["scan"]+"  v2/scan" in info and "dispatch sse2 cpu_avx2 0" in info and
            "cpus 4 sse2 4 avx 0 avx2 0" in info and info[-1] == "PASS", "same scanner on i3")
    cross = read("simd","cross-avx")
    semantics.check(cross)
    for lang, name, exe in (("c","c-build","cc1"),("c++","build","cc1plus")):
        binary = build("simd", name, exe)[exe][1]
        row = cross["languages"][lang]
        require(row["candidate"] == binary and binary+"  "+exe in info and
                not row["targets"][1]["avx2"] and len(row["scans"])==412, "Intel front end "+lang)
    subset = read("simd","cross-avx-diff")
    crashes = subset["upstream_crashes"]
    require(subset["candidate"] == "/work/portable" and not subset["differences"] and
            not subset["assembler_temp_names"] and len(crashes)==1 and
            crashes[0][0]=="g++.dg/cpp0x/vt-88982.C" and
            crashes[0][2][3].splitlines()[0] == crashes[0][3][3].splitlines()[0] and
            "internal compiler error" in crashes[0][2][3] and
            subset["results"]=={"gcc": {"same_object":295, "same_rejection":5},
                               "g++": {"same_object":210, "same_rejection":89, "upstream_ice":1}},
            "Intel compiler differences")


def check_profiles():
    scripts=HERE/"profiles"
    for label in ("bolt","thin","dev"):
        for mode in ("debug","syntax"):
            p=scripts/"data"/(label+"-"+mode+".json")
            d=read("profiles",p.stem)
            require(d["arch"]=="aarch64" and d["rounds"]==6 and d["mode"]==mode, "perf metadata")
            sp.run([sys.executable,"-B", scripts/"profile.py","check",p], stderr=sp.PIPE,check=True)
    sp.run([sys.executable,"-B", scripts/"self.py",scripts/"data/sample-ryzen.json","--check"],
           stdout=sp.PIPE,check=True)


def check_counts():
    binary=build("gc","gc-build")["cc1plus"][1]
    for mode in ("debug","syntax"):
        d=read("gc",mode)
        require(d["frontend"]==binary and d["patch"]==digest(HERE/"gc/counts.patch")
                and len(d["units"])==(4 if mode=="debug" else 5),"page measurement identity")
        for row in d["units"]:
            audit.validate(row["counts"], row["bins"])
    d=read("options","opt-count01")
    require(d["frontend"]==build("options","opt-count01-build")["cc1plus"][1]
            and d["patch"]==digest(HERE/"options/counts.patch") and len(d["units"])==6,"options")
    for row in d["units"]:
        option_counts.validate(row["counts"])
    build("options","target-count-build")


def check_series():
    base=read("profiles","sample-ryzen")["program"]
    frontends={"base":base,"dev-skip":read("profiles","dev-debug")["program"]}
    for label, (area, name) in BUILDS.items():
        b=build(area,name)
        if not label.startswith("dev-"):
            require(b["cc1plus"][0]==base, name+" wrong baseline")
        frontends[label]=b["cc1plus"][1]
    frontends["plain032"]="04c947d9286ff69a71c2b46dcfebb6fdd66bbaf1c36e06d78925b5e998853a56"
    frontends["bolt032"]="8a3333555f4163bd5219f03581db30bb964ec26f2dc6333c1904d821a6e0c93d"
    limits=build("gc","limits-build")
    c_limits=build("gc","limits-c-build","cc1")
    require(limits["cc1plus"][0]==frontends["plain032"] and
            c_limits["cc1"][0]=="d8d018706148e5d066d7c35d3f68031f2c75e388e499ddd85e16267b86383ca8",
            "wrong base for cgroup patch")
    frontends["limited032"]=limits["cc1plus"][1]
    results = (HERE/"gc/data/limits01-thresholds.txt").read_text().splitlines()
    expected_limits = {"hidden":262144,"host":327680,"large":327680,"less":262144,
                       "small":174762,"tiny":131072,"soft":131072}
    require(results == [f"{key} {c} {v} 327680 49152 131072" for key,v in expected_limits.items()
                        for c in ("gcc-14","g++-14")]+["PASS"], "GGC limits or user overrides")
    total=0
    for area,f,n,labels,units,modes in SERIES:
        d=read(area,f)
        machine="x86_64" if labels.startswith(("base","plain032")) else "aarch64"
        require(d["machine"]==machine and d["env"]==measure.ENV and d["seed"]==84154 and
                d["rounds"]==n and d["warmup"]==1 and list(d["variants"])==labels.split(),f+" identity")
        for label, meta in d["variants"].items():
            tag, _, val=label.partition("@")
            require(meta["frontend"]==frontends[tag],f+" executable")
            kb=1024*(int(val) if val else (320 if tag in ("budget","bolt032","plain032","limited032") else 256))
            require(meta["heap_kib"]==kb and meta["expand"]==100 and
                    meta["params"]==(["--param=ggc-min-heapsize="+str(kb)] if val else []), f+" GGC")
        expected=[(unit,mode) for unit in units.split() for mode in modes.split()]
        for row, identity in zip(d["units"],expected,strict=True):
            require((row["name"],row["mode"])==identity,f+" case order")
            keys={"stdout","stderr"}
            if row["mode"]!="syntax":
                keys.update(["unit.o","unit.d"])
            require(set(row["outputs"])==keys and all(re.fullmatch("[0-9a-f]{64}",v) for v in
                    row["outputs"].values()), f+" recorded outputs")
            require(not any("pch" in flag.lower() for flag in row["flags"]), f+" PCH")
        measure.verify(d)
        total+=n*len(d["units"])*len(d["variants"])
    return total


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--verbose",action="store_true")
    args=p.parse_args()
    with redirect_stdout(sys.stdout if args.verbose else StringIO()):
        check_scan()
        check_profiles()
        check_counts()
        n=check_series()
    print("OK: 7 profiles, counters, guard and byte tests, Ryzen and Intel (3000 + 600 cases),",
          len(SERIES),"timing series,", n, "timed compiler invocations")


if __name__=="__main__":
    main()
