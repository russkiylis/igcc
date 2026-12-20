#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Separate installed C++ headers, toolchain paths and code generation on two Qt inputs."""
from argparse import ArgumentParser
import difflib
from hashlib import sha256
import json
import os
from pathlib import Path
import re
from subprocess import run
import sys
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[2]/"bench/github"))
import quick

require = quick.require
CASES = ("metatype", "qml-test")
ARCHIVE = "8f462c9d575128205428b5ef922c816bf20774ea8a8b03ba176ab93ea3e33ee0"
MODES = ("normal", "mapped", "common_ii")
TOOLS = ("debian", "igcc", "original")


def measure(args, root):
    require(os.geteuid() != 0 and quick.digest(args.archive) == ARCHIVE, "wrong lab inputs")
    quick.unpack(args.archive, root)
    folder = root/"real-gcc"
    tools = dict(debian=[args.debian.absolute()], igcc=[args.candidate.absolute()],
                 original=[args.candidate.absolute(), "-B"+str(args.original.absolute())+"/"])
    result = dict(schema=1, archive=ARCHIVE, manifest=quick.digest(quick.LIST), programs={}, cases={})

    def get(*command, verbose=False):
        job = run(command, cwd=folder, env=quick.environment(), input=b"", capture_output=True, timeout=300)
        require(job.returncode == 0, job.stderr[-800:])
        return job.stderr if verbose else job.stdout

    maps = {}
    for label, cmd in tools.items():
        require(get(*cmd, "-dumpfullversion").strip() == b"16.2.0", "expected GNU 16.2")
        result["programs"][label] = quick.digest(Path(get(*cmd, "-print-prog-name=cc1plus").decode().strip()))
        dirs = get(*cmd, "-E", "-x", "c++", "-v", "-", verbose=True).decode().splitlines()
        # Use the compiler's own spelling, including any uncollapsed '..' components.
        paths = [line.strip() for line in dirs if line.startswith(" /") and "/include/c++" in line]
        require(len(paths) >= 2, "no C++ include directory")
        maps[label] = [f"-ffile-prefix-map={p}=/toolchain/include/{i}" for i, p in enumerate(paths)]
    manifest = json.loads(quick.LIST.read_text())
    for case, flags, source in quick.compiler_rows(manifest, quick.BASE/"plans/real-gcc/compile_commands.json"):
        if case["id"] not in CASES:
            continue
        name = case["id"]
        results = result["cases"][name] = {}
        opts = quick.rebase_flags(flags, root)
        src = source.replace(quick.ORIGINAL, str(root))
        # Keep line directives and builtins from the Debian preprocessing pass.
        common = folder/"common.ii"
        common.write_bytes(get(*tools["debian"], *opts, "-E", src))
        for mode in MODES:
            outputs = results[mode] = {}
            traces = []
            for label, cmd in tools.items():
                inp = "common.ii" if mode == "common_ii" else src
                extra = maps[label] if mode == "mapped" else []
                get(*cmd, *opts, *extra, "-c", inp, "-o", "unit.o")
                get("objcopy", "--remove-section=.comment", "unit.o", "clean.o")
                listing = get("objdump", "-drw", "unit.o")
                outputs[label] = dict(raw=quick.digest(folder/"unit.o"), clean=quick.digest(folder/"clean.o"),
                                      assembly=sha256(listing).hexdigest())
                if mode != "common_ii" and label != "original":
                    pp = get(*cmd, *opts, *extra, "-E", "-P", inp)
                    outputs[label]["preprocessed"] = sha256(pp).hexdigest()
                traces.append(listing.splitlines())
            print(name, mode, [k for k, v in outputs["debian"].items() if v != outputs["igcc"][k]], flush=True)
            if traces[0] != traces[1]:
                # A few local debugging lines only. Published data contain digests.
                for line in difflib.diff_bytes(difflib.unified_diff, traces[0], traces[1], n=0):
                    if line.startswith(b"@@"):
                        print(str(line[:90]), flush=True)
                        break
        common.unlink()
    return result


def verify(doc):
    require(doc["schema"] == 1 and doc["archive"] == ARCHIVE and doc["manifest"] == quick.digest(quick.LIST)
            and set(doc["cases"]) == set(CASES) and set(doc["programs"]) == set(TOOLS)
            and len(set(doc["programs"].values())) == 3, "wrong compiler or corpus")
    for case, modes in doc["cases"].items():
        require(set(modes) == set(MODES), case)
        for mode, records in modes.items():
            require(set(records) == set(TOOLS), mode)
            for key, digests in records.items():
                keys = {"raw", "clean", "assembly"}
                if mode != "common_ii" and key != "original":
                    keys.add("preprocessed")
                require(set(digests) == keys and all(re.fullmatch("[a-f0-9]{64}", h)
                        for h in digests.values()), key)
            require(records["original"]["raw"] == records["igcc"]["raw"], (case, mode, "GNU mismatch"))
            print(case, mode, "Debian vs igcc", " ".join(key for key in records["debian"]
                  if records["debian"][key] != records["igcc"][key]) or "identical")


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("output", type=Path)
    p.add_argument("--archive", type=Path)
    p.add_argument("--debian", type=Path)
    p.add_argument("--candidate", type=Path, default=Path("/usr/bin/ig++"))
    p.add_argument("--original", type=Path)
    opts = p.parse_args()
    if opts.archive:
        require(opts.debian and opts.original and not opts.output.exists(), "need both references and new output")
        with TemporaryDirectory() as path:
            data = measure(opts, Path(path))
        verify(data)
        with opts.output.open("x") as f:
            f.write(json.dumps(data, indent=2, sort_keys=True)+"\n")
    else:
        verify(json.loads(opts.output.read_text()))
