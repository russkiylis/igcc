#!/usr/bin/env python3
"""Check a local benchmark with bench/edit/score.py before updating a display slot."""
import argparse
from datetime import datetime
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "build" / "board"
MACHINES = {"arm": "aarch64", "pc": "x86_64", "x86": "x86_64"}
SERIES = ("current", "repeat", "prev", "scale", "large", "compare", "rc", "rclarge", "rcrelease", "release", "nopl", "nocache")


def publish(source, machine, series, *, data=DATA):
    if machine not in MACHINES or series not in (*SERIES, 'warm'):
        raise ValueError("Unknown machine or series")
    raw = source.read_bytes()
    record = json.loads(raw)
    if record["machine"] != MACHINES[machine]:
        raise ValueError("Wrong architecture for this machine")
    if type(record["jobs"]) is not int or record["jobs"] < 1:
        raise ValueError("Invalid job count")
    ts = datetime.strptime(record["time"], "%Y-%m-%d %H:%M:%S %z").timestamp()
    # Score the same immutable data we read above, even if the input is replaced.
    with tempfile.TemporaryDirectory() as td:
        snapshot = Path(td) / "benchmark.json"
        snapshot.write_bytes(raw)
        scorer = "reuse.py" if series == "warm" else "score.py"
        out = subprocess.check_output([sys.executable, "-B", str(ROOT / "bench/edit" / scorer),
                                       str(snapshot), "--json"], cwd=ROOT, stderr=subprocess.PIPE)
    summary = json.loads(out)
    summary.update(ts=ts, jobs=record["jobs"], sha256=sha256(raw).hexdigest())
    data.mkdir(mode=0o700, parents=True, exist_ok=True)
    target = data / f"{machine}-{series}.json"
    with tempfile.TemporaryDirectory(dir=data) as td:
        tmp = Path(td) / target.name
        tmp.write_text(json.dumps(summary, indent=2, allow_nan=False) + "\n", encoding="utf-8")
        tmp.chmod(0o600)
        tmp.replace(target)
    return target


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("source", type=Path)
    p.add_argument("--machine", choices=MACHINES, required=True)
    p.add_argument("--series", choices=(*SERIES, "warm"), default="current")
    args = p.parse_args()
    print(publish(args.source, args.machine, args.series).relative_to(ROOT))


if __name__ == "__main__":
    main()
