#!/usr/bin/env python3
"""Collect exact, non-timed walker counts. Never include raw GCC diagnostics or paths in JSON."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from build import HERE, limit, sha

FIELDS = "calls empty attempts nulls checks callbacks stops prunes mode2 hooks list_no_purpose".split()
SETS = "roots tiny single found elements contexts null_contexts null_ids null_exceptions".split()
GROUPS = ("packs", "parms", "cpp", "other", "plain")
VIS = {
    "visibility": ("types type_nodes expressions expr_nodes mode2 eligible saved classes indirect "
                   "aliases restricted anonymous mismatches constants").split(),
    "abi": "find_roots find find_mode2 find_single mark_roots mark mark_mode2 mark_single".split(),
}


def sections(data, prefix, layout):
    counts = {}
    for line in data.splitlines():
        if line.startswith(b"! "):
            raise ValueError("A precompiled header was used")
        if not line.startswith(prefix):
            continue
        _, tag, *pairs = line.decode("ascii").split()
        if tag not in layout or tag in counts:
            raise ValueError("Unexpected or duplicate counter section")
        fields = layout[tag]
        words = [p.split("=") for p in pairs]
        if [k for k, v in words] != fields or not all(v.isdecimal() for k, v in words):
            raise ValueError("Malformed counter")
        counts[tag] = {k: int(v) for k, v in words}
    if counts.keys() != layout.keys():
        raise ValueError("Incomplete walk counts")
    return counts


def parse_vis(data):
    counts = sections(data, b"igcc-vis-v1 ", VIS)
    v, a = counts["visibility"], counts["abi"]
    if not (max(v["classes"], v["indirect"], v["aliases"], v["mismatches"])
            <= v["eligible"] <= v["types"] and
            v["anonymous"] <= v["restricted"] <= v["eligible"] and
            v["eligible"] <= v["saved"] <= v["type_nodes"] and
            v["mode2"] <= v["type_nodes"] and v["constants"] <= v["expressions"] and
            all(a[k+"_mode2"] <= a[k] and a[k+"_single"] <= min(a[k], a[k+"_roots"])
                for k in ("mark", "find"))):
        raise ValueError("Invalid visibility totals")
    return counts


def parse(data):
    counts = sections(data, b"igcc-walk-v1 ", dict.fromkeys(GROUPS, FIELDS) | {"sets": SETS})
    for tag in GROUPS:
        b = counts[tag]
        b["duplicates"] = duplicates = b["attempts"] - b["nulls"] - b["callbacks"]
        if not (
            0 <= b["empty"] <= b["calls"] <= b["attempts"] and
            0 <= b["nulls"]-b["empty"] <= b["attempts"]-b["calls"] and
            0 <= duplicates <= b["checks"] <= b["attempts"]-b["nulls"] and
            b["stops"]+b["prunes"]+max(b["hooks"], b["mode2"]) <= b["callbacks"] and
            b["list_no_purpose"] <= b["hooks"]
        ):
            raise ValueError("Inconsistent counts for "+tag)
    s = counts["sets"]
    if not (s["single"] <= s["tiny"] <= s["roots"] and s["found"] <= s["roots"] and
            s["elements"] >= s["single"]+5*(s["roots"]-s["tiny"]) and
            s["null_contexts"] <= s["contexts"] and
            s["null_contexts"]+s["null_ids"]+s["null_exceptions"] <= counts["packs"]["empty"]):
        raise ValueError("Inconsistent pack counts")
    return counts


def collect(project, top, folder, modes, extra, visibility=False):
    sys.path.insert(0, str(project/"review/gc"))
    from audit import ENV, MODES, channel, select
    driver = Path("/usr/bin/g++-14")
    frontend = folder/"cc1plus"
    proof = json.loads((folder/"verified.json").read_text())
    built = json.loads((folder/"build.json").read_text())
    variant = ("vis2-counts" if proof["variant"] == "vis2-counts" else "vis-counts") if visibility else "counts"
    fn = parse_vis if visibility else parse
    flag = "IGCC_VIS_COUNTS" if visibility else "IGCC_WALK_COUNTS"
    patch = sha(HERE/(variant+".patch"))
    if (proof["variant"] != variant or built["cc1plus"][1] != sha(frontend)
            or built["patches"] != [[variant+".patch", patch]]):
        raise ValueError("Wrong count-only build")
    report = dict(driver=sha(driver), frontend=sha(frontend), patch=patch,
                  base=proof["base"], original=built["cc1plus"][0], units=[])
    with tempfile.TemporaryDirectory(prefix="walk-count-", dir=folder.parent) as t:
        tmp = Path(t)
        env = ENV | {"HOME": t, "TMPDIR": t, "COMPILER_PATH": str(folder), flag: "1"}
        exe = subprocess.check_output([driver, "-print-prog-name=cc1plus"], env=env, text=True)
        if not frontend.samefile(exe.strip()):
            raise ValueError("Unexpected cc1plus")
        units = [channel(top, tmp)]
        if extra:
            units.extend(select(top, tmp, cases=extra, qt=True))
        for unit in units:
            for mode in modes:
                obj = tmp/"sample.o"
                obj.unlink(missing_ok=True)
                cmd = [driver, *unit.flags, "-frandom-seed=igcc", "-H", *MODES[mode],
                       *(["-o", obj.name] if mode != "syntax" else []), unit.source]
                proc = subprocess.run(cmd, cwd=tmp, env=env, capture_output=True, timeout=600)
                if proc.returncode or proc.stdout or obj.exists() != (mode != "syntax"):
                    raise ValueError(f"Compilation failed for {unit.name} in {mode}, exit {proc.returncode}")
                row = dict(name=unit.name, source=sha(unit.source), mode=mode,
                           counts=fn(proc.stderr))
                report["units"].append(row)
    return report


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("project", type=Path)
    p.add_argument("top", type=Path)
    p.add_argument("meter", type=Path)
    p.add_argument("--mode", choices=("syntax", "debug"), action="append")
    p.add_argument("--visibility", action="store_true", help="validate vis-counts instrumentation")
    p.add_argument("--extra", choices=("ninja", "fmt", "eigen", "qcustomplot"), action="append")
    args = p.parse_args()
    limit()
    print(json.dumps(collect(args.project.resolve(), args.top.resolve(), args.meter.resolve(),
                            args.mode or ["syntax", "debug"], args.extra, args.visibility), indent=2))
