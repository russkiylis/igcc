#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Check selected GNU GCC 16.2 DejaGNU results using the actual installed package."""
from argparse import ArgumentParser
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from hashlib import file_digest
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]/"tests"))
import compare_runs
import selected

GROUPS = dict(selected.GROUPS)
GROUPS.update(legacy=("g++", "old-deja.exp"))
for family in ("cpp0x", "cpp1y", "cpp1z", "cpp26", "warn", "ext", "opt", "other",
               "diagnostic", "expr", "conversion", "cpp", "tls", "ipa", "tree-ssa",
               "template", "lookup", "reflect"):
    GROUPS[family] = ("g++", "dg.exp="+family+"/*.C")
PREFIX = Path("/usr/lib/igcc/toolchains/16")


def sha(path):
    with path.open("rb") as f:
        return file_digest(f, "sha256").hexdigest()


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def use(groups):
    require(groups and len(set(groups)) == len(groups), "empty or duplicate groups")
    selected.GROUPS = compare_runs.GROUPS = {k: GROUPS[k] for k in groups}


def summarize(records):
    counts = Counter()
    for entry, n in records.items():
        counts[entry.split(b":", 1)[0].decode()] += n
    return dict(counts)


def run_suites(args):
    use(args.groups)
    src = args.source.resolve(strict=True)
    original = args.original.resolve(strict=True)
    require((src/"gcc/BASE-VER").read_text().strip() == "16.2.0", "source version")
    out = args.path.resolve()
    out.mkdir(parents=True, exist_ok=False)
    raw = out/"raw"
    plain = raw/"reference-bin"
    plain.mkdir(parents=True)
    candidate = Path(os.environ.get("IGCC_BINDIR", "/usr/bin")).resolve()
    for tool in ("gcc", "g++"):
        exe = original/"bin"/tool
        require(sha(exe) == sha(PREFIX/"bin"/tool), "mismatched native driver")
        wrapper = plain/("i"+tool)
        wrapper.write_text('#!/bin/sh\nexec '+shlex.quote(str(exe))+' "$@"\n')
        wrapper.chmod(0o755)
    target = subprocess.check_output([original/"bin/gcc", "-dumpmachine"], text=True).strip()
    runtime = PREFIX/"lib/gcc"/target/"16"
    env = dict(LC_ALL="C", PATH="/usr/bin:/bin", BASELINE="0", HOME=str(raw),
               LD_LIBRARY_PATH=str(runtime), CCACHE_DISABLE="1", PYTHONDONTWRITEBYTECODE="1")
    tools = {}
    for variant, folder in (("reference", plain), ("candidate", candidate)):
        tools[variant] = {}
        for driver, prog in (("igcc", "cc1"), ("ig++", "cc1plus")):
            exe = folder/driver
            version = subprocess.check_output([exe, "-dumpfullversion"], env=env, text=True)
            require(version.strip() == "16.2.0", variant)
            frontend = Path(subprocess.check_output([exe, "-print-prog-name="+prog], env=env, text=True).strip())
            tools[variant][prog] = sha(frontend)
    require(all(tools["reference"][k] != tools["candidate"][k] for k in ("cc1", "cc1plus")),
            "identical control and candidate")
    meta = dict(schema=1, version="16.2.0", target=target, groups=selected.GROUPS, tools=tools,
                files={}, counts={}, exit_codes={})
    for label, folder in (("reference", plain), ("candidate", candidate)):
        dest = raw/label
        dest.mkdir()
        def execute(group):
            return selected.run(group, src, dest, env | {"IGCC_BINDIR": str(folder)})
        with ThreadPoolExecutor(max_workers=args.jobs) as pool:
            statuses = list(pool.map(execute, args.groups))
        meta["exit_codes"][label] = dict(zip(args.groups, statuses))
        file = out/(label+".tsv.gz")
        records = compare_runs.export(dest, file)
        require(records == compare_runs.load_records(file), "outcome export")
        meta["files"][label] = sha(file)
        meta["counts"][label] = {g: summarize(record) for g, record in records.items()}
    (out/"report.json").write_text(json.dumps(meta, indent=2)+"\n")


def check(out, info):
    meta = json.loads((out/"report.json").read_text())
    use(list(meta["groups"]))
    require(meta["schema"] == 1 and meta["version"] == "16.2.0" and
            meta["groups"] == {g: list(v) for g, v in selected.GROUPS.items()}, "suite changed")
    if info:
        lines = info.read_text().splitlines()
        require(all(sha256+"  "+k in lines for k, sha256 in meta["tools"]["candidate"].items()),
                "package changed")
    runs = []
    for label in ("reference", "candidate"):
        file = out/(label+".tsv.gz")
        require(meta["files"][label] == sha(file), "damaged "+label)
        table = compare_runs.load_records(file)
        require(meta["counts"][label] == {g: summarize(r) for g, r in table.items()}, "bad counts")
        for group, entries in table.items():
            counts = summarize(entries)
            require(counts.get("PASS", 0) > 0, ("empty", group))
            status = meta["exit_codes"][label][group]
            require(status in (0, 1) and (not status or
                    {"FAIL", "XPASS", "ERROR", "UNRESOLVED", "KPASS"}.intersection(counts)),
                    ("unexpected runner failure", group, status))
        runs.append(table)
    total = Counter()
    changed = []
    for group in selected.GROUPS:
        left, right = (r[group] for r in runs)
        if left != right:
            changed.append((group, (left-right).most_common(3), (right-left).most_common(3)))
        total.update(summarize(right))
    print(len(selected.GROUPS), "suites", sum(total.values()), "outcomes", dict(total))
    require(not changed, changed[:8])
    print("All outcome records match including non-passing tests.")


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("path", type=Path)
    p.add_argument("--source", type=Path, help="GCC 16.2 source root, omit to replay reports")
    p.add_argument("--original", type=Path, help="vanilla GCC prefix containing bin/g++")
    p.add_argument("--groups", nargs="+", choices=sorted(GROUPS), default=list(selected.GROUPS))
    p.add_argument("--jobs", type=int, default=4)
    p.add_argument("--info", type=Path)
    args = p.parse_args()
    if args.source:
        if not args.original or args.jobs < 1:
            p.error("--original and positive job count required")
        run_suites(args)
    check(args.path, args.info)
