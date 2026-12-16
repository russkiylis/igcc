#!/usr/bin/env python3
"""Verify an isolated Debian pair or, without arguments, the archived Intel repeat.

Supply SHA-256 values from independent build records or binaries on the target.
No command in the reports is executed. Neither SSH nor a compiler is required.
"""
from argparse import ArgumentParser
from collections import Counter
from contextlib import redirect_stdout
from hashlib import sha256
import io
import json
from pathlib import Path
import re

from verify_series import (DATA, HERE, check_build, check_extra, check_units, measure,
                           paired_metrics, read, require, rtti_products, verify)

INTEL = DATA/"intel"
CASES = ("ninja", "fmt", "eigen", "channel")
MODES = ("syntax", "debug")
ELF = re.compile(r"\(\('(LOCAL|GLOBAL|WEAK)', '(DEFAULT|HIDDEN|PROTECTED|INTERNAL)'\), ([1-9][0-9]?)\)")


def identity(driver, control, candidate):
    require(all(re.fullmatch("[a-f0-9]{64}", value) and value != verify.EMPTY
                for value in (driver, control, candidate)), "invalid SHA-256")
    require(control != candidate, "same frontend in both arms")
    return dict(driver_sha256=driver, frontends=dict(control=control, vis=candidate))


def evidence(path):
    return json.loads(path.read_bytes())


def check_logs(templates, visibility):
    # Console versions can have one optional success marker from the runner.
    def lines(path):
        return path.read_text().removesuffix("PASS\n").splitlines()
    require(lines(templates) == ["2 valid and 8 invalid pairs matched, both executables ran for both ABIs"],
            "incomplete template test")
    expected = [(abi, mode) for abi in (0, 14) for mode in ("default", "hidden")]
    reports = lines(visibility)
    require(len(reports) == len(expected), "missing visibility test")
    for (abi, mode), line in zip(expected, reports):
        rows = [((bind, vis), int(count)) for bind, vis, count in ELF.findall(line)]
        require(line == f"ABI {abi} {mode} matched {rows}"
                and len(dict(rows)) == len(rows) and sum(dict(rows).values()) == 18,
                "wrong ELF visibility summary")
    return dict(template_pairs=10, visibility_pairs=4, symbols_each=18)


def check_speed(report, pair, machine, rounds):
    require(report["machine"] == machine and report["driver_sha256"] == pair["driver_sha256"]
            and report["env"] == measure.ENV and report["seed"] == 84154
            and report["rounds"] == rounds and rounds >= 4 and rounds % 2 == 0
            and report["warmup"] == 1, "unexpected timing setup")
    variants = report["variants"]
    require(len(variants) == 2 and [v["frontend"] for v in variants.values()] ==
            [pair["frontends"][name] for name in ("control", "vis")], "timed binaries or order")
    control, candidate = variants.values()
    require(control["params"] == candidate["params"] == []
            and all(type(control[k]) is int and control[k] == candidate[k] > 0
                    for k in ("heap_kib", "expand")), "different GC settings")
    units = report["units"]
    require([(u["name"], u["mode"]) for u in units] == [(n, m) for n in CASES for m in MODES],
            "expected four translation units in both modes")
    check_units(units, read("vis"), machine)
    with redirect_stdout(io.StringIO()):
        metrics = measure.verify(report)[1::2]
    return {m: paired_metrics(units[i::2], metrics[i::2], list(variants)) for i, m in enumerate(MODES)}


def check_diff(report, console):
    # This is a comparison with Debian GCC; the differential summary itself
    # does not record a frontend hash. Never use it to establish provenance.
    original = evidence(HERE.parents[1]/"releases/0.4.0/amd64/diff-3000.json")
    require(report["candidate"] == "vis" and (report | {"candidate": "installed"}) == original,
            "different GNU test sample or outcomes")
    require(report["seed"] == 14020 and not report["differences"] and not report["upstream_crashes"]
            and not report["assembler_temp_names"]
            and all(sum(group.values()) == 1500 for group in report["results"].values()),
            "incomplete compiler comparisons")
    require(console == str({k: Counter(v) for k, v in report["results"].items()})+"\n",
            "different console and JSON compiler outcomes")
    return report["results"]


def intel():
    files = ["debug.json", "extra.json", "normal.txt", "visibility.txt", "differential.json",
             "differential.txt"]
    require((INTEL/"SHA256SUMS").read_text().splitlines() ==
            [sha256((INTEL/name).read_bytes()).hexdigest()+"  "+name for name in sorted(files)],
            "Intel archive integrity")
    syntax = read("vis")
    build = read("vis-build")
    check_build(read("vis-verified"), build, syntax)
    pair = identity(syntax["driver_sha256"], *build["cc1plus"])
    speed = evidence(INTEL/"debug.json")
    require(list(speed["variants"]) == ["control", "vis"]
            and speed["variants"]["control"]["heap_kib"] == 244039
            and speed["variants"]["control"]["expand"] == 100, "Intel labels or GC settings")
    for name, ryzen in [("normal", "templates"), ("visibility", "visibility")]:
        require((INTEL/(name+".txt")).read_bytes() ==
                (DATA/f"abi-{ryzen}.txt").read_bytes().removesuffix(b"PASS\n"), "unexpected Intel ABI result")
    return dict(speed=check_speed(speed, pair, "x86_64", 4),
                extra=check_extra(evidence(INTEL/"extra.json"), pair),
                compat=check_logs(INTEL/"normal.txt", INTEL/"visibility.txt"),
                differential=check_diff(evidence(INTEL/"differential.json"),
                                        (INTEL/"differential.txt").read_text()))


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--driver-sha", help="native /usr/bin/g++-14")
    parser.add_argument("--control-sha", help="reference cc1plus")
    parser.add_argument("--candidate-sha", help="experimental cc1plus")
    parser.add_argument("--extra", type=Path, help="RTTI and module report from differential.py")
    parser.add_argument("--templates", type=Path, help="compat.py log")
    parser.add_argument("--visibility", type=Path, help="compat.py --visibility log")
    parser.add_argument("--speed", type=Path, help="paired gc/measure.py report")
    parser.add_argument("--machine", choices=["aarch64", "x86_64"])
    parser.add_argument("--rounds", type=int)
    args = parser.parse_args()
    if all(value is None for value in vars(args).values()):
        return intel()
    if not (args.extra and args.driver_sha and args.control_sha and args.candidate_sha):
        parser.error("supply --extra with all three independent SHA-256 values")
    if bool(args.visibility) != bool(args.templates):
        parser.error("supply --visibility and --templates together")
    if not (bool(args.speed) == bool(args.machine) == (args.rounds is not None)):
        parser.error("supply --speed, --machine and --rounds together")
    pair = identity(args.driver_sha, args.control_sha, args.candidate_sha)
    seen = rtti_products(evidence(args.extra), pair)
    # Whether the two *flags* change a given output is architecture-dependent.
    # Within every individual pair all digests must still agree.
    result = dict(rtti_and_module_pairs=4, changed_between_flags=sorted(k for k in seen if len(seen[k]) == 2))
    if args.visibility:
        result["compat"] = check_logs(args.templates, args.visibility)
    if args.speed:
        result["speed"] = check_speed(evidence(args.speed), pair, args.machine, args.rounds)
    return result


if __name__ == "__main__":
    print(json.dumps(main(), indent=2))
