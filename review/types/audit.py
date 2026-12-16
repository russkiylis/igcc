#!/usr/bin/env python3
"""Count record walks in GCC. No results from this binary are used as timings."""
from argparse import ArgumentParser
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "scopes"))
from corpus import Unit, select, sha
from timing import ENV, MODES

PREFIX = b"igcc-type-v1 "
PATCH = HERE/"counts.patch"


def generate(path, count=2048, uses=256):
    members = [f"unsigned m{j};" for j in range(count)]
    methods = [f"void f{j}();" for j in range(count)]
    tests = [f"static_assert(look<example, {i}>::value == {4*count});" for i in range(uses)]
    path.write_text("\n".join(["struct example {", *members, *methods, "};",
        "template<class T, int> struct look { static constexpr unsigned value = sizeof(T); };",
        *tests, ""]) )


def cases(top, temp):
    path = temp/"layout.cc"
    generate(path)
    yield Unit("layout", path, role="stress")
    yield Unit("language", HERE/"language.cc", role="control")
    yield from select(top, temp, cases=["project"], qt=True)


def check(c):
    if not all(type(n) is int and n >= 0 for n in c.values()):
        raise ValueError("negative count")
    if not (c["queries"] >= c["records"] >= c["scans"] >= c["same_pair"]
            and c["records"] >= c["complete"] >= c["fixed_layouts"]
            and c["records"] >= c["null_fn"] >= c["fixed_layouts"]
            and c["null_nodes"] + c["fn_nodes"] == c["nodes"]
            and c["same_nodes"] + c["different_fn_nodes"] + c["incomplete_nodes"] <= c["nodes"]
            and c["nodes"] >= c["null_nodes"] >= c["fixed_nodes"] >= c["repeated_fixed_nodes"]
            and c["same_nodes"] >= c["repeated_fixed_nodes"]
            and c["nodes"] >= c["largest"] and c["nodes"] >= c["fields"] >= c["null_fields"]
            and c["fields"] >= c["same_fields"] and c["records"] >= c["unions"]+c["qual_unions"]):
        raise ValueError("inconsistent totals")


def parse(stderr):
    counters = [line for line in stderr.splitlines(keepends=True) if line.startswith(PREFIX)]
    if len(counters) != 1:
        raise ValueError("expected one instrumentation line")
    fields = (token.split("=") for token in counters[0].decode().split()[1:])
    counts = {k: int(n) for k, n in fields}
    check(counts)
    return counts, stderr.replace(counters[0], b"")


def run(top, directory, output, label):
    folder = top/"frontends"/label
    driver = "/usr/bin/g++-14"
    env = ENV | {"COMPILER_PATH": str(folder), "IGCC_TYPE_AUDIT": "1"}
    resolved = subprocess.check_output([driver, "-print-prog-name=cc1plus"], text=True, env=env)
    if not (folder/"cc1plus").samefile(resolved.strip()):
        raise ValueError("wrong compiler")
    report = dict(patch=sha(PATCH), frontend=sha(folder/"cc1plus"), driver=sha(Path(driver)), units=[])
    for unit in cases(top, directory):
        for mode in (["syntax", "opt"] if unit.name != "qcustomplot" else ["syntax"]):
            obj = directory/"unit.o"
            obj.unlink(missing_ok=True)
            cmd = [driver, *unit.flags, "-frandom-seed=igcc", "-fdiagnostics-color=never",
                   *MODES[mode], *(["-o", obj.name] if mode != "syntax" else []), unit.source]
            p = subprocess.run(cmd, cwd=directory, env=env, capture_output=True, timeout=300)
            if p.returncode or p.stdout or obj.exists() != (mode == "opt"):
                raise ValueError((unit.name, p.stderr[:1400]))
            counts, err = parse(p.stderr)
            row = unit.details()
            row["flags"] = [s.replace(str(top), "$TOP") for s in row["flags"]]
            row.update(mode=mode, counts=counts, stderr=hashlib.sha256(err).hexdigest(),
                       object_sha256=sha(obj) if obj.exists() else None)
            report["units"].append(row)
            print(unit.name, mode, *(counts[k] for k in ("queries", "scans", "nodes", "fields",
                  "null_nodes", "same_nodes", "different_fn_nodes", "repeated_fixed_nodes")), flush=True)
    output.write_text(json.dumps(report, indent=2)+"\n")


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("top", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--label", default="type-audit")
    a = p.parse_args()
    with tempfile.TemporaryDirectory(prefix="igcc-types-") as d:
        run(a.top.resolve(), Path(d), a.output, a.label)
