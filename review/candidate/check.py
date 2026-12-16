#!/usr/bin/env python3
"""Match RC packages to their staged tree, compiler identities and fresh-work observations."""
import argparse
from hashlib import sha256
import json
import re
import runpy
from pathlib import Path
import subprocess as sp
import sys
import tarfile
import tempfile

import stage
ROOT = stage.ROOT
DATA = Path(__file__).resolve().parent / "data"
sys.path[:0] = [str(ROOT/"releases"), str(ROOT/"review/simd")]
import evidence as e
from archive_checks import require
import semantics

DEB = "9efe014c3902a537d8a982bf9ec6841f54665063f5e2fba42e0b0f6506ac5e6f"
SOURCE = "40deef2d13bd99179f9d46d4f4021d49255413ecb03fe45a0e45c3acb37c61eb"
FRONTS = {
    "cc1": "807904898fec372c465008882a58ed49c740cd7cc0f9f3e3df24a66cd60dbe88",
    "cc1plus": "8e7d29f315bbff3542b8fe416230772cd0b4818b452bc7e95545ce7ddf40bc15",
}
CPU = "ryzen"
VER = stage.VERSION


def files(dist):
    base = "igcc_"+VER+"_amd64"
    deb = e.release_file(dist, base+".deb", DEB)
    src = e.release_file(dist, base+"_source.tar.gz", SOURCE)
    with tempfile.TemporaryDirectory() as td:
        staged = Path(td)/"src"
        stage.stage(staged)
        want = {p.relative_to(staged): (bool(p.stat().st_mode & 0o111), e.sha(p))
                for p in staged.rglob("*") if p.is_file() and p.name != ".gitignore"}
    with tarfile.open(src, "r|gz") as t:
        actual = e.inventory(t, "igcc-"+VER)
    changed = [str(p) for p in sorted(want.keys() | actual.keys()) if want.get(p)!=actual.get(p)]
    require(len(want)==602 and not changed, "RC source archive mismatch: "+repr(changed[:10]))
    desc = "/usr/share/doc/igcc/build-info"
    lib = "/usr/libexec/igcc/14/"
    payload = e.deb_files(deb, [desc, "/usr/bin/igcc", *[lib+k for k in FRONTS]])
    require(payload[desc]==(DATA/CPU/"build-info-rc1").read_bytes(), "mismatched metadata")
    for name, h in FRONTS.items():
        blob = payload[lib+name]
        require(sha256(blob).hexdigest()==h and blob[:6]==b"\x7fELF\x02\x01"
                and blob[18:20]==b"\x3e\x00", "wrong frontend "+name)
    print("602 project files and executable bits, Debian metadata and both amd64 frontends verified")
    return sha256(payload["/usr/bin/igcc"]).hexdigest()


def check_frontends(root, *, native_avx2):
    meta = (root/"build-info-rc1").read_text().splitlines()
    require(meta[0]=="igcc "+VER and all(h+"  "+k in meta for k,h in FRONTS.items()), "build info")
    before = (root/"rc1-before.sha256").read_bytes()
    stock = {Path(path).name: h for h,path in (s.split() for s in before.decode().splitlines())}
    require(len(stock)==10 and before==(root/"rc1-after.sha256").read_bytes(), "system files changed")
    check = e.read(root/"cross032.json")
    semantics.check(check)
    for language, prog in (("c","cc1"),("c++","cc1plus")):
        d = check["languages"][language]
        require(d["candidate"]==FRONTS[prog] and d["stock"]==stock[prog] and
                d["targets"][1]["avx2"] is native_avx2 and len(d["scans"])==412, "probe "+prog)
    require((root/"tests032.log").read_text().rstrip().endswith("\nOK") and
            "Ran 33 tests in" in (root/"tests032.log").read_text(), "installation")
    require("Assembly identical " in (root/"offload032.log").read_text(), "offload")
    print(root.name, "installed frontends, 824 comparisons, 18 target probes and 10 system files verified")
    return check


def build():
    root = DATA/CPU
    for op in ("prepare","instrument","train","optimize"):
        require("Exit status: 0" in (root/("rc1-"+op+".time")).read_text(), "failed "+op)
    for op in ("package032","repack032"):
        require("Package contents OK" in (root/(op+".log")).read_text(), op)
    require("Source preparation passed for "+VER in (root/"from032.log").read_text(), "restore")
    require("Ran 4 tests in" in (root/"amd64-package-rc1.log").read_text() and
            (root/"amd64-package-rc1.log").read_text().rstrip().endswith("\nOK"), "packaging")
    diff = e.read(root/"cross032-diff.json")
    require(diff==e.read(ROOT/"releases/0.3.1/amd64/diff-3000.json") and
            not any(diff[k] for k in ("differences","upstream_crashes","assembler_temp_names"))
            and diff["results"]=={"gcc":{"same_object":1470,"same_rejection":30},
                                   "g++":{"same_object":1033,"same_rejection":467}}, "3000-case results")
    checks = runpy.run_path(str(ROOT/"releases/0.3.1/verify_release.py"))
    require(checks["diagnostics_check"](root, FRONTS)==656, "diagnostic coverage")
    checks["pch"](root, FRONTS, "pch032.json")
    upstream=(root/"upstream032.log").read_text()
    require(re.findall(r"100% tests passed, 0 tests failed out of (\d+)",upstream)==["2","1","20"]
            and "zlib 64-bit test OK" in upstream, "upstream projects")
    print("Build steps, source recovery, 3000 comparisons, 656 diagnostics, PCH and 23 CTests verified")


def qt(path, units, jobs, config, version=VER):
    data = e.read(path)
    require(data["machine"]=="x86_64" and data["tools"]["package"]=="igcc\t"+version
            and data["units"]==units and data["jobs"]==jobs and data["rounds"]==4
            and data["config"]==config and data["kind"]=="qt" and data["linker"]=="mold"
            and set(data["modes"])=={"gcc","igcc"}, path.name)
    summary = json.loads(sp.check_output([sys.executable,"-B",ROOT/"bench/edit/score.py",path,"--json"]))
    require(list(summary["steps"])==["clean","local","spread","private"]
            and summary["steps"]["clean"]["objects"]==units+1, "wrong comparison")
    wins = sum(row["wins"] for row in summary["steps"].values())
    print(path.name, f"{wins}/16 pairs, clean x{summary['steps']['clean']['ratio']:.3f}, "
          f"sum of fresh medians x{summary['fresh']['ratio']:.3f}")
    return summary


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dist", type=Path)
    args = parser.parse_args()
    if args.dist:
        files(args.dist)
    build()
    ryzen = check_frontends(DATA/CPU, native_avx2=True)
    intel = check_frontends(DATA/"intel", native_avx2=False)
    for lang in ("c", "c++"):
        first, second = (host["languages"][lang] for host in (ryzen, intel))
        require(first["scans"] == second["scans"], "host-dependent scan output")
        for a, b in zip(first["targets"], second["targets"], strict=True):
            require(a == b or a["flags"] == b["flags"] == ["-march=native"],
                    "host-dependent explicit target")
    diff = e.read(DATA/"intel/cross032-diff.json")
    expected = e.read(ROOT/"review/simd/data/cross-avx-diff.json")
    require(diff == dict(expected, candidate="installed"), "Intel differential outputs")
    require(not diff["differences"] and not diff["assembler_temp_names"]
            and diff["results"] == {"gcc":{"same_object":295, "same_rejection":5},
                                    "g++":{"same_object":210, "same_rejection":89, "upstream_ice":1}},
            "Intel differential counts")
    incident, = diff["upstream_crashes"]
    require(incident[0] == "g++.dg/cpp0x/vt-88982.C" and
            incident[2][-1].splitlines()[0] == incident[3][-1].splitlines()[0], "shared ICE")
    checks = runpy.run_path(str(ROOT/"releases/0.3.1/verify_release.py"))
    intel_dir = DATA/"intel"
    require(checks["diagnostics_check"](intel_dir, FRONTS) == 656, "Intel line endings")
    checks["pch"](intel_dir, FRONTS, "pch032.json")
    upstream = (intel_dir/"upstream032.log").read_text()
    require(re.findall(r"100% tests passed, 0 tests failed out of (\d+)", upstream) == ["2", "1", "20"]
            and "zlib 64-bit test OK" in upstream, "Intel upstream projects")
    print("Intel 505 objects, 94 rejections, one shared ICE, 656 diagnostics, PCH and 23 CTests")
    qt(DATA/"qt-intel-17.json", 17, 2, "Debug")
    qt(DATA/"qt-ryzen-17.json", 17, 6, "Debug")
    qt(DATA/"qt-ryzen-65.json", 65, 10, "Debug")
    qt(DATA/"qt-ryzen-release.json", 17, 6, "Release")
