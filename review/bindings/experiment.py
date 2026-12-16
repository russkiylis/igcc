#!/usr/bin/env python3
"""Exercise and measure C++ binding preservation. Linux, standard library only."""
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
import timing

TYPES = ("block", "class", "mixed")
SIZES = (32, 2048)
TAGS = 256
AUDIT = ("audit", "auditnew")
PATCHES = ("direct.patch", "audit.patch", "audit-direct.patch")


def stress(file, kind, count, uses=TAGS):
    if kind not in TYPES:
        raise ValueError(kind)
    lines = ["template<int I> struct tag { static constexpr int v = I; };", "namespace test {"]
    if kind == "mixed":
        lines.extend(f"using ident{j} = unsigned;" for j in range(count))
    if kind == "class":
        lines.append("struct cl {")
    else:
        lines.append("constexpr int test() {")
    lines.extend(f"using ident{j} = long;" for j in range(count))
    if kind == "mixed":
        lines.append("struct inner {")
        lines.extend(f"using ident{j} = char;" for j in range(count))
    lines.extend(f"static_assert(tag<{j}>::v == {j});" for j in range(uses))
    name = f"ident{count-1}"
    if kind == "mixed":
        lines.append(f"static_assert(sizeof({name}) == sizeof(char));")
        lines.append("};")
    lines.append(f"static_assert(sizeof({name}) == sizeof(long));")
    if kind == "class":
        lines.append("};")
    else:
        lines.append("return 1;\n}")
        lines.append("static_assert(test() == 1);")
    if kind == "mixed":
        lines.append(f"static_assert(sizeof({name}) == sizeof(unsigned));")
    lines.append("}")
    file.write_text("\n".join(lines) + "\n")


def inputs(top, directory, *, qt=False, cases=None):
    if cases:
        return select(top, directory, qt=qt, cases=cases)
    return [Unit("collisions", HERE/"collisions.cc", role="control"),
            *generated(directory), *select(top, directory, qt=qt, cases=["shadow", "project"])]


def generated(directory):
    for kind in TYPES:
        for count in SIZES:
            path = directory/f"{kind}-{count}.cc"
            stress(path, kind, count)
            yield Unit(path.stem, path, role="stress")


def parse_counts(stderr):
    records = [line for line in stderr.splitlines(keepends=True) if line.startswith(b"igcc-bindings-v1 ")]
    if len(records) != 1:
        raise ValueError("Expected one counter record, got " + str(stderr[:480]))
    fields = (part.split("=") for part in records[0].decode("ascii").split()[1:])
    return {k: int(v) for k, v in fields}, stderr.replace(records[0], b"")


def compare(a, b):
    fields = ["accepted", "class_saved", "pushes"]
    if any(a[k] != b[k] for k in fields) or a["class_repeat"]:
        raise ValueError(f"Binding mismatch: {a} vs {b}")


def count(top, directory, output):
    probes = {k: top/"frontends"/k/"cc1plus" for k in AUDIT}
    env = timing.ENV | {"IGCC_BINDING_AUDIT": "1"}
    records = dict(frontends={k: sha(p) for k, p in probes.items()},
                   patches={k: sha(HERE/k) for k in PATCHES}, units=[])
    for unit in inputs(top, directory, qt=True):
        values = unit.details()
        values["flags"] = [s.replace(str(top), "$TOP") for s in values["flags"]]
        reference = None
        for key, exe in probes.items():
            local = env | {"COMPILER_PATH": str(exe.parent)}
            gxx = "/usr/bin/g++-14"
            path = subprocess.check_output([gxx, "-print-prog-name=cc1plus"], text=True, env=local)
            if not exe.samefile(path.strip()):
                raise ValueError(f"Unexpected frontend {path}")
            result = subprocess.run([gxx, *unit.flags, "-fsyntax-only", unit.source], cwd=directory,
                                    env=local, capture_output=True, timeout=180)
            if result.returncode or result.stdout:
                raise ValueError(f"{unit.name} failed with {key}: {result.stderr[:1000]}")
            values[key], diag = parse_counts(result.stderr)
            if reference is not None and reference != diag:
                raise ValueError(f"Diagnostics differ for {unit.name}")
            reference = diag
        a, b = (values[k] for k in AUDIT)
        compare(a, b)
        values["stderr"] = hashlib.sha256(reference).hexdigest()
        print(unit.name, a["accepted"], a["class_saved"], a["local_repeat"], a["premarked"],
              a["grows"], b["grows"], a["capacity_peak"], b["capacity_peak"], flush=True)
        records["units"].append(values)
    output.write_text(json.dumps(records, indent=2)+"\n")


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("command", choices=["count", "time"])
    p.add_argument("top", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--rounds", type=int, default=8)
    p.add_argument("--case", action="append")
    p.set_defaults(qt=True, mode=["syntax"], base="skip", candidate="direct")
    a = p.parse_args()
    with tempfile.TemporaryDirectory(prefix="igcc-bindings-") as d:
        if a.command == "count":
            count(a.top.resolve(), Path(d), a.output)
        else:
            timing.run(a, Path(d), make_inputs=inputs)
