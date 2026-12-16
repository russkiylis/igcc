#!/usr/bin/env python3
"""Time the final link with LTO on the exact same Release objects."""
import argparse
from functools import partial
import hashlib
from pathlib import Path
import re
import shlex
import tempfile

from common import measure, run, save, source, timed


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def ninja_commands(build):
    run("cmake", "-G", "Ninja", "-S", source("ninja-build"), "-B", build,
        "-DBUILD_TESTING=OFF", "-DCMAKE_BUILD_TYPE=Release",
        "-DCMAKE_CXX_COMPILER=/usr/bin/g++")
    run("ninja", "-C", build, "-j4", "ninja")
    command = run("ninja", "-C", build, "-t", "commands", "ninja", read=True).splitlines()[-1]
    parts = shlex.split(command)
    if parts[:3] != [":", "&&", "/usr/bin/g++"] or parts[-2:] != ["&&", ":"]:
        raise RuntimeError("unexpected link command: " + command)
    flags = parts[3:-2]
    if "-flto=auto" not in flags or flags[flags.index("-o")+1] != "ninja":
        raise RuntimeError("expected LTO link of Ninja: " + command)
    app = build / "ninja"
    expected = run(app, "--version", read=True)
    root = build.parent
    (root / "build.ninja").write_text("rule test\n  command = touch $out\nbuild ok: test\n")

    def check():
        if run(app, "--version", read=True) != expected:
            raise RuntimeError("wrong Ninja version")
        (root / "ok").unlink(missing_ok=True)
        run(app, "-C", root, "ok")
        if not (root / "ok").is_file():
            raise RuntimeError("Ninja failed to execute a build rule")
    return "Ninja Release LTO", "g++", app, flags, command, check


def zlib_commands(build):
    src = source("zlib")
    build.mkdir()
    flags = ["-O3", "-DNDEBUG", "-flto=auto", "-fno-fat-lto-objects"]
    names = ("adler32 compress crc32 deflate gzclose gzlib gzread gzwrite infback "
             "inffast inflate inftrees trees uncompr zutil test/example").split()
    run("gcc", *flags, "-DHAVE_UNISTD_H", "-I", src, "-c",
        *(src / (n + ".c") for n in names), cwd=build)
    flags += [Path(n).name + ".o" for n in names] + ["-o", "example"]
    app = build / "example"
    run("gcc", *flags, cwd=build)
    expected = run(app, read=True, cwd=build)

    def check():
        if run(app, read=True, cwd=build) != expected:
            raise RuntimeError("zlib example output changed")
    return "zlib Release LTO", "gcc", app, flags, shlex.join(["gcc", *flags]), check


def link_trials(root, args):
    build = root / "build"
    setup = zlib_commands if args.project == "zlib" else ninja_commands
    title, name, app, flags, command, check = setup(build)
    objects = [build / p for p in flags if p.endswith(".o")]
    if len(objects) < 10 or not all(p.is_file() for p in objects):
        raise RuntimeError("unexpected link inputs")
    # Include the installed driver, and a control changing only -fuse-ld.
    driver = "/usr/bin/" + name
    installed = "/usr/bin/i" + name
    standard = Path(run(driver, "-print-prog-name=lto1", read=True)).resolve(strict=True)
    used = Path(run(installed, "-print-prog-name=lto1", read=True)).resolve(strict=True)
    programs = {"Debian": (driver, [], {}, standard),
                "igcc": (installed, [], {}, used),
                "mold": (driver, ["-fuse-ld=mold"], {}, standard)}
    for index, spec in enumerate(args.candidate):
        label, file = spec.split("=", 1)
        if not label or label in programs:
            raise ValueError("bad label: " + label)
        path = Path(file).resolve(strict=True)
        d = root / f"candidate-{index}"
        d.mkdir()
        (d / "lto1").symlink_to(path)
        programs[label] = (driver, [], {"COMPILER_PATH": str(d)}, path)

    checks = {}
    sums = {key: set() for key in programs}

    def one(key, trace=False):
        driver, extra, env, compiler = programs[key]
        app.unlink(missing_ok=True)
        log = root / "trace"
        prefix = ["strace", "-qq", "-f", "-e", "trace=execve", "-s", "512",
                  "-o", log] if trace else []
        ms = timed(*prefix, driver, *extra, *flags, cwd=build, env=env)
        if trace:
            lines = log.read_text(errors="replace").splitlines()
            commands = [(Path(m.group(1)), line) for line in lines
                        if (m := re.search(r'execve\("([^"]+)"', line)) and line.endswith("= 0")]
            selected = [(p, line) for p, line in commands if p.name == "lto1"]
            wpa = sum('"-fwpa' in s for _, s in selected)
            ltrans = sum('"-fltrans"' in s for _, s in selected)
            if not selected or not wpa or not ltrans or any(
                    not p.samefile(compiler) for p, _ in selected):
                raise RuntimeError(f"{key}: LTO not verified, " + repr(
                    [(str(p), line[:210]) for p, line in selected[:3]]))
            checks[key] = {"lto1_sha256": digest(compiler), "wpa": wpa, "ltrans": ltrans,
                           "exec": [p.name for p, _ in commands]}
        check()
        sums[key].add(digest(app))
        return ms

    for key in programs:
        one(key, trace=True)
        print(key, checks[key]["wpa"], checks[key]["ltrans"], flush=True)
    t = measure(title, {k: partial(one, k) for k in programs}, args.rounds)
    t.update(objects=len(objects), bytes=sum(p.stat().st_size for p in objects),
             sources=source(args.project).name, command=command, trace=checks,
             hashes={k: sorted(v) for k, v in sums.items()})
    return t


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("output")
    p.add_argument("--rounds", type=int, default=7)
    p.add_argument("--project", choices=["ninja-build", "zlib"], default="ninja-build")
    p.add_argument("--candidate", action="append", default=[], help="name=/path/to/lto1")
    args = p.parse_args()
    with tempfile.TemporaryDirectory(dir="/var/tmp") as tmp:
        row = link_trials(Path(tmp), args)
        save(args.output, [row])
        if len({h for k, v in row["hashes"].items() if k != "mold" for h in v}) != 1:
            raise RuntimeError("different executable bytes with the same linker, see JSON")
