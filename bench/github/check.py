#!/usr/bin/env python3
"""Cross-check a pair of CMake plans and, if supplied, clean Ninja runs offline."""
import argparse
from collections import Counter
from hashlib import sha256
import json
import lzma
from pathlib import Path
import re


def require(ok, detail):
    if not ok:
        raise ValueError(str(detail))


def read(path):
    if path.exists():
        return path.read_bytes()
    return lzma.decompress(path.with_name(path.name + ".xz").read_bytes())


def classify(source):
    if source.startswith("SRC/"):
        return "source"
    if "/qmlcache/" in source:
        return "qmlcache"
    if "mocs_compilation" in source or "/moc_" in source:
        return "moc"
    if "/qrc_" in source:
        return "resources"
    return "other_generated"


def plan(root, project, driver, *, compiler=None):
    folder = root / f"{project}-{driver}"
    blob = read(folder / "compile_commands.json")
    rows = json.loads(blob)
    require(rows, folder)
    build = Path(rows[0]["directory"])
    src = build.parent / ("src" if project == "real" else "ide")
    if compiler:
        cc, cxx, family, version = compiler
    elif driver == "clang":
        cc, cxx = "/usr/bin/clang-19", "/usr/bin/clang++-19"
        family, version = "Clang", "19.1.7"
    else:
        require(driver in ("gcc", "igcc"), driver)
        cc = "/usr/bin/" + driver
        cxx = cc.removesuffix("cc") + "++"
        family, version = "GNU", "14.2.0"
    settings = dict(re.findall(r"(?m)^(\w+):\w+=(.*)$", read(folder / "CMakeCache.txt").decode()))
    expected = dict(CMAKE_C_COMPILER=cc, CMAKE_CXX_COMPILER=cxx,
                    CMAKE_DISABLE_PRECOMPILE_HEADERS="ON", CMAKE_UNITY_BUILD="OFF",
                    CMAKE_LINKER_TYPE="MOLD", CMAKE_BUILD_TYPE="Debug", BUILD_WITH_PCH="OFF")
    if project == "real":
        expected.update(QT_FEATURE_precompile_header="OFF", QT_FEATURE_ccache="OFF")
    for key, value in expected.items():
        require(settings.get(key) == value, (folder, key, settings.get(key)))
    for lang, exe in (("C", cc), ("CXX", cxx)):
        pattern = f"CMakeFiles/*/CMake{lang}Compiler.cmake"
        info, = folder.glob(pattern)
        text = info.read_text()
        for attr, value in (("", exe), ("_ID", family), ("_VERSION", version)):
            require(f'set(CMAKE_{lang}_COMPILER{attr} "{value}")' in text, (folder, lang, attr))
    commands, types, opts, languages, modules = {}, Counter(), Counter(), Counter(), Counter()
    for row in rows:
        out, source = row["output"], Path(row["file"])
        exe, args = row["command"].split(" ", 1)
        require(row["directory"] == str(build) and exe in (cc, cxx), (folder, exe))
        require(out.endswith(".o") and out not in commands and " -c " in args, out)
        require(not re.search(r"cmake_pch|\.(?:gch|pch)\b|\bprecompile_header\b|/Unity/unity_|(?:^| )-x *(?:c|c\+\+)-header", args), out)
        if source.is_relative_to(src):
            label = "SRC/" + str(source.relative_to(src))
        else:
            label = "BUILD/" + str(source.relative_to(build))
        lang = "C" if exe == cc else "C++"
        languages[lang] += 1
        types[classify(label)] += 1
        modules[out.partition("/")[0]] += 1
        flags = re.findall(r"(?:^|\s)(-O\S*)", args)
        opts[flags[-1] if flags else "default"] += 1
        commands[out] = (lang, label, args.replace(str(build) + "/", "BUILD/")
                         .replace(str(build) + " ", "BUILD ").replace(str(src) + "/", "SRC/"))
    encoded = json.dumps(commands, sort_keys=True).encode()
    counts = dict(commands=len(commands), distinct_files=len({v[1] for v in commands.values()}),
                  classes=types, languages=languages, optimization=opts, modules=modules,
                  normalized_sha256=sha256(encoded).hexdigest())
    return commands, counts, sha256(blob).hexdigest()


def pair(root, project):
    a, info, ha = plan(root, project, "gcc")
    b, other, hb = plan(root, project, "igcc")
    if a != b:
        bad = sorted(k for k in a.keys() | b.keys() if a.get(k) != b.get(k))
        raise ValueError(f"{len(bad)} different commands, e.g. {bad[:3]}")
    require(info == other, project)
    return a, dict(**info, gcc_sha256=ha, igcc_sha256=hb)


def timing(folder, label, objects, jobs=10, target="all"):
    report = read(folder / f"{label}-build.time").decode()
    require(re.search(r"(?m)^\s*Exit status: 0$", report) and "terminated by signal" not in report, label)
    require(jobs > 0 and target in ("all", "Core") and re.search(
        rf'(?m)^\s*Command being timed: "ninja -C {re.escape(label)} -j{jobs} {target}"$', report), label)
    wall = re.search(r"Elapsed .*?\): ([0-9.:]+)", report)[1]
    seconds = 0.
    for field in wall.split(":"):
        seconds = seconds * 60 + float(field)
    rows = read(folder / f"{label}.ninja_log").decode().splitlines()
    require(rows[0] in ("# ninja log v5", "# ninja log v6"), rows[0])
    durations = {}
    last = 0
    for row in rows[1:]:
        start, end, _, output, _ = row.split("\t")
        last = max(last, int(end))
        if output in objects:
            require(output not in durations, f"repeated: {output}")
            durations[output] = int(end) - int(start)
            require(durations[output] >= 0, output)
    missing = objects.keys() - durations.keys()
    require(not missing, f"{len(missing)} missing: {sorted(missing)[:3]}")
    require(abs(last / 1000 - seconds) < 5, (last, seconds))
    categories = Counter()
    for out, ms in durations.items():
        categories[classify(objects[out][1])] += ms
    return dict(seconds=round(seconds, 3), object_count=len(durations),
                last_edge_ms=last, sum_object_ms=categories,
                slowest=[[ms, k] for ms, k in sorted(((v, k) for k, v in durations.items()),
                                                     reverse=True)[:10]])


def diagnostics(folder, label):
    text = read(folder / f"{label}-build.log").decode(errors="replace")
    text = text.replace("/" + label + "/", "/BUILD/")
    require("ninja: build stopped:" not in text, label)
    warnings = Counter(line for line in text.splitlines() if "warning:" in line.lower())
    return dict(cxx=text.count("] Building CXX object "), c=text.count("] Building C object "),
                link_steps=text.count("] Linking "), spirv_messages=text.count("Failed to run spirv-opt"),
                locale_messages=text.count('Detected locale "C"'),
                warnings=sum(warnings.values())), warnings


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path, help="Parent of real-gcc, real-igcc, ide-gcc and ide-igcc")
    p.add_argument("--project", choices=("real", "ide"), action="append")
    p.add_argument("--jobs", type=int, default=10)
    p.add_argument("--runs", type=Path, help="Directory of GNU time and Ninja records")
    opts = p.parse_args()
    result = {}
    for proj in opts.project or ("real", "ide"):
        objects, info = pair(opts.root, proj)
        if opts.runs:
            warnings = []
            for name in ("gcc", "igcc"):
                label = f"{proj}-{name}"
                info[name] = timing(opts.runs, label, objects, opts.jobs)
                stats, lines = diagnostics(opts.runs, label)
                require(stats["cxx"] == info["languages"]["C++"] and stats["c"] == info["languages"]["C"], label)
                info[name]["logged"] = stats
                warnings.append(lines)
            info["only_gcc_warnings"] = sum((warnings[0]-warnings[1]).values())
            info["only_igcc_warnings"] = sum((warnings[1]-warnings[0]).values())
            info["speedup"] = round(info["gcc"]["seconds"] / info["igcc"]["seconds"], 5)
        result[proj] = info
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
