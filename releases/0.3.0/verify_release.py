#!/usr/bin/env python3
"""Offline verification of igcc 0.3.0 and companion igcc-lab 0.2.0."""
from argparse import ArgumentParser
from collections import Counter
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import evidence as e
from evidence import ROOT, require, read

VERSION = "0.3.0"
REV = "6c39b4e59df484bf107d7340dd180bdce86a07e2"
LAB_REV = "f77f8f9cd9c7df261028a04abe8e461036bc21f2"
DEB = "65106c64d2a6e3269a21d9f2d8b154eb12e5f1747a18fc420bce3d5027bcd181"
SOURCE = "6da155eb561b9878b4b9d787eb2100efc17bdaf85664e910b2a8f25361863abd"
LAB_DEB = "f1b2c17888ddfcddc7f4ffcfa64181924dce2ce80d347d90ca4232459f9583f8"
OLD_COMPILER = "939274d6d0d8038d46d75bbe3aaf0d2997345335673c59aa7196fc81464ce0de"


def check_build(dist):
    programs = e.source_and_package(dist, HERE, VERSION, REV, 405, DEB, SOURCE)
    root = HERE/"build"
    lines = (root/"outputs.sha256").read_text().splitlines()
    require([l.split()[0] for l in lines] == [DEB, DEB, SOURCE], "repacking")
    for cmd in ("prepare", "instrument", "train", "optimize", "bolt"):
        text = (root/("r030-"+cmd+".time")).read_text()
        require("Exit status: 0" in text and "Maximum resident set size" in text, cmd+" failed")
    for log in ("package030", "repack030"):
        doc = (root/(log+".log")).read_text()
        require("Package contents OK" in doc and "gcc/cp/name-lookup.cc: OK" in doc, log)
    require("Source preparation passed for 0.3.0 with clang" in (root/"source.log").read_text(),
            "compiler preparation")
    with e.tarfile.open(dist/"igcc_0.3.0_source.tar.gz", "r|gz") as bundle:
        hashes = {str(k): record[1] for k, record in e.inventory(bundle, "igcc-0.3.0").items()}
    require(e.original_manifest(hashes, "igcc_0.3.0_source.tar.gz") == read(root/"manifest.json"),
            "source manifest")
    e.lab_package(dist, HERE, LAB_REV, "0.2.0", LAB_DEB)
    return programs


def tests(programs):
    ref = read(HERE/"reference.json")
    require(ref["architecture"] == "aarch64" and ref["triplet"] == "aarch64-linux-gnu"
            and ref["testsuite"]["files"] == 101854, "reference host")
    require(all(e.sha(ROOT/"tests"/f) == expected for f,expected in ref["scripts"].items()),
            "reference scripts changed, use tagged commit")
    e.comparison(HERE)
    e.upgrade(HERE, "0.2.3", VERSION)
    staged = (HERE/"checks/staged-tests.log").read_text()
    require("OK (skipped=1)" in staged and "test_path_shims" in staged, "staged installation")
    scope = e.records(HERE, "scopes", HERE, programs)
    core = e.records(HERE, "core", HERE, programs)
    require(e.reference.summarize(core) == {"PASS":63872, "FAIL":15, "XFAIL":265, "UNSUPPORTED":3896}
            and e.reference.summarize(scope) == {"PASS":35157, "XFAIL":60, "UNSUPPORTED":2315},
            "full group totals")
    failures = Counter(x for x in core["modules"].elements() if x.startswith(b"FAIL:"))
    for label in ("gcc", "igcc"):
        recorded = (HERE/"core"/(label+"-modules.fail")).read_bytes().splitlines()
        require(Counter(recorded) == failures and len(recorded) == 15, "module failures "+label)
    print("15 module failures on both sides. No mismatch among 105580 outcome records.")


def syntax(programs):
    installed = programs["/usr/libexec/igcc/14/cc1plus"]
    stock = read(HERE/"reference.json")["tools"]["/usr/libexec/gcc/aarch64-linux-gnu/14/cc1plus"]
    for tag, frontend in (("stock", stock), ("v023", OLD_COMPILER)):
        e.timing(HERE, tag+"-v030.json", {tag: frontend, "v030": installed}, expected_rounds=10)


def projects(programs):
    compilers = {
        "v023": {"cc1": "9c6df306cb323059923e68d13bc8d64adb62dcd1678d7093774dd0843f349d28",
                 "cc1plus": OLD_COMPILER},
        "v030": {n: programs["/usr/libexec/igcc/14/"+n] for n in ("cc1", "cc1plus")},
    }
    for config in ("Debug", "RelWithDebInfo", "Release"):
        e.project_runs(HERE, "installed", config, {})
        rows = e.project_runs(HERE, "core", config, compilers)
    linked = [h for items in rows[2]["linker_outputs"].values() for h in items]
    require(len(linked) == 21 and len(set(linked)) == 1, "Ninja Release bytes")
    case = read(HERE/"checks/lto-seeds.json")
    require(case["epoch"] == 1760000000 and case["source"] == rows[2]["sources"]
            and case["seed"] == rows[2]["lto_seeds"][case["object"]], "seed selection")
    for mode, expected in (("default", 4), ("seeded", 1)):
        variants = case[mode]
        require(list(variants) == ["stock1", "stock2", "v023", "v030"], "LTO variants")
        require(len({v["raw"] for v in variants.values()}) == expected and
                len({v["masked"] for v in variants.values()}) == 1 and
                all(v["sections"] == 162 and e.HEX.fullmatch(v["raw"]) and e.HEX.fullmatch(v["masked"])
                    for v in variants.values()), "LTO section names")
    require(all(v["suffix"] == case["seed"] for v in case["seeded"].values()), "section suffixes")
    print("Ninja Release with per-object seeds, 21 identical executable hashes")


def verify(dist):
    programs = check_build(dist)
    tests(programs)
    syntax(programs)
    projects(programs)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("dist", type=Path, nargs="?", default=ROOT/"dist")
    verify(parser.parse_args().dist)
