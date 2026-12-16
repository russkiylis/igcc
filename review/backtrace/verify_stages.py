#!/usr/bin/env python3
"""Verify the staged compilers, differential summaries, stack frames and paired timings."""
from argparse import ArgumentParser
from contextlib import redirect_stdout
from hashlib import sha256
import io
import json
from pathlib import Path
import re
import subprocess
from statistics import geometric_mean, median
import sys

import smoke
from feedback_probe import WRAPPERS

HERE = Path(__file__).resolve().parent
RELEASE = HERE.parents[1]/"releases/0.4.0"
sys.path.insert(0, str(HERE.parent/"gc"))
import measure

require = smoke.require
EMPTY = sha256(b"").hexdigest()
LONG = "315a051b61ada3e64104c7928676c841dfd8160b9f27ad167249f6ad466135ae"
SHORT = "785053f3e9acf6c278755307f524bef82594e3a73f53d981a5802df714ac6c0b"
LOGGER = dict(amd64="6e43522c9f60c08ddc72209014581dec12e87c330420fbe0f4b9d30bd5634bf2",
              arm64="b4055207f8cf0b8fcb135673cf1e62771f8331d6adab246367a18c49b8d64993")


def read(path):
    return json.loads(path.read_bytes())


def integrity(folder):
    lines = (folder/"SHA256SUMS").read_text().splitlines()
    expect = [sha256(p.read_bytes()).hexdigest()+"  "+p.name for p in sorted(folder.iterdir())
              if p.name != "SHA256SUMS"]
    require(lines == expect, "changed or missing reports in "+str(folder))


def check_logs(folder, arch):
    log = (folder/"integration.log").read_text()
    require("Ran 33 tests in " in log and log.count(" ... ok") == 32
            and "test_path_shims) ... skipped 'requires installed package'" in log
            and log.rstrip().endswith("OK (skipped=1)"), "integration")
    report = read(folder/"differential.json")
    short = folder.name == "intel" and folder.parent.name == "exp1"
    require(report["cases_sha256"] == (SHORT if short else LONG) and report["seed"] == 14020
            and not report["differences"], "unexpected differential outcome or sample")
    results = report["results"]
    if short:
        expected = {"gcc": dict(same_object=295, same_rejection=5),
                    "g++": dict(same_object=210, same_rejection=89, upstream_ice=1)}
        case, = report["upstream_crashes"]
        require(case[:2] == ["g++.dg/cpp0x/vt-88982.C", "-O0"]
                and all(c[:3] == [1, None, ""] and smoke.SITE in c[-1]
                        and len(smoke.frames(c[-1])) >= 2 for c in case[2:])
                and len(case) == 4, "expected matching named ICE")
    elif arch == "arm64":
        expected = {"gcc": dict(same_object=1469, same_rejection=31),
                    "g++": dict(same_object=1034, same_rejection=465, assembler_temp_name=1)}
        name, level, a, b = report["assembler_temp_names"][0]
        normalize = lambda msg: re.sub(r"/tmp/cc[a-zA-Z0-9]+\.s:", "tmp.s:", msg)
        require((name, level) == ("g++.dg/abi/structret1.C", "-O3")
                and a[:3] == b[:3] == [1, None, ""] and a != b
                and normalize(a[-1]) == normalize(b[-1]), "unexpected ARM diagnostic")
    else:
        expected = {"gcc": dict(same_object=1470, same_rejection=30),
                    "g++": dict(same_object=1033, same_rejection=467)}
    require(results == expected and len(report["upstream_crashes"]) == int(short)
            and len(report["assembler_temp_names"]) == int(arch == "arm64"), "outcome counts")


def check_logger(info, pilot, candidate, arch):
    require(info["logger"] == LOGGER[arch] and info["source"] == smoke.SHA256, "input or logger")
    for key, binary in (("pilot", pilot), ("experiment", candidate)):
        row = info[key]
        group = row["group"]
        require(row["cc1plus"] == binary["cc1plus_sha256"] and group["count"] == 2
                and group["tool"] == "ig++" and group["kind"] == "internal"
                and group["stage"] == "object", "missing group for "+key)
        frames = [name for name in binary["named_frames"] if name not in WRAPPERS][:4]
        require(len(frames) == row["frames"], "frame count")
        if key == "pilot":
            identifier = sha256((RELEASE/arch/"build-info").read_bytes()).hexdigest()[:16]
            require(not frames and group["build"] == identifier, "wrong installed build")
        else:
            sig = sha256(b"internal/frames-v1/" + b"\0".join(x.encode() for x in frames))
            require(len(frames) >= 2 and group["bucket"] == sig.hexdigest()[:20]
                    and group["build"] is None, "wrong staged incident")
    require(info["pilot"]["group"]["bucket"] != info["experiment"]["group"]["bucket"],
            "independent signatures expected")


def check_stage(row, name, baseline):
    for k in ("test", "target", "source_sha256", "flags"):
        require(row[k] == baseline[k], "different ICE input or target")
    require(row["source_sha256"] == smoke.SHA256 and row["flags"] == smoke.FLAGS
            and row["route"] == "staged" and row["require_bolt"] == (name != "optimized")
            and row["diagnostics_passed"] is True and row["errors"] == [], "stage metadata")
    original, new = row["reference"], row["candidate"]
    require(original["cc1plus_sha256"] == baseline["reference"]["cc1plus_sha256"]
            and new["cc1plus_sha256"] != baseline["candidate"]["cc1plus_sha256"]
            and not smoke.errors_for(original, new, True, name != "optimized")
            and new["bolt"] == (name != "optimized") and new["stripped"] == (name == "stripped"),
            "wrong binary, stage or stack")
    for case in (original, new):
        require(case["named_frames"] == [n for _, n in smoke.frames(case["stderr"])],
                "recorded and parsed frames differ")
    return new


def verify_timing(folder, file, expected, rounds):
    report = read(folder/file)
    require(report["machine"] == ("aarch64" if folder.name == "arm64" else "x86_64")
            and report["warmup"] == 1 and report["rounds"] == rounds and report["seed"] == 84154
            and report["env"] == measure.ENV, "benchmark settings")
    require(list(report["variants"]) == list(expected), "compiler order")
    for key, value in report["variants"].items():
        require(value["frontend"] == expected[key] and not value["params"]
                and value["expand"] == 100, "different binary or parameters")
    with redirect_stdout(io.StringIO()):
        measure.verify(report)
    names = ["eigen", "channel"] if file == "control.json" else ["ninja", "fmt", "eigen", "channel"]
    units = report["units"]
    require([(u["name"], u["mode"]) for u in units] == [(n, m) for n in names
            for m in ("syntax", "debug")], "incomplete screen")
    for unit in units:
        out = unit["outputs"]
        require(out["stdout"] == out["stderr"] == EMPTY, "output in timing run")
        if unit["mode"] == "debug":
            require(all(re.fullmatch("[a-f0-9]{64}", out[f]) and out[f] != EMPTY
                        for f in ("unit.o", "unit.d"))
                    and "-g" in unit["flags"] and "-O0" in unit["flags"], "missing Debug outputs")
        else:
            require(set(out) == {"stdout", "stderr"} and "-fsyntax-only" in unit["flags"],
                    "wrong syntax-only flags")
    labels = list(expected)
    pairs = [(labels[0], k) for k in labels[1:]]
    if len(labels) == 3 and "same040" not in labels:
        pairs.append((labels[1], labels[2]))
    for old, new in pairs:
        def ratios(unit, key):
            return [s[new][key] / s[old][key] for s in unit["samples"]]
        for mode in ("syntax", "debug"):
            rows = [u for u in units if u["mode"] == mode]
            wall = [median(ratios(u, "wall_ms")) for u in rows]
            cpu = [median(ratios(u, "cpu_ms")) for u in rows]
            wins = sum(r < 1 for u in rows for r in ratios(u, "wall_ms"))
            print(f"  {file} {mode} {new}/{old} wall {geometric_mean(wall)-1:+.3%} "
                  f"cpu {geometric_mean(cpu)-1:+.3%} {wins}/{len(rows)*rounds}",
                  *(f"{u['name']} {r-1:+.2%}" for u, r in zip(rows, wall)))


def verify_visibility(folder, labels, baseline):
    driver = read(folder/"speed.json")["driver_sha256"]
    if folder.name != "intel":
        head, sep, body = (folder/"negative.log").read_text().partition("\n{\n")
        require(sep and "The stripped cc1plus failed the GCC 14 stack test." in head,
                "missing package refusal")
        negative = json.loads("{\n"+body)
        require(negative["candidate"]["cc1plus_sha256"] == labels["release040"]
                and negative["reference"]["cc1plus_sha256"] == baseline["reference"]["cc1plus_sha256"]
                and negative["source_sha256"] == smoke.SHA256 and negative["flags"] == smoke.FLAGS
                and negative["diagnostics_passed"] is False
                and not smoke.frames(negative["candidate"]["stderr"])
                and negative["errors"] == smoke.errors_for(
                    negative["reference"], negative["candidate"], True, True)
                and len(negative["errors"]) == 1 and "need distinct named frames" in negative["errors"][0],
                "negative test rejected for the wrong reason")
    root = HERE.parent/"walk"
    sys.path.insert(0, str(root))
    import verify_subobjects
    reference = None
    for old in ("release040", "exp041"):
        # verify_pair loads the original GCC screen and its own verify.py.
        # Keep its Python imports independent from the allocator check above.
        proc = subprocess.run([sys.executable, "-B", str(root/"verify_pair.py"),
                "--extra", str(folder/("extra-"+old+".json")),
                "--templates", str(folder/("templates-"+old+".log")),
                "--visibility", str(folder/("visibility-"+old+".log")),
                "--driver-sha", driver, "--control-sha", labels[old],
                "--candidate-sha", labels["exp042"]], check=True, capture_output=True, timeout=30)
        require(json.loads(proc.stdout)["rtti_and_module_pairs"] == 4, "module pairs")
        cases = read(folder/("subobjects-"+old+".json"))
        require(cases["driver"] == driver, "subobject test driver")
        verify_subobjects.check_positive(cases, {"control": {"sha256": labels[old]},
                                                "vis": {"sha256": labels["exp042"]}})
        shared = cases["results"]
        require(reference is None or reference == shared, "different positive controls")
        reference = shared
    print("  Two ABI, ELF, RTTI, CMI and warning comparisons passed")


def run(folder):
    integrity(folder)
    arch = "arm64" if folder.name == "arm64" else "amd64"
    version = folder.parent.name
    baseline = read(RELEASE/arch/"backtrace040.json")
    require(not baseline["candidate"]["named_frames"] and not baseline["diagnostics_passed"],
            "pilot failure not reproduced")
    check_logs(folder, arch)
    info = (folder/"build-info").read_text().splitlines()
    require(info[0] == "igcc 0.4.1~"+version and info[1] == "Debian gcc-14-source 14.2.0-19"
            and info[3:5] == [k+": PGO + ThinLTO + BOLT" for k in ("cc1", "cc1plus")],
            "package provenance")
    stages = ["stripped"] if folder.name == "intel" else ["optimized", "bolt", "stripped"]
    data = [check_stage(read(folder/(name+".json")), name, baseline) for name in stages]
    require(len({row["cc1plus_sha256"] for row in data}) == len(data)
            and info[-1] == data[-1]["cc1plus_sha256"] + "  cc1plus", "shipped front end")
    check_logger(read(folder/"logger.json"), baseline["candidate"], data[-1], arch)
    print(version, folder.name, "named frames", *[len(row["named_frames"]) for row in data],
          "diagnostics, groups, differential and integration OK")
    if folder.name == "intel":
        require(info == (folder.parent/"amd64/build-info").read_text().splitlines(),
                "different x86 binaries")
    else:
        conf = (folder/"config.log").read_text()
        require(all(x in conf for x in ("FORMAT_FILE = elf.lo", "BACKTRACE_ELF_SIZE 64",
                "BACKTRACE_SUPPORTED 1", "\nelf.o\n")) and "unknown.o" not in conf, "ELF backend")
        deb = "igcc_0.4.1~"+version+"_"+arch+".deb"
        require(re.fullmatch("[a-f0-9]{64}  "+re.escape(deb)+"\n",
                             (folder/(deb+".sha256")).read_text()), "package receipt")
    labels = {"release040": baseline["candidate"]["cc1plus_sha256"]}
    labels["exp041"] = read(HERE/"data/exp1"/arch/"stripped.json")["candidate"]["cc1plus_sha256"]
    if version == "exp2":
        labels["exp042"] = data[-1]["cc1plus_sha256"]
        verify_visibility(folder, labels, baseline)
    if folder.name != "intel" or (folder/"speed.json").exists():
        verify_timing(folder, "speed.json", labels, 4 if version == "exp1" else 6)
    if version == "exp1" and arch == "arm64":
        twins = dict(release040=labels["release040"], same040=labels["release040"], exp041=labels["exp041"])
        verify_timing(folder, "control.json", twins, 10)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("folders", type=Path, nargs="*")
    paths = parser.parse_args().folders or sorted((HERE/"data").glob("exp*/*"))
    require(all((HERE/"data/exp1"/name).is_dir() for name in ("amd64", "arm64", "intel")),
            "missing base checks")
    for path in paths:
        run(path)
