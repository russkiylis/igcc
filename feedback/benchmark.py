#!/usr/bin/env python3
"""Compare a direct command, the Python launcher, and the native pipe with the same Python writer."""
from argparse import ArgumentParser
import hashlib
import json
import os
from pathlib import Path
import random
import statistics
import subprocess
import tempfile
import time

HERE = Path(__file__).resolve().parent
SEED = 711
CASES = {
    "startup": ["/usr/bin/true"],
    "compile-c": ["igcc", "-std=c17", "-O2", "-c", "small.c", "-o", "small.o"],
    "compile-cpp": ["ig++", "-std=c++20", "-O2", "-c", "small.cc", "-o", "small.o"],
    "error": ["ig++", "-std=c++20", "-fsyntax-only", "invalid.cc"],
}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def measure(temp, opts):
    (temp/"small.c").write_text("int add(int a,int b){return a+b;}\n")
    (temp/"small.cc").write_text("template<int I> int add(int a){return a+I;}\nint call(){return add<8>(10);}\n")
    (temp/"invalid.cc").write_text("constexpr int x=missing_name;\n")
    py = HERE/"igcc-log"
    native = opts.launcher.resolve(strict=True)
    prefixes = {"direct": [], "python": ["/usr/bin/python3", str(py)], "native": [str(native)]}
    data = dict(rounds=opts.rounds, warmups=2, seed=SEED, launchers={k: sha(p.read_bytes())
                for k, p in (("python", py), ("native", native))},
                installed=Path("/usr/share/doc/igcc/build-info").read_text().splitlines(), cases=[])
    rng = random.Random(SEED)
    for case, cmd in CASES.items():
        logs = {k: temp/(case+"-"+k) for k in prefixes}
        values = {k: [] for k in prefixes}
        order = list(prefixes)
        reference = None
        schedule = []
        for i in range(-2, opts.rounds):
            if i % 2 == 0:
                rng.shuffle(order)
            else:
                order.reverse()
            if i >= 0:
                schedule.append(order.copy())
            for label in order:
                env = dict(PATH="/usr/bin:/bin", HOME=str(temp), LC_ALL="C", CCACHE_DISABLE="1",
                           IGCC_CACHE="0", SOURCE_DATE_EPOCH="1760000000", IGCC_LOG_DIR=str(logs[label]))
                obj = temp/"small.o"
                obj.unlink(missing_ok=True)
                start = time.perf_counter_ns()
                proc = subprocess.run([*prefixes[label], *cmd], cwd=temp, env=env, capture_output=True)
                elapsed = (time.perf_counter_ns()-start)/1e6
                record = dict(code=proc.returncode, stdout=sha(proc.stdout), stderr=sha(proc.stderr),
                              obj=sha(obj.read_bytes()) if obj.exists() else None)
                if reference is None:
                    reference = record
                if (record != reference or (case == "error") != bool(proc.stderr)
                        or proc.returncode != int(case == "error") or obj.exists() != case.startswith("compile-")):
                    raise ValueError((case, label, record, reference))
                if i >= 0:
                    values[label].append(elapsed)
        summary = {label: statistics.median(v) for label, v in values.items()}
        print(case, {k: round(v, 3) for k, v in summary.items()}, flush=True)
        for label, directory in logs.items():
            records = [json.loads(f.read_text()) for f in directory.glob("*.json")]
            expected = opts.rounds+2 if case == "error" and label != "direct" else 0
            if len(records) != expected or any(e["code"] != 1 or e["stage"] != "syntax" for e in records):
                raise ValueError(f"wrong number of failure events for {label}")
        row = dict(name=case, command=cmd, outputs=reference, ms=values, schedule=schedule, median_ms=summary)
        data["cases"].append(row)
        opts.output.write_text(json.dumps(data, indent=2)+"\n")


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("output", type=Path)
    p.add_argument("--launcher", type=Path, default=Path("/usr/bin/igcc-log"))
    p.add_argument("--rounds", type=int, default=30)
    a = p.parse_args()
    if a.rounds < 2 or a.rounds % 2:
        p.error("use an even positive number of rounds")
    with tempfile.TemporaryDirectory(prefix="igcc-log-") as tmp:
        measure(Path(tmp), a)
