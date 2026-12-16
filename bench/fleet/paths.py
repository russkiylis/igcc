#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Check differing Protobuf objects with GCC in the original igcc path, outside the timer."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import lzma
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess

import report
import run

require = run.require


def inputs(bundle, machine):
    row = report.score(bundle, "protobuf", machine)
    raw = bundle["trials"]
    files = {d: json.loads(raw[d]["objects.json"]) for d in ("gcc", "igcc")}
    different = {k: v for k, v in files["igcc"].items() if files["gcc"][k] != v}
    names = set(re.findall(r"/protobuf-igcc/(trial-[a-z0-9_]{8})/", raw["igcc"]["build.log"]))
    require(len(names) == 1, "expected one original path")
    name = names.pop()
    return row["identical"], different, name, json.loads(raw["igcc"]["result.json"])


def verify(bundle, machine, data):
    same, wanted, name, rec = inputs(bundle, machine)
    require(data["plan"] == rec["plan"]["normalized_sha256"] and data["original_dir"] == name,
            "different configuration")
    require(data["compiler_sha256"] == json.loads(bundle["trials"]["gcc"]["result.json"])["compiler"][
        "/usr/bin/g++"]["sha256"], "different GCC")
    require(data["removed"] is True and data["objects"].keys() == wanted.keys(), "incomplete replay")
    resolved = embedded = 0
    for k, (digest, contains) in data["objects"].items():
        require(type(contains) is bool and re.fullmatch("[0-9a-f]{64}", digest), k)
        resolved += digest == wanted[k]
        embedded += contains
    return dict(identical=same, replayed=len(wanted), identical_after_replay=resolved,
                embedded_root=embedded, remaining=len(wanted)-resolved)


def replay(folder, archives, out, machine):
    bundle = report.collect(folder, "protobuf")
    _, wanted, name, rec = inputs(bundle, machine)
    parent = folder / "protobuf-igcc"
    tmp = parent / name
    require(not out.exists() and parent.resolve() == parent and folder.is_absolute(), "unexpected paths")
    require(shutil.disk_usage(parent).free > run.MIN_FREE, "low disk space")
    require(str(tmp) + "/" in bundle["trials"]["igcc"]["build.log"], "must run on the original stand")
    sha = run.digest(Path("/usr/bin/g++"))
    require(sha == json.loads(bundle["trials"]["gcc"]["result.json"])["compiler"]["/usr/bin/g++"]["sha256"],
            "GCC changed")
    tmp.mkdir(mode=0o700)
    try:
        src = run.source(run.SOURCES["protobuf"], archives, tmp)
        build = tmp / "build"
        build.mkdir()
        env = run.environment("igcc", rec["jobs"], tmp, src)
        recipe = run.HERE / "recipes/protobuf.sh"
        subprocess.run(["/bin/bash", recipe, "configure"], cwd=build, env=env, check=True,
                       stdout=subprocess.DEVNULL)
        require(run.cmake_plan(build, env) == rec["plan"], "CMake plan changed")
        rows = json.loads((build / "compile_commands.json").read_bytes())
        jobs = [row for row in rows if row["output"] in wanted]

        def compile_again(row):
            key = row["output"]
            args = shlex.split(row["command"])
            path = build / key
            require(args[0] == env["CXX"] and args[-4:] == ["-o", key, "-c", row["file"]]
                    and Path(row["file"]).resolve().is_relative_to(src)
                    and path.resolve().is_relative_to(build) and key.endswith(".o")
                    and not path.exists(), key)
            args[0] = "/usr/bin/g++"
            subprocess.run(args, env=env, cwd=build, check=True)
            value = [run.digest(path), os.fsencode(tmp) in path.read_bytes()]
            path.unlink()
            return key, value

        with ThreadPoolExecutor(max_workers=rec["jobs"]) as pool:
            objects = dict(pool.map(compile_again, jobs))
    finally:
        shutil.rmtree(tmp)
    result = dict(compiler_sha256=sha, original_dir=name, plan=rec["plan"]["normalized_sha256"],
                  removed=not tmp.exists(), objects=objects)
    summary = verify(bundle, machine, result)
    with out.open("x") as f:
        json.dump(result, f, sort_keys=True, indent=2)
        f.write("\n")
    print(summary)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("machine", choices=report.MACHINES)
    parser.add_argument("output", type=Path)
    parser.add_argument("--replay", nargs=2, type=Path, metavar=("RESULT_DIR", "ARCHIVES"))
    opts = parser.parse_args()
    if opts.replay:
        require(os.getuid() != 0, "never run as root")
        replay(*opts.replay, opts.output, opts.machine)
    else:
        archive = report.ROOT / opts.machine / "protobuf.json.xz"
        original = json.loads(lzma.decompress(archive.read_bytes()))
        print(verify(original, opts.machine, json.loads(opts.output.read_text())))
