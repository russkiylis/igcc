#!/usr/bin/env python3
"""Build a standalone arm64 Darwin libcpp client. These runs are not GCC driver tests."""
from argparse import ArgumentParser
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
from build import BASE, NEW, COUNTS, ONCE, HERE, require
from once import suite, sample
from count import parse
from deferred import cases, Case, LANGS, digest
sys.path.insert(0, str(HERE.parent/"lexer"))
from check_patch import CONFIG, C, CPP, LEX


def compile_clients(src, tmp):
    require((platform.system(), platform.machine()) == ("Darwin", "arm64"), "macOS arm64 only")
    cpp = src/"libcpp"
    orig = (cpp/"files.cc").read_bytes()
    require(digest(orig) == BASE and digest((cpp/"lex.cc").read_bytes()) == LEX, "GCC source mismatch")
    staged = tmp/"libcpp/files.cc"
    staged.parent.mkdir()
    staged.write_bytes(orig)
    (tmp/"before.cc").write_bytes(orig)
    for name, patch, check in [("after", "deferred.patch", NEW), ("meter", "counts.patch", COUNTS),
                               ("index", "once-list.patch", ONCE)]:
        cmd = ["patch", "-F0", "-p1", "-i", str(HERE/patch)]
        subprocess.run(cmd, cwd=tmp, check=True, stdout=subprocess.PIPE)
        require(digest(staged.read_bytes()) == check, "wrong patched files.cc")
        (tmp/(name+".cc")).write_bytes(staged.read_bytes())
        subprocess.run(cmd+["-R"], cwd=tmp, check=True, stdout=subprocess.PIPE)
        require(staged.read_bytes() == orig, "patch round trip failed")
    (tmp/"config.h").write_text(CONFIG)
    (tmp/"localedir.h").write_text('#define LOCALEDIR ""\n')
    flags = ["-I.", "-I"+str(src/"include"), "-I"+str(cpp/"include"), "-I"+str(cpp),
             "-O2", "-Wno-deprecated-declarations", "-Wno-format-security", "-c"]
    common = ["lex", *(n for n in CPP.split() if n != "files")]
    # Verify the entire index order by walking the original list after each
    # insertion and mark. This instrumented build is never used for timing.
    idx = (tmp/"index.cc").read_text()
    insertion = "/* Keep all_files intact"
    verifier = """
static unsigned long long visits;
static struct report_visits {
  ~report_visits () { fprintf (stderr, "index-visits %llu\\n", visits); }
} igcc_report;
static void check_order (cpp_reader *pfile)
{
  _cpp_file *fast = first_once_file (pfile);
  for (_cpp_file *f = pfile->all_files; f; f = f->next_file)
    if (f->once_only)
      {
        if (f != fast) exit (12);
        fast = fast->next_once;
      }
  if (fast) exit (13);
}
"""
    for anchor, repl in [(insertion, verifier+insertion),
                         ("pfile->all_files = file;", "pfile->all_files = file; check_order (pfile);"),
                         ("file->once_only = true;", "file->once_only = true; check_order (pfile);"),
                         ("if (f == file)", "++visits; if (f == file)")]:
        require(idx.count(anchor) == 1, "changed assertion point")
        idx = idx.replace(anchor, repl)
    (tmp/"assertions.cc").write_text(idx)
    versions = ("before", "after", "meter", "index", "assertions")
    subprocess.run(["clang", "-std=gnu17", "-DHAVE_CONFIG_H", *flags,
                    *[src/"libiberty"/(n+".c") for n in C.split()]], cwd=tmp, check=True)
    subprocess.run(["clang++", "-std=gnu++17", *flags, HERE/"probe.cc",
                    *[cpp/(n+".cc") for n in common], *[v+".cc" for v in versions]], cwd=tmp, check=True)
    for v in versions:
        subprocess.run(["clang++", "-o", v, v+".o", "probe.o",
                        *[n+".o" for n in common+C.split()]], cwd=tmp, check=True)


def probe(tmp, name, folder, src, api=False):
    p = subprocess.run([tmp/name, src], cwd=folder, capture_output=True, timeout=10,
                       env=os.environ | {"IGCC_INCLUDE_COUNTS": "1"} |
                       ({"IGCC_TEST_HEADER_API": "1"} if api else {}))
    counts, log = parse(p.stderr) if name == "meter" else (None, p.stderr)
    if name == "assertions":
        log, marker, count = log.rpartition(b"index-visits ")
        require(marker and count.strip().isdigit(), "index invariant failed")
        counts = dict(visits=int(count))
    require(p.returncode in (0, 1) and (not p.returncode or bool(log)),
            f"abnormal {name} result on {folder.name} {p.returncode}, "+str(log[:200]))
    return p.returncode, log, counts


def series(tmp, size, once):
    # The unique byte lengths rule out accidental matches on the metadata filter.
    headers = {}
    for i in range(size):
        guard = f"HEADER_{i:04d}"
        body = f"#ifndef {guard}\n#define {guard}\n#endif\n"
        if once and i == 0:
            body = "#pragma once\n"
        headers[f"inc/h{i:04d}.h"] = body+"\n"*i
    names = "".join(f"#include <h{i:04d}.h>\n" for i in range(size))
    folder = tmp/f"series-{size}-{int(once)}"
    Case("series", names*2, headers=headers).prepare(folder)
    code, _, c = probe(tmp, "meter", folder, "test.cc")
    require(not code and c["direct"] == size and c["reads"] == c["stacked"] == size+1
            and c["skip_once"] == int(once) and c["skip_guard"] == size-int(once)
            and c["visits"] == (size*(size+1)//2+size-2 if once else 0)
            and c["eligible"] == (size-1 if once else 0) and not c["candidates"],
            "unexpected all_files walk")
    indexed = probe(tmp, "assertions", folder, "test.cc")
    require(not indexed[0] and indexed[2]["visits"] == c["eligible"], "unnecessary visits")
    c["indexed_visits"] = indexed[2]["visits"]
    return c


def test_index(tmp):
    root = tmp/"index-cases"
    root.mkdir()
    api = sample(root, "api", "#include <target.h>\\n#include <fake.h>\\n"
                 "#include <virtual.h>\\n#include <virtual.h>\\n"
                 "#if !FAKE || !VIRTUAL\\n#error missing\\n#endif\\n",
                 {"inc/target.h": "#error read_a_header_unit\\n",
                  "inc/fake.h": "#define FAKE 1\\n",
                  "inc/provider.h": "#pragma once\\n#ifdef VIRTUAL\\n#error duplicate\\n#endif\\n#define VIRTUAL 1\\n"})
    rows = {}
    for case in [*suite(root), api]:
        # Configure the standalone client with the same include order.
        if case.name == "order-2":
            (case.root/"inc").rename(case.root/"swap")
            (case.root/"inc2").rename(case.root/"inc")
            (case.root/"swap").rename(case.root/"inc2")
        base, fast, checked = [probe(tmp, n, case.root, "test.cc", case is api)
                               for n in ("before", "index", "assertions")]
        require(base[:2] == fast[:2] == checked[:2] and base[0] == case.expected, "mismatch "+case.name)
        rows[case.name] = dict(code=base[0], visits=checked[2]["visits"])
    return rows


def run(tmp):
    r = dict(compiler=subprocess.check_output(["clang++", "--version"], text=True).splitlines()[0],
             arch=platform.machine(), sources=dict(before=BASE, after=NEW, meter=COUNTS, index=ONCE),
             probe=digest((HERE/"probe.cc").read_bytes()), rows={}, synthetic={})
    for c in cases():
        wd = tmp/c.name
        c.prepare(wd)
        row = dict(inputs=c.identity())
        for lang, (src, _, _) in LANGS.items():
            before, after, meter = [probe(tmp, name, wd, src) for name in ("before", "after", "meter")]
            require(before[:2] == meter[:2] and before[0] == int(bool(c.before))
                    and after[0] == int(bool(c.after)), "wrong behavior in "+c.name)
            row[lang] = dict(before=before[0], after=after[0], meter=meter[0])
            if c.name in ("pragma-alias", "undef-guard", "angle-quote") and lang == "cxx":
                row["counts"] = meter[2]
        r["rows"][c.name] = row
    for n in (8, 64, 256):
        r["synthetic"][n] = dict(guard=series(tmp, n, False), first_once=series(tmp, n, True))
    r["once_list"] = test_index(tmp)
    return r


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path, help="GCC 14 tree with libcpp, include and libiberty")
    parser.add_argument("output", type=Path, help="new JSON report")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="include-native-") as td:
        tmp = Path(td).resolve()
        compile_clients(args.src.resolve(), tmp)
        report = run(tmp)
    with args.output.open("x") as file:
        json.dump(report, file, sort_keys=True, indent=2)
        file.write("\n")
    print(len(report["rows"]), "cases x 2 languages x 3 clients, 6 synthetic controls,",
          len(report["once_list"]), "once-list cases")
