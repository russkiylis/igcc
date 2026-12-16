#!/usr/bin/env python3
"""Check the patch hunks, hash arithmetic and counter protocol without a complete GCC build."""
from argparse import ArgumentParser
import hashlib
import json
import os
from pathlib import Path
import platform
from statistics import median
import subprocess
import tarfile
import tempfile

from count import HERE, parse, require, digest, tables

SOURCE = "gcc/cp/pt.cc"
EXPECTED = {
    SOURCE: "a878c9669f6b4d2f9b29e240dfcb93925337c0a93ad97603ac97730640d4f770",
    "libiberty/hashtab.c": "a2068eeba6b0bfbfbcf2695bb784b5fdc3fbb753d7e1d62905786b8d14bda012",
    "include/hashtab.h": "4f67da376b7df87caf9da7c34e9ce8e02e02023b7928fb70cb4d8a2f278c90d2",
    "gcc/inchash.h": "6954594012af582d841b9a610006a53c46d62e6c2e8766f78a50ca9c46ae12bb",
}


def inputs(path):
    found = {}
    with tarfile.open(path) as archive:
        for item in archive:
            if item.name in EXPECTED:
                require(item.isfile() and item.name not in found, "expected unique regular files")
                data = archive.extractfile(item).read()
                require(hashlib.sha256(data).hexdigest() == EXPECTED[item.name], "unexpected "+item.name)
                found[item.name] = data.decode()
    require(found.keys() == EXPECTED.keys(), "incomplete source archive")
    return found


PROGRAM = r'''
#include <chrono>
#include <cstdlib>
#include <cstdio>
#include <ctime>
#include <climits>
#include <cstring>
enum tree_code { low = 0, high = 800 };
struct node { unsigned uid; };
typedef node *tree;
#define NULL_TREE ((tree)0)
#define DECL_UID(T) ((T)->uid)
#define TYPE_HASH(T) ((T)->uid)
'''
CHECK = r'''
static unsigned cases;
template<typename T> void verify (const T &v, unsigned seed)
{
  if (hash_template_word (v, seed) != iterative_hash_object (v, seed))
    std::abort ();
  ++cases;
}

static unsigned random_word ()
{
  static unsigned x = 0x78291bac;
  x ^= x << 13;
  x ^= x >> 17;
  x ^= x << 5;
  return x;
}

template<unsigned N> void bytes ()
{
  struct { unsigned char pad; unsigned char key[N]; } input;
  for (int i = 0; i < 1000; ++i)
    {
      for (unsigned j = 0; j < N; ++j) input.key[j] = random_word ();
      verify (input.key, random_word ());
    }
}

static unsigned stream[1 << 18];
static volatile unsigned sink;
template<bool candidate, typename T>
static inline hashval_t step (const T &word, unsigned h)
{
  return candidate ? hash_template_word (word, h) : iterative_hash_object (word, h);
}

// No GCC trees are used.  The noinline case retains a call boundary per key.
template<bool candidate> static inline unsigned flat_key (const unsigned *data)
{
  unsigned h = step<candidate> (data[0], 0);
  h = step<candidate> (tree_code (data[1] & 511), h);
  h = step<candidate> (tree_code (data[2] & 511), h);
  return step<candidate> (data[3], h);
}

template<bool candidate> __attribute__((noinline)) unsigned call_key (const unsigned *data)
{
  return flat_key<candidate> (data);
}

template<bool candidate, int kind> hashval_t run (unsigned seed)
{
  const auto t = std::chrono::steady_clock::now ();
  const auto cpu = std::clock ();
  if (kind)
    for (unsigned i = 0; i < (1u << 18); i += 4)
      seed += kind == 1 ? flat_key<candidate> (&stream[i]) : call_key<candidate> (&stream[i]);
  else
    for (unsigned x : stream)
      seed = step<candidate> (x, seed);
  sink = seed;
  const auto used = std::clock () - cpu;
  const auto elapsed = std::chrono::steady_clock::now () - t;
  std::printf ("%d %d %lld %lld\n", kind, int (candidate), (long long)
               std::chrono::duration_cast<std::chrono::nanoseconds> (elapsed).count (),
               (long long) used * 1000000000 / CLOCKS_PER_SEC);
  return seed;
}

template<int kind> void compare ()
{
  for (int i = 0; i <= 10; ++i)
    {
      unsigned seed = random_word ();
      unsigned a = i%2 ? run<true, kind> (seed) : run<false, kind> (seed);
      unsigned b = i%2 ? run<false, kind> (seed) : run<true, kind> (seed);
      if (a != b) std::abort ();
    }
}

int main (int argc, char **)
{
  const unsigned edge[] = {0, 1, 2, 3, 4, 5, 0x9e3779b9, 0x7fffffff, 0x80000000, ~4u, ~3u, ~0u};
  for (unsigned x : edge)
    for (unsigned seed : edge)
      verify (x, seed);
  for (unsigned &x : stream)
    {
      x = random_word ();
      verify (x, random_word ());
      verify (tree_code (x % 801), random_word ());
    }
  bytes<1> (); bytes<2> (); bytes<3> (); bytes<4> (); bytes<5> ();
  bytes<8> (); bytes<11> (); bytes<12> (); bytes<13> (); bytes<25> ();
  std::printf ("%u %u\n", cases, unsigned (sizeof (tree_code)));
  if (argc > 1)
    {
      compare<0> ();
      compare<1> ();
      compare<2> ();
    }
  return 0;
}
'''


def check(source, root, bench):
    env = dict(PATH="/usr/bin:/bin", TMPDIR=str(root), HOME=str(root), LC_ALL="C")

    def call(*cmd, extra=None):
        p = subprocess.run(cmd, cwd=root, env=env | (extra or {}), text=True, capture_output=True)
        if p.returncode:
            raise RuntimeError(f"{cmd[0]}: {p.stdout}\n{p.stderr}")
        return p

    src = root/SOURCE
    src.parent.mkdir(parents=True)
    fragments = []
    for which, start in (("word", "/* Specialize libiberty"), ("counts", "/* Observation build only")):
        src.write_text(source[SOURCE])
        call("patch", "-f", "-F", "0", "-p1", "-i", HERE/(which+".patch"))
        text = src.read_text()
        begin = text.index(start)
        fragments.append(text[begin:text.index("\n}\n\n", begin)+3])
        if which == "word":
            require(text.count("hash_template_word (") == 4, "expected three word sites")
            undo = text.replace(fragments[-1]+"\n", "").replace("hash_template_word (", "iterative_hash_object (")
            require(undo == source[SOURCE], "unrelated source changes")
        else:
            points = ("tree marked_type = result;", "TYPENAME_IS_RESOLVING_P (result) = 1;",
                      "result = resolve_typename_type (result, only_current_p);",
                      "if (marked_type != result)", "TYPENAME_IS_RESOLVING_P (result) = 0;")
            positions = [text.index(point) for point in points]
            require(positions == sorted(positions), "wrong recursion instrumentation")
    header = source["include/hashtab.h"].splitlines(keepends=True)
    ref = source["libiberty/hashtab.c"].splitlines(keepends=True)
    mix = source["gcc/inchash.h"].splitlines(keepends=True)[160:172]
    require(mix == ref[886:898], "mix definitions differ")
    (root/"reference.c").write_text("#include <stddef.h>\n"+header[41]+"".join(mix+ref[927:985]))
    (root/"probe.cc").write_text(PROGRAM+header[41]+'extern "C" {\n'+header[198]+'}\n'+header[200]
                                +"".join(mix+fragments)+CHECK)
    cc, cxx = os.getenv("CC", "cc"), os.getenv("CXX", "c++")
    flags = ["-O3", "-Wall", "-Wextra", "-Werror"]
    call(cc, "-std=c11", *flags, "-c", "reference.c")
    report = dict(machine=platform.machine(), cc=call(cc, "--version").stdout.splitlines()[0],
                  cxx=call(cxx, "--version").stdout.splitlines()[0], patch=digest(HERE/"word.patch"),
                  counters=digest(HERE/"counts.patch"), trials=[])
    for short in (False, True):
        call(cxx, "-std=c++11", *flags, *(["-fshort-enums"] if short else []),
             "probe.cc", "reference.o", "-o", "probe")
        measure = bench and not short
        run = call("./probe", *(["time"] if measure else []), extra={"IGCC_TEMPLATE_COUNTS": "1"})
        counts = parse(run.stderr)
        simulated = run.stderr.replace("keys=0", "keys=1").replace("entries=0", "entries=1")
        simulated = simulated.replace("visits=0", "visits=2").replace("canonical=0", "canonical=1")
        expected_sites = sum(n for n, size in zip((1, 2, 1), counts["sizes"]) if size == 4)
        require(parse(simulated)["four_byte_calls"] == expected_sites, "missed word sites")
        lines = [list(map(int, line.split())) for line in run.stdout.splitlines()]
        cases, width = lines.pop(0)
        require(cases == 534432 and counts["sizes"][1] == width, "wrong test count or enum width")
        require(counts["four_byte_calls"] == 0, "unexpected instrumented compiler calls")
        for bad in ("", run.stderr*2, run.stderr.replace("keys=0", "keys=1"),
                    run.stderr.replace("discarded=0", "discarded=1")):
            try:
                parse(bad)
            except ValueError:
                continue
            raise ValueError("bad counter record accepted")
        trial = dict(cases=cases, enum_bytes=width, short_enums=short)
        if measure:
            trial.update(words=2**18, warmups=1)
            for mode, name in enumerate(("chain", "flat_keys", "function_keys")):
                raw = [(impl, wall, cpu) for kind, impl, wall, cpu in lines if kind == mode]
                require([r[0] for r in raw] == [0, 1, 1, 0]*5+[0, 1], "wrong pair order")
                samples = [dict((k, (wall, cpu)) for k, wall, cpu in raw[i:i+2]) for i in range(0, 22, 2)]
                trial[name] = dict(ns=raw, paired_ratio={
                    label: median(row[1][i]/row[0][i] for row in samples[1:])
                    for i, label in enumerate(("wall", "cpu"))})
        report["trials"].append(trial)
    flags = ["-std=c++20", "-fsyntax-only", str(HERE/"cases.cc")]
    call(cxx, *flags)
    bad = subprocess.run([cxx, "-DIGCC_REDEFINITION_TEST", *flags], cwd=root,
                         env=env, text=True, capture_output=True)
    require(bad.returncode == 1 and "redefinition" in bad.stderr, "expected duplicate specialization")
    report["fixture"] = digest(HERE/"cases.cc")
    return report


def stats_smoke():
    test = ("(No per-node statistics)\n"
            "decl_specializations: size 37, 3 elements, 0.100000 collisions\n"
            "type_specializations: size 79, 47 elements, 1.420000 collisions\n")
    parsed = tables(test)
    require(parsed["decl"]["live"] == 3 and parsed["type"]["extra_probes_per_search"] == 1.42,
            "table statistics")
    for bad in ("", test+test, test.replace("type_specializations", "decl_specializations")):
        try:
            tables(bad)
        except ValueError:
            continue
        raise ValueError("incomplete or duplicate stats accepted")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--bench", action="store_true", help="time a synthetic chain and independent keys")
    options = parser.parse_args()
    stats_smoke()
    with tempfile.TemporaryDirectory(dir=HERE.parents[1]/"build", prefix="agent-template-check-") as tmp:
        print(json.dumps(check(inputs(options.archive), Path(tmp), options.bench), indent=2))
