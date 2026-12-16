#!/usr/bin/env python3
"""Collect one counts.patch record per C++ source, never benchmark that binary."""
from argparse import ArgumentParser
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent/"scopes"))
from corpus import select

FIELDS = ("entries keys zero visits nulls vectors elements canonical aliases constructors "
          "discarded discard_depth expr compares other_template same_args constrained equal "
          "resolves changed changed_code").split()


def require(condition, message):
    if not condition:
        raise ValueError(message)


def parse(stderr):
    prefix = "igcc-template-v1 "
    lines = [line[len(prefix):] for line in stderr.splitlines() if line.startswith(prefix)]
    require(len(lines) == 1, "expected one template record per cc1plus process")
    tokens = lines[0].split()
    data = dict(item.split("=") for item in tokens)
    require(len(tokens) == len(data) and set(data) == {*FIELDS, "sizes"}, "wrong counter fields")
    widths = [int(x) for x in data.pop("sizes").split(",")]
    require(len(widths) == 3 and min(widths) > 0, "unexpected scalar widths")
    counts = {k: int(v) for k, v in data.items()}
    c = counts
    require(min(c.values()) >= 0, "negative counter")
    require(c["keys"] == c["entries"] + c["aliases"] and c["zero"] <= c["entries"], "key accounting")
    require(c["resolves"] >= c["changed"] >= c["changed_code"], "typename resolution accounting")
    require(c["visits"] >= max(c["keys"], c["elements"], c["discarded"]), "missing visits")
    require(c["discard_depth"] == 0 and c["discarded"] >= c["constructors"], "unbalanced recursion")
    require(c["visits"] >= sum(c[k] for k in ("nulls", "vectors", "canonical", "aliases",
                                                "constructors", "expr")), "overlapping nodes")
    require(c["compares"] >= c["other_template"]+max(c["same_args"], c["equal"], c["constrained"]),
            "impossible comparison counts")
    sites = (c["keys"], c["visits"]-c["nulls"], c["canonical"])
    return dict(counts, sizes=widths, four_byte_calls=sum(n for n, width in zip(sites, widths) if width == 4))


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def tables(stderr):
    rows = re.findall(r"^(decl|type)_specializations: size (\d+), (\d+) elements, ([\d.]+) collisions$",
                      stderr, re.MULTILINE)
    require(len(rows) == 2 and {r[0] for r in rows} == {"decl", "type"}, "missing -fstats tables")
    return {k: dict(slots=int(n), live=int(used), extra_probes_per_search=float(probes))
            for k, n, used, probes in rows}


def run(top, directory):
    binary = (directory/"cc1plus").resolve(strict=True)
    result = dict(cc1plus=digest(binary), patch=digest(HERE/"counts.patch"), units=[])
    with tempfile.TemporaryDirectory(prefix="igcc-pt-count-") as tmp:
        env = {"PATH": "/usr/bin:/bin", "LC_ALL": "C", "SOURCE_DATE_EPOCH": "1760000000",
               "IGCC_TEMPLATE_COUNTS": "1", "COMPILER_PATH": str(binary.parent), "HOME": tmp,
               "TMPDIR": tmp, "CCACHE_DISABLE": "1"}
        driver = "/usr/bin/g++-14"
        found = subprocess.check_output([driver, "-print-prog-name=cc1plus"], text=True, env=env, cwd=tmp)
        require(binary.samefile(found.strip()), "wrong compiler frontend")
        units = select(top, Path(tmp), qt=True, cases=["project"])
        for unit in units:
            command = [driver, *unit.flags, "-H", "-fstats", "-fsyntax-only", unit.source]
            p = subprocess.run(command, cwd=tmp, env=env, capture_output=True, text=True, timeout=180)
            if p.returncode:
                raise RuntimeError(p.stderr[-1600:])
            require(not any(s.startswith("! ") for s in p.stderr.splitlines()), "PCH detected")
            counts = parse(p.stderr)
            result["units"].append(dict(name=unit.name, source=digest(unit.source), counts=counts,
                                        tables=tables(p.stderr)))
            print(unit.name, counts["four_byte_calls"], "word calls,", counts["constructors"],
                  "constructors,", counts["discarded"], "discarded visits", file=sys.stderr)
    return result


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("top", type=Path)
    parser.add_argument("compiler", type=Path, help="directory containing instrumented cc1plus")
    options = parser.parse_args()
    print(json.dumps(run(options.top.resolve(), options.compiler), indent=2))
