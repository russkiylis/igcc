#!/usr/bin/env python3
"""Check the prediction against unmodified coercion, without timing the observer."""
from argparse import ArgumentParser
import json
from pathlib import Path
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "scopes"))
from corpus import select, sha

FIELDS = ("calls slots eligible eligible_slots single verified mismatches metadata_diffs "
          "diagnostics depth lookups same_vector nested_calls nested_eligible").split()


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def parse(stderr):
    prefix = "igcc-substitution-v1 "
    lines = [s[len(prefix):] for s in stderr.splitlines() if s.startswith(prefix)]
    require(len(lines) == 1, "expected one substitution record")
    values = {}
    for field in lines[0].split():
        key, _, value = field.partition("=")
        require(key not in values and value.isascii() and value.isdecimal(), "malformed field")
        values[key] = int(value)
    v = values
    require(set(v) == set(FIELDS), "unexpected counters")
    require(v["calls"] >= v["eligible"] >= v["single"], "impossible call counts")
    require(v["eligible"] >= v["metadata_diffs"], "metadata accounting")
    require(v["slots"] >= v["eligible_slots"] >= 2*v["eligible"] - v["single"],
            "impossible parameter counts")
    require(v["eligible"] > v["single"] or v["eligible_slots"] == v["single"],
            "unexpected slots for single-argument lists")
    require(v["lookups"] >= v["same_vector"] and v["depth"] == 0, "unbalanced lookups")
    require(v["nested_eligible"] <= min(v["eligible"], v["nested_calls"])
            and v["nested_calls"] - v["nested_eligible"] <= v["calls"] - v["eligible"]
            and (v["lookups"] or not v["nested_calls"]), "invalid nested counts")
    require(v["eligible"] == v["verified"] and not (v["mismatches"] or v["diagnostics"]),
            f"counterexample in GCC's conversion: {v}")
    return v


def run(top, compiler):
    binary = (compiler / "cc1plus").resolve(strict=True)
    driver = "/usr/bin/g++-14"
    result = dict(cc1plus=sha(binary), observer=sha(HERE / "counts.patch"),
                  candidate=sha(HERE / "canonical.patch"), units=[])
    with tempfile.TemporaryDirectory(prefix="igcc-sub-") as tmp:
        env = {"PATH": "/usr/bin:/bin", "LC_ALL": "C", "SOURCE_DATE_EPOCH": "1760000000",
               "IGCC_SUBSTITUTION_COUNTS": "1", "COMPILER_PATH": str(binary.parent),
               "CCACHE_DISABLE": "1", "HOME": tmp, "TMPDIR": tmp}
        found = subprocess.check_output([driver, "-print-prog-name=cc1plus"], env=env,
                                        cwd=tmp, text=True)
        require(binary.samefile(found.strip()), "wrong compiler frontend")
        for unit in select(top, Path(tmp), qt=True, cases=["project"]):
            cmd = [driver, *unit.flags, "-H", "-fsyntax-only", unit.source]
            p = subprocess.run(cmd, env=env, cwd=tmp, capture_output=True, text=True, timeout=180)
            if p.returncode:
                raise RuntimeError(p.stderr[-1600:])
            require(not any(line.startswith("! ") for line in p.stderr.splitlines()), "PCH used")
            v = parse(p.stderr)
            result["units"].append(dict(name=unit.name, source=sha(unit.source), counts=v))
            print(f"{unit.name}: {v['eligible']}/{v['calls']} direct lists, "
                  f"{v['eligible_slots']} direct conversions, "
                  f"{v['nested_eligible']} lists under aggregate lookup", file=sys.stderr)
    return result


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("top", type=Path)
    parser.add_argument("compiler", type=Path, help="directory containing instrumented cc1plus")
    args = parser.parse_args()
    print(json.dumps(run(args.top.resolve(), args.compiler), indent=2))
