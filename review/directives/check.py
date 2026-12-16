#!/usr/bin/env python3
"""Check the GCC 14 directives-only stream and recompile the exact bytes as C++20."""
from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
from cases import MARK, cases

HERE = Path(__file__).resolve().parent
DRIVER = "/usr/bin/g++-14"
FLAGS = ["-std=c++20", "-nostdinc", "-fdiagnostics-plain-output"]
COMMANDS = {
    "syntax": ["-fsyntax-only", "test.cc"],
    "ordinary": ["-E", "-P", "test.cc"],
    "directives": ["-E", "-P", "-fdirectives-only", "test.cc"],
    "replay": ["-fpreprocessed", "-fdirectives-only", "-fsyntax-only", "stage.ii"],
}


def digest(data):
    return sha256(data).hexdigest()


def compiler(tmp, folder):
    env = dict(PATH="/usr/bin:/bin", HOME=str(tmp), TMPDIR=str(tmp), LC_ALL="C",
               SOURCE_DATE_EPOCH="1760000000", CCACHE_DISABLE="1")
    if folder:
        env["COMPILER_PATH"] = str(folder.resolve(strict=True))

    def query(flag):
        return subprocess.check_output([DRIVER, flag], cwd=tmp, env=env, text=True).strip()

    frontend = Path(query("-print-prog-name=cc1plus"))
    if folder and not frontend.samefile(folder / "cc1plus"):
        raise ValueError(f"Expected cc1plus in {folder}, got {frontend}")
    return env, dict(cc1plus=digest(frontend.read_bytes()), target=query("-dumpmachine"),
                     version=query("-dumpfullversion"))


def exercise(case, tmp, env, flags=FLAGS, commands=COMMANDS):
    case.write(tmp)
    row = {}
    for name, command in commands.items():
        if name == "replay" and row["directives"]["code"] != 0:
            continue
        result = subprocess.run([DRIVER, *flags, *command], cwd=tmp, env=env, timeout=30,
                                capture_output=True)
        raw = result.stdout
        row[name] = dict(code=result.returncode, stdout=digest(raw),
                         stderr=result.stderr.decode("ascii"))
        if name == "directives":
            # -P hides line markers, but GCC still emits built-in definitions.
            # Discard them for the byte comparison only. Replay the entire file.
            mark = raw.find(MARK)
            row[name]["body"] = raw[mark:].decode("ascii") if mark >= 0 else None
            if result.returncode == 0:
                (tmp / "stage.ii").write_bytes(raw)
    return row


def validate(report):
    issues = []

    def expect(good, *details):
        if not good:
            issues.append(" ".join(map(str, details)))

    before, after = report["before"], report["after"]
    expect(report["driver"] == DRIVER and report["flags"] == FLAGS
           and report["commands"] == COMMANDS, "Unexpected commands")
    expect(before["cc1plus"] != after["cc1plus"], "Identical cc1plus binaries")
    for key in ("target", "version"):
        expect(before[key] == after[key], "Mismatched", key)
    inputs = list(cases())
    expect(len(inputs) == len({case.name for case in inputs}), "Duplicate case names")
    expect(set(report["rows"]) == {case.name for case in inputs}, "Unexpected case list")
    for case in inputs:
        row = report["rows"][case.name]
        expect(row["kind"] == case.kind and row["source"] == digest(case.source)
               and row["header"] == digest(case.header), case.name, "input changed")
        for step in ("syntax", "ordinary"):
            expect(row["before"][step] == row["after"][step], case.name, step, "changed")
        if case.kind in {"invalid", "ok", "extra-cr"}:
            expect(row["before"] == row["after"], case.name, "unexpected differential")
        for version in ("before", "after"):
            info = row[version]
            label = f"{case.name} {version}"
            for step, item in info.items():
                expect(item["code"] in (0, 1) and "internal compiler error" not in item["stderr"],
                       label, step, "abnormal termination")
            invalid = case.kind == "invalid"
            for step in ("syntax", "ordinary"):
                expect(info[step]["code"] == int(invalid), label, step, "status")
                expect(bool(info[step]["stderr"]) == invalid, label, step, "diagnostic")
            predicted = case.predicted(version)
            result = info["directives"]
            expect(result["code"] == int(predicted is None), label, "directives exit", result["code"])
            if predicted is None:
                diagnosis = {"error-cr": "#error INSIDE_LITERAL", "outside": "#error OUTSIDE_LITERAL",
                             "overlong": "raw string delimiter longer than 16 characters"}
                expected = diagnosis.get(case.name, "unterminated literal")
                expect("error: " + expected in result["stderr"], label, "wrong diagnostic")
                expect("replay" not in info, label, "replayed rejected input")
                continue
            expect(result["body"] == predicted.decode("ascii"), label, "wrong output bytes")
            expect(not result["stderr"], label, "unexpected diagnostic")
            lost = case.kind == "lost" and version == "before"
            replay = info.get("replay", {})
            expect(replay.get("code") == int(lost), label, "replay exit", replay.get("code"))
            if lost:
                expect("raw text changed" in replay.get("stderr", ""), label, "missing static assertion")
            else:
                expect(not replay.get("stderr"), label, "unexpected replay diagnostic")
    return issues


def run(tmp, base, candidate):
    report = dict(driver=DRIVER, driver_sha256=digest(Path(DRIVER).read_bytes()),
                  flags=FLAGS, commands=COMMANDS, rows={})
    environments = {}
    for version, folder in (("before", base), ("after", candidate)):
        environments[version], report[version] = compiler(tmp, folder)
    for case in cases():
        work = tmp / case.name
        work.mkdir()
        row = dict(kind=case.kind, source=digest(case.source), header=digest(case.header))
        for version, env in environments.items():
            row[version] = exercise(case, work, env)
        report["rows"][case.name] = row
    return report


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("candidate", type=Path, help="directory of the modified cc1plus")
    parser.add_argument("--base", type=Path, help="control directory, defaults to system GCC 14")
    parser.add_argument("--output", type=Path, required=True, help="save JSON even on failed checks")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="igcc-directives-") as directory:
        result = run(Path(directory), args.base, args.candidate)
    issues = validate(result)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2) + "\n", encoding="ascii")
    print(len(result["rows"]), "inputs", dict(Counter(x["kind"] for x in result["rows"].values())))
    for item in issues[:15]:
        print(item, file=sys.stderr)
    if issues:
        raise SystemExit(f"{len(issues)} failed checks, see {args.output}")
    print("All checks passed, including two known terminal CR duplications")
