#!/usr/bin/env python3
"""Regression check for deferred __has_include misses, no external headers required."""
import argparse
from dataclasses import dataclass, field
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
import tempfile


MISSING = "absent-igcc-389.h"
ANGLE, QUOTE = f"<{MISSING}>", f'"{MISSING}"'
MAIN = "int main(void) { return 0; }\n"
MODES = {"syntax": ["-fsyntax-only"], "preprocess": ["-E", "-P"],
         "dependency": ["-M", "-MG", "-MT", "unit.o"]}
LANGS = {"c": ("test.c", "cc1", ["-std=c17"]),
         "cxx": ("test.cc", "cc1plus", ["-std=c++17", "-nostdinc++"])}


def digest(data):
    return sha256(data).hexdigest()


def miss(test, fn="__has_include"):
    return f"#if {fn}({test})\n#error unexpected\n#endif\n"


@dataclass
class Case:
    name: str
    body: str
    before: int = 0       # failing line, 0 if successful
    after: int = 0
    headers: dict = field(default_factory=dict)
    chains: bool = True

    def prepare(self, root):
        root.mkdir()
        for d in ("inc", "inc2", "quotes"):
            (root/d).mkdir()
        for name, text in self.headers.items():
            (root/name).write_text(text)
        for name, _, _ in LANGS.values():
            (root/name).write_text(self.body + MAIN)

    def identity(self):
        return digest(json.dumps([self.body+MAIN, self.headers, self.chains],
                                 sort_keys=True).encode())


def cases():
    for probe, head in (("off", "\n\n\n"), ("angle", miss(ANGLE)), ("quote", miss(QUOTE))):
        for label, header in (("angle", ANGLE), ("quote", QUOTE)):
            yield Case(f"{probe}-{label}", head+f"#include {header}\n",
                       0 if (probe, label) == ("angle", "quote") else 4, 4, chains=False)
    required = f"#include {QUOTE}\n"
    yield Case("extra-quote-chain", miss(ANGLE)+required, 0, 4)
    yield Case("macro", f"#define HEADER {ANGLE}\n"+miss("HEADER")+required, 0, 5)
    yield Case("from-nested", '#include "helper.h"\n'+required, 0, 2,
               {"helper.h": miss(ANGLE)})
    yield Case("from-next", '#include "helper.h"\n'+required, 0, 2,
               {"helper.h": miss(ANGLE, "__has_include_next")})
    yield Case("twice", miss(ANGLE)+required*2, 5, 4)
    yield Case("repeat-probes", miss(ANGLE)+miss(QUOTE)+miss(ANGLE)+required, 10, 10)
    yield Case("probes-only", miss(ANGLE)+miss(QUOTE)+miss(ANGLE))
    yield Case("inactive", miss(ANGLE)+"#if 0\n"+required+"#endif\n")
    check = "#if GOT != 37\n#error wrong_header\n#endif\n"
    for name, directory in (("current", ""), ("iquote", "quotes/")):
        yield Case(name+"-shadows-miss", miss(ANGLE)+required+check,
                   headers={directory+MISSING: "#define GOT 37\n"})
    yield Case("present", f"#if !__has_include({ANGLE})\n#error missing\n#endif\n"+required+check,
               headers={"inc/"+MISSING: "#define GOT 37\n", "inc2/"+MISSING: "#error wrong_order\n"})
    yield Case("include-next", "#include <forward.h>\n"+check,
               headers={"inc/forward.h": "#if !__has_include_next(<forward.h>)\n"
                                         "#error missing_next\n#endif\n#include_next <forward.h>\n",
                        "inc2/forward.h": "#define GOT 37\n"})
    yield Case("undef-guard", '#include <g.h>\n#include "g.h"\n#ifdef GOT\n#error premature\n#endif\n'
               '#undef GUARD\n#include <g.h>\n'+check,
               headers={"inc/g.h": "#ifndef GUARD\n#define GUARD\n#ifdef FIRST\n#define GOT 37\n"
                                    "#endif\n#define FIRST\n#endif\n"})
    yield Case("pragma-alias", '#include <o.h>\n#include "o.h"\n#include <./o.h>\n'+check,
               headers={"inc/o.h": "#pragma once\n#ifdef GOT\n#error repeated\n#endif\n#define GOT 37\n"})


def invoke(cmd, root, env):
    return subprocess.run(cmd, cwd=root, env=env, capture_output=True, timeout=30)


def select(driver, exe, folder, root):
    env = dict(PATH="/usr/bin:/bin", LC_ALL="C", HOME=str(root), TMPDIR=str(root),
               CCACHE_DISABLE="1", IGCC_CACHE="0", IGCC_PIPE="0", IGCC_LD="system",
               SOURCE_DATE_EPOCH="1760000000")
    if folder:
        from measure import frontend_directory
        env["COMPILER_PATH"] = str(frontend_directory(folder))
    def query(flag):
        p = invoke([driver, flag], root, env)
        if p.returncode:
            raise ValueError(f"{driver.name} failed {flag}")
        return p.stdout.decode().strip()
    frontend = Path(query("-print-prog-name="+exe))
    if not frontend.is_absolute() or not frontend.is_file() or (
            folder and not frontend.samefile(folder/exe)):
        raise ValueError("unexpected "+exe)
    return env, dict(driver=driver.name, driver_sha256=digest(driver.read_bytes()),
                     frontend_sha256=digest(frontend.read_bytes()), target=query("-dumpmachine"),
                     version=query("-dumpfullversion"))


def observe(p):
    return dict(code=p.returncode, stdout_sha256=digest(p.stdout), stderr_sha256=digest(p.stderr),
                missing_dep=p.stdout.split().count(MISSING.encode()))


def verify(p, source, mode, line, label):
    dependency = mode == "dependency"
    if p.returncode != int(line > 0 and not dependency):
        raise ValueError(f"{label} unexpected status {p.returncode}")
    if dependency:
        tokens = p.stdout.split()
        if tokens[:2] != [b"unit.o:", source.encode()] or tokens.count(MISSING.encode()) != int(line > 0):
            # A local file with the same spelling is a real dependency in the shadowing test.
            if not (label.startswith("current-shadows-miss ") and
                    tokens == [b"unit.o:", source.encode(), MISSING.encode()]):
                raise ValueError(f"{label} wrong generated dependencies")
    if line and not dependency:
        expected = f"{source}:{line}:10: fatal error: {MISSING}: No such file or directory\n"
        if p.stderr != (expected+"compilation terminated.\n").encode():
            raise ValueError(f"{label} wrong diagnostic at line {line}")
    elif p.stderr:
        raise ValueError(f"{label} unexpected diagnostics")
    if mode == "preprocess" and not line and MAIN.strip().encode() not in p.stdout:
        raise ValueError(f"{label} missing program")


def run(args, root):
    versions = {"before": args.base}
    if args.candidate:
        versions["after"] = args.candidate
    result = dict(schema=1, modes=MODES, tools={}, rows={})
    for lang in args.lang or LANGS:
        source, exe, flags = LANGS[lang]
        driver = (args.cc if lang == "c" else args.cxx).absolute()
        envs, tools = {}, {}
        for version, folder in versions.items():
            envs[version], tools[version] = select(driver, exe, folder, root)
        if "after" in tools:
            if (tools["before"]["frontend_sha256"] == tools["after"]["frontend_sha256"]
                    or any(tools["before"][k] != tools["after"][k] for k in ("version", "target"))):
                raise ValueError("expected distinct frontends for the same GCC version and target")
        result["tools"][lang] = tools
        for case in cases():
            name = lang+"-"+case.name
            folder = root/name
            case.prepare(folder)
            row = dict(input_sha256=case.identity())
            opts = [*flags, "-fdiagnostics-plain-output", "-nostdinc", "-I", "inc"]
            if case.chains:
                opts += ["-iquote", "quotes", "-I", "inc2"]
            for version, env in envs.items():
                row[version] = {}
                line = getattr(case, version)
                for mode, command in MODES.items():
                    p = invoke([driver, *opts, *command, source], folder, env)
                    verify(p, source, mode, line, " ".join((case.name, lang, version, mode)))
                    row[version][mode] = observe(p) | dict(expected_error_line=line if mode != "dependency" else 0)
            if case.before == case.after and "after" in row and row["before"] != row["after"]:
                raise ValueError(name+" control outputs changed")
            result["rows"][name] = row
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidate", type=Path, help="optional directory of modified cc1 and cc1plus")
    parser.add_argument("--base", type=Path, help="optional reference frontend directory")
    parser.add_argument("--cc", type=Path, default=Path("/usr/bin/gcc-14"))
    parser.add_argument("--cxx", type=Path, default=Path("/usr/bin/g++-14"))
    parser.add_argument("--lang", choices=tuple(LANGS), action="append", help="default both")
    parser.add_argument("--output", type=Path, required=True, help="new aggregate JSON report")
    args = parser.parse_args()
    if args.output.exists():
        parser.error("choose a new output file")
    with tempfile.TemporaryDirectory(prefix="igcc-deferred-") as tmp:
        report = run(args, Path(tmp).resolve())
    with args.output.open("x") as out:
        json.dump(report, out, indent=2, sort_keys=True)
        out.write("\n")
    print(len(report["rows"]), "inputs x", len(MODES), "modes,",
          "reference and candidate" if args.candidate else "reference behavior only")
