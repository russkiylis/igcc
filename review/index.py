#!/usr/bin/env python3
"""Inventory selected GCC source trees and locate definitions for follow-up reviews."""
import argparse
import gzip
from hashlib import sha256
import json
from pathlib import Path
import tarfile
from collections import Counter, defaultdict
import re

HERE = Path(__file__).resolve().parent
FOCUS = (
    "gcc/gcc.cc", "gcc/cp/name-lookup.cc", "gcc/tree.cc", "gcc/ggc-page.cc",
    "gcc/ggc-common.cc", "gcc/bitmap.cc", "gcc/cp/pt.cc", "gcc/toplev.cc",
    "gcc/cp/parser.cc", "gcc/c/c-parser.cc", "libcpp/lex.cc", "libiberty/hashtab.c",
    "gcc/diagnostic.cc", "gcc/diagnostic-format-json.cc", "gcc/collect2.cc", "gcc/passes.cc",
    "gcc/tree-ssa.cc", "gcc/final.cc", "gcc/ira.cc", "gcc/opts.cc", "gcc/rtl.cc", "gcc/ipa.cc")
SUFFIXES = {".c", ".h", ".cc", ".cpp", ".C", ".cxx", ".inc", ".hpp"}


def area(path):
    root, *rest = Path(path).parts
    if root != "gcc":
        return root
    if len(rest) > 1:
        return "gcc/" + rest[0]
    name = rest[0]
    for key, prefixes in {
        "driver": ("gcc.", "gcc-", "opts", "collect", "toplev", "common.opt", "incpath", "spec"),
        "diagnostics": ("diagnostic", "pretty-print", "rich-location", "input.", "line-map", "text-art"),
        "memory": ("ggc", "gengtype", "vec.", "hash-", "bitmap", "sbitmap", "obstack", "alloc-"),
        "lto-ipa": ("lto", "ipa", "cgraph", "symtab", "varpool"),
        "gimple-tree": ("tree", "gimple", "fold-", "gimplify", "match", "value-", "vr-"),
        "rtl": ("rtl", "ira", "lra", "combine", "reload", "final", "reg", "emit-", "sched", "recog"),
        "generated-tools": ("gen", "md-", "read-md"),
    }.items():
        if name.startswith(prefixes):
            return "gcc/" + key
    return "gcc/other"


def original(data):
    # The VM build tree contains exactly this local GGC change over Debian's version.
    patch = (HERE.parent / "patches/ggc-headroom.patch").read_bytes()
    for hunk in patch.split(b"\n@@ ")[1:]:
        lines = hunk.splitlines()[1:]
        new = b"\n".join(s[1:] for s in lines if s.startswith(b"+"))
        old = b"\n".join(s[1:] for s in lines if s.startswith(b"-"))
        if new and data.count(new) == 1:
            data = data.replace(new, old)
        elif not old or data.count(old) != 1:
            raise ValueError("Unexpected ggc-common.cc revision")
    return data


def store(path, lines):
    with path.open("wb") as f, gzip.GzipFile(filename="", mode="wb", fileobj=f, mtime=0) as out:
        for row in lines:
            out.write(("\t".join(map(str, row)) + "\n").encode())


def ast(data, name):
    import tree_sitter as ts
    import tree_sitter_cpp, tree_sitter_c
    lang = ts.Language((tree_sitter_c if name.endswith(".c") else tree_sitter_cpp).language())
    tree = ts.Parser(lang).parse(data)
    query = ts.Query(lang, "(function_definition) @fn")
    nodes = ts.QueryCursor(query).captures(tree.root_node).get("fn", [])
    for fn in sorted(nodes, key=lambda n: n.start_byte):
        decl = fn.child_by_field_name("declarator")
        if decl is None:
            continue
        while decl.child_by_field_name("declarator") is not None:
            decl = decl.child_by_field_name("declarator")
        ident = b" ".join(data[decl.start_byte:decl.end_byte].split())[:200].decode(errors="replace")
        body = data[fn.start_byte:fn.end_byte]
        yield (name, fn.start_point.row + 1, fn.end_point.row + 1, ident,
               int(fn.has_error), sha256(body).hexdigest())


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("archive", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--all-ast", action="store_true")
    opts = p.parse_args()
    opts.output.mkdir(parents=True, exist_ok=True)
    inventory, anchors, queue = [], [], []
    stats = defaultdict(Counter)
    # Candidate anchors for GCC-style signatures. Not proof of a definition.
    marker = re.compile(rb"(?m)^([A-Za-z_][a-zA-Z_0-9:]*)[ \t]*\([^;{}#]{0,1400}\)[^;{}]{0,110}\n\{")
    with tarfile.open(opts.archive, "r:") as tar:
        for member in tar:
            if not member.isfile():
                continue
            name = member.name
            path = Path(name)
            data = tar.extractfile(member).read()
            if name == "gcc/ggc-common.cc":
                data = original(data)
            kind = area(name)
            lines = (data.count(b"\n") + int(bool(data) and not data.endswith(b"\n"))
                     if b"\0" not in data else 0)
            stats[kind]["files"] += 1
            stats[kind]["lines"] += lines
            inventory.append((name, kind, len(data), lines, sha256(data).hexdigest()))
            if path.suffix not in SUFFIXES:
                continue
            stats[kind]["c_family_files"] += 1
            if opts.all_ast or name in FOCUS:
                queue.append(name)
            line, last = 1, 0
            for m in marker.finditer(data):
                line += data.count(b"\n", last, m.start())
                last = m.start()
                anchors.append((name, line, m[1].decode()))
                stats[kind]["anchors"] += 1
        if len(set(row[0] for row in inventory)) != len(inventory):
            raise ValueError("duplicate entries")
        store(opts.output / "files.tsv.gz", sorted(inventory))
        store(opts.output / "anchors.tsv.gz", sorted(anchors))
        (opts.output / "areas.json").write_text(json.dumps(stats, sort_keys=True, indent=2) + "\n")
        print(len(inventory), "files,", len(anchors), "anchors,", len(queue), "AST inputs", flush=True)
        findings = []
        for name in sorted(queue):
            data = tar.extractfile(name).read()
            if name == "gcc/ggc-common.cc":
                data = original(data)
            findings.extend(ast(data, name))
        store(opts.output / "definitions.tsv.gz", findings)
        print(len(findings), "AST definitions,", sum(r[4] for r in findings), "with parse errors")
        if not opts.all_ast and set(queue) != set(FOCUS):
            raise ValueError("Missing inputs: " + str(set(FOCUS) - set(queue)))


if __name__ == "__main__":
    main()
