#!/usr/bin/env python3
"""Replay the 0.4.0 pilot evidence offline, optionally checking the delivered packages."""
from argparse import ArgumentParser
import ast
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re
import runpy
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import evidence as e
from evidence import ROOT, require, read
sys.path.insert(0, str(ROOT/"review/simd"))
import semantics

PREVIOUS = runpy.run_path(str(HERE.parent/"0.3.1"/"verify_release.py"))
VERSION = "0.4.0"
REV = "6134bef5ebf50369254ad5a9243700d1fa3ab44c"
LIB = "/usr/libexec/igcc/14/"
DEBS = {
    "amd64": ("23f9d20d8f3dec5b6886e0038756d7845fc1a07a5883fc9f8e4fe91c0a27ff45",
              "ec4e421dd685074a194d1c90a67991fcf4d3821fd4c88aaf5e289f33463c4a29",
              "9d7a4ef84fe0de12bd6f72b92b7d2aba8655112aa636bb75f961eda991b3e2ad"),
    "arm64": ("375b1a445c0b4efd30dc45aa4e21771e7b5966b2613dd79801d28959ac55af30",
              "8d832a8658c9c34cdcda4f652515ad9df67f15ce2e7a12342ebb213e77fd4a71",
              "8ba1923af6b285560fb758389e063e67d384f323df9a634cb00a5d6ac581d1e0"),
}
CPUS = {"amd64": ("x86_64", 6), "intel": ("x86_64", 2), "arm64": ("aarch64", 4)}
OLD = {"arm64": "0.3.1", "intel": "0.3.2~rc1", "amd64": "0.3.2~rc1"}


def sums(path, count):
    lines = path.read_text().splitlines()
    pairs = dict(s.split("  ", 1)[::-1] for s in lines)
    require(len(lines) == len(pairs) == count and all(e.HEX.fullmatch(h) for h in pairs.values()),
            f"wrong files in {path.name}")
    return pairs


def artifacts(folder, dist):
    arch = folder.name
    meta = (folder/"build-info").read_bytes()
    lines = meta.decode().splitlines()
    require(lines[:2] == ["igcc "+VERSION, "Debian gcc-14-source 14.2.0-19"]
            and lines[3:5] == [f"{name}: PGO + ThinLTO + BOLT" for name in ("cc1", "cc1plus")]
            and lines[5].startswith("Compiler built with: Debian Clang 19.1.7"), "build method")
    progs = {n: h for h, n in [s.split("  ") for s in lines[6:]]}
    require(set(progs) == {"cc1", "cc1plus"} and len(lines) == 8
            and all(e.HEX.fullmatch(h) for h in progs.values()), "frontend list")
    for filename in ("package040.log", "repack040.log"):
        require("Package contents OK" in (folder/filename).read_text(), filename)
    require("Source preparation passed for 0.4.0 with clang" in (folder/"from040.log").read_text(),
            "driver restoration from sources")
    passed(folder/"package-tests.log", 5)
    deb, source, driver = DEBS[arch]
    if arch == "amd64":
        passed(folder/"staged-tests-040.log", 33, skipped=1)
        for op in ("prepare", "instrument", "train", "optimize", "bolt"):
            require("Exit status: 0" in (folder/f"r040-{op}.time").read_text(), op)
        require("Candidates ready in /work/native040/bolt/final" in (folder/"r040-bolt.log").read_text(),
                "missing native build")
        for name, digest in sums(folder/"r040-tools.sha256", 34).items():
            require(name.startswith("tools/") and ".." not in name and
                    sha256(subprocess.check_output(["git", "show", e.published_revision(REV)+":"+name], cwd=ROOT)).hexdigest()
                    == digest, f"recipe changed in {name}")
    else:
        require((folder/"build-info-031").read_bytes() ==
                (HERE.parent/"0.3.1/arm64/build-info").read_bytes(), "previous ARM release")
        both = {"/usr/bin/igcc": driver, **{LIB+k: v for k,v in progs.items()}}
        for when in ("before", "after"):
            require(sums(folder/f"igcc-{when}.sha256", 3) == both, "ARM binary changed")
    if dist is not None:
        binary = e.release_file(dist, f"igcc_{VERSION}_{arch}.deb", deb)
        suffix = "_amd64" if arch == "amd64" else ""
        archive = e.release_file(dist, f"igcc_{VERSION}{suffix}_source.tar.gz", source)
        e.compare_snapshot(archive, REV, VERSION, 879)
        info = "/usr/share/doc/igcc/build-info"
        payload = e.deb_files(binary, [info, "/usr/bin/igcc", *[LIB+k for k in progs]])
        require(payload[info] == meta and sha256(payload["/usr/bin/igcc"]).hexdigest() == driver,
                "metadata or launcher in package")
        for name, digest in progs.items():
            raw = payload[LIB+name]
            require(sha256(raw).hexdigest() == digest and raw[:6] == b"\x7fELF\x02\x01"
                    and b".note.bolt_info" in raw
                    and int.from_bytes(raw[18:20], "little") == (62 if arch == "amd64" else 183),
                    f"wrong {arch} {name} in package")
        print(arch, "Debian archive, launcher, architecture, BOLT and source snapshot OK")
    return progs


def upgrade(folder, programs):
    old, new = [read(folder/f) for f in ("previous.json", "current.json")]
    same = folder.name == "arm64"
    require(old["version"] == "igcc "+OLD[folder.name] and new["version"] == "igcc "+VERSION
            and new["programs"] == programs and (old["programs"] == programs) == same
            and (old["key"] == new["key"]) == same
            and "cache key "+new["key"] in (folder/"build-info").read_text().splitlines(), "cache key")
    for language in ("c", "c++"):
        a, b = [d["languages"][language] for d in (old, new)]
        require(all(a[k] == b[k] and e.HEX.fullmatch(b[k]) for k in ("object", "dependency"))
                and all(x["new_pch_used"] and e.HEX.fullmatch(x["pch"]) for x in (a,b)), language)
        require(a["stats"] == dict(cache_miss=1, direct_cache_hit=1, preprocessed_cache_hit=0)
                and b["stats"] == dict(cache_miss=int(not same), direct_cache_hit=1+int(same),
                                      preprocessed_cache_hit=0), "upgrade cache hits")
        require(b["old_pch"] == "reused" if same else "different GCC executable" in b["old_pch"],
                "stale PCH accepted or valid PCH rejected")


def passed(path, count, skipped=0):
    log = path.read_text()
    require(f"Ran {count} tests in" in log and log.count(" ... ok") == count-skipped
            and log.rstrip().endswith(f"\nOK (skipped={skipped})" if skipped else "\nOK"), path.name)


def install(folder, programs):
    passed(folder/"tests040.log", 33)
    old, new = [sums(folder/f"r040-{name}.sha256", 10) for name in ("before", "after")]
    require(old == new and {Path(p).name for p in old} == {
        "gcc", "g++", "cc", "c++", "ld", "gcc-14", "g++-14", "cc1", "cc1plus", "lto1"},
        "system compiler overwritten")
    upgrade(folder, programs)
    trace = (folder/"trace040.log").read_text()
    require("cache_miss\t2" in trace and "direct_cache_hit\t2" in trace, "cache trace")
    upstream = (folder/"upstream040.log").read_text()
    require(re.findall(r"100% tests passed, 0 tests failed out of (\d+)", upstream) == ["2","1","20"]
            and "zlib 64-bit test OK" in upstream, "upstream projects")
    require((folder/"offload040.log").read_text().count("Identical .offload_var_table") == 8, "offload")
    require(PREVIOUS["diagnostics_check"](folder, programs) == 656, "diagnostics")
    PREVIOUS["pch"](folder, programs, "pch040.json")
    if folder.name != "intel":
        PREVIOUS["differential"](folder)
        check_missing_stack(folder, programs, old)
    else:
        diff = read(folder/"diff-600.json")
        require(diff["seed"] == 14020 and diff["candidate"] == "installed" and
                diff["cases_sha256"] == "785053f3e9acf6c278755307f524bef82594e3a73f53d981a5802df714ac6c0b"
                and not diff["differences"] and not diff["assembler_temp_names"] and diff["results"] ==
                {"gcc": {"same_object": 295, "same_rejection": 5},
                 "g++": {"same_object": 210, "same_rejection": 89, "upstream_ice": 1}}, "i3 outcomes")
        (path, opt, stock, candidate), = diff["upstream_crashes"]
        require(path == "g++.dg/cpp0x/vt-88982.C" and opt == "-O0"
                and stock[:3] == candidate[:3] == [1, None, ""]
                and stock[3].splitlines()[0] == candidate[3].splitlines()[0]
                and "internal compiler error: in tsubst_pack_expansion, at cp/pt.cc:13687" in stock[3]
                and re.search(r"(?m)^0x[0-9a-f]+ ", stock[3])
                and not re.search(r"(?m)^0x[0-9a-f]+ ", candidate[3]), "known missing stack changed")
    print(folder.name, "33 tests, 656 diagnostics, 23 CTests, upgrade, PCH, offload, differential and system files OK")
    if folder.name == "arm64":
        return
    data = read(folder/"cross040.json")
    semantics.check(data)
    for language, prog in (("c", "cc1"), ("c++", "cc1plus")):
        d = data["languages"][language]
        require(d["candidate"] == programs[prog]
                and d["stock"] == old["/usr/libexec/gcc/x86_64-linux-gnu/14/"+prog]
                and d["targets"][1]["avx2"] is (folder.name == "amd64")
                and len(d["scans"]) == 412, "x86 dispatch "+prog)
    print(folder.name, "824 scanner comparisons and 18 target probes OK")


def check_missing_stack(folder, programs, original):
    # This records a real limitation of the pilot, not a test of the repaired build.
    info = read(folder/"backtrace040.json")
    target = CPUS[folder.name][0]+"-linux-gnu"
    check = runpy.run_path(str(ROOT/"review/backtrace/smoke.py"))
    base, candidate = info["reference"], info["candidate"]
    errors = check["errors_for"](base, candidate, False, True)
    require(info["source_sha256"] == check["SHA256"] and info["flags"] == check["FLAGS"]
            and info["route"] == "installed" and info["target"] == target and info["require_bolt"]
            and not info["diagnostics_passed"] and info["errors"] == errors and len(errors) == 1
            and errors[0].startswith("candidate: need distinct named frames")
            and base["cc1plus_sha256"] == original["/usr/libexec/gcc/"+target+"/14/cc1plus"]
            and candidate["cc1plus_sha256"] == programs["cc1plus"]
            and not check["frames"](candidate["stderr"]) and not candidate["named_frames"]
            and len(check["frames"](base["stderr"])) == (6 if folder.name == "amd64" else 8),
            "recorded 0.4.0 ICE or stack changed")
    print(folder.name, "KNOWN LIMIT: expected test ICE, pilot drops named frames")


def thresholds():
    lines = (HERE/"amd64/package040-thresholds.txt").read_text().splitlines()
    expected = {"hidden": 262144, "host": 327680, "large": 327680, "less": 262144,
                "small": 174762, "tiny": 131072, "soft": 131072}
    require(lines[-1] == "PASS" and lines[:-1] == [
        f"{case} {driver} {default} 327680 49152 131072"
        for case, default in expected.items() for driver in ("igcc", "ig++")], "GGC thresholds")
    print("Ryzen 56 GGC limits and explicit arguments OK")


def dejagnu(programs):
    folder = HERE/"amd64/dejagnu"
    data = read(folder/"stock/manifest.json")
    require(data["architecture"] == "x86_64" and data["testsuite"] == dict(
        files=101854, sha256="90a17ea70010f4f6d26f554e9fde02f98c2ed6b88be06957b03ec1786ef93650"),
        "reference tree")
    require(all(e.sha(ROOT/"tests"/f) == h for f,h in data["scripts"].items()), "comparison scripts")
    system = sums(HERE/"amd64/r040-before.sha256", 10)
    require(all(data["tools"][p] == system[p] for p in system if p in data["tools"]), "stock machine")
    original = Counter()
    expected = {LIB+n: h for n,h in programs.items()}
    expected.update({"/usr/bin/"+k: DEBS["amd64"][2] for k in ("igcc", "ig++")})
    for family, n in (("core", 12), ("scopes", 9)):
        base = e.reference.read(folder/"stock", family)
        with e.reference.use(family):
            candidate = e.compare_runs.load_records(folder/(family+".tsv.gz"))
        require(base == candidate and len(candidate) == n, family+" DejaGNU mismatch")
        original.update(e.reference.summarize(base))
        require(all(b"g++.dg/modules/bad-mapper-3.C" in case for rows in base.values()
                    for case in rows if case.startswith(b"FAIL:")), "unexplained FAIL")
        receipt, = [line for line in (folder/f"dg-compare-{family}.log").read_text().splitlines()
                    if line.startswith(family+" same outcomes ")]
        require(ast.literal_eval(receipt.split("} ", 1)[1]) == expected, "DejaGNU compiler mismatch")
        for role in ("gcc", "igcc"):
            log = (folder/f"dg-{role}-{family}.log").read_text()
            require(("Non-zero exit in: modules" in log) == (family == "core"), "DejaGNU exit")
    require(original == {"PASS":99478, "FAIL":6, "UNSUPPORTED":6100, "XFAIL":324}, "DejaGNU totals")
    print("Ryzen 105908 matching DejaGNU outcomes, including six common module failures")


def qt(folder, name, units, jobs, config):
    path = folder/f"qt-{name}040.json"
    data = read(path)
    warm = name == "warm"
    require(data["machine"] == CPUS[folder.name][0] and data["tools"]["package"] == "igcc\t"+VERSION
            and data["units"] == units and data["jobs"] == jobs and data["rounds"] == 4
            and data["config"] == config and data["kind"] == "qt" and data["linker"] == "mold"
            and set(data["modes"]) == ({"gcc","igcc","gcc-cache"} if warm else {"gcc","igcc"}), name)
    for mode, setup in data["modes"].items():
        opts = setup["options"]
        require({"-DCMAKE_DISABLE_PRECOMPILE_HEADERS=ON", "-DCMAKE_UNITY_BUILD=OFF", "-DEDIT_PCH=OFF",
                 "-DEDIT_BATCH=0", "-DCMAKE_LINKER_TYPE=MOLD"} <= set(opts)
                and setup["elf_mold"] and not setup["overrides"] and setup["compiler"] == "14.2.0"
                and (mode == "gcc-cache" or not any("_COMPILER_LAUNCHER=" in opt for opt in opts)),
                f"not a direct test: {folder.name} {mode}")
    program = "reuse.py" if warm else "score.py"
    summary = json.loads(subprocess.check_output(
        [sys.executable, "-B", ROOT/"bench/edit"/program, path, "--json"]))
    steps = summary["steps"]
    if warm:
        for mode in ("gcc-cache", "igcc"):
            for step, (misses, hits) in {"clean": (72,0), "local": (4,0), "undo": (0,4),
                                         "warm": (0,72), "idle": (0,0)}.items():
                row = steps[step][mode]
                require((row["cache_miss"], row["direct_cache_hit"] + row["preprocessed_cache_hit"])
                        == (misses, hits), f"{mode} {step} cache counts")
        print(folder.name, "72/72 warm hits and 4/4 undo hits, both caches, restored object bytes OK")
        return
    require(list(steps) == ["clean","local","spread","private"] and
            steps["clean"]["objects"] == units+1, "fresh edits")
    wins = sum(row["wins"] for row in steps.values())
    print(folder.name, config, units, f"{wins}/16 pairs, clean x{steps['clean']['ratio']:.3f}, "
          f"sum of fresh medians x{summary['fresh']['ratio']:.3f}")


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--dist", type=Path)
    args = parser.parse_args()
    compilers = {k: artifacts(HERE/k, args.dist) for k in DEBS}
    require((HERE/"intel/build-info").read_bytes() == (HERE/"amd64/build-info").read_bytes(),
            "different Intel package")
    for machine, (_, jobs) in CPUS.items():
        folder = HERE/machine
        install(folder, compilers["amd64" if machine == "intel" else machine])
        for name in ("direct", "warm"):
            qt(folder, name, 17, jobs, "Debug")
    qt(HERE/"amd64", "release", 17, 6, "Release")
    qt(HERE/"amd64", "large", 65, 10, "Debug")
    thresholds()
    dejagnu(compilers["amd64"])
    print("0.4.0 verified", "including archives" if args.dist else "retained results only")


if __name__ == "__main__":
    main()
