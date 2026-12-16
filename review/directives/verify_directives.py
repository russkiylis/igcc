#!/usr/bin/env python3
"""Verify saved compiler identities, diagnostics and bytes. Optionally replay 36 callback streams."""
from argparse import ArgumentParser
from collections import Counter
import gzip
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
import check
import native
import terminal
from check import digest, HERE, FLAGS
from terminal import edges

DATA = HERE / "data"
SYSTEM = "83afb477da92b95eced28fc567f1f7f04edf367be37f99ddf32c4ea46cdaa2ed"
DRIVER = "ac4f48ec03aa3988b0c087fd8a0ae681c2922354b321065ff49911b8ab20db73"
REPLAY = ["-fpreprocessed", "-fdirectives-only", "-fsyntax-only", "-x", "c++", "-"]


def require(condition, message):
    if not condition:
        raise ValueError(message)


def load(name):
    path = DATA / name
    raw = gzip.decompress(path.read_bytes()) if path.suffix == ".gz" else path.read_bytes()
    require(not re.search(rb"/(?:Users|home|tmp|var/tmp)/", raw), name + " contains a private path")
    return json.loads(raw)


def builds():
    control = json.loads((HERE.parent / "types/data/build-dev-skip.json").read_bytes())
    ids = [control["cc1plus"][1]]
    scope = HERE.parents[1] / "patches/skip-namespace.patch"
    patches = [[scope.name, digest(scope.read_bytes())]]
    require(control["patches"] == patches, "wrong control")
    for filename, patch in (("build.json", native.RAW), ("terminal-build.json", native.TERMINAL)):
        log = load(filename)
        patches.append([patch.name, digest(patch.read_bytes())])
        require(log["patches"] == patches, filename + " patch set")
        require(log["profile"] is None and log["review_checking"] == "release", filename + " profile")
        require(log["cc1plus"][0] == control["cc1plus"][0], filename + " original compiler")
        require(log["changed"]["cp/name-lookup.o"] == control["changed"]["cp/name-lookup.o"],
                filename + " changed scope control")
        for item in ("libcpp/lex.o", "../libcpp/libcpp.a", "cc1plus-checksum.o"):
            require(len(set(log["changed"][item])) == 2, filename + " unchanged " + item)
        ids.append(log["cc1plus"][1])
    require(len(set([SYSTEM, *ids])) == 4, "expected four different Debian frontends")
    return ids


def validate_archives():
    base, fixed, extra = builds()
    raw, system, end, mac = [load(name + ".json.gz") for name in
                             ("directives", "directives-system", "terminal", "native")]
    for data, before, after, module in ((raw, base, fixed, check), (system, SYSTEM, fixed, check),
                                         (end, fixed, extra, terminal)):
        require(data["driver"] == check.DRIVER and data["driver_sha256"] == DRIVER, "wrong driver")
        for role, identity in (("before", before), ("after", after)):
            require(data[role] == dict(target="aarch64-linux-gnu", version="14.2.0", cc1plus=identity),
                    "unexpected compiler " + role)
        issues = module.validate(data)
        require(not issues, issues)
    require(raw["rows"] == system["rows"], "system and control cases differ")
    require(len(raw["rows"]) == 68 and len(end["rows"]) == 104, "case count")
    require(mac["machine"] == "arm64" and mac["flags"] == ["-fsanitize=address,undefined",
                                                           "-fno-omit-frame-pointer"], "native config")
    require(mac["patches"] == [digest(path.read_bytes()) for path in (native.RAW, native.TERMINAL)],
            "native patch mismatch")
    require(mac["sources"]["original"] == native.LEX and len(set(mac["sources"].values())) == 4,
            "native source mismatch")
    require(mac["probe"] == digest((HERE / "probe.cc").read_bytes()), "probe changed")
    native.validate(mac)
    for name, row in raw["rows"].items():
        require(row["after"] == end["rows"][name]["before"], "different dev-directives result " + name)
    for report, role, variant in ((raw, "before", "original"), (raw, "after", "raw"),
                                  (end, "before", "raw"), (end, "after", "terminal")):
        for name, row in report["rows"].items():
            gcc = row[role]["directives"]
            local = mac["rows"][name][variant]
            require((gcc["body"], gcc["code"]) == (local["body"], local["code"]),
                    "callback and GCC differ " + name + " " + variant)
    print("Debian: 68 cases with two controls, 104 terminal cases, 36 repeated with line markers")
    print("Darwin: 104 cases with four libcpp builds, callbacks agree with the GCC 14 streams")
    return mac


def replay(mac, driver):
    # The bodies contain no dependencies on definitions emitted before MARK.
    # __LINE__ checks use line differences, so the omitted prefix cancels out.
    driver = driver.absolute()
    report = dict(driver=driver.name, flags=FLAGS, command=REPLAY, rows={})
    with tempfile.TemporaryDirectory(prefix="directives-replay-") as tmp:
        env = dict(PATH="/usr/bin:/bin", LC_ALL="C", HOME=tmp, TMPDIR=tmp)
        for name, flag in (("target", "-dumpmachine"), ("version", "-dumpfullversion")):
            report[name] = subprocess.check_output([driver, flag], text=True, env=env).strip()
        for case in edges():
            results = dict(extra_flags=list(case.flags))
            for variant in ("raw", "naive", "terminal"):
                payload = mac["rows"][case.name][variant]["body"].encode("ascii")
                # -std=c++20 must precede the explicit -trigraphs override.
                proc = subprocess.run([driver, *FLAGS, *case.flags, *REPLAY], input=payload, env=env, cwd=tmp,
                                      timeout=30, capture_output=True)
                results[variant] = dict(code=proc.returncode, stderr=proc.stderr.decode("ascii"),
                                        sha256=digest(payload))
            report["rows"][case.name] = results
    return report


def validate_replay(mac, report):
    require(report["flags"] == FLAGS and report["command"] == REPLAY
            and len(report["rows"]) == len(list(edges())), "replay profile")
    failed = Counter()
    for case in edges():
        require(report["rows"][case.name]["extra_flags"] == list(case.flags), case.name + " flags")
        for variant in ("raw", "naive", "terminal"):
            result = report["rows"][case.name][variant]
            payload = mac["rows"][case.name][variant]["body"].encode("ascii")
            require(result["sha256"] == digest(payload), "replay input " + case.name)
            lost = case.kind == "known-splice" or (variant == "naive" and case.splice)
            shifted = ((variant == "raw" and case.kind == "shift")
                       or (variant == "naive" and case.name in ("line-cr-lf", "line-empty-cr-lf")))
            require(result["code"] == int(lost or shifted), "replay " + case.name + " " + variant)
            if lost or shifted:
                failed[variant] += 1
                phrase = "survived" if lost else "line drift"
                require(phrase in result["stderr"], "replay diagnostic " + case.name)
    require(failed == {"raw": 10, "naive": 10, "terminal": 2}, failed)
    print(report["target"], report["version"], "expected failures among 36 inputs", dict(failed))


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--replay", type=Path, help="optional path to a GNU C++ driver")
    p.add_argument("--output", type=Path, help="write the additional replay as JSON")
    args = p.parse_args()
    if args.output and not args.replay:
        p.error("--output needs --replay")
    mac = validate_archives()
    if args.replay:
        result = replay(mac, args.replay)
        if args.output:
            args.output.write_text(json.dumps(result, indent=2) + "\n", encoding="ascii")
        validate_replay(mac, result)
    else:
        validate_replay(mac, load("replay.json.gz"))
