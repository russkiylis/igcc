#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Explain, without relaxing, object and diagnostic differences on pinned Qt commands."""
from argparse import ArgumentParser
from collections import Counter
import difflib
from hashlib import sha256
import json
from pathlib import Path
import re
from subprocess import run
import sys
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[2]/"bench/github"))
import quick

require = quick.require
METRICS = ("object_sha256", "stderr_sha256", "without_comment", "disassembly",
           "without_paths", "warnings", "preprocessed", "comment")


def signature(report):
    data = json.loads(report.read_text())
    manifest = json.loads(quick.LIST.read_text())
    quick.summarize(manifest, data)
    expected = {s["side"]: {r["id"]: {k: r[k] for k in METRICS[:2]}
                            for r in s["samples"]} for s in data["runs"]}
    return manifest, data, expected


def audit(a, root):
    manifest, data, expected = signature(a.report)
    require(quick.digest(a.archive) == data["archive_sha256"], "wrong source archive")
    quick.unpack(a.archive, root)
    tools = {"base": a.base.absolute(), "candidate": a.candidate.absolute()}
    env = quick.environment()
    folder = root/"real-gcc"

    def out(*cmd):
        return run(cmd, check=True, env=env, cwd=folder, capture_output=True).stdout

    def digest(s):
        return sha256(s).hexdigest()

    for name, tool in tools.items():
        identity = data["drivers"][name]
        cc = Path(out(tool, "-print-prog-name=cc1plus").decode().strip())
        require(quick.digest(tool) == identity["driver_sha256"]
                and quick.digest(cc) == identity["cc1plus_sha256"], "compiler mismatch")

    result = dict(schema=1, reference=quick.digest(a.report), cases={})
    for case, flags, source in quick.compiler_rows(manifest, quick.BASE/"plans/real-gcc/compile_commands.json"):
        key = case["id"]
        outputs = result["cases"][key] = {}
        traces = []
        flags = quick.rebase_flags(flags, root)
        source = source.replace(quick.ORIGINAL, str(root))
        for name, tool in tools.items():
            obj = folder/"unit.o"
            task = run([tool, *flags, "-c", source, "-o", obj], check=True, cwd=folder,
                       env=env, capture_output=True)
            err = task.stderr
            row = outputs[name] = dict(object_sha256=quick.digest(obj), stderr_sha256=digest(err))
            require(row["object_sha256"] == expected[name][key]["object_sha256"], (name, key, "could not reproduce timing sample", row))
            traces.append(err.decode(errors="replace").splitlines())
            row["comment"] = digest(out("readelf", "-p", ".comment", obj))
            row["disassembly"] = digest(out("objdump", "-drw", "unit.o"))
            out("objcopy", "--remove-section=.comment", obj, "clean.o")
            row["without_comment"] = quick.digest(folder/"clean.o")
            row["without_paths"] = digest(re.sub(rb"/[^ \t\r\n:]+/", b"<dir>/", err))
            row["warnings"] = digest(b"\n".join(re.findall(rb"warning: (.*)", err)))
            row["preprocessed"] = digest(out(tool, *flags, "-E", "-P", source))
            obj.unlink()
            (folder/"clean.o").unlink()
        print(key, "differ", [k for k in METRICS if outputs["base"][k] != outputs["candidate"][k]])
        # Local log only, never put excerpts or absolute paths in the JSON record.
        changes = difflib.unified_diff(*traces, n=0)
        for line in list(changes)[2:8]:
            print(line[:160])
    return result


def verify(result, report):
    manifest, _, expected = signature(report)
    require(result["schema"] == 1 and result["reference"] == quick.digest(report), "wrong report")
    cases = result["cases"]
    require(set(cases) == {c["id"] for c in manifest["cases"]}, "cases")
    counts = Counter()
    for key, rows in cases.items():
        require(set(rows) == {"base", "candidate"}, "drivers")
        for name, row in rows.items():
            require(set(row) == set(METRICS) and all(re.fullmatch("[0-9a-f]{64}", s) for s in row.values())
                    and row["object_sha256"] == expected[name][key]["object_sha256"], "object")
        # Diagnostics mention the random extraction directory. The timing and audit
        # runs must agree about equality for the two compilers within each run.
        require((rows["base"]["stderr_sha256"] == rows["candidate"]["stderr_sha256"]) ==
                (expected["base"][key]["stderr_sha256"] == expected["candidate"][key]["stderr_sha256"]),
                "diagnostic equality changed")
        counts.update(k for k in METRICS if rows["base"][k] == rows["candidate"][k])
    print(len(cases), "cases", {k: counts[k] for k in METRICS})


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("output", type=Path)
    p.add_argument("--report", type=Path, required=True)
    p.add_argument("--archive", type=Path)
    p.add_argument("--base", type=Path)
    p.add_argument("--candidate", type=Path, default=Path("/usr/bin/ig++"))
    args = p.parse_args()
    if args.archive:
        require(args.base and not args.output.exists(), "provide a baseline and a new result path")
        with TemporaryDirectory() as tmp:
            doc = audit(args, Path(tmp))
        verify(doc, args.report)
        with args.output.open("x") as f:
            f.write(json.dumps(doc, indent=2, sort_keys=True)+"\n")
    else:
        verify(json.loads(args.output.read_text()), args.report)
