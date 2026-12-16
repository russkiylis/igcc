#!/usr/bin/env python3
"""Count GCC option-node lookups without using the instrumented compiler as a stopwatch."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "gc"))
from audit import select, channel, sha, ENV, MODES


def validate(c):
    if (set(c) != {"calls", "hashes", "new", "default", "current"}
            or any(type(n) is not int or n < 0 for n in c.values())
            or not 1 <= c["new"] <= c["calls"] <= c["hashes"]
            or max(c["default"], c["current"]) >= c["calls"]):
        raise ValueError("Invalid option counters")


def parse(text):
    records = [s for s in text.splitlines() if s.startswith("igcc-options-v1 ")]
    record, = records
    fields = record.split()[1:]
    counters = {k: int(v) for k, v in (s.split("=") for s in fields)}
    if len(fields) != len(counters) or any(s.startswith("! ") for s in text.splitlines()):
        raise ValueError("Duplicate fields or active PCH")
    validate(counters)
    return counters


def run(top, folder):
    program = (folder / "cc1plus").resolve(strict=True)
    driver = "/usr/bin/g++-14"
    rows = []
    with tempfile.TemporaryDirectory() as work:
        temp = Path(work)
        env = ENV | {"COMPILER_PATH": str(program.parent), "IGCC_OPTION_COUNTS": "1",
                     "TMPDIR": work, "HOME": work}
        selected = subprocess.check_output([driver, "-print-prog-name=cc1plus"], env=env, text=True)
        if not program.samefile(selected.strip()):
            raise ValueError("Unexpected front end")
        examples = select(top, temp, qt=True, cases=["project"]) + [channel(top, temp)]
        for unit in examples:
            for mode in (["syntax", "debug"] if unit.name == "channel" else ["syntax"]):
                args = [driver, *unit.flags, *MODES[mode], "-H", unit.source]
                if mode != "syntax":
                    args.extend(["-o", temp / "test.o"])
                res = subprocess.run(args, cwd=work, env=env, capture_output=True, text=True,
                                     timeout=240, check=True)
                c = parse(res.stderr)
                print(unit.name, mode, c, file=sys.stderr)
                rows.append(dict(name=unit.name, mode=mode, source=sha(unit.source), counts=c))
    return dict(frontend=sha(program), patch=sha(HERE / "counts.patch"), units=rows)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("top", type=Path)
    p.add_argument("folder", type=Path)
    args = p.parse_args()
    print(json.dumps(run(args.top.resolve(), args.folder), indent=2))
