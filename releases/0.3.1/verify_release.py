#!/usr/bin/env python3
"""Replay the retained 0.3.1 evidence. With --dist also verify all Debian and source payloads."""
import argparse
import ast
from collections import Counter
from hashlib import sha256
from pathlib import Path
import re
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import evidence as e
from evidence import ROOT, read, require
sys.path.insert(0, str(ROOT/"review/line-scan"))
import diagnostics

VERSION = "0.3.1"
REV = "890b44d5873e3a63bd56cf7561c1a2cc1f51e676"
LIB = "/usr/libexec/igcc/14/"
ARTIFACTS = {
    "amd64": ("5f666c6e29d7e0badae28a58fd8886a1b117302221e3d5e6dbc99e0ea3c24a66",
              "6e5718896f1203871298e34daac83f079d370de86bbd7bbab3c8fe6898da5881"),
    "arm64": ("6c6400a2e22f2bbfb09adadc7064ac3ccdc950b245b1d2fc9e74e401cc31206e",
              "bf92790eb53bf1e126aee0a4a59f7119a79b1f4b092cba8733bb7ed65162b1bc"),
}
SAMPLE = "315a051b61ada3e64104c7928676c841dfd8160b9f27ad167249f6ad466135ae"
LANG = {"c": "cc1", "c++": "cc1plus"}


def package(arch, root, dist):
    meta = (root/"build-info").read_bytes()
    text = meta.decode().splitlines()
    method = "PGO + ThinLTO" + (" + BOLT" if arch == "arm64" else "")
    require(text[:2] == ["igcc 0.3.1", "Debian gcc-14-source 14.2.0-19"]
            and all(f"{exe}: {method}" in text for exe in LANG.values())
            and any("Debian Clang 19.1.7" in line for line in text), "build method")
    hashes = {line.split()[1]: line.split()[0] for line in text if re.fullmatch(r"[0-9a-f]{64}  cc1(plus)?", line)}
    require(set(hashes) == set(LANG.values()), "frontend list")
    if dist:
        deb, bundle = ARTIFACTS[arch]
        binary = e.release_file(dist, f"igcc_{VERSION}_{arch}.deb", deb)
        suffix = "_amd64" if arch == "amd64" else ""
        archive = e.release_file(dist, f"igcc_{VERSION}{suffix}_source.tar.gz", bundle)
        e.compare_snapshot(archive, REV, VERSION, 599)
        description = "/usr/share/doc/igcc/build-info"
        files = e.deb_files(binary, [description, "/usr/bin/igcc", *[LIB+k for k in hashes]])
        require(files[description] == meta, "embedded metadata")
        for name, h in hashes.items():
            data = files[LIB+name]
            require(sha256(data).hexdigest() == h and data[:6] == b"\x7fELF\x02\x01"
                    and int.from_bytes(data[18:20], "little") == (62 if arch == "amd64" else 183),
                    "frontend identity or CPU")
        if arch == "arm64":
            digest = sha256(files["/usr/bin/igcc"]).hexdigest()
            for family in ("core", "scopes"):
                require(digest in (root/f"dejagnu/dg-compare-{family}.log").read_text(), "driver mismatch")
    for op in ["prepare", "instrument", "train", "optimize"] + (["bolt"] if arch=="arm64" else []):
        file = ("amd-" if arch=="amd64" else "r031-")+op+".time"
        require("Exit status: 0" in (root/file).read_text(), op)
    for name in ("package031", "repack031"):
        require("Package contents OK" in (root/(name+".log")).read_text(), name)
    require("Source preparation passed for 0.3.1 with clang" in (root/"from031.log").read_text(), "sources")
    return hashes


def diagnostics_check(folder, programs):
    total = 0
    for lang, exe in LANG.items():
        report = read(folder/("lines-"+lang+".json"))
        require(report["compilers"]["installed"]["frontend"] == programs[exe]
                and report["repeats"]==4 and report["language"]==lang, "line binary")
        trials = changed = 0
        for row, (fmt, size, before, count) in zip(report["cases"], diagnostics.layouts(4), strict=True):
            control = row["oracle"]
            require((row["format"], row["size"], row["before"]) == (fmt, size, before.hex())
                    and control["code"] == 1 and control["error"] and not control["ice"]
                    and not control["confused"] and (control["shown"] or fmt=="json"), "LF control")
            expected = [(ending, i) for ending in diagnostics.ENDINGS
                        for i in range(count if ending in ("cr","none") else 1)]
            for case, pair in zip(row["trials"], expected, strict=True):
                require(pair == (case["ending"],case["step"]) and set(case["differences"]) <= {"debian"},
                        "igcc differs from LF or sample out of order")
                trials += 1
                changed += bool(case["differences"])
        require(trials==328 and report["counts"]["installed"] == {"match":328, "confused":0, "ice":0}
                and changed == report["counts"]["debian"]["changed"], "diagnostics totals")
        total += trials
    return total


def pch(folder, programs, file="pch031.json"):
    data = read(folder/file)
    for lang, exe in LANG.items():
        results = set()
        for label in ["stock", "installed"]:
            row, = [r for r in data[label] if r["language"]==lang]
            if label == "installed":
                require(row["frontend"] == programs[exe], "PCH frontend")
            for action in ["include","pragma"]:
                it = row[action]
                require(it["exit"] == 0 and it["bad_closes"] == int(label=="stock" and action=="pragma"),
                        "PCH close")
                results.add(it["object_sha256"])
        require(len(results)==1 and re.fullmatch("[0-9a-f]{64}", results.pop()), "PCH object bytes")


def differential(folder):
    doc = read(folder/"diff-3000.json")
    require(doc["seed"]==14020 and doc["candidate"]=="installed" and doc["cases_sha256"]==SAMPLE
            and not doc["differences"] and not doc["upstream_crashes"], "corpus or mismatch")
    rows = doc["results"]
    require(set(rows)=={"gcc","g++"} and all(sum(c.values())==1500 for c in rows.values()), "corpus size")
    total = Counter()
    for c in rows.values():
        total.update(c)
    names = doc["assembler_temp_names"]
    require(len(names)==int(folder.name=="arm64") and total["same_object"]==2503
            and total["same_rejection"]==497-len(names) and total["assembler_temp_name"]==len(names),
            "unexpected diagnostic exception")
    for path, _, a, b in names:
        clean = lambda v: re.sub(r"/tmp/cc[A-Za-z0-9]+\.s\b", "$TMP.s", v)
        require(path=="g++.dg/abi/structret1.C" and a[:3]==b[:3]==[1,None,""] and a[3]!=b[3]
                and clean(a[3])==clean(b[3]), "assembler differed beyond temporary path")


def tests(arch, folder, programs):
    for name, end in (("staged-tests","OK (skipped=1)"),("tests031","OK")):
        text=(folder/(name+".log")).read_text()
        require("Ran 33 tests" in text and text.rstrip().endswith(end)
                and text.count(" ... ok")== (32 if name=="staged-tests" else 33), "integration tests: "+name)
    trace=(folder/"trace031.log").read_text()
    require("cache_miss\t2" in trace and "direct_cache_hit\t2" in trace, "cache trace")
    upstream=(folder/"upstream.log").read_text()
    require([int(s) for s in re.findall(r"100% tests passed, 0 tests failed out of (\d+)", upstream)]
            ==[2,1,20] and "zlib 64-bit test OK" in upstream, "upstream projects")
    require((folder/"offload031.log").read_text().count("Identical .offload_var_table")==8, "offload")
    if arch=="amd64":
        require((folder/"stock-before.sha256").read_bytes() == (folder/"stock-after.sha256").read_bytes()
                and len((folder/"stock-before.sha256").read_text().splitlines())==10, "system tools")
        require("Ran 4 tests" in (folder/"amd64-package.log").read_text()
                and (folder/"amd64-package.log").read_text().rstrip().endswith("OK"), "package tests")
    else:
        after=(folder/"upgrade-after.log").read_text()
        require(after.count("new PCH OK")==2 and after.count("invalid-pch")==2, "arm64 upgrade")
    pch(folder, programs)
    differential(folder)
    require(diagnostics_check(folder, programs)==656, "line count")


def dejagnu(folder, programs):
    root = folder/"dejagnu"
    data = read(root/"stock/manifest.json")
    require(data["architecture"]=="aarch64" and data["testsuite"]["files"]==101854, "reference")
    require(all(e.sha(ROOT/"tests"/f)==h for f,h in data["scripts"].items()), "changed comparison scripts")
    original=Counter()
    for family, n in [("core",12),("scopes",9)]:
        baseline=e.reference.read(root/"stock", family)
        with e.reference.use(family):
            candidate=e.compare_runs.load_records(root/(family+".tsv.gz"))
        require(baseline==candidate and len(candidate)==n, family+" outcome mismatch")
        original.update(e.reference.summarize(baseline))
        receipt=(root/("dg-compare-"+family+".log")).read_text().splitlines()[-1]
        require(receipt.startswith(family+" same outcomes "), "no comparison log")
        paths=ast.literal_eval(receipt.split("} ", 1)[1])
        require(all(paths[LIB+n]==h for n,h in programs.items()), "incorrect DejaGNU target")
        for role in ("gcc","igcc"):
            failed = (root/f"dg-{role}-{family}.log").read_text()
            require(("Non-zero exit in: modules" in failed)==(family=="core"), "unexpected suite exit")
    require(original == {"PASS":99029,"FAIL":15,"UNSUPPORTED":6211,"XFAIL":325}, "DejaGNU totals")
    print("ARM64: 105580 identical DejaGNU outcomes, including 15 shared module failures.")


def qt(folder):
    for report in sorted(folder.glob("qt-*.json")):
        recorded=read(report)
        require(recorded["tools"]["package"].split()==["igcc", VERSION] and recorded["rounds"]==4
                and recorded["units"]==17 and recorded["config"]=="Debug", "Qt input")
        out=subprocess.check_output([sys.executable, "-B", ROOT/"bench/edit/score.py", report],text=True)
        require(out==report.with_suffix(".txt").read_text(), "score mismatch")
        print(folder.name, report.name, "clean", out.splitlines()[2].split()[3],
              "edits", out.splitlines()[-1].split()[3])


def intel():
    root = HERE/"intel"
    src = root/"native"
    require((root/"build-info").read_bytes()==(HERE/"amd64/build-info").read_bytes(),
            "Ryzen package not identified on i3")
    require((root/"stock-before.sha256").read_bytes()==(root/"stock-after.sha256").read_bytes()
            and len((root/"stock-after.sha256").read_text().splitlines())==10, "system files on i3")
    require("Ran 33 tests in" in (root/"tests031.log").read_text() and
            (root/"tests031.log").read_text().rstrip().endswith("\nOK"), "installed on i3")
    require("Assembly identical" in (root/"offload031.log").read_text() and
            "ig++ hit" in (root/"trace031.log").read_text(), "driver on i3")
    require((src/"build-info").read_bytes()!=(root/"build-info").read_bytes() and
            "OK (skipped=1)" in (src/"staged-tests.log").read_text(), "independent build on i3")
    for step in ("prepare","instrument","train","optimize"):
        require("Exit status: 0" in (src/f"amd-{step}.time").read_text(), "i3 "+step)
    require("Package contents OK" in (src/"repack031.log").read_text() and
            "Source preparation passed for 0.3.1" in (src/"from031.log").read_text() and
            "Ran 4 tests in" in (src/"amd64-package.log").read_text(), "i3 packaging")
    require(read(root/"qt-direct031.json")["jobs"]==2, "Intel parallelism")
    qt(root)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--dist",type=Path)
    args=p.parse_args()
    for arch in ARTIFACTS:
        folder=HERE/arch
        programs=package(arch, folder, args.dist)
        tests(arch, folder, programs)
        if arch=="arm64":
            dejagnu(folder, programs)
        require(len(list(folder.glob("qt-*.json")))==(1 if arch=="amd64" else 2), "Qt series")
        qt(folder)
        print(arch, "OK", "including Debian archives" if args.dist else "retained evidence only")
    intel()


if __name__=="__main__":
    main()
