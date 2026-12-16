#!/usr/bin/env python3
"""Check the real installed upgrade in a new isolated user directory. No use of the user's cache."""
from argparse import ArgumentParser
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess

DOC = Path("/usr/share/doc/igcc/build-info")


def sha(file):
    return hashlib.sha256(file.read_bytes()).hexdigest()


def run(work, current, same_frontends=False):
    work = work.resolve()
    if current:
        previous = json.loads((work/"previous.json").read_text())
    else:
        work.mkdir()
    env = dict(PATH="/usr/bin:/bin", HOME=os.environ["HOME"], LC_ALL="C",
               CCACHE_DIR=str(work/"cache"), CCACHE_CONFIGPATH="/dev/null",
               SOURCE_DATE_EPOCH="1760000000", IGCC_TRACE="1")

    def cmd(*args, code=0):
        r = subprocess.run(args, cwd=work, env=env, capture_output=True, text=True, timeout=60)
        if r.returncode != code:
            raise RuntimeError(f"{args} failed with {r.returncode}: {r.stderr[:750]}")
        return r

    version = DOC.read_text().splitlines()[0]
    key = re.search(r"^cache key ([a-f0-9]{32})$", DOC.read_text(), re.M)[1]
    front = Path("/usr/libexec/igcc/14")
    programs = {prog: sha(front/prog) for prog in ("cc1", "cc1plus")}
    expected_key = hashlib.sha256("".join(
        f"{digest}  {prog}\n" for prog, digest in programs.items()).encode()).hexdigest()[:32]
    if key != expected_key:
        raise ValueError("Cache namespace does not identify the installed pair")
    if current:
        if version == previous["version"] or (key == previous["key"]) != same_frontends:
            raise ValueError("Unexpected version or cache namespace for the selected upgrade")
        if (programs == previous["programs"]) != same_frontends:
            raise ValueError("Unexpected frontends for the selected upgrade")
    result = dict(version=version, key=key, programs=programs, languages={})
    for cc, lang, ext, mode in (("igcc", "c", "c", "c17"), ("ig++", "c++", "cc", "c++20")):
        flags = ["-std="+mode, "-O2"]
        src = "computed."+ext
        hdr = "probe-"+ext+".h"
        test = "use."+ext
        if not current:
            (work/src).write_text("unsigned doubled(unsigned n) { return n+n; }\n")
            (work/hdr).write_text("#define IGCC_UPGRADE 119\n")
            (work/test).write_text('#include "'+hdr+'"\nint main(void) { return IGCC_UPGRADE != 119; }\n')
        out = "compute-"+ext+".o"
        argv = [cc, *flags, "-MD", "-MF", ext+".d", "-c", src, "-o", out]
        cmd("ccache", "--zero-stats")
        objects = set()
        for _ in range(2):
            res = cmd(*argv)
            if "cache=depend" not in res.stderr:
                raise ValueError("cache not active: "+res.stderr[:250])
            objects.add(sha(work/out))
        raw = dict(line.split() for line in cmd("ccache", "--print-stats").stdout.splitlines())
        stats = {k: int(raw[k]) for k in ("cache_miss", "direct_cache_hit", "preprocessed_cache_hit")}
        expected_misses = 0 if current and same_frontends else 1
        if len(objects) != 1 or stats["cache_miss"] != expected_misses or sum(stats.values()) != 2:
            raise ValueError(f"{cc}: {objects}, {stats}")
        info = dict(stats=stats, object=objects.pop(), dependency=sha(work/(ext+".d")))
        pch = work/(hdr+".gch")
        check = [cc, *flags, "-H", "-Werror=invalid-pch", "-fsyntax-only", test]
        if current:
            old = previous["languages"][lang]
            if any(info[k] != old[k] for k in ("object", "dependency")) or sha(pch) != old["pch"]:
                raise ValueError(f"{cc}: changed object, dependency file or earlier PCH")
            if same_frontends:
                diagnostics = cmd(*check).stderr
                if "! "+pch.name not in diagnostics:
                    raise ValueError("Existing PCH not used by "+cc)
                info["old_pch"] = "reused"
            else:
                diagnostics = cmd(*check, code=1).stderr
                if "invalid-pch" not in diagnostics or "different GCC executable" not in diagnostics:
                    raise ValueError(diagnostics[:600])
                info["old_pch"] = next(line for line in diagnostics.splitlines() if "invalid-pch" in line)
            # Also execute a normal build, with fallback when the header precompile is stale.
            cmd(cc, *flags, test, "-o", "test-"+ext)
            cmd("./test-"+ext)
            pch.rename(work/(hdr+".previous"))
        cmd(cc, *flags, "-x", lang+"-header", hdr, "-o", pch.name)
        if "! "+pch.name not in cmd(*check).stderr:
            raise ValueError("new PCH not used by " + cc)
        info["pch"] = sha(pch)
        info["new_pch_used"] = True
        result["languages"][lang] = info
        print(version, lang, stats, info.get("old_pch", ""), "new PCH OK", flush=True)
    dest = work/("current.json" if current else "previous.json")
    with dest.open("x") as f:
        f.write(json.dumps(result, indent=2)+"\n")


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("step", choices=("before", "after"))
    p.add_argument("directory", type=Path)
    p.add_argument("--same-frontends", action="store_true",
                   help="expect byte-identical compilers, cache hits and old PCH reuse after upgrade")
    a = p.parse_args()
    if a.same_frontends and a.step != "after":
        p.error("--same-frontends is meaningful only after installation")
    run(a.directory, a.step == "after", a.same_frontends)
