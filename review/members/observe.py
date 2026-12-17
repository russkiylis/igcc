# SPDX-License-Identifier: GPL-3.0-or-later
"""Same-process-environment Qt checks for two private builds, outside timed experiments."""
from pathlib import Path
import json
import subprocess
import tempfile

from count import quick, require


def load(path):
    return json.loads(path.read_text())


def run_pair(args, variant, switch, check_compiler, parser):
    manifest = load(quick.LIST)
    folder = args.run.resolve(strict=True)
    data = dict(archive_sha256=quick.digest(args.archive), rows={})
    require(not args.result.exists(), "output exists")
    for name in ("control", variant):
        data[name] = load(folder / name / "verified.json")
        require(data[name]["cc1plus"] == quick.digest(folder / name / "cc1plus"), name)
    check_compiler(data["control"], data[variant], variant)
    with tempfile.TemporaryDirectory() as td:
        root = Path(td).resolve()
        quick.unpack(args.archive, root)
        obj = root / "test.o"
        db = quick.BASE / "plans/real-gcc/compile_commands.json"
        for case, flags, source in quick.compiler_rows(manifest, db):
            row = data["rows"][case["id"]] = {}
            source = source.replace(quick.ORIGINAL, str(root))
            flags = quick.rebase_flags(flags, root)
            for name in ("control", variant):
                cmd = ["/usr/bin/g++", "-B" + str(folder / name) + "/", *flags, "-c", source, "-o", str(obj)]
                proc = subprocess.run(cmd, cwd=root / "real-gcc", capture_output=True,
                                      env=dict(quick.environment(), **{switch: "1"}))
                require(proc.returncode == 0, proc.stderr[-950:])
                row[name] = quick.digest(obj)
                obj.unlink()
                if name == "control":
                    warnings = proc.stderr
                else:
                    counters, actual = parser(proc.stderr)
                    row["counters"] = counters
                    require(warnings == actual, "changed diagnostics")
                    require(row[name] == row["control"] == case["object_sha256"], "changed object")
                    print(case["id"], "objects and diagnostics match", flush=True)
    with args.result.open("x") as f:
        json.dump(data, f, indent=2, sort_keys=True)
        f.write("\n")
