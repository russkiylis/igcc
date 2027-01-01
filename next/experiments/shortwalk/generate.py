#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Generate four pinned GCC 16.2 units in an isolated cc1plus experiment."""
from argparse import ArgumentParser
from hashlib import sha256
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import re

HERE = Path(__file__).resolve().parent
PINS = {
    "tree.cc": "275abbcfa647cc6c122b11aaf03582a674e499452ad56a5b574d1808c8bc9c6d",
    "cp/tree.cc": "bcbb26d75542ef869b48aaec71ce9eb80ead71d94de25535e5e2a366bd826fae",
    "cp/pt.cc": "d6232f9534b807d3d0368c1982c8995e0c1d5d1fe8009a2250eae51f8e7444c2",
    "cp/cp-tree.h": "3916c0ab7cbb81fea7df385002fa792438b61ac7b25262292149641a924374e0",
    "tree.h": "65c8b4d692804d7cc2d5883f7f919eb027c739c35ca48b984c239c8926f80b6c",
    "tree-core.h": "332d9a25c22adfd1e82ee5b676681cb4ca1de8c266fa9d0d5dd594e2266ada71",
    "hash-table.h": "68d6418844f2893b1f2a10dbb26b2ae6c52cd088e1b5735a0e103edc477257bc",
    "hash-set.h": "052c2a5efb2455e5616b458b32cf0e728a11a4a8bb6cec5aa82cd744b5d5f946",
}
FOLD = {
    "lean": "2483386d6d2e66f2c68d00d5cb35ba647b49af8e4551e18c0e22d2aad0f0a1ef",
    "audit": "a55e53c62e09f279977968b3f9ef456b9c630828763823fcc93ee2925094a431",
}
MODES = ("base", "lean", "paired", "audit", "counts")
DECL = """
struct igcc_walk_marks;
extern tree igcc_walk_tree_1 (tree *, walk_tree_fn, void *, igcc_walk_marks *);
"""
CP_HOOK = """
extern tree cp_walk_subtrees (tree *, int *, walk_tree_fn, void *, hash_set<tree> *);
extern tree igcc_cp_walk_unique (tree *, walk_tree_fn, void *);
"""
ROOT = """
tree
igcc_cp_walk_unique (tree *tp, walk_tree_fn func, void *data)
{
  igcc_walk_marks marks;
#ifdef IGCC_WALK_COUNTS
  marks.kind = 0;
#endif
  return igcc_walk_tree_1 (tp, func, data, &marks);
}
"""
OBSERVE = """
extern void igcc_walk_observe (unsigned, unsigned long long, unsigned long long,
                               bool, unsigned, unsigned);
"""
PACK_ROOTS = {
    "uses_parameter_packs": ("tree", "t"),
    "make_pack_expansion": ("tree", "arg, complain"),
    "check_for_bare_parameter_packs": ("bool", "t, loc"),
    "fixed_parameter_pack_p": ("tree", "parm"),
}


def change(text, old, new, n=1):
    if text.count(old) != n:
        raise ValueError("unexpected occurrence count for " + repr(old[:50]))
    return text.replace(old, new)


def inc(name):
    return (HERE / (name + ".inc")).read_text()


def marks(mode):
    body = DECL
    if mode in ("counts", "audit"):
        body += "#define IGCC_WALK_AUDIT\n"
    if mode == "counts":
        body += "#define IGCC_WALK_COUNTS\n" + OBSERVE
    return body + inc("marks")


def generic_walk(src):
    # Copy GCC's preorder visit, tail recursion and type-field recursion
    # together. This copy is private to cp/tree.cc with the sole C++ hook.
    start = src.index("#define WALK_SUBTREE(NODE)", src.index("/* This is a subroutine of walk_tree") - 500)
    end = src.index("#undef WALK_SUBTREE\n", start) + len("#undef WALK_SUBTREE\n")
    code = src[start:end]
    code = change(code, "walk_tree_1 (", "igcc_walk_tree_1 (", 2)
    code = change(code, "walk_type_fields (", "igcc_walk_type_fields (", 3)
    code = change(code, "hash_set<tree> *pset, walk_tree_lh lh", "igcc_walk_marks *pset", 2)
    code = change(code, "pset, lh)", "pset)", 3)
    code = change(code, "  if (lh)\n    {\n      result = (*lh) (", "  {\n      result = igcc_cp_walk_subtrees (")
    if "walk_tree_lh" in code or "(*lh)" in code:
        raise ValueError("unhandled language hook")
    return code


def cpp_unit(src, generic, mode):
    start = src.index("tree\ncp_walk_subtrees (tree *tp,")
    end = src.index("\n}", start) + 2
    hook = src[start:end]
    if hook.count("pset") != 2:
        raise ValueError("the C++ hook started using pset directly")
    hook = change(hook, "tree\ncp_walk_subtrees (", "static tree\nigcc_cp_walk_subtrees (")
    hook = change(hook, "hash_set<tree> *pset", "igcc_walk_marks *pset")
    hook = change(hook, "cp_walk_tree (&(NODE), func, data, pset)",
                  "igcc_walk_tree_1 (&(NODE), func, data, pset)")
    code = marks(mode)
    if mode == "counts":
        code += inc("counts")
    return src[:end] + "\n" + code + hook + "\n" + generic + ROOT + src[end:]


def backend(src, mode):
    entry = "tree\nwalk_tree_without_duplicates_1 (tree *tp, walk_tree_fn func, void *data,"
    pos = src.index("  tree result;", src.index(entry))
    test = "lh == cp_walk_subtrees"
    extra = CP_HOOK
    if mode == "paired":
        extra += inc("select")
        test = "igcc_shortwalk_enabled && " + test
    route = "  if (" + test + ")\n    return igcc_cp_walk_unique (tp, func, data);\n"
    src = src[:pos] + route + src[pos:]
    return change(src, entry, extra + entry)


def pack_fragment(code):
    # The original ppd can service multiple calls in one scope, including
    # a base initializer and all its arguments. Retain exactly those scopes.
    code = code.replace("hash_set<tree> *visited;", "igcc_walk_marks *visited;")
    code = code.replace("cp_walk_tree (", "igcc_walk_tree_1 (")
    code = code.replace("          delete ppd.visited;\n          return error_mark_node;",
                        "          return error_mark_node;")
    code = re.sub(r"^( +)ppd\.visited = new hash_set<tree>;\n",
                  r"\1{\n\1  igcc_walk_marks marks;\n\1  ppd.visited = &marks;\n", code, flags=re.M)
    return code.replace("delete ppd.visited;", "}")


def pack_unit(src, mode):
    start = src.index("struct find_parameter_pack_data\n")
    end = src.index("\n}", src.index("find_parameter_packs_r (tree *tp", start)) + 2
    helper = src[start:end]
    fix = src.index("static void\nfixed_parameter_pack_p_1 (tree parm, struct find_parameter_pack_data *ppd)")
    spans = [(helper, None), (src[fix:src.index("\n}", fix)+2], None)]
    for name, (kind, args) in PACK_ROOTS.items():
        i = src.index(kind + "\n" + name + " (")
        spans.append((src[i:src.index("\n}", i)+2], (name, args)))
    text = "\n".join(s for s, _ in spans)
    if (text.count("ppd.visited = new hash_set<tree>;") != 5
            or text.count("delete ppd.visited;") != 6
            or text.count("hash_set<tree> *visited;") != 1
            or text.count("cp_walk_tree (") != text.count("ppd.visited)") + text.count("ppd->visited)")):
        raise ValueError("unexpected parameter-pack walk")
    if pack_fragment(text).count("igcc_walk_marks marks;") != 5 or pack_fragment(text).count("\n}") != text.count("\n}"):
        raise ValueError("unexpected parameter-pack storage")
    header = marks(mode)
    if mode == "paired":
        header += "extern const bool igcc_shortwalk_enabled;\n"
    for old, entry in spans:
        new = pack_fragment(old)
        if mode == "paired":
            for key in ("find_parameter_pack_data", "find_parameter_packs_r", "fixed_parameter_pack_p_1"):
                new = new.replace(key, "igcc_" + key)
            if entry:
                name, args = entry
                new = "static " + change(new, "\n" + name + " (", "\nigcc_" + name + " (")
                guard = "\n{\n  if (igcc_shortwalk_enabled)\n    return igcc_" + name + " (" + args + ");"
                new += "\n\n" + old.replace("\n{", guard, 1)
            else:
                new += "\n\n" + old
        src = change(src, old, (header if old == helper else "") + new)
    return src


def generate(root, mode):
    if mode not in MODES:
        raise ValueError("unknown shortwalk mode")
    files = {}
    for name, expected in PINS.items():
        raw = (root / "gcc" / name).read_bytes()
        if sha256(raw).hexdigest() != expected:
            raise ValueError("expected the pinned GCC 16.2 gcc/" + name)
        if name.endswith(".cc"):
            files[name] = raw.decode()
    if mode != "base":
        files["cp/tree.cc"] = cpp_unit(files["cp/tree.cc"], generic_walk(files["tree.cc"]), mode)
        files["tree.cc"] = backend(files["tree.cc"], mode)
        files["cp/pt.cc"] = pack_unit(files["cp/pt.cc"], mode)
    spec = spec_from_file_location("shortwalk_fold", HERE.parent / "foldreuse" / "generate.py")
    fold = module_from_spec(spec)
    spec.loader.exec_module(fold)
    folding = "audit" if mode == "audit" else "lean"
    body = fold.generate(root, folding)
    if sha256(body).hexdigest() != FOLD[folding]:
        raise ValueError("unexpected foldreuse source")
    return {"gcc/cp/cp-gimplify.cc": body, **{"gcc/" + k: v.encode() for k, v in files.items()}}


def write(root, out, mode):
    root = root.resolve()
    if any(ord(c) < 32 or c in ('"', '\\') for c in str(root)):
        raise ValueError("unsupported source path")
    if out.resolve().is_relative_to(root):
        raise ValueError("choose an output outside the source tree")
    units = generate(root, mode)
    out.mkdir(mode=0o700)
    for source, body in units.items():
        name = "cp-tree.cc" if source == "gcc/cp/tree.cc" else Path(source).name
        with (out / name).open("xb") as f:
            f.write(f'#line 1 "{root}/{source}"\n'.encode() + body)


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("root", type=Path)
    cli.add_argument("out", type=Path)
    cli.add_argument("mode", choices=MODES)
    args = cli.parse_args()
    write(args.root, args.out, args.mode)
