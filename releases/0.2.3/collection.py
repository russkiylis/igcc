#!/usr/bin/env python3
"""2 x 2 test: same debug and release flags, compiler build and GGC threshold varied independently."""
from argparse import ArgumentParser
from functools import partial
import hashlib
from pathlib import Path
import re
import statistics
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "bench"))
from common import measure, run, save, timed  # noqa: E402

ENV = {"IGCC_PIPE": "0", "IGCC_LD": "system", "IGCC_CACHE": "0", "CCACHE_DISABLE": "1",
       "SOURCE_DATE_EPOCH": "1760000000"}
VARIANTS = {"GCC 128": ("g++", 128), "igcc 128": ("ig++", 128),
            "GCC 256": ("g++", 256), "igcc 256": ("ig++", 256)}


def flags(driver, mib, mode):
    # Headers, source path, output, seed and optimization are common to all four.
    # Keep the experimental threshold out of DW_AT_producer for direct comparison.
    return [driver, "-std=c++20", "-I/usr/include/eigen3", *mode,
            "-gno-record-gcc-switches", "-frandom-seed=igcc",
            "--param=ggc-min-heapsize=" + str(mib * 1024), "-c", ROOT / "bench/eigen.cpp",
            "-o", "eigen.o"]


def diagnostics(d, command):
    # GCC 14 ggc-page.cc prints "{GC <size> -> ...}" on actual collection under -Q.
    # The separate "{GC <size>}" expansion message has no arrow.
    import subprocess as sp
    from common import ENV as base
    result = sp.run([*command, "-Q"], cwd=d, env=base | ENV, capture_output=True, check=True)
    events = re.findall(rb"\{GC [^{}\n]{1,100} -> [^{}\n]{1,100}\}", result.stderr)
    return [event.decode("ascii") for event in events]


def experiment(d, mode, rounds):
    commands = {label: flags(*pair, mode) for label, pair in VARIANTS.items()}
    rss = {key: [] for key in commands}
    hashes = {key: set() for key in commands}
    sources = {key: [str(s).replace(str(ROOT), "$REPO") for s in cmd]
               for key, cmd in commands.items()}

    def one(label):
        (d / "eigen.o").unlink(missing_ok=True)
        elapsed = timed("/usr/bin/time", "-f", "%M", "-o", "rss", *commands[label], cwd=d, env=ENV)
        rss[label].append(int((d / "rss").read_text()))
        hashes[label].add(hashlib.sha256((d / "eigen.o").read_bytes()).hexdigest())
        return elapsed

    title = "Eigen " + " ".join(mode)
    events = {k: diagnostics(d, args) for k, args in commands.items()}
    print(title, events, flush=True)
    if not rounds:
        return
    row = measure(title, {k: partial(one, k) for k in commands}, rounds)
    row.update(commands=sources, gc_events=events, peak_kib={k: v[1:] for k, v in rss.items()},
               median_peak_kib={k: statistics.median(v[1:]) for k, v in rss.items()},
               object_sha256={k: sorted(v) for k, v in hashes.items()})
    if len(set.union(*hashes.values())) != 1:
        raise ValueError("Different object bytes: " + str(row["object_sha256"]))
    return row


def main():
    p = ArgumentParser(description=__doc__)
    p.add_argument("output", type=Path)
    p.add_argument("--rounds", type=int, default=5, help="0 for the untimed -Q check alone")
    args = p.parse_args()
    if args.rounds < 0:
        p.error("rounds cannot be negative")
    default = {}
    for driver in ("g++", "ig++"):
        data = run(driver, "-Q", "--help=params", "-x", "c++", "-c", "/dev/null",
                   "-o", "/dev/null", env=ENV, read=True)
        default[driver] = int(re.search(r"--param=ggc-min-heapsize=\s+(\d+)", data)[1])
    print("Default GGC thresholds, KiB", default, flush=True)
    trials = []
    with tempfile.TemporaryDirectory(prefix="igcc-gc-") as tmp:
        for mode in (["-O0", "-g"], ["-O2"]):
            row = experiment(Path(tmp), mode, args.rounds)
            if row:
                trials.append(row)
                save(args.output, trials, default_kib=default, env=ENV)


if __name__ == "__main__":
    main()
