#!/usr/bin/env python3
"""Check the standalone recorder delivery and both native Debian reports without installing it."""
from argparse import ArgumentParser
from hashlib import sha256
from io import BytesIO
from pathlib import Path, PurePosixPath
import gzip
import json
import random
import re
from statistics import median
import subprocess
import sys
import tarfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from evidence import ROOT, deb_files, release_file, require

ARTIFACTS = {"amd64": "512ee4ecf1b7436d1bacb7899e4372cead28a70cf8a0ace1085f2bf8696c92af", "arm64": "b77d121ff50f2587a2c706b20a8b03e7a911a8dd6cb91c5c2edc76cf65edfda4"}
LAUNCHERS = {"amd64": "6e43522c9f60c08ddc72209014581dec12e87c330420fbe0f4b9d30bd5634bf2",
             "arm64": "b4055207f8cf0b8fcb135673cf1e62771f8331d6adab246367a18c49b8d64993"}
SOURCES = set(["COPYING","feedback/Makefile","feedback/README.md","feedback/benchmark.py","feedback/check_package.py","feedback/cmake-check","feedback/igcc-log","feedback/igcc-log.1","feedback/launcher.c","feedback/package","feedback/preinst","feedback/test.py"])


def tar_files(blob):
    files = {}
    with tarfile.open(fileobj=BytesIO(blob), mode="r:*") as archive:
        for entry in archive:
            path = PurePosixPath(entry.name)
            require(not path.is_absolute() and ".." not in path.parts, entry.name)
            if entry.isdir():
                continue
            require(entry.isfile() and str(path) not in files, entry.name)
            files[str(path)] = archive.extractfile(entry).read()
    return files


def deb(arch, dist, digest):
    pkg = release_file(dist, f"igcc-log_0.3.0_{arch}.deb", digest)
    meta = tar_files(subprocess.check_output(["ar", "p", str(pkg), "control.tar.xz"]))
    require(meta.keys() == {"control", "preinst", "md5sums"} and meta["preinst"] ==
            (ROOT/"feedback/preinst").read_bytes(), "maintainer scripts")
    fields = dict(line.split(": ", 1) for line in meta["control"].decode().splitlines()
                  if line and not line.startswith(" "))
    require(fields["Package"] == "igcc-log" and fields["Architecture"] == arch
            and fields["Version"] == "0.3.0"
            and re.fullmatch(r"python3 \(>= 3\.9\), libc6 \(>= [0-9.]+\)", fields["Depends"])
            and not {"Breaks", "Conflicts", "Replaces"}.intersection(fields), "metadata")
    base = "/usr/share/doc/igcc-log/"
    tool = "/usr/bin/igcc-log"
    writer = "/usr/libexec/igcc-log/igcc-log.py"
    manual = "/usr/share/man/man1/igcc-log.1.gz"
    source = base+"source.tar.gz"
    payload = deb_files(pkg, [tool, writer, manual, source, base+"README.md"])
    binary = payload[tool]
    require(binary[:6] == b"\x7fELF\x02\x01" and int.from_bytes(binary[18:20], "little")
            == (62 if arch == "amd64" else 183), arch+" launcher")
    src = tar_files(payload[source])
    require(src.keys() == SOURCES and all(src[f] == (ROOT/f).read_bytes() for f in src), "source bundle")
    require(payload[writer] == src["feedback/igcc-log"] and
            gzip.decompress(payload[manual]) == src["feedback/igcc-log.1"]
            and payload[base+"README.md"] == src["feedback/README.md"], "package content")
    return sha256(binary).hexdigest()


def check_measurements(folder, arch, info):
    packet = json.loads((folder/"speed.json").read_text())
    require(packet["installed"] == info.read_text().splitlines() and packet["rounds"] == 30
            and packet["warmups"] == 2 and packet["seed"] == 711, "benchmark target")
    require(packet["launchers"] == {"native": LAUNCHERS[arch],
        "python": sha256((ROOT/"feedback/igcc-log").read_bytes()).hexdigest()}, "launchers")
    require([item["name"] for item in packet["cases"]] ==
            ["startup", "compile-c", "compile-cpp", "error"], "workloads")
    rng = random.Random(packet["seed"])
    empty = sha256(b"").hexdigest()
    for trial in packet["cases"]:
        order = ["direct", "python", "native"]
        schedule = []
        for i in range(-2, packet["rounds"]):
            if i % 2 == 0:
                rng.shuffle(order)
            else:
                order.reverse()
            if i >= 0:
                schedule.append(order.copy())
        require(schedule == trial["schedule"] and set(trial["ms"]) == set(order)
                and set(trial["median_ms"]) == set(order), "measurement order")
        for label in order:
            values = trial["ms"][label]
            require(len(values) == packet["rounds"] and all(0 < x < 60000 for x in values)
                    and median(values) == trial["median_ms"][label], "measurement values")
        output = trial["outputs"]
        failure = trial["name"] == "error"
        require(output["stdout"] == empty and (output["stderr"] != empty) == failure and
                output["code"] == int(failure) and
                (bool(re.fullmatch("[a-f0-9]{64}", output["obj"] or "")) ==
                 trial["name"].startswith("compile-")), "workload return and artifacts")
    if arch == "amd64":
        text = (folder/"isolated-install.log").read_text()
        require(text.count(": dpkg exit 0") == 3 and "Removing igcc-log (0.3.0)" in text
                and "Unpacking igcc-log (0.3.0) over (0.3.0)" in text
                and "Ran 20 tests" in text and text.count("PASS CMake compile failure") == 2
                and "/var/lib/dpkg/status: OK" in text and
                text.endswith("PASS install, reinstall, purge, package set and host status restored\n"),
                "isolated package cycle")
    print(arch, "30 timed runs for each of four workloads and three launchers OK")


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--dist", type=Path)
    opts = parser.parse_args()
    for arch, digest in ARTIFACTS.items():
        root = HERE/arch
        filename = f"igcc-log_0.3.0_{arch}.deb"
        require((root/(filename+".sha256")).read_text().strip() == digest+"  "+filename, "receipt")
        for attempt in (1, 2):
            log = (root/f"log-030-{attempt}.log").read_text()
            require(log.count(" ... ok") == 20 and "Ran 20 tests in" in log and
                    f"PASS igcc-log 0.3.0 {arch} native package" in log and "Build ID None verified" in log
                    and "PASS CMake compile failure, link failure, repaired build" in log
                    and filename+": OK" in log, "native verification")
        check_measurements(root, arch, HERE.parent/"0.4.0"/arch/"build-info")
        trace = (root/"cmake-igcc.log").read_text()
        bid = sha256((HERE.parent/"0.4.0"/arch/"build-info").read_bytes()).hexdigest()[:16]
        require("Build ID "+bid+" verified" in trace and "events=2 groups=2 ignored=0" in trace
                and "PASS CMake compile failure, link failure, repaired build" in trace, "igcc build")
        print(arch, "20 launcher tests in each build, CMake with GCC and igcc OK")
        if opts.dist is not None:
            require(deb(arch, opts.dist, digest) == LAUNCHERS[arch], "different launcher in package")
            print(arch, "archive, sources and launcher verified")


if __name__ == "__main__":
    main()
