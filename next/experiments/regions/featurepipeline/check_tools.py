# SPDX-License-Identifier: GPL-3.0-or-later
"""Validate a previously enrolled, externally frozen CMake graph and its toolchain."""
from copy import copy
from pathlib import Path
import os
import shlex
import shutil
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent/"featurevisits"))
from repeated import canonical, digest, h, j, narrow, need, read
from run_mix import g, p, ref
from measure_lookup import pins


def build(path):
    libs = ["-lcrypto"]
    if shutil.which("pkg-config"):
        proc = subprocess.run(["pkg-config", "--cflags", "--libs", "libcrypto"],
                              capture_output=True, timeout=15, text=True)
        if not proc.returncode:
            libs = shlex.split(proc.stdout)
    flags = ["-O3", "-std=c++17", "-pthread", "-Wall", "-Wextra", "-Werror"]
    need(not path.exists() and not path.is_symlink(), "choose a new output")
    subprocess.run([*shlex.split(os.environ.get("CXX", "c++")), *flags, HERE/"images.cc",
                    "-o", path, *libs], check=True, timeout=90)


def query(driver, flag, env):
    response = subprocess.run([driver, flag], env=env, stdin=subprocess.DEVNULL,
                              capture_output=True, timeout=20, text=True)
    need(response.returncode == 0 and not response.stderr and response.stdout.count("\n") == 1,
         "unexpected driver response")
    return response.stdout.rstrip("\n")


def commands(tool, launcher):
    # The GCC driver can be a wrapper with -B. Ask both about the actual executables.
    env = tool.env
    compilers, assemblers = [], []
    for driver in (tool.ref, tool.trial):
        need(query(driver, "-dumpmachine", env) == j.native.trial.TRIPLE and
             query(driver, "-dumpfullversion", env) == "16.2.0", "wrong toolchain")
        compiler = Path(query(driver, "-print-prog-name=cc1plus", env))
        need(compiler.is_absolute(), "unresolved frontend")
        compilers.append(compiler.resolve(strict=True))
        assembler = shutil.which(query(driver, "-print-prog-name=as", env), path=env["PATH"])
        need(assembler, "missing assembler")
        assemblers.append(Path(assembler).resolve(strict=True))
    need(assemblers[0] == assemblers[1] and compilers[0] != compilers[1], "unexpected images")
    return (*compilers, tool.ref, tool.trial, assemblers[0], launcher)


def verified(binary, signature, tasks, width):
    need(width in (1, 2) and digest(read(binary)[0]) == signature, "wrong verifier")
    args = [binary, str(width)]
    for path, pin in tasks:
        args.extend([pin, path])
    proc = subprocess.run(args, env=dict(LC_ALL="C", PATH="/usr/bin:/bin"),
                          stdin=subprocess.DEVNULL, capture_output=True, timeout=30)
    need(not proc.returncode and not proc.stdout and not proc.stderr and
         digest(read(binary)[0]) == signature, "toolchain mismatch")


class Enrolled:
    """Keep only command geometry. Recheck the file bytes on every timed run."""
    def __init__(self, a, identity):
        base, sources, ctx = j.configure(a)
        test, control, sig = ref.configure(a)
        need(identity == sig and sources == control and ctx["kind"] == "object" and
             not ctx["skipped"] and a.frozen is True and a.private and not a.sysroot
             and not a.mkspec and a.work == Path.cwd(), "unexpected fixture")
        p.sources_checked(ctx)
        self.cmd = commands(base.tool, a.launcher)
        images = ctx["images"]
        self.digests = [images[k] for k in ("base_cc1plus", "trace_cc1plus", "base", "trace",
                                             "assembler")] + [digest(read(a.launcher)[0])]
        self.base, self.sources, self.test = base, sources, test
        self.signature = digest(read(a.images)[0])
        self.spec = tuple(getattr(a, k) for k in ("control", "trace", "private", "source",
                                                  "work", "autogen", "launcher", "images"))
        self.ctx = ctx
        self.actions = [h.action(test, s) for s in sources]
        self.probe = digest(read(g.PROBE)[0])

    def check_images(self, a):
        need(self.cmd == commands(self.base.tool, a.launcher), "different program paths")
        verified(a.images, self.signature, zip(self.cmd, self.digests, strict=True),
                 2 if a.jobs >= 3 else 1)

    def check_plan(self, a, expected):
        need(a.frozen is True and a.private and not a.sysroot and not a.mkspec
             and Path.cwd() == a.work and self.spec == tuple(getattr(a, k) for k in
                 ("control", "trace", "private", "source", "work", "autogen", "launcher", "images")),
             "wrong configuration")
        base = self.base
        j.native.private(Path.cwd())
        sources = [*j.wide.inventory(a.source), j.wide.generated(a)]
        need(sources == self.sources and base.header.resolve() == base.header
             and base.header.stat().st_nlink == 1 and digest(read(g.PROBE)[0]) == self.probe
             and digest(read(a.launcher)[0]) == self.digests[-1], "unexpected inputs")
        # Repeat source inventory, script, platform and command checks. Tool hashes
        # are placeholders until check_images has also passed. Nothing launches yet.
        ctx = dict(self.ctx)
        del ctx["actions"]
        ctx["sources"] = {s.name:digest(read(s)[0]) for s in sources}
        need(all(ctx["sources"][k] == v for k, v in base.inputs.items()), "pinned input changed")
        ctx["scripts"] = pins()
        platform = copy(base)
        platform.flags = ()
        need(j.wide.platform(platform, a) == ctx["mkspec"], "platform drift")
        test = g.Plan(base, sources, a.launcher)
        need([h.action(test, src) for src in sources] == self.actions, "changed command")
        commands = {s.name:[test.command(s, False), test.command(s, True), test.env(s, True)]
                    for s in sources}
        identity = digest(canonical([ctx, commands, test.tool.env, self.digests[-1], self.probe]))
        need(identity == expected, "configuration drift")
        return test, sources
