#!/usr/bin/env python3
"""Run unchanged walker bodies from a checksum-verified local GCC source archive."""
import argparse
from contextlib import redirect_stdout
import hashlib
import io
import os
from pathlib import Path
import re
import subprocess
import tarfile
import tempfile

import build
import count
import report

HERE = build.HERE
ROOT = HERE.parents[1]
HEADERS = {
    "gcc/coretypes.h": ("e2a69668a90373a7ee4d5969261fca55272ecf1ad3e97690e493ed3587afde01",
                        [(419, 425)]),
    "gcc/tree.h": ("47e35b677c76e8106a7817bbbcb306c512f5b32a3860bd948f8b80dc26d9b00a",
                   [(685, 688), (700, 701)]),
    "gcc/cp/cp-tree.h": ("9c0350665582dfbb4c88f0be5ba15f761d9cc9be1793e368874a03092973d6a7",
                         [(2259, 2259), (2285, 2286), (2293, 2296), (2344, 2345),
                          (3788, 3792), (8140, 8141)]),
}


def section(working, original, first, last):
    # Cut at exact lines following the patchable part, not at post-patch offsets.
    initial = "".join(original[:first-1])
    final = "".join(original[last:])
    if not working.startswith(initial) or not working.endswith(final):
        raise ValueError("Unexpected patch outside selected interval")
    return working[len(initial):-len(final)]


def render(parts):
    template = (HERE/"harness.cc.in").read_text()
    code = re.sub(r"/\*.*?\*/", "", parts, flags=re.S)
    codes = sorted(set(re.findall(r"(?:case\s+|==\s*)([A-Z][A-Z_0-9]+)\b", code))
                   | {"VOID_TYPE", "NULLPTR_TYPE"})
    codes = [c for c in codes if not c.startswith("VISIBILITY_")]
    types = [c for c in codes if c.endswith("_TYPE") or c in (
        "TEMPLATE_TYPE_PARM", "TEMPLATE_TEMPLATE_PARM", "BOUND_TEMPLATE_TEMPLATE_PARM",
        "TYPE_PACK_EXPANSION", "TYPE_ARGUMENT_PACK")]
    specified = set(re.findall(r"#define (\w+)", template + "\n" + code))
    macros = sorted(set(re.findall(r"\b([A-Z_0-9]+) \(", code)) - specified - {"NODE"})
    fields = "\n".join(f"#define {name}(n) ((n)->fields[{i}])" for i, name in enumerate(macros))
    return (template.replace("@CODES@", ",".join(codes))
            .replace("@TYPES@", " || ".join("TREE_CODE(n)=="+t for t in types))
            .replace("@ACCESSORS@", fields).replace("@FIELDS@", str(len(macros)))
            .replace("@GCC@", parts))


def sources(original, tmp, variant):
    for name, lines in original.items():
        dest = tmp/name
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text("".join(lines))
    if variant:
        subprocess.run(["patch", "-p1", "-F", "0", "-i", HERE/(variant+".patch")],
                       cwd=tmp, check=True, capture_output=True)
    def extract(name, a, b):
        return section((tmp/name).read_text(), original[name], a, b)
    pt = "gcc/cp/pt.cc"
    # Keep all three walkers and all C++ switch arms. Only replace GCC's data layout.
    generic = extract("gcc/tree.cc", 11349, 11730)
    language = extract("gcc/cp/tree.cc", 5511, 5763)
    orig = original[pt]
    prologue = "".join(orig[53:54]+orig[167:169])
    # The counters also touch another user of find_parameter_packs_r between these functions.
    patched = extract(pt, 3853, 10870)
    packs, rest = patched.split("".join(orig[4136:4146]))
    _, parms = rest.split("".join(orig[10603:10613]))
    vis = extract("gcc/cp/decl2.cc", 2646, 2771)
    cls = "gcc/cp/class.cc"
    tags = extract(cls, 1771, 1967).split("".join(original[cls][1819:1825]))[0]
    macros = "".join("".join(original[name][a-1:b]) for name, (_, ranges) in HEADERS.items()
                     for a, b in ranges)
    return "\n".join((macros, generic, language, prologue, packs, parms, vis, tags))


def execute(tmp, code, *, counters=False, vis=False, must_fail=False, sanitized=False,
            differential=False):
    source, binary = tmp/"case.cc", tmp/"case"
    source.write_text(render(code))
    env = os.environ | {"TMPDIR": str(tmp), "IGCC_WALK_COUNTS": "1", "IGCC_VIS_COUNTS": "1"}
    flags = ["-DVIS_COUNTS"] if vis else []
    if differential:
        flags += ["-DVIS_DIFFERENTIAL"]
    if sanitized:
        env["ASAN_OPTIONS"] = "detect_leaks=0"
        flags += ["-fsanitize=address,undefined", "-fno-sanitize-recover=undefined"]
    subprocess.run([os.getenv("CXX", "c++"), "-std=c++17", "-O1", *flags, source, "-o", binary],
                   cwd=tmp, env=env, check=True)
    p = subprocess.run([binary], env=env, cwd=tmp, capture_output=True)
    if must_fail:
        assert p.returncode == 77 and b"failed" in p.stderr
        return
    match = re.fullmatch(rb"walk checks passed (\d+)\n", p.stdout)
    assert p.returncode == 0 and match, p
    if differential:
        assert p.stderr == b"differential accepted=55566 rejected=49914\n", p.stderr
        print(p.stderr.decode().strip())
    empty = int(match[1])
    if vis:
        probe = count.parse_vis(p.stderr)
        v = probe["visibility"]
        assert v["mismatches"] == 0 and v["eligible"] > 0 and v["saved"] > v["eligible"]
        assert min(v["anonymous"], v["restricted"], v["indirect"], v["aliases"]) > 0
        assert probe["abi"]["find_roots"] == probe["abi"]["mark_roots"] == 2
    if counters:
        counts = count.parse(p.stderr)
        assert counts["cpp"]["duplicates"] > 0 and counts["cpp"]["mode2"] > 0
        assert counts["packs"]["empty"] > 0 and counts["sets"]["found"] > 0
        assert counts["parms"]["stops"] > 0
        doc = dict(driver="a"*64, base="040", original="b"*64, frontend="c"*64,
                   patch=build.sha(HERE/"counts.patch"), units=[
                       dict(name="channel", source="d"*64, mode="syntax", counts=counts)])
        with redirect_stdout(io.StringIO()) as output:
            report.summarize(doc)
        assert "eligible=" in output.getvalue()
        lines = p.stderr.splitlines(keepends=True)
        for broken in [b"".join(lines[:-1]), p.stderr+lines[0], p.stderr+b"! sample.gch\n",
                       re.sub(rb"calls=\d+", b"calls=999999", p.stderr, count=1)]:
            try:
                count.parse(broken)
            except ValueError:
                continue
            raise AssertionError("Accepted broken counts")
        return empty, sum(counts["sets"][k] for k in ("null_contexts", "null_ids", "null_exceptions"))
    return empty


def adapter(tmp):
    args = ["clang++-19", "-Wl,--emit-relocs,--threads=8,--thinlto-jobs=4,--thinlto-cache-dir=/orig"]
    build.redirect(args, tmp/"cache")
    assert args[-1] == "-Wl,--emit-relocs,--threads=1,--thinlto-jobs=1,--thinlto-cache-dir="+str(tmp/"cache")
    for n in range(1, 5):
        for original in ("", ",--threads=32", ",--thinlto-jobs=all", ",--threads=8,--thinlto-jobs=4"):
            args = ["clang++-19", "-Wl,--thinlto-cache-dir=/orig"+original]
            build.redirect(args, tmp/"cache", jobs=n)
            values = [word for arg in args[1:] for word in arg.split(",")[1:]]
            assert sorted(values) == sorted([f"--threads={n}", f"--thinlto-jobs={n}",
                                              "--thinlto-cache-dir="+str(tmp/"cache")])
    for jobs in (-1, 0, 5, 1.0, True, "all"):
        try:
            build.redirect(["clang++-19", "-Wl,--thinlto-cache-dir=/orig"], tmp/"cache", jobs)
        except ValueError:
            continue
        raise AssertionError("Accepted invalid LLD worker count")
    compile_args = ["clang++-19", "-c", "tree.cc"]
    build.redirect(compile_args, tmp/"cache", 4)
    assert compile_args == ["clang++-19", "-c", "tree.cc"]
    for name, digest in build.MANIFEST.values():
        manifest = ROOT/"patches"/name
        assert build.sha(manifest) == digest
        private = tmp/name
        recipe = build.load(ROOT, manifest, private)
        assert build.sha(Path(recipe.__file__)) == build.sha(ROOT/"review/scopes/relink.py")
        assert build.sha(private/"patches/gcc14.sha256") == digest


def main(path, sanitize):
    originals = {}
    with tempfile.TemporaryDirectory(dir=HERE) as directory, tarfile.open(path) as tar:
        tmp = Path(directory)
        adapter(tmp)
        files = build.BASE | build.VIS | {k: v[0] for k, v in HEADERS.items()}
        for item, digest in files.items():
            name = item.removeprefix("src/")
            data = tar.extractfile(name).read()
            raw = data.decode().split("\n")
            originals[name] = [s+"\n" for s in raw[:-1]]+[raw[-1]]
            assert hashlib.sha256(data).hexdigest() == digest
        baseline = sources(originals, tmp, "")
        before = execute(tmp, baseline, sanitized=sanitize)
        observed, eligible = execute(tmp, sources(originals, tmp, "counts"), counters=True)
        candidate = sources(originals, tmp, "empty")
        after = execute(tmp, candidate, sanitized=sanitize)
        execute(tmp, sources(originals, tmp, "vis-counts"), vis=True)
        fast_vis = sources(originals, tmp, "visibility")
        execute(tmp, fast_vis, sanitized=sanitize)
        execute(tmp, sources(originals, tmp, "vis2-counts"), vis=True)
        fast_sig = sources(originals, tmp, "visibility2")
        execute(tmp, fast_sig, sanitized=sanitize, differential=True)
        assert before == observed and before-after == eligible > 0
        print(f"Fixture only, empty cp_walk_tree pack inputs {before} -> {after}, eligible {eligible}")
        # Deliberately incorrect shortcuts must trigger their corresponding checks.
        for body, old, new in [
            (baseline, "if (code == TREE_LIST)", "if (false)"),
            (baseline, "pset && pset->add (*tp)", "false"),
            (baseline, "*walk_subtrees_p == 1 && typedef_variant_p", "*walk_subtrees_p && typedef_variant_p"),
            (candidate, "TYPE_P (t) && TYPE_CONTEXT (t)", "false"),
            (fast_vis, "return CLASSTYPE_VISIBILITY (type);", "return VISIBILITY_DEFAULT;"),
            (fast_sig, "simple_type_visibility (TREE_VALUE (arg), false)",
             "simple_type_visibility (TREE_PURPOSE (arg), false)"),
        ]:
            assert old in body
            execute(tmp, body.replace(old, new, 1), must_fail=True)
    print("GCC fragments, counter validation, build adapter and six negative controls passed")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("archive", type=Path, nargs="?", default=ROOT/"build/compiler-review.tar")
    p.add_argument("--sanitize", action="store_true", help="run baseline and candidate with ASan + UBSan")
    args = p.parse_args()
    main(args.archive, args.sanitize)
