#!/usr/bin/env python3
"""Test the separate terminal CR experiment after raw-end.patch, with and without line markers."""
from argparse import ArgumentParser
from dataclasses import dataclass
import json
from pathlib import Path
import sys
import tempfile

sys.dont_write_bytecode = True
from cases import Case, cases, EOL, INCLUDE, MAIN, MARK
from check import COMMANDS, FLAGS, compiler, digest, exercise, run

MARKED = {"directives": ["-E", "-fdirectives-only", "test.cc"], "replay": COMMANDS["replay"]}


@dataclass(frozen=True)
class Edge(Case):
    splice: bool = False
    flags: tuple = ()


def edges():
    # A one-line header replaces exactly one #include. Relative __LINE__ is
    # insensitive to the number of built-ins emitted by -fdirectives-only.
    for eol_name, end in {**EOL, "none": b"", "empty-cr": b"\r"}.items():
        header = (b"" if eol_name == "empty-cr" else b"const int v = 0;") + end
        for tail, blank in {"none": b"", **EOL, "space": b" \n"}.items():
            source = (MARK + b"constexpr int first = __LINE__;\n" + INCLUDE + blank
                      + b"static_assert(__LINE__ - first == " + (b"3" if blank else b"2")
                      + b', "line drift");\n' + MAIN + b"\n")
            shift = end == b"\r" and blank != b"\n"
            yield Edge(f"line-{eol_name}-{tail}", "shift" if shift else "stable", source, header)
    # The declaration following an escaped comment must remain in the program.
    source = (MARK + INCLUDE + b"constexpr int survived = 1;\n"
              + b'static_assert(survived == 1, "lost declaration");\n' + MAIN + b"\n")
    for name, tail, splice, flags in (
            ("plain", b"", False, ()), ("backslash", b"\\", True, ()),
            ("space", b"\\ ", True, ()), ("tabs", b"\\\t ", True, ()),
            ("formfeed", b"\\\f", True, ()), ("vertical", b"\\\v", True, ()),
            ("tri-on", b"??/", True, ("-trigraphs",)), ("tri-off", b"??/", False, ()),
            ("not-last", b"\\x ", False, ())):
        yield Edge("comment-" + name, "comment", source, b"// tail" + tail + b"\r", splice, flags)
    # These two pre-existing failures have no terminal CR, so the CR patch
    # must not change them. An escaped line comment eats a parent declaration.
    for name in ("lf", "crlf"):
        yield Edge("other-" + name, "known-splice", source, b"// tail\\" + EOL[name])


def body(case, version):
    if case.header.endswith(b"\r"):
        suffix = b"\r" if version == "before" else (b"\n\n" if getattr(case, "splice", False) else b"\n")
        return case.source.replace(INCLUDE, case.header + suffix)
    if case.name == "terminal-cr" and version == "after":
        return case.expected()
    return case.predicted("after")


def marked_body(case, expected):
    prefix, _, suffix = case.source.partition(INCLUDE)
    header = expected[len(prefix):-len(suffix)]
    line = prefix.count(b"\n") + 2
    return (prefix + b'# 1 "literal.inc" 1\n' + header
            + b'# %d "test.cc" 2\n' % line + suffix)


def validate(report):
    issues = []

    def expect(ok, *details):
        if not ok:
            issues.append(" ".join(map(str, details)))

    expect(report["commands"] == COMMANDS and report["marked_commands"] == MARKED
           and report["flags"] == FLAGS, "Unexpected commands")
    expect(report["before"]["cc1plus"] != report["after"]["cc1plus"], "Identical compilers")
    for key in ("target", "version"):
        expect(report["before"][key] == report["after"][key], "Mismatched", key)
    inputs = [*cases(), *edges()]
    expect(len(report["rows"]) == len(inputs), "Wrong input count")
    for case in inputs:
        row = report["rows"][case.name]
        if isinstance(case, Edge):
            expect(row["extra_flags"] == list(case.flags), case.name, "wrong extra flags")
        expect(row["kind"] == case.kind and row["source"] == digest(case.source)
               and row["header"] == digest(case.header), case.name, "wrong input")
        for step in ("syntax", "ordinary"):
            expect(row["before"][step] == row["after"][step], case.name, step, "changed")
            expect(row["before"][step]["code"] == int(case.kind == "invalid"), case.name, step)
        for marked in (False, True) if isinstance(case, Edge) else (False,):
            modes = row["marked"] if marked else row
            if not (case.header or case.source).endswith(b"\r"):
                expect(modes["before"] == modes["after"], case.name, "changed unrelated output")
            for version in ("before", "after"):
                info = modes[version]
                label = f"{case.name} {version} {'marked' if marked else 'plain'}"
                result = info["directives"]
                expected = body(case, version)
                expect(result["code"] == int(expected is None), label, "directives", result["code"])
                if expected is None:
                    expect("error:" in result["stderr"] and "replay" not in info, label, "diagnostic")
                    continue
                if marked:
                    expected = marked_body(case, expected)
                expect(result["body"] == expected.decode("ascii"), label, "output bytes")
                expect(not result["stderr"], label, "unexpected diagnostic")
                lost = case.kind == "known-splice" and not marked
                shifted = case.kind == "shift" and not marked and version == "before"
                replay = info.get("replay", {})
                expect(replay.get("code") == int(lost or shifted), label, "replay", replay.get("code"))
                if lost or shifted:
                    msg = "survived" if lost else "line drift"
                    expect(msg in replay.get("stderr", ""), label, "wrong diagnostic")
    return issues


def execute(tmp, base, candidate):
    report = run(tmp, base, candidate)
    report["marked_commands"] = MARKED
    env = {key: compiler(tmp, folder)[0] for key, folder in (("before", base), ("after", candidate))}
    for case in edges():
        work = tmp / case.name
        work.mkdir()
        row = dict(kind=case.kind, source=digest(case.source), header=digest(case.header),
                   extra_flags=list(case.flags), marked={})
        for version, environment in env.items():
            flags = [*FLAGS, *case.flags]
            row[version] = exercise(case, work, environment, flags)
            row["marked"][version] = exercise(case, work, environment, flags, MARKED)
        report["rows"][case.name] = row
    return report


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("candidate", type=Path, help="directory containing cc1plus with both patches")
    parser.add_argument("--base", type=Path, required=True, help="cc1plus directory with raw-end.patch")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="igcc-terminal-") as directory:
        result = execute(Path(directory), args.base, args.candidate)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2) + "\n", encoding="ascii")
    issues = validate(result)
    print(len(result["rows"]), "inputs,", len(list(edges())), "also with line markers")
    for item in issues[:15]:
        print(item, file=sys.stderr)
    if issues:
        raise SystemExit(f"{len(issues)} unexpected results, see {args.output}")
    print("All checks passed, including two unresolved LF and CRLF splice cases")
