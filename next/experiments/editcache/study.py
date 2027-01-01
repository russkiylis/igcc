#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Time build cache policies on one unmodified CMake/Ninja graph. Private Linux fixture only."""
from argparse import ArgumentParser
from contextlib import chdir, contextmanager
from copy import copy
import json
import os
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent/"leafpilot"), str(HERE.parent/"regions/featurecompare")]
import qt
import ccache_arm as cc
from ccache_arm import canonical, digest, g, need, read, ref
from run_mix import NAME, PROBE, audit, check, h, j, mutate, p
import verify_policy as verify


def configuration(a):
    # This driver-only experiment intentionally uses the same frontend in every
    # run. The trace fixture requires two distinct cc1plus images, so keep its
    # check intact and bind both paths here instead.
    dirs = [a.source/sub for sub in ("commands", "container", "types", "interfaces")]
    qtroot = a.work/"qt6"
    extra = a.private/j.native.QT/"QtCore/6.8.2"
    includes = [qtroot, qtroot/"QtCore", qtroot/"QtGui", extra, extra/"QtCore"]
    flags = h.FIXED + tuple("-I"+str(d) for d in dirs) + tuple("-isystem"+str(d) for d in includes)
    env = dict(PATH="/usr/bin:/bin", LC_ALL="C", SOURCE_DATE_EPOCH="1750000000", TMPDIR=str(a.work))
    tool = SimpleNamespace(env=env, ref=a.trace)
    base = SimpleNamespace(tool=tool, flags=flags, header=qtroot/"QtCore/qtcore-config.h")
    spec = j.wide.platform(base, a)
    sources = [*j.wide.inventory(a.source), j.wide.generated(a)]
    images = {}
    for role, d in (("base", a.control), ("trace", a.trace)):
        images[role] = digest(read(d, 512 << 20)[0])
        image = Path(qt.query(d, "-print-prog-name=cc1plus")).resolve(strict=True)
        images[role+"_cc1plus"] = digest(read(image, 512 << 20)[0])
    need(len(sources) == verify.N and images["base"] == qt.EXP2["cxx"]
         and images["base_cc1plus"] == images["trace_cc1plus"] == qt.EXP2["cc1plus"]
         and a.trace.name == "ig++" and images["trace"] != images["base"]
         and j.native.assembler(a.control, env) == j.native.assembler(a.trace, env), "driver drift")
    ctx = dict(images=images, mkspec=spec, flags=base.flags,
               sources={s.name:digest(read(s)[0]) for s in sources})
    p.sources_checked(ctx)
    return base, sources, ctx


def fresh(a, base, sources, tree):
    if tree.exists():
        need(tree.is_dir() and tree.resolve() == tree and tree == a.work/"tree", "unsafe clean")
        shutil.rmtree(tree)
    tree.mkdir()
    with chdir(tree):
        j.linked.command(base.tool.env, [a.trace, *base.flags, "-c", a.work/"probe.cpp", "-o", g.PROBE])
        qt.configure(base, sources, a.work/"fixture")
        return qt.Plan(base, sources)


def empty(test, directory):
    directory.mkdir(mode=0o700)
    (directory/"ccache.conf").touch(exist_ok=False)
    env = cc.environment(test, directory)
    need(cc.stats(env) == [0]*3, "nonempty cache")
    return env


def run(a, plan, sources, folder, mode, env, edit, reference):
    """The same executable and flags in all arms. The environment selects the policy."""
    test = copy(plan)
    test.tool = copy(plan.tool)
    test.tool.env = dict(env)
    if mode != a.default:
        test.tool.env["IGCC_CACHE"] = "0" if mode == "off" else mode
    before = cc.stats(env)
    log = read(g.NINJA_LOG)[0] if g.NINJA_LOG.exists() else b""
    edges = copy(test)
    if edit == "body":
        edges.outputs = {s:p for s,p in test.outputs.items() if s.name == NAME}
        need(len(edges.outputs) == 1, "missing edited body")
    stamps = ref.dependency_state(edges)
    timed = qt.timed(test, a.jobs)
    counters = cc.delta(before, cc.stats(env), 0 if mode == "off" else len(edges.outputs))
    ref.dependency_state(edges, stamps)
    g.check_noop(test, a.jobs, g.check_edges(edges, log))
    product = ref.outputs(test, sources, folder, reference is None)
    expected = check.output("mixed" if edit == "body" or edit.endswith("-token") else "flag")
    need(product["consumer"] == expected and audit.archive(test, sources) == verify.N,
         "wrong consumer or archive")
    need(reference is None or product == reference, "control mismatch")
    record = dict(mode=mode, edit=edit, counters=counters, edges=len(edges.outputs),
                  output=digest(canonical(product)), **timed)
    verify.step(record, edit, mode)
    print(edit, mode, round(timed["wall_ns"]/1e9, 4), counters, flush=True)
    return record, product


@contextmanager
def patch(edit, test, body, original):
    # body must come first, before any header changes. The source really changes on
    # each run. Ninja must rebuild only its single edge plus the archive and link.
    saved = read(body)[0]
    if edit == "body":
        with p.replaced(body, saved, mutate(saved)):
            yield
        return
    if edit.endswith("-token"):
        with p.replaced(body, saved, mutate(saved)):
            with p.replaced(test.header, original, h.flip(original, "QT_FEATURE_"+edit[:-6])):
                yield
        return
    if edit == "touch":
        changed = original
    elif edit == "comment":
        changed = original + b"// updated configuration comment\n"
    else:
        changed = h.flip(original, "QT_FEATURE_"+edit)
    with p.replaced(test.header, original, changed):
        yield


def experiment(a):
    base, sources, ctx = configuration(a)
    original = read(base.header)[0]
    body, = (s for s in sources if s.name == NAME)
    need(body == a.source/"commands"/NAME and body.resolve() == body, "private body")
    tree = a.work/"tree"
    (a.work/"probe.cpp").write_bytes(PROBE)
    settings = None
    records = []
    with TemporaryDirectory(dir=a.work) as temp:
        temp = Path(temp)
        refs = dict.fromkeys(["cold", *a.edits])
        for name in refs:
            (temp/name).mkdir()
        for i in range(a.pairs):
            order = verify.order(i, a.version)
            pools = {}
            for mode in order:
                test = fresh(a, base, sources, tree)
                with chdir(tree):
                    directory = temp/f"cache-{i}-{mode}"
                    env = empty(test, directory)
                    actual = cc.settings(env)
                    if settings is None:
                        settings = actual
                    need(settings == actual, "different ccache defaults")
                    row, refs["cold"] = run(a, test, sources, temp/"cold", mode, env,
                                            "cold", refs["cold"])
                    records.append(row)
                    if mode != "off":
                        pools[mode] = directory, cc.snapshot(directory)
            with chdir(tree):
                for name in a.edits:
                    for mode in order:
                        with TemporaryDirectory(dir=temp) as tmp:
                            cache = Path(tmp)/"cache"
                            env = (empty(test, cache) if mode == "off" else
                                   cc.clone(*pools[mode], cache, test, settings))
                            with patch(name, test, body, original):
                                row, refs[name] = run(a, test, sources, temp/name, mode,
                                                       env, name, refs[name])
                                records.append(row)
                for folder, pin in pools.values():
                    need(cc.snapshot(folder) == pin, "cross-trial cache writes")
            need(configuration(a)[2] == ctx and read(base.header)[0] == original, "source drift")
        changed = {k:sum(refs[k]["products"][s.name][0] != refs["cold"]["products"][s.name][0]
                         for s in sources) for k in refs}
    doc = dict(format=a.version, compiler=ctx["images"]["base_cc1plus"], driver=ctx["images"]["trace"],
               version=settings[0], settings=settings[1], jobs=a.jobs, pairs=a.pairs,
               edits=a.edits, changed=changed, records=records)
    verify.validate(doc, a.edits, a.jobs, a.pairs)
    p.store(Path("policy.json"), doc)
    verify.summary(doc)


def main():
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("--autogen", type=Path, required=True)
    cli.add_argument("--jobs", type=int, choices=range(1,13), required=True)
    cli.add_argument("--pairs", type=int, choices=(1,2,6), default=2)
    cli.add_argument("--edits", nargs="+", choices=verify.EDITS, required=True)
    cli.add_argument("--adaptive", action="store_true", help="add adaptive as a fourth arm")
    cli.add_argument("--adaptive-default", action="store_true", help="test a driver defaulting to adaptive")
    a = j.native.options(cli)
    a.version = 2 if a.adaptive or a.adaptive_default else 1
    a.default = "adaptive" if a.adaptive_default else "preprocess"
    a.autogen = a.autogen.resolve(strict=True)
    a.mkspec = None
    need(a.frozen and a.private and not a.sysroot and a.jobs <= len(os.sched_getaffinity(0))
         and verify.edits(a.edits), "invalid setup")
    g.safe(a.work)
    j.native.prepare(a)
    need(not any(f.is_symlink() for f in a.source.rglob("*")), "unsafe project path")
    a.source = shutil.copytree(a.source, a.work/"project", symlinks=True)
    with chdir(a.work):
        experiment(a)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        tb, steps = exc.__traceback__, []
        while tb:
            name = Path(tb.tb_frame.f_code.co_filename).stem
            if name in ("study", "ccache_arm", "qt", "ninja_graph", "verify_policy",
                        "run_holdout", "parallel", "audit", "native", "trial"):
                steps.append(f"{name}@{tb.tb_lineno}")
            tb = tb.tb_next
        print(" ".join(steps), ref.reason(exc), file=sys.stderr)
        sys.exit(2)
