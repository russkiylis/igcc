"""Shared offline review of locally built Debian releases. No execution of package code."""
from collections import Counter
from io import BytesIO
import hashlib
import json
import math
from pathlib import Path, PurePosixPath
import random
import re
import statistics
import subprocess
import sys
import tarfile

from archive_checks import (ROOT, compare_snapshot, digest, inventory, require,
                            original_manifest, published_digest, published_revision)

sys.path[:0] = [str(ROOT/"tests"), str(ROOT/"review/scopes")]
import compare_runs
import reference
import screen
import verify as scopes

HEX = re.compile("[0-9a-f]{64}")


def read(path):
    return json.loads(path.read_text())


def sha(path):
    with path.open("rb") as f:
        return digest(f)


def release_file(dist, name, expected):
    f = dist/name
    actual = sha(f)
    expected = published_digest(name, expected, actual)
    require(actual == expected, f"file digest {name}")
    require(Path(str(f)+".sha256").read_text().strip() == expected+"  "+f.name, name+" sidecar")
    return f


def deb_files(package, requested):
    contents = subprocess.check_output(["ar", "p", str(package), "data.tar.xz"])
    data = {}
    with tarfile.open(fileobj=BytesIO(contents), mode="r|xz") as archive:
        for item in archive:
            path = PurePosixPath(item.name)
            require(not path.is_absolute() and ".." not in path.parts, item.name)
            key = "/"+str(path)
            if key in requested:
                require(item.isfile() and key not in data, item.name)
                with archive.extractfile(item) as stream:
                    data[key] = stream.read()
    require(data.keys() == set(requested), "package files")
    return data


def source_and_package(dist, folder, version, snapshot, expected_count, deb_sha, source_sha):
    source = release_file(dist, "igcc_"+version+"_source.tar.gz", source_sha)
    binary = release_file(dist, "igcc_"+version+"_arm64.deb", deb_sha)
    compare_snapshot(source, snapshot, version, expected_count)
    meta = "/usr/share/doc/igcc/build-info"
    records = folder/"build"
    description = (records/"build-info").read_bytes()
    info = description.decode().splitlines()
    require(info[0] == "igcc "+version and info[1] == "Debian gcc-14-source 14.2.0-19",
            "package version")
    require({"cc1: PGO + ThinLTO + BOLT", "cc1plus: PGO + ThinLTO + BOLT"} <= set(info), "recipe")
    executables = {n: h for h, n in [s.split("  ") for s in info if re.match(r"^[0-9a-f]{64}  ", s)]}
    require(executables.keys() == {"cc1", "cc1plus"}, "compiler inventory")
    lib = "/usr/libexec/igcc/14/"
    files = deb_files(binary, [meta, "/usr/bin/igcc", *[lib+n for n in executables]])
    require(files[meta] == description, "installed metadata")
    expected = {lib+n: h for n, h in executables.items()}
    require(all(hashlib.sha256(files[n]).hexdigest() == h for n, h in expected.items()), "compiler bytes")
    expected["/usr/bin/igcc"] = expected["/usr/bin/ig++"] = hashlib.sha256(files["/usr/bin/igcc"]).hexdigest()
    print("Package", version, "and embedded compilers verified")
    return expected


def records(folder, family, baseline, compilers):
    location = folder/family
    with reference.use(family):
        stock = compare_runs.load_records(location/"debian.tsv.gz")
        candidate = compare_runs.load_records(location/"igcc.tsv.gz")
    manifest = read(baseline/"reference.json")
    require(stock == candidate, family+" different outcomes")
    meta = manifest["outcomes"][family]
    require(sha(location/"debian.tsv.gz") == meta["sha256"], family+" different reference")
    counts = reference.summarize(candidate)
    require(counts == meta["counts"], family+" totals")
    for tag, tools in (("gcc", manifest["tools"]), ("igcc", compilers)):
        lines = (location/(tag+"-tools.sha256")).read_text().splitlines()
        entries = dict(line.split("  ", 1)[::-1] for line in lines)
        require({Path(k).name for k in entries} == {tag, tag.replace("gcc", "g++"), "cc1", "cc1plus"}
                and len(entries) == len(lines) == 4 and all(tools.get(k) == v for k,v in entries.items()),
                family+" tool provenance "+tag)
    print(family, sum(counts.values()), "same outcomes", counts)
    return stock


def comparison(folder):
    root = folder/"checks"
    data = read(root/"diff-3000.json")
    require(data["cases_sha256"] == "315a051b61ada3e64104c7928676c841dfd8160b9f27ad167249f6ad466135ae"
            and data["seed"] == 14020 and data["candidate"] == "installed"
            and not data["upstream_crashes"] and not data["differences"], "differential coverage")
    require(data["results"] == {"gcc":{"same_object":1469, "same_rejection":31},
                                "g++":{"same_object":1034, "same_rejection":465, "assembler_temp_name":1}},
            "differential totals")
    example, = data["assembler_temp_names"]
    require(example[:2] == ["g++.dg/abi/structret1.C", "-O3"] and
            example[2][:3] == example[3][:3] == [1, None, ""], "assembler refusal")
    a, b = [ex[3] for ex in example[2:]]
    require(a != b and re.sub(r"/tmp/cc\w+\.s", "*.s", a) == re.sub(r"/tmp/cc\w+\.s", "*.s", b),
            "assembler output except for temporary name")
    status = (root/"user-tests.log").read_text()
    require("Ran 33 tests" in status and status.rstrip().endswith("\nOK")
            and status.count(" ... ok") == 33, "installed integration")
    upstream = (root/"upstream.log").read_text()
    require(re.findall(r"100% tests passed, 0 tests failed out of (\d+)", upstream) == ["2", "1", "20"]
            and "zlib 64-bit test OK" in upstream, "upstream tests")
    trace = (root/"trace.log").read_text()
    require("cache_miss\t2" in trace and "direct_cache_hit\t2" in trace
            and "/usr/libexec/igcc/14/cc1plus" in trace, "installed cache trace")
    print("Integration, CMake projects, 3000 C/C++ inputs verified")


def upgrade(folder, old_version, version):
    before, after = [read(folder/"checks"/(item+".json")) for item in ("previous", "current")]
    require(before["version"] == "igcc "+old_version and after["version"] == "igcc "+version
            and before["key"] != after["key"]
            and "cache key "+after["key"] in (folder/"build/build-info").read_text().splitlines(),
            "cache identity")
    for lang in ("c", "c++"):
        old, new = [d["languages"][lang] for d in (before, after)]
        require(all(x["stats"] == {"cache_miss":1, "direct_cache_hit":1, "preprocessed_cache_hit":0}
                    and x["new_pch_used"] for x in (old, new)), "cache miss/hit "+lang)
        require(all(old[k] == new[k] and HEX.fullmatch(old[k]) for k in ("dependency", "object")),
                "upgrade output "+lang)
        require(old["pch"] != new["pch"] and "different GCC executable" in new["old_pch"], "PCH "+lang)
    print("C/C++ cache separation, PCH and dependencies", old_version, "to", version)


def timing(folder, path, identities, *, expected_rounds, modes=("syntax",), projects=scopes.PROJECTS):
    series = read(folder/"measurements"/path)
    raw = {k["name"]: k for k in scopes.read("counts")["units"]}
    require(series["rounds"] == expected_rounds and series["machine"] == "aarch64" and series["cpus"] == 4,
            "measurement host and rounds")
    require(series["driver_sha256"] == scopes.read("syntax")["driver_sha256"], "driver")
    expected = {(p, m) for p in projects for m in modes}
    require(scopes.check_measurements(series, *identities, inputs=raw, frontend_digests=identities) == expected,
            path+" inventory")
    metrics = screen.stats(series, expected)
    print(path, "%d/%d wins, paired %+.3f%%, peak RSS %+.3f%%" % (
        metrics["wins"], metrics["runs"], 100*(metrics["wall"]-1), 100*(metrics["rss"]-1)))
    return metrics


def schedule(row, labels, rounds, rng=None, warmups=0):
    rng = rng or random.Random(42)
    order = list(labels)
    expected = []
    for i in range(-warmups, rounds):
        if i % 2:
            order.reverse()
        else:
            rng.shuffle(order)
        if i >= 0:
            expected.append(order.copy())
    require(row.get("order", row.get("schedule")) == expected, "measurement order "+row["name"])
    require(list(row["ms"]) == list(labels), "variants")
    for key, values in row["ms"].items():
        require(len(values) == rounds and all(math.isfinite(n) and n > 0 for n in values), "valid times")
        med = statistics.median(values)
        require(row["median_ms"][key] == (med if warmups else round(med, 4)), "median "+key)
        if not warmups:
            require(row["speedup"][key] == round(row["median_ms"][labels[0]]/row["median_ms"][key], 4),
                    "relative performance "+key)


def lab_package(dist, folder, revision, version, deb_sha):
    root = folder/"lab"
    filename = f"experimental/igcc-lab_{version}_arm64.deb"
    package = release_file(dist, filename, deb_sha)
    hashes = dict(row.split("  ", 1)[::-1] for row in (root/"packaging.sha256").read_text().splitlines())
    require(len(hashes) == 3 and set(hashes.values()) == {deb_sha}, "independent lab packages")
    sources = "/usr/share/doc/igcc-lab/igcc-lab-source.tar.gz"
    tools = dict(row.split("  ", 1)[::-1] for row in (root/"tools.sha256").read_text().splitlines())
    data = deb_files(package, [*tools, sources])
    require({k: hashlib.sha256(data[k]).hexdigest() for k in tools} == tools, "lab tool payload")
    paths = ["experimental/rust-c", "experimental/package", "experimental/README.md", "feedback", "COPYING"]
    ref = subprocess.check_output(["git", "archive", published_revision(revision), *paths], cwd=ROOT)
    with tarfile.open(fileobj=BytesIO(ref)) as bundle, tarfile.open(fileobj=BytesIO(data[sources])) as src:
        compiled = inventory(src)
        require(inventory(bundle) == compiled, "embedded laboratory sources")
    checks = (root/"tests.log").read_text()
    require("Ran 15 tests" in checks and checks.rstrip().endswith("\nOK"), "native launcher tests")
    cmake = (root/"cmake.log").read_text()
    require(cmake.count("compiler identification is GNU 14.2.0") == 2 and "events=2 groups=2 ignored=0" in cmake
            and "repaired build" in cmake, "CMake integration")
    ok, err = (root/"calls.log").read_text().split("err.strace")
    require("/usr/bin/python" not in ok and err.count("/usr/bin/python3") == 1 and
            all("cc1plus" in entry for entry in (ok,err)), "launcher trace")
    rust = (root/"rust.log").read_text()
    require("Matched 227328 return values" in rust and "C++20 client passed" in rust
            and "10 negative tests" in rust, "Rust comparison")
    log = read(root/"logger.json")
    require(log["launchers"] == {"native": tools["/usr/bin/igcc-log"],
                                 "python": tools["/usr/libexec/igcc-lab/igcc-log.py"]}
            and log["installed"] == (folder/"build/build-info").read_text().splitlines(),
            "measured launchers")
    require(log["rounds"] == 30 and log["warmups"] == 2 and log["seed"] == 711, "logger settings")
    require([d["name"] for d in log["cases"]] == ["startup", "compile-c", "compile-cpp", "error"],
            "logger coverage")
    rng = random.Random(711)
    for row in log["cases"]:
        schedule(row, ["direct", "python", "native"], log["rounds"], rng=rng, warmups=2)
        out = row["outputs"]
        require(out["code"] == int(row["name"] == "error") and
                bool(HEX.fullmatch(out["obj"] or "")) == row["name"].startswith("compile-"), "logger exit")
    print("Laboratory", version, len(compiled), "files match Git", revision[:7], "and 4 series verified")


PROJECTS = {
    "zlib": ("zlib-1.3.dfsg+really1.3.1", 34, 5),
    "fmtlib": ("fmtlib-10.1.1+ds1", 2, 0),
    "ninja-build": ("ninja-build-1.12.1", 29, 1),
}


def project_runs(folder, kind, config, candidates, rounds=6):
    series = read(folder/"measurements"/f"{kind}-{config}.json")
    info = (folder/"build/build-info").read_text().splitlines()
    labels = ["Debian", *candidates] if kind == "core" else [
        "Debian", "igcc-compiler", "igcc-core", "igcc-empty", "igcc-warm"]
    require(series["machine"] == "aarch64" and series["cpus"] == 4 and
            series["versions"]["installed_igcc"] == info and
            series["versions"]["gcc"] == "gcc (Debian 14.2.0-19) 14.2.0", "compiler and host")
    require(series["candidate_sha256"] == candidates, "binary provenance")
    require(len(series["trials"]) == len(PROJECTS), "project count")
    for (key, (src, count, links)), row in zip(PROJECTS.items(), series["trials"]):
        require(row["config"] == config and row["sources"] == src and row["ninja_jobs"] == 4,
                "configuration "+key)
        require(row["name"] == ("core " if kind == "core" else "rebuild ")+key and
                row["warmup"] is True and row["rounds"] == rounds, key+" recipe")
        schedule(row, labels, rounds)
        if kind == "core":
            hashes = row["object_hashes"]
            # Older timing files include two untouched IPO configure probes.
            files = {n for n in hashes if not n.startswith("CMakeFiles/_CMakeLTOTest-")}
            require(len(files) == count and all(HEX.fullmatch(h) for h in hashes.values()), "objects "+key)
            require(all(n.endswith(".o") and n.startswith("CMakeFiles/") for n in files), "object paths")
            if key == "ninja-build" and config == "Release":
                expected = {n: hashlib.sha256(n.encode()).hexdigest()[:16] for n in files}
                require(row["lto_seeds"] == expected and len(set(expected.values())) == count, "LTO seeds")
                outputs = row["linker_outputs"]
                require(set(outputs) == set(labels) and all(
                    len(values) == rounds+1 and all(HEX.fullmatch(h) for h in values)
                    for values in outputs.values()), "LTO links")
            else:
                require("lto_seeds" not in row and "linker_outputs" not in row, "unexpected seeds")
            continue
        stats = row["hot_stats"]
        require(int(stats["cache_miss"]) == count and int(stats["direct_cache_hit"]) == count*rounds
                and int(stats["preprocessed_cache_hit"]) == 0, "ccache totals "+key)
        controls = row["control_traces"]
        require(set(controls) == {"compiler", "core"}, "controls")
        require(controls["compiler"]["commands_sha256"] == controls["core"]["commands_sha256"],
                "control commands")
        for label, trace in controls.items():
            require(trace["invocations"] == count+links and HEX.fullmatch(trace["commands_sha256"]),
                    "invocations")
            driver = "gcc" if key == "zlib" else "g++"
            prefix = f"igcc: driver=/usr/bin/{driver}-14 frontend=/usr/libexec/igcc/14 cache=off pipe="
            pipe = "added" if label == "core" and config != "Release" else "gcc"
            decisions = {prefix+pipe+" linker=none": count}
            if links:
                decisions[prefix+"gcc linker=gcc"] = links
            require(trace["decisions"] == decisions, "unexpected driver decisions "+key)
    print(kind, config, "3 projects, 65 compiled objects per pass, balanced", rounds, "rounds")
    return series["trials"]
