#!/usr/bin/env python3
"""Measure ccache strategies in a disposable zlib build. The only report goes to stdout."""
from argparse import ArgumentParser
import hashlib
import json
import os
from pathlib import Path
import random
import re
import resource
import shlex
import shutil
import statistics
import subprocess
import sys
import tempfile
import time


HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
MODES = {"none": {"IGCC_CACHE": "0"}, "depend": {"IGCC_CACHE": "auto"},
         "cpp": {"IGCC_CACHE": "cpp"}, "raw": {"IGCC_CACHE": "auto", "CCACHE_NOCOMPRESS": "1"},
         "noinode": {"IGCC_CACHE": "auto", "CCACHE_NOINODECACHE": "1"},
         "reuse": {"IGCC_CACHE": "auto"}}
STEPS = ("cold", "body", "undo", "conditional", "warm")
COUNTERS = ("cache_miss", "direct_cache_hit", "preprocessed_cache_hit")
PROBE = r'''#include "zlib.h"
#include <stdio.h>
#include <string.h>
int main(void) {
    const unsigned char src[] = "probe: compress and recover";
    unsigned char packed[128], unpacked[128];
    uLongf used = sizeof packed, len = sizeof unpacked;
    if (compress2(packed, &used, src, sizeof src, 1) != Z_OK ||
        uncompress(unpacked, &len, packed, used) != Z_OK ||
        len != sizeof src || memcmp(src, unpacked, sizeof src)) return 1;
    return puts(zlibVersion()) == EOF;
}
'''


def require(ok, message):
    if not ok:
        raise ValueError(message)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def call(cwd, env, *cmd):
    proc = subprocess.run(cmd, cwd=cwd, env=env, text=True, stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT)
    if proc.returncode:
        raise RuntimeError(f"{cmd[0]} failed ({proc.returncode})\n{proc.stdout[-2600:]}")
    return proc.stdout.strip()


def private_env(root):
    env = {"PATH": "/usr/bin:/bin", "LC_ALL": "C", "CCACHE_CONFIGPATH": "/dev/null",
           "SOURCE_DATE_EPOCH": "1760000000", "IGCC_LD": "system", "IGCC_CACHE": "0"}
    for var in ("TMPDIR", "HOME", "XDG_CACHE_HOME", "XDG_CONFIG_HOME", "CCACHE_DIR", "CCACHE_TEMPDIR"):
        path = root/var
        path.mkdir()
        env[var] = str(path)
    return env


def mode_names(raw, inode_check):
    return ["none", "depend", "cpp"] + (["raw"] if raw else []) + (
        ["noinode", "reuse"] if inode_check else [])


def fresh_cache(env, directory, reuse_temp=None):
    # A cache of header hashes can survive replacing CCACHE_DIR. Only the
    # explicit "reuse" control shares its own temporary directory over time.
    local = env.copy()
    for name in ("CCACHE_DIR", "CCACHE_TEMPDIR"):
        reuse = name == "CCACHE_TEMPDIR" and reuse_temp is not None
        path = reuse_temp if reuse else Path(directory)/name
        path.mkdir(exist_ok=reuse)
        local[name] = str(path)
    return local


def inode_kib(env):
    # Logical size of the inode index. ccache's object-cache statistics
    # exclude this mapping and do not establish whether it was created.
    files = Path(env["CCACHE_TEMPDIR"]).glob("inode-cache-*.v*")
    return sum((p.stat().st_size + 1023)//1024 for p in files if p.is_file())


def check_inputs(root):
    require(not any(root.rglob("*.gch")) and not any(root.rglob("*.pch")),
            "unexpected precompiled header")


def compile_count(commands):
    # Ninja adds depfile flags which compile_commands.json may omit.
    count = 0
    for line in commands.splitlines():
        args = shlex.split(line)
        require(not re.search(r"cmake_pch|\.(?:gch|pch)\b|-include-pch|-x\s*\S+-header\b", line),
                "unexpected precompiled header command")
        if "-c" in args:
            require("-MD" in args and "-MMD" not in args, "need full dependencies with -MD")
            count += 1
    require(count >= 3, "unexpected target commands")
    return count


def patch_driver(dest, env):
    (dest/"src").mkdir(parents=True)
    for f in ("Makefile", "VERSION", "src/igcc.c"):
        shutil.copyfile(REPO/f, dest/f)
    call(dest, env, "patch", "-f", "-F", "0", "-p1", "-i", HERE/"cpp.patch")


def build_driver(root, env):
    driver = root/"driver"
    patch_driver(driver, env)
    installed = Path("/usr/share/doc/igcc/build-info").read_text().splitlines()
    key, = [s.split()[-1] for s in installed if s.startswith("cache key ")]
    require(re.fullmatch("[0-9a-f]{32}", key), "unexpected package key")
    call(driver, env, "make", "all", "CACHE_KEY="+key)
    tool = driver/"build/igcc"
    front = Path(call(driver, env, tool, "-print-prog-name=cc1"))
    require(front.samefile(call(driver, env, "igcc", "-print-prog-name=cc1")),
            "installed and test frontends differ")
    require(digest(front.read_bytes())+"  cc1" in installed, "unexpected cc1")
    return tool, dict(package=installed[0], key=key, driver=digest(tool.read_bytes()),
                      source=digest((driver/"src/igcc.c").read_bytes()), cc1=digest(front.read_bytes()),
                      patch=digest((HERE/"cpp.patch").read_bytes()))


def prepare(src):
    spec = src/"CMakeLists.txt"
    text = spec.read_text()
    if not (src/"win32/zlib1.rc").exists():
        text = re.sub(r"(?m)^[ \t]*win32/zlib1\.rc\b[^\n]*\n", "", text)
    spec.write_text(text + '\nadd_executable(cacheprobe cacheprobe.c)\n'
                    'target_link_libraries(cacheprobe PRIVATE zlibstatic)\n')
    (src/"cacheprobe.c").write_text(PROBE)
    body = (src/"zutil.c").read_text()
    header = (src/"zutil.h").read_text()
    require(body.count("return ZLIB_VERSION;") == 1 and
            body.count('#include "zutil.h"') == 1, "expected zlib 1.3.1 sources")
    body = body.replace('#include "zutil.h"', '#define IGCC_VERSION_TU\n#include "zutil.h"')
    body = body.replace('return ZLIB_VERSION;', 'return ZLIB_VERSION IGCC_SUFFIX "-b@BODY@";')
    header += '\n#ifdef IGCC_VERSION_TU\n#define IGCC_SUFFIX "-h@HEADER@"\n#endif\n'
    version = re.search(r'(?m)^#define\s+ZLIB_VERSION\s+"([^"]+)"', (src/"zlib.h").read_text())[1]

    def edit(step, revision):
        b = str(revision if step == "body" else 0)
        h = str(revision if step in ("conditional", "warm") else 0)
        if step in ("cold", "body", "undo"):
            (src/"zutil.c").write_text(body.replace("@BODY@", b))
        if step in ("cold", "conditional"):
            (src/"zutil.h").write_text(header.replace("@HEADER@", h))
        return f"{version}-h{h}-b{b}"

    edit("cold", 0)
    return edit


def stats(out, env):
    counters = dict(line.split() for line in call(out, env, "ccache", "--print-stats").splitlines())
    return {k: int(counters[k]) for k in (*COUNTERS, "cache_size_kibibyte")}


def stamps(out):
    # Metadata-only changes (e.g. chmod) advance ctime without invoking a
    # compiler. Use Ninja's last record for each existing object instead.
    # Ninja may compact the log, so neither its length nor a line number
    # identifies a build. A clean leaves old records but no live outputs.
    objects = {p.relative_to(out).as_posix(): p.name for p in (out/"CMakeFiles").glob("*.dir/*.o")}
    if not objects:
        return {}
    log = out/".ninja_log"
    require(log.is_file(), "Ninja log missing for existing objects")
    records = {}
    for line in log.read_text().splitlines():
        if not line or line.startswith("#"):
            continue
        fields = line.split("\t")
        require(len(fields) >= 5, "invalid Ninja log record")
        if fields[3] in objects:
            records[objects[fields[3]]] = line
    require(len(records) == len(objects), "missing or duplicate object in Ninja log")
    return records


def snapshot(out):
    paths = sorted((out/"CMakeFiles").glob("*.dir/*.o"))
    objects, deps, dependents = {}, {}, set()
    for obj in paths:
        name = obj.name
        require(name not in objects, "duplicate basename")
        data = Path(str(obj)+".d").read_bytes()
        if re.search(rb"(?:^|[/\s])zutil\.h(?:\s|$)", data):
            dependents.add(name)
        objects[name] = digest(obj.read_bytes())
        deps[name] = digest(data)
    require("zutil.c.o" in dependents and len(dependents) >= 2, "missing zutil.h dependencies")
    return objects, deps, dependents


def timed(out, env, jobs):
    def cpu():
        usage = resource.getrusage(resource.RUSAGE_CHILDREN)
        return usage.ru_utime + usage.ru_stime
    start_cpu = cpu()
    start = time.monotonic_ns()
    call(out, env, "ninja", "-d", "keepdepfile", "-j", str(jobs), "cacheprobe")
    return dict(ms=round((time.monotonic_ns()-start)/1e6, 4), cpu_ms=round((cpu()-start_cpu)*1e3, 4))


def trial(out, env, edit, revision, mode, jobs):
    env = env | MODES[mode]
    results = {}
    for step in STEPS:
        expected = edit(step, revision)
        if step in ("cold", "warm"):
            call(out, env, "ninja", "-t", "clean")
            require(not (out/"cacheprobe").exists() and not list((out/"CMakeFiles").glob("*.dir/*.o")),
                    "incomplete clean")
        start = stamps(out)
        before = stats(out, env)
        if step == "cold":
            require(not any(before.values()), "cache not empty")
        previous_inode = inode_kib(env)
        row = timed(out, env, jobs)
        row.update(inode_before_kib=previous_inode, inode_kib=inode_kib(env))
        after = stats(out, env)
        actual = call(out, env, "./cacheprobe")
        require(actual == expected, f"{step}: stale or incorrect executable")
        objects, deps, dependents = snapshot(out)
        if step == "cold":
            require("mold " in call(out, env, "readelf", "-p", ".comment", "cacheprobe"), "missing mold")
            initial = objects
        changed = [n for n, h in objects.items() if initial.get(n) != h]
        require(changed == (["zutil.c.o"] if step in ("body", "conditional", "warm") else []),
                f"{step}: unexpected changed objects {changed}")
        rebuilt = {name for name, stamp in stamps(out).items() if start.get(name) != stamp}
        expected_set = set(objects) if step in ("cold", "warm") else (
            dependents if step == "conditional" else {"zutil.c.o"})
        require(rebuilt == expected_set, f"{step}: different set of rebuilt objects {rebuilt ^ expected_set}")
        row.update(compilations=len(rebuilt), query=actual, kib=after["cache_size_kibibyte"],
                   counters={k: after[k]-before[k] for k in COUNTERS},
                   objects=digest(json.dumps(objects, sort_keys=True).encode()),
                   dependencies=digest(json.dumps(deps, sort_keys=True).encode()))
        results[step] = row
    return results


def validate(group):
    baseline = group["none"]
    for mode, rows in group.items():
        require(list(rows) == list(STEPS), "step order")
        for step, row in rows.items():
            for field in ("objects", "dependencies", "query", "compilations"):
                require(row[field] == baseline[step][field], f"{mode} {step}: different {field}")
            require(row["ms"] > 0 and row["cpu_ms"] > 0, "invalid time")
            miss, direct, cpp = (row["counters"][k] for k in COUNTERS)
            n = row["compilations"] if mode != "none" else 0
            require(min(miss, direct, cpp) >= 0 and miss+direct+cpp == n, f"{mode} {step}: cache accounting")
            if step in ("cold", "body") or (step == "conditional" and mode != "cpp"):
                require(miss == n, f"{mode} {step}: unexpected hit")
            if step in ("undo", "warm"):
                require(miss == 0, f"{mode} {step}: expected reuse")
            if step == "conditional" and mode == "cpp":
                require(miss >= 1 and direct == 0, "branch output must change")
            if "noinode" in group:
                sizes = row["inode_before_kib"], row["inode_kib"]
                require(min(sizes) >= 0, "invalid inode cache size")
                if mode == "noinode":
                    require(max(sizes) == 0, "unexpected inode cache")


def schedule(modes, rounds):
    order = list(modes)
    yield order.copy()  # warm-up
    rng = random.Random(42)
    for turn in range(rounds):
        if turn % 2:
            order.reverse()
        else:
            rng.shuffle(order)
        yield order.copy()


def run(root, options):
    env = private_env(root)
    compiler, meta = build_driver(root, env)
    src, out = root/"zlib", root/"build"
    shutil.copytree(options.source, src)
    check_inputs(src)
    inputs = {p.name: digest(p.read_bytes()) for p in src.iterdir()
              if p.suffix in (".h", ".c", ".cmakein") or p.name == "CMakeLists.txt"}
    edit = prepare(src)
    call(root, env, "cmake", "-S", src, "-B", out, "-G", "Ninja", "-DCMAKE_C_COMPILER="+str(compiler),
         "-DZLIB_BUILD_EXAMPLES=OFF", "-DCMAKE_BUILD_TYPE="+options.config, "-DCMAKE_LINKER_TYPE=MOLD",
         "-DCMAKE_DISABLE_PRECOMPILE_HEADERS=ON", "-DCMAKE_UNITY_BUILD=OFF")
    planned = compile_count(call(out, env, "ninja", "-t", "commands", "cacheprobe"))
    modes = mode_names(options.raw, options.inode_check)
    result = dict(schema=1, machine=os.uname().machine, kernel=os.uname().release,
                  cpus=os.cpu_count(), jobs=options.jobs, config=options.config,
                  time=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                  inputs=digest(json.dumps(inputs, sort_keys=True).encode()),
                  experiment=digest(Path(__file__).read_bytes()),
                  tools={t: call(root, env, t, "--version").splitlines()[0] for t in
                         ("ccache", "gcc", "cmake", "mold", "ninja")},
                  compiler=meta, rounds=options.rounds, modes=modes, trials=[],
                  planned_md=planned, pch=False, cache_scope=(
                      "private-except-reuse" if options.inode_check else "private-dir-and-tempdir"))
    for turn, order in enumerate(schedule(modes, options.rounds)):
        group = {}
        for mode in order:
            with tempfile.TemporaryDirectory(dir=root) as cache:
                reuse_temp = root/"reuse-inodes" if mode == "reuse" else None
                local = fresh_cache(env, cache, reuse_temp)
                group[mode] = trial(out, local, edit, turn+1, mode, options.jobs)
        validate(group)
        require(group["none"]["cold"]["compilations"] == planned, "unexpected object count")
        result["trials"].append(group)
    check_inputs(out)
    return result


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="local Debian zlib-1.3... source tree")
    parser.add_argument("--jobs", type=int, default=4)
    parser.add_argument("--rounds", type=int, default=4)
    parser.add_argument("--config", choices=("Debug", "RelWithDebInfo", "Release"), default="Debug")
    parser.add_argument("--raw", action="store_true", help="also measure ccache with compression off")
    parser.add_argument("--inode-check", action="store_true",
                        help="also disable inode caching or retain its file between repetitions")
    options = parser.parse_args()
    if options.jobs < 1 or options.rounds < 2 or options.rounds % 2:
        parser.error("use positive jobs and an even number of rounds")
    options.source = options.source.resolve(strict=True)
    with tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR", "/var/tmp"), prefix="igcc-cache-") as path:
        root = Path(path).resolve()
        require(options.source not in root.parents, "temporary directory inside source tree")
        result = run(root, options)
    for step in STEPS:
        medians = {mode: round(statistics.median(g[mode][step]["ms"] for g in result["trials"][1:]), 2)
                   for mode in result["modes"]}
        print(step, medians, file=sys.stderr)
    json.dump(result, sys.stdout, indent=2)
    print()


if __name__ == "__main__":
    main()
