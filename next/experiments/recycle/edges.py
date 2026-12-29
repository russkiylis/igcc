#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Check reused libcpp buffers with nesting, large argument lists, invalid pastes and diagnostics."""
from argparse import ArgumentParser
import gzip
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from screen import Job, REFERENCE, compiler, digest, verify_outputs

CASES = {
    "empty": (0, """#define IGNORE(...)
#define ZERO() 0
#define APPLY(F,...) F(__VA_ARGS__)
IGNORE(123)
int x = APPLY(ZERO);
"""),
    "variadic": (0, """#define M(x, ...) int x[] = {1 __VA_OPT__(, __VA_ARGS__)}
#define EXPAND(x, ...) M(x __VA_OPT__(, __VA_ARGS__))
EXPAND(a);
EXPAND(b, 2, 3, 4);
static_assert(sizeof(a)==sizeof(int) && sizeof(b)==4*sizeof(int));
"""),
    "location": (0, """#line 123 "outer.hpp"
#define DEF(v) int here = (v)
#define FILE_NAME __FILE__
DEF(__LINE__);
const char *file = FILE_NAME;
"""),
    "spelling": (0, r"""#define SPELL(a, ...) #a ":" #__VA_ARGS__
#define QUOTE(x) SPELL(x)
const char *x = SPELL("abc",(a,b,c),'\t');
const char *y = QUOTE(__LINE__);
"""),
    "rescan": (0, """#define JOIN_(a,b) a##b
#define JOIN(a,b) JOIN_(a,b)
#define THREE 3
#define NAME(n) JOIN(var,n)
int NAME(THREE) = 1;
int v = var3;
"""),
    "suppress": (0, """#define INDIRECT(x) AGAIN(x)
#define AGAIN(x) INDIRECT(x)
int (INDIRECT)(int);
int x = INDIRECT(42);
"""),
    "paste-error": (1, """#define GLUE(a,b) a##b
#define APPLY(a) GLUE(a, !)
int v = APPLY(7);
"""),
    "arity-error": (1, """#define SUM(a,b) a+b
#define CALL(f) f(1)
int v = CALL(SUM);
"""),
    "unfinished": (1, """#define INNER(...) (__VA_ARGS__)
#define OUTER(x) INNER(x)
int v = OUTER(INNER(1)
"""),
    "cpp-error": (1, """#define USE(x) x
#define TRY(x) USE(x)
int v = TRY(undeclared_in_nested_macro);
"""),
    "warning": (0, """#define A "one"
#define A "two"
const char *message = A;
"""),
}


def cases():
    yield from CASES.items()
    for n in (1, 8, 40, 99, 127, 257, 513, 1024, 2048):
        # Force several distinct extents around the 8 KiB cutoff. Interleave
        # tiny and large expansions rather than keeping allocation size fixed.
        args = ",".join(str(i) for i in range(n))
        seq = [f"MAKE(v{i},{args if i%2 else '1'})\n" for i in range(6)]
        text = "#define MAKE(v,...) int v[] = { __VA_ARGS__ };\n"+"".join(seq)
        yield "tokens-"+str(n), (0, text)
    for n in (1, 8, 32, 64, 128, 256, 512):
        names = ",".join(f"a{i}" for i in range(n))
        args = ",".join(str(i) for i in range(n))
        yield "params-"+str(n), (0, f"#define PICK({names}) a{n//2}\nint a = PICK({args});\n")
    for n in (1, 8, 16, 32, 64, 128):
        text = "#define A0(v) (v)\n"+"".join(f"#define A{i}(v) A{i-1}(v)+1\n" for i in range(1, n+1))
        yield "depth-"+str(n), (0, text+f"static_assert(A{n}(1)=={n+1});\n")


def run(root, tool):
    report = dict(format=1, compiler=compiler(tool), reference=compiler(REFERENCE),
                  script=digest(Path(__file__).read_bytes()), tests={})
    job = Job(root, root/"cases.cpp", root, ["-std=c++20", "-fdiagnostics-color=never"], 0)
    for name, (expected, data) in cases():
        job.write(data.encode())
        item = verify_outputs(job, tool, "object", expected)
        report["tests"][name] = dict(item, source=digest(data.encode()))
        print(name, item["products"]["control"]["status"], flush=True)
    return report


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("tool", type=Path)
    cli.add_argument("output", type=Path)
    args = cli.parse_args()
    with TemporaryDirectory() as tmp:
        data = run(Path(tmp).resolve(), args.tool.resolve())
    with args.output.open("xb") as out:
        out.write(gzip.compress((json.dumps(data, sort_keys=True, indent=2)+"\n").encode(), mtime=0))
