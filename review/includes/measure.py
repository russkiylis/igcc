#!/usr/bin/env python3
"""Count include activity and file syscalls on real Debian GCC 14 / Qt inputs."""
import argparse
import codecs
from collections import Counter, defaultdict
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import resource
import shlex
from statistics import median
import subprocess
import sys
import tempfile
from time import perf_counter_ns


def require(ok, message):
    if not ok:
        raise ValueError(message)


def frontend_directory(folder):
    """Keep GCC's build-private headers out of the driver's include search."""
    directory = folder.resolve(strict=True)
    for name in ("include", "include-fixed"):
        require(not (directory/name).is_dir(),
                "COMPILER_PATH also exposes " + name +
                ". Put only cc1 and cc1plus symlinks in a fresh directory.")
    return directory


def digest(file):
    return sha256(file.read_bytes()).hexdigest()


def counts(paths):
    c = Counter(paths)
    return dict(calls=c.total(), unique=len(c), extra=c.total()-len(c),
                repeated_keys=sum(n > 1 for n in c.values()), most=max(c.values(), default=0))


def group(path, project):
    if any(path.startswith(p+b"/") for p in project):
        return "project"
    key = path.lower()
    if b"/qt5/" in key:
        return "qt"
    if b"/eigen3/" in key:
        return "eigen"
    if b"/include/c++/" in key:
        return "libstdcxx"
    if key.startswith((b"/usr/", b"/lib/", b"/etc/")) or key == b"/usr":
        return "system"
    return "other"


def breakdown(paths, project):
    by_group = defaultdict(list)
    for path in paths:
        by_group[group(path, project)].append(path)
    return dict(total=counts(paths), groups={g: counts(v) for g, v in by_group.items()})


# Use -ff so execve and its subsequent file operations are in a per-process log.
# Filter before parsing the remaining arguments (e.g. readlink's target).
FILE_CALL = re.compile(rb'^(?:(open|readlink)\(|(openat2?|readlinkat)\([^,]+,\s*)'
                       rb'"((?:[^"\\]|\\.)*)"(,.*)\)\s+= (-?\d+)(?: ([A-Z0-9_]+))?')
EXEC = re.compile(rb'^execve\("((?:[^"\\]|\\.)*)", .*\)\s+= 0$')
PREFIXES = (b"open(", b"openat(", b"openat2(", b"readlink(", b"readlinkat(")


def unescape(data):
    return codecs.escape_decode(data)[0] if b"\\" in data else data


def trace_stats(lines, header_set, project):
    buckets, errors = defaultdict(list), defaultdict(Counter)
    for line in lines:
        if not line.startswith(PREFIXES):
            continue
        m = FILE_CALL.match(line)
        require(m, "truncated or unsupported open/readlink in strace")
        operation = m[1] or m[2]
        path = unescape(m[3])
        ok = int(m[5]) >= 0
        if operation.startswith(b"open"):
            if b"O_RDONLY" not in m[4]:
                continue
            kind = "open_read"
            if ok and path in header_set:
                buckets["open_matching_H"].append(path)
        else:
            kind = "readlink"
        buckets[kind].append(path)
        if ok:
            buckets[kind+"_ok"].append(path)
        else:
            error = (m[6] or b"unknown").decode("ascii")
            errors[kind][error] += 1
            if error in ("ENOENT", "EINVAL", "ENOTDIR"):
                buckets[kind+"_"+error].append(path)
    require(buckets["open_read_ok"], "no successful read-only opens in cc1plus log")
    return dict(errors=dict(errors), **{k: breakdown(buckets[k], project) for k in
                sorted(set(buckets) | {"open_matching_H", "open_read_ENOENT", "readlink",
                                       "readlink_EINVAL", "readlink_ok", "readlink_ENOENT"})})


def trace_frontend(root, frontend, header_set, project):
    result = []
    for log in root.glob("trace.*"):
        with log.open("rb") as file:
            for line in file:
                m = EXEC.match(line)
                if m and unescape(m[1]).endswith(b"/cc1plus"):
                    require(frontend.samefile(os.fsdecode(unescape(m[1]))), "unexpected cc1plus")
                    result.append(trace_stats(file, header_set, project))
    require(len(result) == 1, "expected exactly one successful execve of the requested cc1plus")
    return result[0]


def includes(text, stderr, project):
    require(not re.search(rb'^(?:\.*[!x] |.*\.gch(?:/|$))', stderr, re.M), "PCH path detected")
    names = re.findall(rb'^#\s*(include_next|include|import)[ \t]+([^\n]+)', text, re.M)
    entries = re.findall(rb'^(\.+) (.+)$', stderr, re.M)
    require(names and entries, "no -dI directives or -H header entries")
    paths = [name for _, name in entries]
    advice = stderr.partition(b"Multiple include guards may be useful for:\n")[2].splitlines()
    return dict(dI_spellings=counts([name for _, name in names]),
                directives=dict(Counter(op.decode() for op, _ in names)),
                H_paths=breakdown(paths, project),
                max_depth=max(len(dots) for dots, _ in entries),
                dI_minus_H=len(names)-len(entries), H_advice_lines=len(advice)), set(paths)


def run(args, root, env):
    start = perf_counter_ns()
    p = subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                       cwd=root, env=env, timeout=180)
    elapsed = perf_counter_ns()-start
    if p.returncode:
        # Keep diagnostics local. A failed run must never become timing data.
        raise RuntimeError(f"{Path(args[0]).name} failed ({p.returncode}), "
                           f"diagnostics SHA256 {sha256(p.stderr).hexdigest()}")
    return p, elapsed


def cpu():
    r = resource.getrusage(resource.RUSAGE_CHILDREN)
    return round((r.ru_utime + r.ru_stime) * 1e9)


def timing(commands, root, env, rounds):
    samples = []
    for cmd in commands.values():
        run(cmd, root, env)
    for i in range(rounds):
        order = list(commands)
        if i % 2:
            order.reverse()
        sample = {"order": order}
        for name in order:
            start = cpu()
            _, elapsed = run(commands[name], root, env)
            sample[name] = dict(wall_ns=elapsed, cpu_ns=cpu()-start)
        samples.append(sample)
    def summarize(key):
        ratios = [s["variant"][key]/s["default"][key] for s in samples]
        return dict(default_median=median(s["default"][key] for s in samples),
                    variant_median=median(s["variant"][key] for s in samples),
                    median_paired_ratio=median(ratios), faster_pairs=sum(r < 1 for r in ratios))
    return dict(pairs=samples, wall_ns=summarize("wall_ns"), cpu_ns=summarize("cpu_ns"))


def experiment(args, tmp):
    env = dict(PATH="/usr/bin:/bin", LC_ALL="C", HOME=str(tmp), TMPDIR=str(tmp),
               CCACHE_DISABLE="1", IGCC_CACHE="0", IGCC_PIPE="0", IGCC_LD="system",
               SOURCE_DATE_EPOCH="1760000000")
    plot = args.source.resolve(strict=True)
    header = plot.with_name("qcustomplot.h")
    require(plot.name == "qcustomplot.cpp" and header.is_file(), "expected qcustomplot.cpp and .h")
    driver = Path("/usr/bin/ig++" if args.installed else "/usr/bin/g++-14")
    def query(*cmd):
        return run(cmd, tmp, env)[0].stdout.decode().strip()
    triplet = query(driver, "-dumpmachine")
    require(triplet in ("x86_64-linux-gnu", "aarch64-linux-gnu"), "unexpected Debian target")
    version = query(driver, "-dumpfullversion")
    require(re.fullmatch(r"14\.[0-9.]+", version), "expected GCC 14")
    frontend = Path(query(driver, "-print-prog-name=cc1plus"))
    expected = Path("/usr/libexec/igcc" if args.installed else "/usr/libexec/gcc/"+triplet)
    require(frontend.samefile(expected/"14/cc1plus"), "unexpected frontend")
    src, flags, modules = plot, ["-std=c++17", "-fPIC"], ["Qt5Widgets", "Qt5PrintSupport"]
    if args.channel:
        sys.path.insert(0, str(Path(__file__).resolve().parents[2]/"bench/edit"))
        from fixture import Project
        fixture = Project(tmp/"fixture", "qt", 17)
        fixture.create()
        src = fixture.path/"channel00007.cpp"
        flags = ["-std=c++20", "-fPIC", "-DHAVE_QCUSTOMPLOT", "-I"+str(plot.parent)]
        modules.append("eigen3")
    projects = [os.fsencode(p) for p in {src.parent, plot.parent}]
    pkgflags = shlex.split(query("pkg-config", "--cflags", *modules))
    require(not any(f.startswith(("-include", "-fpch", "-imacros")) for f in pkgflags),
            "unexpected preinclude from pkg-config")
    base = [str(driver), *flags, *pkgflags, str(src)]
    extras = {"default": [], "variant": [] if args.aa else ["-fno-canonical-system-headers"]}
    for extra in extras.values():
        diagnostic = run(base+extra+["-E", "-###"], tmp, env)[0].stderr
        require(os.fsencode(frontend) in diagnostic and b"-fpch-preprocess" not in diagnostic,
                "driver did not select expected frontend or requested PCH")
    commands = {name: base+extra+["-E", "-o", "/dev/null"] for name, extra in extras.items()}
    result = dict(schema=1, input=src.name, source_sha256=digest(src), plot_header_sha256=digest(header),
                  compiler=driver.name, driver_sha256=digest(driver), frontend_sha256=digest(frontend),
                  target=triplet, gcc_version=version,
                  packages={m: query("pkg-config", "--modversion", m) for m in modules},
                  stage="preprocess -E", variant_flags=extras["variant"], trace=not args.no_trace,
                  timing=timing(commands, tmp, env, args.rounds))
    for name, extra in extras.items():
        root = tmp/name
        root.mkdir()
        cmd = base+extra+["-E", "-H", "-dI", "-MD", "-MT", "unit.o", "-MF", "unit.d", "-o", "unit.ii"]
        prefix = ([] if args.no_trace else
                  ["strace", "-ff", "-qq", "-s", "4096", "-e", "trace=%file", "-o", "trace"])
        p, _ = run(prefix+cmd, root, env)
        ii = root/"unit.ii"
        summary, paths = includes(ii.read_bytes(), p.stderr, projects)
        require(summary["H_paths"]["groups"].get("qt"), "expected actual Qt5 headers")
        if args.channel:
            require(summary["H_paths"]["groups"].get("eigen"), "expected actual Eigen headers")
        summary["marked_sha256"] = digest(ii)
        summary["deps_sha256"] = digest(root/"unit.d")
        summary["stderr_sha256"] = sha256(p.stderr).hexdigest()
        if prefix:
            summary["syscalls"] = trace_frontend(root, frontend, paths, projects)
        run(base+extra+["-E", "-P", "-o", "plain.ii"], root, env)
        summary["plain_sha256"] = digest(root/"plain.ii")
        result[name] = summary
    result["same"] = {k: result["default"][k] == result["variant"][k]
                      for k in ("plain_sha256", "marked_sha256", "deps_sha256", "stderr_sha256")}
    require(not args.aa or all(result["same"].values()), "A/A control output differed")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="qcustomplot.cpp")
    parser.add_argument("output", type=Path, help="new JSON file, aggregate data only")
    parser.add_argument("--rounds", type=int, default=8, help="even number of untraced pairs")
    parser.add_argument("--installed", action="store_true", help="use installed ig++")
    parser.add_argument("--channel", action="store_true", help="Qt + QCustomPlot + Eigen fixture")
    parser.add_argument("--aa", action="store_true", help="repeat identical default commands")
    parser.add_argument("--no-trace", action="store_true", help="skip strace when ptrace is unavailable")
    args = parser.parse_args()
    if args.rounds < 2 or args.rounds % 2 or args.output.exists():
        parser.error("need even rounds >= 2 and a new output path")
    with tempfile.TemporaryDirectory(prefix="igcc-includes-") as tmp:
        result = experiment(args, Path(tmp).resolve())
    with args.output.open("x") as out:
        json.dump(result, out, sort_keys=True, indent=2)
        out.write("\n")
    print(json.dumps(dict(wall_ns=result["timing"]["wall_ns"], same=result["same"])))


if __name__ == "__main__":
    main()
