#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Replay only differing objects with system GCC at the igcc paths, outside the timer."""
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


CMAKE = ("protobuf", "opencv")
MAKE = ("ffmpeg", "openssl")


def inputs(bundle, machine, project="protobuf"):
    require(project in CMAKE + MAKE, "unsupported project")
    row = report.score(bundle, project, machine)
    raw = bundle["trials"]
    files = {d: json.loads(raw[d]["objects.json"]) for d in ("gcc", "igcc")}
    different = {k: v for k, v in files["igcc"].items() if files["gcc"][k] != v}
    names = set(re.findall(rf"/{project}-igcc/(trial-[a-z0-9_]{{8}})/", raw["igcc"]["build.log"]))
    require(len(names) == 1, "expected one original path")
    name = names.pop()
    return row["identical"], different, name, json.loads(raw["igcc"]["result.json"])


def fingerprint(project, record):
    return (record["plan"]["normalized_sha256"] if project in CMAKE
            else record["phases"]["build"]["log_sha256"])


def verify(bundle, machine, data, project="protobuf"):
    same, wanted, name, rec = inputs(bundle, machine, project)
    require(data["plan"] == fingerprint(project, rec) and data["original_dir"] == name,
            "different configuration")
    require(data["compiler_sha256"] == json.loads(bundle["trials"]["gcc"]["result.json"])["compiler"][
        "/usr/bin/g++" if project in CMAKE else "/usr/bin/gcc"]["sha256"], "different GCC")
    require(data["removed"] is True and data["objects"].keys() == wanted.keys(), "incomplete replay")
    resolved = embedded = 0
    for k, (digest, contains) in data["objects"].items():
        require(type(contains) is bool and re.fullmatch("[0-9a-f]{64}", digest), k)
        resolved += digest == wanted[k]
        embedded += contains
    return dict(identical=same, replayed=len(wanted), identical_after_replay=resolved,
                embedded_root=embedded, remaining=len(wanted)-resolved)


def compile_lines(text, wanted, driver):
    commands = {}
    for row in text.splitlines():
        if not row.startswith(driver + " ") or " -o " not in row:
            continue
        args = shlex.split(row)
        key = args[args.index("-o") + 1]
        if key in wanted:
            require(key not in commands and "-c" in args, "duplicate or non-compile command")
            commands[key] = args[1:]
    require(wanted.keys() == commands.keys(), "missing Make commands")
    return commands


def make_objects(build, env, project, wanted, original):
    # Use the fixed Makefiles, never execute commands read from saved logs.
    for key in wanted:
        require(re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_./-]*\.o", key) and ".." not in key
                and (build / key).resolve().is_relative_to(build), "bad object name")
    make = ["make", "-j" + env["JOBS"], "--output-sync=target", "V=1"]
    if project == "openssl":
        # Record the original compiler in buildinf.h even though GCC will compile cversion.c.
        subprocess.run(make + ["build_generated", "crypto/buildinf.h"], env=env,
                       cwd=build, stdout=subprocess.DEVNULL, check=True)
    else:
        release = (Path(env["SRC"]) / "RELEASE").read_text().strip()
        require(re.fullmatch(r"[0-9.]+", release), "unexpected version")
        make.append("REVISION=" + release)
    gcc = "/usr/bin/gcc"
    actual = subprocess.check_output(make + ["CC=" + gcc, *sorted(wanted)], env=env,
                                     cwd=build, text=True)
    require(compile_lines(actual, wanted, gcc) == compile_lines(original, wanted, env["CC"]),
            "different compiler arguments")
    result = {}
    for name in wanted:
        file = build / name
        require(file.is_file() and not file.is_symlink(), "missing Make output")
        result[name] = [run.digest(file), os.fsencode(build.parent) in file.read_bytes()]
    return result


def opencv_headers(build, src, env, log):
    # Generating these targets via Ninja would also build unrelated library dependencies.
    modules = "core imgproc features2d photo calib3d objdetect stitching video".split()
    for name in modules:
        dest = build / "modules" / name
        args = ["/usr/bin/cmake", "-DMODULE_NAME=" + name,
                "-DCL_DIR=" + str(src / "modules" / name / "src/opencl"),
                "-DOUTPUT=" + str(dest / f"opencl_kernels_{name}.cpp"),
                "-P", str(src / "cmake/cl2cpp.cmake")]
        require(f"cd {dest} && " + " ".join(args) + "\n" in log, "unexpected OpenCL generator")
        subprocess.run(args, cwd=dest, env=env, check=True)


def replay(folder, archives, out, machine, project="protobuf"):
    bundle = report.collect(folder, project)
    _, wanted, name, rec = inputs(bundle, machine, project)
    parent = folder / (project + "-igcc")
    tmp = parent / name
    require(not out.exists() and parent.resolve() == parent and folder.is_absolute(), "unexpected paths")
    require(shutil.disk_usage(parent).free > run.MIN_FREE, "low disk space")
    require(str(tmp) + "/" in bundle["trials"]["igcc"]["build.log"], "must run on the original stand")
    driver = "/usr/bin/g++" if project in CMAKE else "/usr/bin/gcc"
    sha = run.digest(Path(driver))
    require(sha == json.loads(bundle["trials"]["gcc"]["result.json"])["compiler"][driver]["sha256"],
            "GCC changed")
    tmp.mkdir(mode=0o700)
    try:
        src = run.source(run.SOURCES[project], archives, tmp)
        build = tmp / "build"
        build.mkdir()
        env = run.environment("igcc", rec["jobs"], tmp, src)
        recipe = run.HERE / "recipes" / (project + ".sh")
        subprocess.run(["/bin/bash", recipe, "configure"], cwd=build, env=env, check=True,
                       stdout=subprocess.DEVNULL)
        if project == "opencv":
            opencv_headers(build, src, env, bundle["trials"]["igcc"]["build.log"])
        if project in CMAKE:
            objects = cmake_objects(build, env, rec, src, tmp, wanted)
        else:
            objects = make_objects(build, env, project, wanted, bundle["trials"]["igcc"]["build.log"])
    finally:
        shutil.rmtree(tmp)
    result = dict(compiler_sha256=sha, original_dir=name, plan=fingerprint(project, rec),
                  removed=not tmp.exists(), objects=objects)
    summary = verify(bundle, machine, result, project)
    with out.open("x") as f:
        json.dump(result, f, sort_keys=True, indent=2)
        f.write("\n")
    print(summary)


def cmake_objects(build, env, rec, src, tmp, wanted):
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
        return dict(pool.map(compile_again, jobs))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("machine", choices=report.MACHINES)
    parser.add_argument("output", type=Path)
    parser.add_argument("--project", choices=CMAKE + MAKE, default="protobuf")
    parser.add_argument("--replay", nargs=2, type=Path, metavar=("RESULT_DIR", "ARCHIVES"))
    opts = parser.parse_args()
    if opts.replay:
        require(os.getuid() != 0, "never run as root")
        replay(*opts.replay, opts.output, opts.machine, opts.project)
    else:
        archive = report.ROOT / opts.machine / (opts.project + ".json.xz")
        original = json.loads(lzma.decompress(archive.read_bytes()))
        print(verify(original, opts.machine, json.loads(opts.output.read_text()), opts.project))
