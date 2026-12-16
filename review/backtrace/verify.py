#!/usr/bin/env python3
"""Check the compiler-side backtrace experiment. All checks below are offline."""
from pathlib import Path
import gzip
import json
import re
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent/"scopes"))
from verify import check_measurements, PROJECTS, require

ROOT = HERE/"data/intel"
FRONT = {"unknown": "d7ac31e9788a1418a820428ee13a49ac0d7ae8347fc54967a40e500c8e1c701a",
         "elf": "4e456382a3de63e31e6a7d378893c5717a51ab28717b383e22e1480424f31932"}


def main():
    read = lambda name: (ROOT/name).read_text()
    require(read("magic.txt").splitlines() ==
            ["-fno-lto  7f 45 4c 46 filetype=elf64", "-flto=thin  42 43 c0 de filetype="],
            "object probe")
    require({Path(f).parent.name: h for h, f in map(str.split,read("front.sha256").splitlines())}
            == FRONT, "packaged binaries")
    cmd = json.loads(read("link.json"))
    require(cmd[0] == "clang++-19" and "-flto=thin" in cmd and
            [s for s in cmd if "backtrace.a" in s] == ["/work/bt01/lib/.libs/libbacktrace.a"] and
            cmd[cmd.index("-o")+1] == "/work/bt01/with-elf/cc1plus", "link")
    values = []
    for label, expected in (("original", 0), ("with-elf", 9), ("stripped", 6)):
        raw = read(label+".log")
        lines = raw.splitlines()
        values.append(lines[:3])
        frames = re.findall(r"(?m)^0x[0-9a-f]+ (.+)$", raw)
        require(len(frames) == expected and
                ("include the complete backtrace" in raw) == bool(expected), label+" frame count")
        if expected:
            require(any(f.startswith("tsubst_pack_expansion(") for f in frames), "missing failing function")
        print(label, len(frames), "named frames")
    require(values[0] == values[1] == values[2] and "internal compiler error" in values[0][0]
            and "vt-88982.C:15:27" in values[0][0] and "cp/pt.cc:13687" in values[0][0], "site")
    require(read("stripped.sha256").split()[0] == FRONT["elf"], "stripped executable")
    sizes = {Path(f).parent.name:int(n) for n,f in map(str.split, read("sizes.txt").splitlines())}
    require(sizes == {"unknown":55304112, "elf":55397288}, "sizes")
    data = json.loads(read("paired.json"))
    # Same Qt warnings on both hosts. Use the original reference text, adapting
    # only the absolute build root and Debian's multiarch include directory.
    with gzip.open(HERE.parent/"scopes/data/qcustomplot.stderr.gz", "rb") as handle:
        warnings = handle.read().replace(b"/var/tmp/igcc-review.OavvYVnw", b"/work/bt01")
    warnings = warnings.replace(b"aarch64-linux-gnu", b"x86_64-linux-gnu")
    expected = {("qcustomplot", mode): warnings for mode in ("syntax", "debug")}
    seen = check_measurements(data, "unknown", "elf", frontend_digests=FRONT, expected_stderr=expected)
    require(seen == {(p,m) for p in PROJECTS for m in ("syntax","debug")}
            and data["rounds"] == 4 and data["machine"] == "x86_64", "measurements")
    diffs = [(t["stats"]["cpu_ms"]["ratio"]-1)*100 for t in data["trials"]]
    print(f"32 pairs. Median CPU changes by case: {min(diffs):+.2f}% .. {max(diffs):+.2f}%")


if __name__ == "__main__":
    main()
