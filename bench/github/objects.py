#!/usr/bin/env python3
"""Compare two Qt builds, then retry differing objects with GCC in igcc's tree."""
import argparse
import concurrent.futures
from hashlib import file_digest
import json
import lzma
import os
from pathlib import Path
import re
import shlex
import subprocess
import tempfile

import check


def digest(path):
    with path.open("rb") as f:
        return file_digest(f, "sha256").hexdigest()


def invocation(row, root, obj, compilers=None):
    exe, *args = shlex.split(row["command"])
    if compilers is None:
        compilers = {"/usr/bin/igcc": "/usr/bin/gcc", "/usr/bin/ig++": "/usr/bin/g++"}
    compiler = compilers[exe]
    check.require(row["directory"] == str(root), "unexpected directory")
    check.require(args[-4:] == ["-o", row["output"], "-c", row["file"]], obj)
    check.require(re.fullmatch(r"[\w./+-]+\.o", row["output"])
                  and ".." not in Path(row["output"]).parts, row["output"])
    source = Path(row["file"])
    check.require(source.is_absolute() and source.resolve().is_relative_to(root.parent)
                  and source.suffix in (".c", ".cpp", ".cc", ".cxx"), source)
    for flag in args[:-4]:
        check.require(not flag.startswith(("@", "-o", "-fplugin", "-fprofile", "-fdump", "-save-temps",
                                            "-fstack-usage", "-B", "-specs", "-M", "-Wa,", "-Wp,", "-X")),
                      flag)
    return [compiler, *args[:-4], "-o", str(obj), "-c", row["file"]]


def compare(project, out, jobs, limit):
    here = Path.cwd()
    commands, info = check.pair(here, project)
    builds = [here / f"{project}-{s}" for s in ("gcc", "igcc")]
    rows = json.loads((builds[1] / "compile_commands.json").read_bytes())
    require = check.require
    out.mkdir()
    results = {}
    retry = []
    for row in rows:
        key = row["output"]
        hashes = []
        for base in builds:
            obj = base / key
            require(obj.resolve().is_relative_to(base) and obj.is_file() and not obj.is_symlink(), obj)
            hashes.append(digest(obj))
        results[key] = hashes
        if hashes[0] != hashes[1]:
            retry.append(row)
    print(f"{project}: {len(rows)} objects, {len(retry)} require same-tree comparison", flush=True)

    def save():
        payload = dict(project=project, plan=info["normalized_sha256"], objects=results)
        tmp = out / "partial.xz"
        tmp.write_bytes(lzma.compress(json.dumps(payload, sort_keys=True).encode(), preset=2))
        tmp.replace(out / "objects.json.xz")

    save()

    def replay(row):
        with tempfile.TemporaryDirectory(dir=out) as tmp:
            obj = Path(tmp).absolute() / "compare.o"
            cmd = invocation(row, builds[1], obj)
            env = dict(os.environ, LC_ALL="C", CCACHE_DISABLE="1", IGCC_CACHE="0")
            r = subprocess.run(cmd, cwd=builds[1], env=env, stdout=subprocess.DEVNULL,
                               stderr=subprocess.PIPE)
            if r.returncode != 0:
                raise RuntimeError((row["output"], r.stderr[-1500:]))
            return row["output"], digest(obj)

    selected = retry if limit is None else retry[:limit]
    with concurrent.futures.ThreadPoolExecutor(max_workers=jobs) as pool:
        for index, (key, value) in enumerate(pool.map(replay, selected), 1):
            results[key].append(value)
            if index % 200 == 0:
                print("replayed", index, "/", len(selected), flush=True)
            if index % 600 == 0:
                save()
    save()
    report = verify(out / "objects.json.xz", commands, info)
    print(json.dumps(report, indent=2))


def verify(path, commands, info):
    data = json.loads(lzma.decompress(path.read_bytes()))
    check.require(data["plan"] == info["normalized_sha256"], "different inputs")
    rows = data["objects"]
    check.require(commands.keys() == rows.keys(), "incomplete object set")
    counts = dict(identical=0, identical_after_replay=0, untested=0, different=0)
    for key, values in rows.items():
        check.require(len(values) in (2, 3) and all(re.fullmatch("[0-9a-f]{64}", s) for s in values), key)
        if values[0] == values[1]:
            check.require(len(values) == 2, key)
            state = "identical"
        elif len(values) == 2:
            state = "untested"
        elif values[1] == values[2]:
            state = "identical_after_replay"
        else:
            state = "different"
        counts[state] += 1
    return counts


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("project", choices=("ide", "real"))
    ap.add_argument("output", type=Path)
    ap.add_argument("--jobs", type=int, default=10, choices=range(1, 13))
    ap.add_argument("--limit", type=int, help="Replay only the first N differences, mark others untested")
    ap.add_argument("--verify", type=Path, help="Read saved results only, using these plans")
    opt = ap.parse_args()
    if opt.verify:
        print(verify(opt.output / "objects.json.xz", *check.pair(opt.verify, opt.project)))
    else:
        compare(opt.project, opt.output, opt.jobs, opt.limit)
