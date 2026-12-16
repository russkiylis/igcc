#!/usr/bin/env python3
"""Regression tests for the two named closing characters in GCC 14, C++23."""
from argparse import ArgumentParser
from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
PDF = r"\N{POP DIRECTIONAL FORMATTING}"
PDI = r"\N{POP DIRECTIONAL ISOLATE}"
LRE = r"\N{LEFT-TO-RIGHT EMBEDDING}"
LRI = r"\N{LEFT-TO-RIGHT ISOLATE}"


@dataclass(frozen=True)
class Example:
    tag: str
    text: str
    before: int
    after: int


def cases(mode):
    if mode == "unpaired":
        for name, code, close, close_code in (
                ("LEFT-TO-RIGHT EMBEDDING", "202A", PDF, "202C"),
                ("RIGHT-TO-LEFT EMBEDDING", "202B", PDF, "202C"),
                ("LEFT-TO-RIGHT OVERRIDE", "202D", PDF, "202C"),
                ("RIGHT-TO-LEFT OVERRIDE", "202E", PDF, "202C"),
                ("LEFT-TO-RIGHT ISOLATE", "2066", PDI, "2069"),
                ("RIGHT-TO-LEFT ISOLATE", "2067", PDI, "2069"),
                ("FIRST STRONG ISOLATE", "2068", PDI, "2069")):
            opening = "\\N{" + name + "}"
            yield Example("named-" + code, opening + close, 1, 0)
            yield Example("mixed-" + code, "\\u" + code + close, 1, 0)
            yield Example("numeric-" + code, opening + "\\u" + close_code, 0, 0)
        yield Example("nested", LRE + LRI + PDI + PDF, 1, 0)
        yield Example("close-through-embedding", LRI + LRE + PDI, 1, 0)
        yield Example("missing-pdf", LRE, 1, 1)
        yield Example("missing-pdi", LRI, 1, 1)
        yield Example("wrong-pdf", LRI + PDF, 1, 1)
        yield Example("wrong-pdi", LRE + PDI, 1, 1)
        yield Example("escaped-slash", "\\" + PDF + "\\" + PDI, 0, 0)
        yield Example("ordinary-name", r"\N{LATIN SMALL LETTER A}", 0, 0)
    elif mode == "any":
        for prefix in (0, 1, 31, 127, 129):
            for suffix, closing in (("pdf", PDF), ("pdi", PDI)):
                yield Example(f"stray-{suffix}-{prefix}", "x"*prefix + closing, 0, 1)
    elif mode == "invalid":
        # Only lex these incomplete names. Full C++ semantic checking rightly rejects them.
        for suffix, closing in (("pdf", PDF), ("pdi", PDI)):
            for length in range(2, len(closing)):
                yield Example(f"truncated-{suffix}-{length}", closing[:length], 0, 0)
            for i, name in enumerate((closing[:-1]+"X}", closing[:-2]+"}", closing.lower(),
                                      closing.replace("DIRECTIONAL ", "DIRECTIONAL  "))):
                yield Example(f"wrong-name-{suffix}-{i}", name, 0, 0)
    else:
        raise ValueError(mode)


def prepare(tmp, mode):
    rows = list(cases(mode))
    file = tmp / (mode + ".cc")
    lines = [f'constexpr auto x{i} = U"{r.text}";' for i, r in enumerate(rows)]
    file.write_text("\n".join(lines) + "\n", encoding="ascii")
    return file, lines, rows


def validate(mode, version, lines, rows, warnings):
    expected = [i for i, row in enumerate(rows, 1) if getattr(row, version)]
    actual = [w[0] for w in warnings]
    if expected != actual:
        raise ValueError((mode, version, "warning lines", expected, actual))
    if mode == "any":
        for number, start, finish in warnings:
            line = lines[number-1]
            target = (line.index("\\N{") + 1, line.index("}") + 1)
            if (start, finish) != target:
                raise ValueError((mode, version, rows[number-1].tag, target, (start, finish)))
    return dict(cases=len(rows), warnings=warnings)


def native(tmp):
    report = {}
    for mode in ("unpaired", "any", "invalid"):
        file, lines, rows = prepare(tmp, mode)
        data = {}
        for version, name in (("before", "base"), ("after", "bidi")):
            cmd = [tmp/name, file, "5", "0", "0", "unpaired" if mode == "unpaired" else "any"]
            result = subprocess.run(cmd, cwd=tmp, check=True, capture_output=True, text=True, timeout=30)
            warnings = [list(map(int, line.split())) for line in result.stderr.splitlines()]
            data[version] = validate(mode, version, lines, rows, warnings)
            # Raw location_t identifiers can move when a new diagnostic occupies a slot.
            # Compare token text, flags and physical ranges, including both endpoints.
            trace, summary = result.stdout.rstrip("\n").rsplit("\n", 1)
            signature = [summary.split()[0], sha256(trace.encode()).hexdigest()]
            if "signature" in data and signature != data["signature"]:
                raise ValueError((mode, "token signature changed", data["signature"], signature))
            data["signature"] = signature
        report[mode] = data
    return report


def diagnostics(items):
    # GCC can place every subsequent warning of a diagnostic group in children.
    for item in items:
        yield item
        yield from diagnostics(item.get("children", ()))


def warning_ranges(stderr):
    warnings = []
    for item in diagnostics(json.loads(stderr)):
        if item["kind"] != "warning" or item.get("option") != "-Wbidi-chars=":
            raise ValueError(item)
        loc = item["locations"][0]
        caret = loc["caret"]
        warnings.append([caret["line"], loc.get("start", caret)["column"],
                         loc.get("finish", caret)["column"]])
    return warnings


def gcc(tmp, folder, version):
    env = {"LC_ALL": "C", "PATH": "/usr/bin:/bin", "CCACHE_DISABLE": "1"}
    if folder:
        env["COMPILER_PATH"] = str(folder.resolve())
    driver = "/usr/bin/g++-14"
    frontend = Path(subprocess.check_output([driver, "-print-prog-name=cc1plus"], env=env, text=True).strip())
    if folder and not frontend.samefile(folder/"cc1plus"):
        raise ValueError("The requested cc1plus was not resolved")
    report = dict(cc1plus=sha256(frontend.read_bytes()).hexdigest())
    for mode in ("unpaired", "any"):
        file, lines, rows = prepare(tmp, mode)
        args = [driver, "-std=c++23", "-fsyntax-only", f"-Wbidi-chars={mode},ucn",
                "-fdiagnostics-format=json", file.name]
        result = subprocess.run(args, cwd=tmp, env=env, check=True, capture_output=True, timeout=60)
        warnings = warning_ranges(result.stderr)
        report[mode] = validate(mode, version, lines, rows, warnings)
    return report


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("candidate", type=Path, help="directory containing the patched cc1plus")
    p.add_argument("--base", type=Path, help="directory of control cc1plus, default Debian g++-14")
    p.add_argument("--output", type=Path)
    args = p.parse_args()
    with tempfile.TemporaryDirectory(prefix="igcc-bidi-") as directory:
        tmp = Path(directory)
        results = {"before": gcc(tmp, args.base, "before"), "after": gcc(tmp, args.candidate, "after")}
        if results["before"]["cc1plus"] == results["after"]["cc1plus"]:
            raise ValueError("The two compilers are identical")
        report = json.dumps(results, indent=2) + "\n"
        if args.output:
            args.output.write_text(report)
        else:
            print(report, end="")
