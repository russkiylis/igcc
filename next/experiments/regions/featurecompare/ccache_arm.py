# SPDX-License-Identifier: GPL-3.0-or-later
"""Give each trial its own writable copy of a single, pre-edit ccache generation."""
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent/"featurepipeline"))
from check_tools import canonical, digest, need, read
from run_mix import g, ref

CCACHE = Path("/usr/bin/ccache")
KEYS = ("direct_cache_hit", "preprocessed_cache_hit", "cache_miss")


def environment(test, directory):
    need(directory.is_absolute() and directory.resolve() == directory and directory.is_dir()
         and not directory.stat().st_mode & 0o077 and directory.stat().st_uid == os.getuid()
         and read(directory/"ccache.conf")[0] == b"", "not a private empty config")
    env = dict(test.tool.env, CCACHE_DIR=str(directory), CCACHE_CONFIGPATH=str(directory/"ccache.conf"))
    need({k for k in env if k.startswith("CCACHE")} == {"CCACHE_DIR", "CCACHE_CONFIGPATH"}
         and "IGCC_LAB_SESSION" not in env, "unexpected cache setting")
    return env


def output(env, option):
    proc = subprocess.run([CCACHE, option], env=env, stdin=subprocess.DEVNULL,
                          timeout=60, capture_output=True, text=True)
    need(not proc.returncode and not proc.stderr, "could not inspect ccache")
    return proc.stdout


def settings(env):
    version = output(env, "--version").splitlines()[0]
    need(re.fullmatch(r"ccache version [0-9.]+", version), "unknown ccache")
    lines = output(env, "--show-config").splitlines()
    values = {}
    for line in lines:
        name, sep, value = line.rpartition(") ")
        need(sep and name.startswith("("), "unexpected ccache configuration")
        k, sep, v = value.partition(" = ")
        need(sep and k not in values, "invalid ccache record")
        values[k] = v
    need(values["cache_dir"] == env["CCACHE_DIR"] and values["direct_mode"] == "true"
         and values["disable"] == "false" and not values["sloppiness"] and
         not values["remote_storage"] and values["stats"] == "true"
         and not values["prefix_command"] and not values["prefix_command_cpp"],
         "expected ordinary local ccache")
    return version, digest(canonical({k:v.replace(env["CCACHE_DIR"], "<cache>") for k,v in values.items()}))


def stats(env):
    result = {}
    for line in output(env, "--print-stats").splitlines():
        k, v = line.split()
        need(k not in result and v.isdigit(), "bad counter")
        result[k] = int(v)
    return [result[k] for k in KEYS]


def delta(before, after, edges):
    numbers = [b-a for a, b in zip(before, after, strict=True)]
    need(len(numbers) == len(KEYS) and all(type(x) is int and x >= 0 for x in numbers)
         and sum(numbers) == edges, "ccache did not account for every requested compile")
    return numbers


def snapshot(root):
    need(root.is_absolute() and root.resolve() == root and root.is_dir(), "unexpected cache root")
    files = []
    for path in sorted(root.rglob("*")):
        need(not path.is_symlink() and (path.is_file() or path.is_dir()), "nonordinary cache path")
        if path.is_file():
            files.append((str(path.relative_to(root)), digest(read(path, 512<<20)[0])))
    need(len(files) > 1, "empty cache")
    return digest(canonical(files))


def clone(seed, pin, root, test, expected):
    need(not root.exists() and not root.is_symlink() and snapshot(seed) == pin, "changed ccache seed")
    shutil.copytree(seed, root, symlinks=True)
    need(snapshot(root) == pin, "bad ccache clone")
    env = environment(test, root)
    need(settings(env) == expected, "different ccache settings")
    return env


class Fallback(ref.Requests):
    """Only a clean refusal can try ccache. A hit or a failed restore must never be retried."""
    def __init__(self, test, cache, choices, *, env):
        super().__init__(test, cache, choices)
        self.env = env

    def serve(self, key):
        if super().serve(key) is not False:
            return
        src = self.test.keys[key]
        # An exact CMake command and its cwd have already been verified. Hold the
        # Ninja job until its own compiler has finished. No extra compiler pool.
        result = subprocess.run([CCACHE, *self.test.command(src, False)], env=self.env,
                                stdin=subprocess.DEVNULL, capture_output=True, timeout=300)
        need(not result.returncode and not result.stdout and not result.stderr,
             "ccache failed or produced diagnostics")
