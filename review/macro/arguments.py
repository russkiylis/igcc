#!/usr/bin/env python3
"""Measure GCC 14 argument lengths and a conservative identity predicate. No timing."""
from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
from build import BASE
from native import compile_clients, digest, execute, require


def instrument(src):
    require(sha256(src.encode()).hexdigest() == BASE, "unexpected macro.cc")
    lines = src.splitlines(keepends=True)
    require("alloc_expanded_arg_mem" in lines[2698] and "_cpp_pop_context" in lines[2731],
            "changed expansion probes")
    lines[2698] = """  /* Observe a possible fast path without taking it.  */
  bool candidate = (arg->count <= 16 && !pfile->state.directive_file_token
                    && !CPP_OPTION (pfile, traditional) && arg->first
                    && (!track_macro_exp_p || arg->virt_locs));
  for (unsigned int j = 0; candidate && j < arg->count; ++j)
    {
      const cpp_token *t = arg->first[j];
      if ((t->flags & PASTE_LEFT)
          || (t->type == CPP_NAME && t->val.node.node->type != NT_VOID)
          || t->type == CPP_PADDING || t->type == CPP_COMMENT
          || t->type == CPP_PRAGMA || t->type == CPP_PRAGMA_EOL
          || t->type == CPP_EOF
          || (track_macro_exp_p && !arg->virt_locs[j] && t->src_loc))
        candidate = false;
    }
""" + lines[2698]
    lines[2731] = """  bool identical = arg->count == arg->expanded_count;
  for (unsigned int j = 0; identical && j < arg->count; ++j)
    identical = (arg->first[j] == arg->expanded[j]
                 && (!track_macro_exp_p || arg->virt_locs[j] == arg->expanded_virt_locs[j]));
  fprintf (stderr, "arg %u %u %u %u %zu\\n", arg->count, arg->expanded_count,
           unsigned (candidate), unsigned (identical), capacity);
""" + lines[2731]
    return "".join(lines)


def capacity(start, n):
    # expand_arg asks for room before reading the end marker too.
    calls, slots = 0, start
    while n + 1 > slots:
        calls += 1
        slots = 2 * (slots + 1)
    return calls, slots


def summarize(hist):
    by_length = sorted(n for (raw, n, ok, same, cap), times in hist.items() for _ in range(times))
    def count(test):
        return sum(times for row, times in hist.items() if test(*row))
    model = {}
    for start in (4, 8, 16, 32, 64, 128, 256):
        changes = [capacity(start, n) for n in by_length]
        model[str(start)] = dict(would_grow=sum(c > 0 for c, _ in changes),
                                 growth_events=sum(c for c, _ in changes),
                                 initial_bytes=12 * start * len(changes),
                                 final_bytes=12 * sum(slots for _, slots in changes))
    return dict(args=len(by_length), tokens=sum(by_length), maximum=by_length[-1],
                nearest_rank={str(p): by_length[(len(by_length)*p + 99)//100 - 1]
                              for p in (50, 75, 90, 95, 99)},
                identical=count(lambda raw, n, ok, same, cap: same),
                candidate=count(lambda raw, n, ok, same, cap: ok),
                candidate_changed=count(lambda raw, n, ok, same, cap: ok and not same),
                model=model)


def sample(src, qt, root):
    (root/"qt-directives.ii").symlink_to(qt)
    meta = compile_clients(src, root, ("base",), False, False, False, False)
    observed = root/"observed.cc"
    observed.write_text(instrument((root/"base.cc").read_text()))
    cpp = src/"libcpp"
    subprocess.run(["clang++", "-std=gnu++17", "-I.", "-I"+str(src/"include"),
                    "-I"+str(cpp/"include"), "-I"+str(cpp), *meta["flags"], observed.name],
                   cwd=root, check=True)
    objects = sorted(p.name for p in root.glob("*.o") if p.name != "base.o")
    subprocess.run(["clang++", "-o", "observed", *objects], cwd=root, check=True)
    args = ("qt-directives.ii", "directives", "2")
    baseline = execute(root, "base", *args)[0]
    result = subprocess.run([root/"observed", args[0], "time", args[1], "cxx17", args[2]],
                            cwd=root, capture_output=True, timeout=90, check=True,
                            env=dict(PATH="/usr/bin:/bin", HOME=str(root), TMPDIR=str(root),
                                     LC_ALL="C", SOURCE_DATE_EPOCH="1760000000"))
    require(result.stdout.decode().splitlines()[0] == baseline, "observer changed stream signature")
    hist = Counter()
    for line in result.stderr.decode().splitlines():
        tag, *fields = line.split()
        require(tag == "arg" and len(fields) == 5, "unexpected diagnostic")
        raw, n, ok, same, cap = map(int, fields)
        require(raw > 0 and n >= 0 and ok in (0, 1) and same in (0, 1)
                and capacity(256, n)[1] == cap, "inconsistent observed capacity")
        hist[raw, n, ok, same, cap] += 1
    require(hist, "no expanded arguments")
    return dict(build=meta, qt=digest(qt), signature=baseline, instrumented=digest(observed),
                script=digest(Path(__file__)), summary=summarize(hist),
                columns=["input", "expanded", "candidate", "identical", "capacity", "frequency"],
                histogram=[[*row, n] for row, n in sorted(hist.items())])


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path)
    parser.add_argument("qt", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("expected a fresh output path")
    with tempfile.TemporaryDirectory(dir=args.output.parent, prefix="macro-args-") as td:
        root = Path(td).resolve()
        os.environ["TMPDIR"] = str(root)
        report = sample(args.src.resolve(strict=True), args.qt.resolve(strict=True), root)
    with args.output.open("x") as stream:
        json.dump(report, stream, sort_keys=True, indent=2)
        stream.write("\n")
    print(report["summary"])
