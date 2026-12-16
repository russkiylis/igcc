#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Sequential clean builds of pinned projects in one fresh, disposable tree per trial."""
import argparse
from collections import Counter
from datetime import datetime, timezone
from hashlib import file_digest, sha256
import json
import lzma
import os
from pathlib import Path
import platform
import re
import resource
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time

HERE = Path(__file__).resolve().parent
SOURCES = {s["name"]: s for s in json.loads((HERE / "sources.json").read_text())}
TOOLS = {"gcc": ("gcc", "g++"), "igcc": ("igcc", "ig++"), "clang": ("clang-19", "clang++-19")}
CMAKE = {"onetbb", "protobuf", "opencv"}
MIN_FREE = 5 * 2**30


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def stamp():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def digest(path):
    with path.open("rb") as f:
        return file_digest(f, "sha256").hexdigest()


def save(path, data):
    tmp = path.with_suffix(".new")
    with tmp.open("x") as f:
        json.dump(data, f, indent=2, sort_keys=True, allow_nan=False)
        f.write("\n")
    tmp.replace(path)


def source(spec, archives, tmp):
    path = archives / spec["archive"]
    require(digest(path) == spec["sha256"], "archive SHA-256: " + path.name)
    with tarfile.open(path, "r:gz") as t:
        root = t.next()
        require(root.isdir() and root.name == spec["top"] and len(Path(root.name).parts) == 1
                and t.pax_headers.get("comment") == spec["commit"], "unexpected tag root")
        t.extractall(tmp, filter="data")
    return tmp / spec["top"]


def environment(driver, jobs, tmp, src):
    cc, cxx = ["/usr/bin/" + x for x in TOOLS[driver]]
    home = tmp / "home"
    home.mkdir()
    scratch = tmp / "tmp"
    scratch.mkdir()
    return dict(PATH="/usr/bin:/bin", LANG="C", LC_ALL="C", CC=cc, CXX=cxx,
                HOME=str(home), TMPDIR=str(scratch), SRC=str(src), JOBS=str(jobs),
                SOURCE_DATE_EPOCH="1735689600",
                IGCC_LD="system", CCACHE_DISABLE="1", IGCC_CACHE="0",
                NINJA_STATUS="[%f/%t %e] ", CMAKE_BUILD_PARALLEL_LEVEL=str(jobs),
                PYTHONDONTWRITEBYTECODE="1", GIT_CONFIG_NOSYSTEM="1", GIT_TERMINAL_PROMPT="0")


def cmake_plan(build, env):
    plan = json.loads((build / "compile_commands.json").read_bytes())
    commands, drivers = {}, Counter()
    for row in plan:
        exe, args = row["command"].split(" ", 1)
        require(exe in (env["CC"], env["CXX"]), f"unexpected CMake driver: {exe}")
        require(not re.search(r"cmake_pch|\.gch\b|/Unity/unity_| -x (?:c|c\+\+)-header", args),
                "precompiled input or unity build")
        out = row["output"]
        require(out not in commands, "duplicate object")
        command = args.replace(env["SRC"], "SRC").replace(str(build), "BUILD")
        command = command.replace(str(build.parent), "TRIAL")
        commands[out] = ("C" if exe == env["CC"] else "C++", command)
        drivers[exe] += 1
    require(len(commands) > 5, "implausible CMake plan")
    return dict(commands=len(commands), drivers=drivers,
                normalized_sha256=sha256(json.dumps(commands, sort_keys=True).encode()).hexdigest())


def inventory(build, log, env, project):
    objects = {}
    for p in build.rglob("*.o"):
        if not p.is_symlink() and p.is_file() and "CMakeScratch" not in p.parts:
            objects[p.relative_to(build).as_posix()] = digest(p)
    require(len(objects) > 5, "no compiled objects")
    require(not any(p.suffix in (".gch", ".pch") for p in build.rglob("*")), "PCH artifacts")
    lines = log.read_text(errors="replace").splitlines()
    # Check actual verbose commands as well as the generated plan. In FFmpeg
    # and OpenSSL a make recipe may contain an additional host or assembler step.
    counts = Counter()
    for line in lines:
        for tool in (env["CC"], env["CXX"]):
            if tool + " " in line and re.search(r"(?:^|\s)-c(?:\s|$)", line):
                counts[tool] += 1
    require(sum(counts.values()) > 5, "expected verbose compiler commands")
    result = dict(objects=len(objects), compiler_lines=counts,
                  assembly_lines=sum(" -c " in x and bool(re.search(r"\.[sS](?:\s|$)", x))
                                     for x in lines if env["CC"] + " " in x),
                  warnings=sum("warning:" in x.lower() for x in lines))
    if project in CMAKE:
        result.update(plan=cmake_plan(build, env))
        require(result["plan"]["drivers"] == counts, "built commands differ from CMake plan")
    return result, objects


def phase(stage, recipe, folder, env, out):
    logfile = out / (stage + ".log")
    timefile = out / (stage + ".time")
    command = ["/usr/bin/time", "-v", "-o", str(timefile), "/bin/bash", str(recipe), stage]
    start = time.monotonic_ns()
    with logfile.open("xb") as f:
        ret = subprocess.run(command, cwd=folder, env=env, stdout=f, stderr=subprocess.STDOUT)
    seconds = (time.monotonic_ns() - start) / 1e9
    text = timefile.read_text()
    rss = re.search(r"Maximum resident set size \(kbytes\): (\d+)", text)
    return dict(code=ret.returncode, seconds=round(seconds, 6),
                max_rss_kib=int(rss[1]) if rss else None,
                log_sha256=digest(logfile), time_sha256=digest(timefile))


def trial(project, driver, archives, out, jobs):
    out.mkdir()
    recipe = HERE / "recipes" / (project + ".sh")
    record = dict(project=project, driver=driver, jobs=jobs, arch=platform.machine(),
                  recipe_sha256=digest(recipe), archive_sha256=SOURCES[project]["sha256"],
                  start=stamp(), state="preparing", phases={})
    if recipe.with_suffix(".cpp").exists():
        record["smoke_sha256"] = digest(recipe.with_suffix(".cpp"))
    report = out / "result.json"
    save(report, record)
    try:
        require(shutil.disk_usage(out).free > MIN_FREE, "need 5 GiB free before extraction")
        # Only the temporary directory created here is removed, including if a build fails.
        with tempfile.TemporaryDirectory(prefix="trial-", dir=out) as td:
            tmp = Path(td)
            src = source(SOURCES[project], archives, tmp)
            build = tmp / "build"
            build.mkdir()
            env = environment(driver, jobs, tmp, src)
            record["compiler"] = {}
            for tool in (env["CC"], env["CXX"]):
                version = subprocess.check_output([tool, "--version"], env=env, text=True)
                record["compiler"][tool] = dict(version=version.splitlines()[0], sha256=digest(Path(tool)))
            for step in ("configure", "build", "check"):
                record.update(state=step)
                save(report, record)
                print(stamp(), project, driver, step, flush=True)
                result = phase(step, recipe, build, env, out)
                record["phases"][step] = result
                require(result["code"] == 0, f"{step} failed with exit {result['code']}")
                if step == "build":
                    info, objects = inventory(build, out / "build.log", env, project)
                    record.update(info)
                    save(out / "objects.json", objects)
                    record["objects_sha256"] = digest(out / "objects.json")
            record["state"] = "ok"
    except (ValueError, KeyError, OSError, subprocess.SubprocessError, tarfile.TarError) as e:
        record.update(failed_step=record["state"], state="failed", error=str(e)[:240])
    finally:
        if record["state"] not in ("failed", "ok"):
            record["state"] = "interrupted"
        record.update(end=stamp(), temp_removed=not any(out.glob("trial-*")))
        for log in out.glob("*.log"):
            if log.stat().st_size > 4096:
                with log.open("rb") as src, lzma.open(str(log)+".xz", "xb", preset=1) as dst:
                    shutil.copyfileobj(src, dst)
                with lzma.open(str(log)+".xz", "rb") as check:
                    require(file_digest(check, "sha256").hexdigest() == digest(log), "log mismatch")
                log.unlink()
        save(report, record)
    print(stamp(), project, driver, record["state"], record.get("objects", "-"),
          record["phases"].get("build", {}).get("seconds"), record.get("error", ""), flush=True)
    return record


def order(drivers, offset):
    return drivers[offset % len(drivers):] + drivers[:offset % len(drivers)]


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("archives", type=Path)
    p.add_argument("out", type=Path, help="Fresh output directory on local build storage")
    p.add_argument("-j", "--jobs", type=int, required=True)
    p.add_argument("--driver", choices=TOOLS, action="append")
    p.add_argument("--project", choices=SOURCES, action="append")
    p.add_argument("--offset", type=int, default=0)
    args = p.parse_args()
    drivers, projects = args.driver or list(TOOLS), args.project or list(SOURCES)
    require(1 <= args.jobs <= 128 and len(drivers) == len(set(drivers)) and
            len(projects) == len(set(projects)), "invalid jobs or duplicate entry")
    require(sys.platform == "linux" and os.getuid() != 0, "use an unprivileged Linux build account")
    os.umask(0o077)
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    out = args.out.resolve()
    require(not any(c.isspace() for c in str(out)), "use a path without spaces")
    out.mkdir()
    matrix = [(project, driver) for n, project in enumerate(projects)
              for driver in order(drivers, n + args.offset)]
    save(out / "plan.json", dict(jobs=args.jobs, order=matrix, arch=platform.machine(),
                                 runner_sha256=digest(Path(__file__))))
    errors = 0
    for project, driver in matrix:
        tag = project + "-" + driver
        save(out / "current.json", dict(name=tag))
        result = trial(project, driver, args.archives.resolve(), out / tag, args.jobs)
        if result["state"] != "ok":
            errors += 1
    print(stamp(), "completed", len(matrix), "failures", errors, flush=True)
    return int(errors > 0)


if __name__ == "__main__":
    sys.exit(main())
