#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Measure consecutive saves in a persistent CMake build with a single local ccache."""
from argparse import ArgumentParser
from contextlib import chdir
import os
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory

import study as s
from study import NAME, PROBE, cc, h, j, need, p, read, verify

CASES = ["cold", "body", "filesystemwatcher-token", "comment-token", "datestring-token"]


def experiment(a):
    base, sources, ctx = s.configuration(a)
    body, = (f for f in sources if f.name == NAME)
    need(body == a.source/"commands"/NAME and body.resolve() == body, "not the private copy")
    tree = a.work/"tree"
    (a.work/"probe.cpp").write_bytes(PROBE)
    header = read(base.header)[0]
    cpp = read(body)[0]
    flag = h.flip(header, "QT_FEATURE_filesystemwatcher")
    comment = flag+b"// updated configuration comment\n"
    date = h.flip(header, "QT_FEATURE_datestring")
    settings = None
    records = []
    refs = dict.fromkeys(CASES)
    with TemporaryDirectory(dir=a.work) as directory:
        root = Path(directory)
        for k in refs:
            (root/k).mkdir()

        def timed(name):
            row, refs[name] = s.run(a, test, sources, root/name, mode, env, name, refs[name])
            records.append(row)

        for i in range(2):
            for mode in verify.order(i, 2):
                test = s.fresh(a, base, sources, tree)
                with chdir(tree):
                    env = s.empty(test, root/f"cache-{i}-{mode}")
                    actual = cc.settings(env)
                    if settings is None:
                        settings = actual
                    need(settings == actual, "different cache settings")
                    timed("cold")
                    with p.replaced(body, cpp, s.mutate(cpp)):
                        timed("body")
                        with p.replaced(base.header, header, flag):
                            timed("filesystemwatcher-token")
                            with p.replaced(base.header, flag, comment):
                                timed("comment-token")
                                with p.replaced(base.header, comment, date):
                                    timed("datestring-token")
                need(s.configuration(a)[2] == ctx and read(base.header)[0] == header, "source drift")
        changed = {"cold":0}
        for previous, name in zip(CASES, CASES[1:]):
            changed[name] = sum(refs[name]["products"][f.name][0] !=
                                refs[previous]["products"][f.name][0] for f in sources)
    need(changed["body"] == 1 and changed["comment-token"] == 0 and
         changed["datestring-token"] > 0, "wrong effects")
    data = dict(format=1, compiler=ctx["images"]["base_cc1plus"], driver=ctx["images"]["trace"],
                version=settings[0], settings=settings[1], jobs=a.jobs,
                changed=changed, records=records)
    validate(data, a.jobs)
    p.store(Path("series.json"), data)
    print("consecutive changes", changed, flush=True)


def validate(data, jobs):
    need(set(data) == verify.TOP-{"pairs", "edits"} and type(data["format"]) is int
         and data["format"] == 1 and data["compiler"] == verify.FRONTEND
         and verify.pin(data["driver"]) and verify.pin(data["settings"])
         and data["version"] == "ccache version 4.11.2" and type(data["jobs"]) is int
         and data["jobs"] == jobs and 1 <= jobs <= 12 and set(data["changed"]) == set(CASES)
         and type(data["records"]) is list, "bad series")
    schedule = [(m,e) for i in range(2) for m in verify.order(i, 2) for e in CASES]
    outputs = {}
    for row, (mode, name) in zip(data["records"], schedule, strict=True):
        verify.step(row, name, mode)
        need(row["output"] == outputs.setdefault(name, row["output"]), "unequal products")
        n = data["changed"][name]
        need(type(n) is int and 0 <= n <= row["edges"], "bad change count")
    need(outputs["cold"] != outputs["body"] and
         outputs["filesystemwatcher-token"] == outputs["comment-token"] and
         outputs["comment-token"] != outputs["datestring-token"], "unexpected transition")


def main():
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("--autogen", type=Path, required=True)
    cli.add_argument("--jobs", type=int, choices=range(1,13), required=True)
    cli.add_argument("--adaptive-default", action="store_true")
    a = j.native.options(cli)
    a.default = "adaptive" if a.adaptive_default else "preprocess"
    a.autogen = a.autogen.resolve(strict=True)
    a.mkspec = None
    need(a.frozen and a.private and not a.sysroot and a.jobs <= len(os.sched_getaffinity(0)),
         "invalid setup")
    s.g.safe(a.work)
    j.native.prepare(a)
    need(not any(f.is_symlink() for f in a.source.rglob("*")), "unsafe project path")
    a.source = shutil.copytree(a.source, a.work/"project", symlinks=True)
    with chdir(a.work):
        experiment(a)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        tb, lines = exc.__traceback__, []
        while tb:
            stem = Path(tb.tb_frame.f_code.co_filename).stem
            if stem in ("series", "study", "verify_policy", "ccache_arm", "qt", "ninja_graph", "run_mix"):
                lines.append(f"{stem}@{tb.tb_lineno}")
            tb = tb.tb_next
        print(" ".join(lines), s.ref.reason(exc), file=sys.stderr)
        sys.exit(2)
