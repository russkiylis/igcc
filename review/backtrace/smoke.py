#!/usr/bin/env python3
"""Verify named frames on one expected GCC 14 ICE. A successful compile fails this test."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import tempfile


SOURCE = "vt-88982.C"
SHA256 = "a4e2409d23f397d94225df74ff9a3c6085883ed5eb8df0a841d27982db94e110"
SITE = SOURCE + ":15:27: internal compiler error: in tsubst_pack_expansion, at cp/pt.cc:13687"
FLAGS = ["-std=gnu++20", "-O0", "-frandom-seed=igcc", "-fdiagnostics-color=never",
         "-fmax-errors=5", "-c", SOURCE, "-o", "test.o"]
ENV = dict(PATH="/usr/bin:/bin", LC_ALL="C", SOURCE_DATE_EPOCH="1760000000",
           IGCC_CACHE="0", CCACHE_DISABLE="1", IGCC_PIPE="0", IGCC_LD="system")
STOCK = "/usr/bin/g++-14"
INSTALLED = Path("/usr/libexec/igcc/14/cc1plus")
TEMPLATES = {"tsubst_pack_expansion", "lookup_template_class", "finish_template_type",
             "coerce_template_parms"}
FRAME = re.compile(r"(?m)^0x([0-9a-fA-F]+) ([a-zA-Z_]\w*)\([^\n]*\)[^\n]*\n\t[^\n]+:\d+$")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def check_source(data):
    require(hashlib.sha256(data).hexdigest() == SHA256 and
            b'dg-ice "tsubst_pack_expansion"' in data, "expected unmodified GCC 14 " + SOURCE)


def frames(stderr):
    # gcc/diagnostic.cc bt_callback prints the address, function and a second
    # line for the file and line number. Stripping can leave the latter as ???:0.
    body = stderr.partition("\nPlease submit a full bug report")[0]
    return [(int(pc, 16), name) for pc, name in FRAME.findall(body) if int(pc, 16)]


def check_case(result):
    require(result["exit"] == 1 and not result["object_created"] and not result["stdout"],
            "expected compiler exit 1, no object and empty stdout")
    text = result["stderr"]
    require(text.startswith(SITE + "\n") and text.count("internal compiler error") == 1,
            "expected the original ICE at " + SITE)
    chain = frames(text)
    names = {name for _, name in chain}
    require(len({pc for pc, _ in chain}) >= 2 and len(names) >= 2 and names & TEMPLATES,
            "need distinct named frames including a C++ template frame")
    require("Please include the complete backtrace with any bug report." in text.splitlines(),
            "missing backtrace notice")


def errors_for(reference, trial, staged, require_bolt):
    errors = []
    for label, case in (("reference", reference), ("candidate", trial)):
        try:
            check_case(case)
        except ValueError as error:
            errors.append(label + ": " + str(error))
    if trial["cc1plus_sha256"] == reference["cc1plus_sha256"]:
        errors.append("candidate is a copy of the system compiler")
    if not staged and not trial["stripped"]:
        errors.append("installed cc1plus still has .symtab")
    if require_bolt and not trial["bolt"]:
        errors.append("candidate has no BOLT note")
    return errors


def run_case(directory, driver, frontend, override=False):
    env = ENV | {"TMPDIR": str(directory)}
    if override:
        env["COMPILER_PATH"] = str(frontend.parent)

    def output(*args):
        return subprocess.check_output(args, cwd=directory, env=env, text=True, timeout=45)

    selected = Path(output(driver, "-print-prog-name=cc1plus").strip())
    require(selected.is_absolute() and selected.samefile(frontend), "unexpected frontend for " + driver)
    plan = subprocess.run([driver, "-###", *FLAGS], cwd=directory, env=env, text=True,
                          capture_output=True, check=True, timeout=45)
    require(re.search(r'(?m)^\s*"?' + re.escape(str(selected)) + r'"?\s', plan.stderr),
            "driver would use another frontend for this input")
    sections = output("readelf", "-SW", str(frontend)).split()
    with frontend.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    obj = directory/"test.o"
    obj.unlink(missing_ok=True)
    result = subprocess.run([driver, *FLAGS], cwd=directory, env=env, text=True,
                            capture_output=True, timeout=45)
    return dict(cc1plus_sha256=digest, bolt=".note.bolt_info" in sections,
                stripped=".symtab" not in sections, exit=result.returncode,
                object_created=obj.exists(), stdout=result.stdout, stderr=result.stderr,
                named_frames=[name for _, name in frames(result.stderr)])


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("source", type=Path, help="path to gcc/testsuite/g++.dg/cpp0x/vt-88982.C")
    p.add_argument("--cc1plus", type=Path, help="preview a staged cc1plus instead of installed ig++")
    p.add_argument("--require-bolt", action="store_true", help="require the .note.bolt_info section")
    args = p.parse_args()
    data = args.source.read_bytes()
    check_source(data)
    target = subprocess.check_output([STOCK, "-dumpmachine"], env=ENV, text=True, timeout=15).strip()
    require(target in ("x86_64-linux-gnu", "aarch64-linux-gnu"), "unexpected Debian target")
    system = Path("/usr/libexec/gcc")/target/"14/cc1plus"
    candidate = args.cc1plus.absolute() if args.cc1plus else INSTALLED
    require(candidate.name == "cc1plus" and not candidate.samefile(system),
            "expected a separate igcc cc1plus")
    with tempfile.TemporaryDirectory(prefix="igcc-ice-") as tmp:
        directory = Path(tmp)
        (directory/SOURCE).write_bytes(data)
        reference = run_case(directory, STOCK, system)
        trial = run_case(directory, STOCK if args.cc1plus else "/usr/bin/ig++", candidate,
                         override=bool(args.cc1plus))
    report = dict(test="known-dg-ice-backtrace", target=target, source_sha256=SHA256, flags=FLAGS,
                  route="staged" if args.cc1plus else "installed", require_bolt=args.require_bolt,
                  reference=reference, candidate=trial)
    errors = errors_for(reference, trial, bool(args.cc1plus), args.require_bolt)
    print(json.dumps(report | {"errors": errors, "diagnostics_passed": not errors}, indent=2))
    if errors:
        raise SystemExit("\n".join(errors))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, subprocess.SubprocessError) as exc:
        raise SystemExit(str(exc))
