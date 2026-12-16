#!/usr/bin/env python3
"""Standalone GCC 14 libcpp comparison on Darwin arm64. Run screen before verify."""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import statistics
import subprocess
import sys
import tempfile
import time

sys.dont_write_bytecode = True
from build import BASE, HERE, VARIANTS
from meter import FIELDS, instrument
sys.path.insert(0, str(HERE.parent/"lexer"))
from check_patch import CONFIG, C, CPP, LEX, MAP, HEADER

CANDIDATES = tuple(n for n in VARIANTS if n != "control")
TRACK = ("0", "1", "2")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def digest(path):
    h = sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def compile_clients(src, root, versions, screen, sanitize, checking, no_maps):
    require((platform.system(), platform.machine()) == ("Darwin", "arm64"), "macOS arm64 only")
    cpp = src/"libcpp"
    checks = {cpp/"macro.cc": BASE, cpp/"lex.cc": LEX, cpp/"line-map.cc": MAP,
              cpp/"include/line-map.h": HEADER}
    for f, expected in checks.items():
        require(digest(f) == expected, "unexpected digest of "+f.name)
    orig = (cpp/"macro.cc").read_bytes()
    staged = root/"libcpp/macro.cc"
    staged.parent.mkdir()
    staged.write_bytes(orig)
    (root/"base.cc").write_bytes(orig)
    patches = {}
    built = list(versions)
    for name in versions[1:]:
        patch = HERE/(name+".patch")
        expected, checksum = VARIANTS[name]
        require(digest(patch) == checksum, "patch hash mismatch "+name)
        cmd = ["patch", "-F0", "-p1", "-i", patch]
        subprocess.run(cmd, cwd=root, check=True, stdout=subprocess.PIPE)
        require(digest(staged) == expected, "unexpected macro.cc after "+name)
        (root/(name+".cc")).write_bytes(staged.read_bytes())
        subprocess.run(cmd+["-R"], cwd=root, check=True, stdout=subprocess.PIPE)
        require(staged.read_bytes() == orig, "patch reversal failed "+name)
        patches[name] = checksum
    if screen:
        (root/"meter.cc").write_text(instrument(orig.decode()))
        built.append("meter")
    config = CONFIG
    if checking:
        config = CONFIG.replace("CHECKING_P 0", "CHECKING_P 1") + "#define ENABLE_ASSERT_CHECKING 1\n"
    (root/"config.h").write_text(config)
    (root/"localedir.h").write_text('#define LOCALEDIR ""\n')
    san = ["-fsanitize=address,undefined", "-fno-omit-frame-pointer"] if sanitize else []
    flags = ["-I.", "-I"+str(src/"include"), "-I"+str(cpp/"include"), "-I"+str(cpp),
             "-O1" if sanitize else "-O2", "-fno-modules", "-Wno-deprecated-declarations",
             "-Wno-format-security", *san, "-c"]
    common = ["lex", *(x for x in CPP.split() if x != "macro")]
    cpp_sources = {n: cpp/(n+".cc") for n in common}
    if no_maps:
        # Simulate the documented NULL return without a multi-gigabyte input.
        name = "line-map"
        source = cpp_sources[name].read_text()
        start = "  location_t start_location\n    = LINEMAPS_MACRO_LOWEST_LOCATION (set) - num_tokens;"
        require(source.count(start) == 1, "macro map injection point changed")
        cpp_sources[name] = root/"line-map.cc"
        cpp_sources[name].write_text(source.replace(start, "  return NULL;\n"+start))
    subprocess.run(["clang", "-std=gnu17", "-DHAVE_CONFIG_H", *flags,
                    *[src/"libiberty"/(n+".c") for n in C.split()]], cwd=root, check=True)
    subprocess.run(["clang++", "-std=gnu++17", *flags, HERE/"probe.cc",
                    *cpp_sources.values(), *[n+".cc" for n in built]],
                   cwd=root, check=True)
    for name in built:
        subprocess.run(["clang++", *san, "-o", name, "probe.o", name+".o",
                        *[n+".o" for n in common+C.split()]], cwd=root, check=True)
    return dict(compiler=subprocess.check_output(["clang++", "--version"], text=True).splitlines()[0],
                arch=platform.machine(), flags=flags[4:], config=digest(root/"config.h"),
                macro={v: digest(root/(v+".cc")) for v in built}, patches=patches,
                line_map=digest(cpp_sources["line-map"]),
                probe=digest(HERE/"probe.cc"), native=digest(Path(__file__)))


def execute(root, name, src, mode, track, lang="cxx17", trace=None):
    cmd = [root/name, src, "trace" if trace else "time", mode, lang, track]
    env = dict(PATH="/usr/bin:/bin", LC_ALL="C", HOME=str(root), TMPDIR=str(root),
               SOURCE_DATE_EPOCH="1760000000", ASAN_OPTIONS="detect_leaks=0:halt_on_error=1",
               UBSAN_OPTIONS="halt_on_error=1:print_stacktrace=1")
    start = time.perf_counter_ns()
    p = subprocess.run(cmd, cwd=root, env=env, stdout=trace or subprocess.PIPE,
                       stderr=subprocess.PIPE, timeout=90)
    elapsed = time.perf_counter_ns() - start
    if p.returncode not in (0, 1) or any(s in p.stderr for s in (b"Sanitizer", b"runtime error:")):
        raise ValueError((src, name, track, p.returncode, p.stderr[:700]))
    if trace:
        return p.returncode, sha256(p.stderr).hexdigest(), len(p.stderr)
    require(p.returncode == 0 and (name == "meter" or not p.stderr), "unexpected diagnostics "+src)
    signature, clock = p.stdout.decode().splitlines()
    require(clock.startswith("cpu_ns="), "unexpected clock output")
    counts = dict(x.split("=") for x in p.stderr.decode().splitlines())
    if name == "meter":
        require(set(counts) == set(FIELDS), "unexpected counter report")
    return signature, [int(clock.split("=")[1]), elapsed], {k: int(v) for k, v in counts.items()}


def summarize(rows, i):
    ratios = [b[i]/a[i] for a, b in rows]
    return dict(median=statistics.median(ratios), quartiles=statistics.quantiles(ratios, method="inclusive"),
                faster=sum(r < 1 for r in ratios),
                control_ns=statistics.median(a[i] for a, _ in rows),
                candidate_ns=statistics.median(b[i] for _, b in rows))


def screen(root, rounds, plain, chosen):
    tests = {"qt": ("qt-directives.ii", "directives", chosen),
             "aa": ("qt-directives.ii", "directives", "base")}
    if plain:
        tests["plain"] = ("qt-plain.ii", "plain", chosen)
    data = {}
    for key, (src, mode, candidate) in tests.items():
        sig, _, _ = execute(root, "base", src, mode, "2")
        require(sig == execute(root, candidate, src, mode, "2")[0], "warmup mismatch")
        data[key] = dict(signature=sig, pairs=[])
    # Alternate both the order within a pair and the starting task in each round.
    for i in range(rounds):
        keys = list(tests)
        k = i % len(keys)
        for key in keys[k:]+keys[:k]:
            src, mode, candidate = tests[key]
            direction = -1 if i % 2 else 1
            order = ("base", candidate)[::direction]
            samples = [execute(root, name, src, mode, "2") for name in order]
            require(all(row[0] == data[key]["signature"] for row in samples), "timing signature changed")
            data[key]["pairs"].append([row[1] for row in samples[::direction]])
    for key, case in data.items():
        src, mode, _ = tests[key]
        case.update(cpu=summarize(case["pairs"], 0), wall=summarize(case["pairs"], 1))
        print(key, case["cpu"], flush=True)
        if key != "aa":
            sig, _, counts = execute(root, "meter", src, mode, "2")
            require(sig == case["signature"], "instrumentation changed signature")
            case["counts"] = counts
    return data


def compare(root, fixtures, plain, versions):
    jobs = [("qt", "qt-directives.ii", "directives", "cxx17", 0)]
    if plain:
        jobs.append(("plain", "qt-plain.ii", "plain", "cxx17", 0))
    for key, text, lang, expected in fixtures:
        src = key+(".c" if lang == "c17" else ".cc")
        (root/src).write_text(text)
        jobs.append((key, src, "source", lang, expected))
    result = {}
    trace = root/"stream.bin"
    for key, src, mode, lang, expected in jobs:
        require(key not in result, "duplicate fixture "+key)
        hashes = {}
        for track in TRACK:
            rows = []
            for name in versions:
                with trace.open("wb") as out:
                    rc, err, n = execute(root, name, src, mode, track, lang, out)
                rows.append(dict(status=rc, trace=digest(trace), bytes=trace.stat().st_size,
                                 diagnostic=err, diagnostic_bytes=n))
            require(all(row == rows[0] for row in rows) and rows[0]["status"] == expected
                    and rows[0]["bytes"] > 0 and (not expected or rows[0]["diagnostic_bytes"] > 0),
                    f"trace mismatch {key} track={track} {rows}")
            hashes[track] = rows[0]
        result[key] = dict(input=digest(root/src), lang=lang, tracks=hashes)
    print(len(result), "inputs x", len(TRACK), "tracking modes x", len(versions), "clients")
    return result


def run(args, root):
    main = root/"qt-directives.ii"
    main.symlink_to(args.qt.resolve(strict=True))
    inputs = {"qt": digest(main)}
    if args.plain:
        plain = root/"qt-plain.ii"
        plain.symlink_to(args.plain.resolve(strict=True))
        inputs["plain"] = digest(plain)
    variants = CANDIDATES if args.variant == "all" else (args.variant,)
    versions = ("base", *variants)
    report = compile_clients(args.src.resolve(strict=True), root, versions, args.action == "screen",
                             args.sanitize, args.checking, args.no_maps)
    report.update(action=args.action, inputs=inputs, sanitized=args.sanitize, checking=args.checking,
                  no_maps=args.no_maps)
    if args.action == "screen":
        report["cases"] = screen(root, args.rounds, args.plain, args.variant)
    else:
        from cases import cases
        report["fixtures"] = digest(HERE/"cases.py")
        report["cases"] = compare(root, cases(), args.plain, versions)
    require(digest(main) == inputs["qt"] and (not args.plain or digest(plain) == inputs["plain"]),
            "input changed during test")
    return report


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("screen", "verify"))
    parser.add_argument("src", type=Path, help="GCC 14 tree with libcpp, libiberty, include")
    parser.add_argument("qt", type=Path, help="Qt replay generated with -E -fdirectives-only -P")
    parser.add_argument("output", type=Path, help="new JSON file")
    parser.add_argument("--plain", type=Path, help="negative control generated with -E -P")
    parser.add_argument("--rounds", type=int, default=24)
    parser.add_argument("--variant", choices=(*CANDIDATES, "all"), default="packed")
    parser.add_argument("--checking", action="store_true", help="enable GCC internal checks for verify")
    parser.add_argument("--no-maps", action="store_true", help="simulate linemap_enter_macro returning NULL")
    parser.add_argument("--sanitize", action="store_true", help="ASan and UBSan for verify")
    args = parser.parse_args()
    if args.output.exists() or args.rounds < 2 or args.rounds % 2:
        parser.error("need a fresh output and an even number of pairs >= 2")
    if args.action != "verify" and (args.sanitize or args.checking or args.no_maps or args.variant == "all"):
        parser.error("screen uses two release clients with ordinary macro maps")
    with tempfile.TemporaryDirectory(dir=args.output.parent, prefix="macro-") as td:
        root = Path(td).resolve()
        os.environ["TMPDIR"] = str(root)
        result = run(args, root)
    with args.output.open("x") as f:
        json.dump(result, f, sort_keys=True, indent=2)
        f.write("\n")
