#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Compare stock and traced GCC 16.2 cc1plus on small C++20 sources, without Qt."""
from argparse import ArgumentParser
from collections import Counter
from contextlib import chdir
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

import direct
from store import canonical, dependencies, digest, need, parse

MAIN, HEADER = Path("case.cc"), Path("settings.h")
START = '#include "settings.h"\n'
EPOCH = 1750000000
FLAGS = ("-quiet", "-nostdinc", "-std=gnu++20", "-O0", "-g", "-fPIC",
         "-frandom-seed=regions", "-fdiagnostics-color=never", "-Werror=date-time")
OUTPUTS = (Path("file.s"), Path("file.d"))
REGIONS, SEARCH = Path("events"), Path("search")
CACHE = Path("cache")


def write(path, text, delta=0):
    Path(path).write_text(text, encoding="ascii")
    os.utime(path, (EPOCH + delta,) * 2)


def compile_one(image, flags, trace):
    for path in (*OUTPUTS, REGIONS, SEARCH):
        path.unlink(missing_ok=True)
    env = dict(PATH="/usr/bin:/bin", TMPDIR=str(Path.cwd()), LC_ALL="C", SOURCE_DATE_EPOCH=str(EPOCH))
    if trace:
        env.update(IGCC_EXPERIMENT_REGIONS=str(REGIONS), IGCC_EXPERIMENT_SEARCH=str(SEARCH))
    cmd = [image, *FLAGS, *flags, "-MD", "file.d", "-MT", "file.o", MAIN, "-o", "file.s"]
    p = subprocess.run(cmd, env=env, stdin=subprocess.DEVNULL, capture_output=True, timeout=30)
    return p.returncode, p.stdout, p.stderr, *(f.read_bytes() if f.exists() else None for f in OUTPUTS)


def check_regions(raw, records):
    # Each file name marks one buffer push. A tuple names an exact discarded token.
    expected = [b"regions 1"]
    visits, ranges, sizes = Counter(), {}, {}
    for event in records:
        name = event[0] if isinstance(event, tuple) else event
        path = Path(name)
        st = path.stat()
        key = st.st_dev, st.st_ino
        if isinstance(event, tuple):
            token = str(event[1]).encode()
            data = path.read_bytes()
            need(data.count(token) == 1, ("ambiguous fixture", name, token))
            slot = data.index(token), len(token)
            ranges.setdefault(key, []).append(slot)
            expected.append(b"d %d %d %d %d" % (*key, *slot))
        else:
            visits[key] += 1
            sizes[key] = st.st_size
            expected.append(b"f %d %d %d" % (*key, st.st_size))
    expected.append(b"end %d %d" % (sum(visits.values()), sum(map(len, ranges.values()))))
    need(raw == b"\n".join(expected) + b"\n", ("unexpected region records", raw, expected))
    filtered = {k: (sizes[k], v) for k, v in ranges.items() if visits[k] == 1}
    need(parse(raw) == filtered, "changed interpretation of repeated visits")


def check_search(raw, flags, extra, reject):
    parts = raw.split(b"\0")
    entries = parts[1:-2]
    need(parts[:1] == [b"lookups 1"] and parts[-2:] == [b"end %d" % len(entries), b""],
         "incomplete search trace")
    need((b"x" in entries) == reject, ("unexpected unsupported marker", entries))
    expected = [b"i" + opt[2:].encode() for opt in flags]
    expected += [b"hcase.cc", b"pcase.cc.gch", b"hsettings.h", b"psettings.h.gch", *extra]
    need([s for s in entries if s != b"x"] == expected, ("unexpected search order", entries, expected))
    if reject:
        try:
            direct.queries(raw)
        except ValueError:
            return
        raise AssertionError("unsupported lookup accepted")
    need(direct.queries(raw) == sorted(set(expected)), "lookup parser disagrees")


class Probe:
    def __init__(self, ref, trial):
        self.ref, self.trial = ref, trial
        self.count = 0
        self.previous = None
        CACHE.mkdir(mode=0o700)
        write(MAIN, START)

    def version(self, header, records=(), *, flags=(), extra=(), reject=False,
                delta=0, diagnostic=b"", error=False, hit=None, changed=None):
        write(HEADER, header, delta)
        action = digest(canonical([FLAGS, flags]))
        # A real lookup cannot inspect the next compilation's trace. In particular,
        # changing a discarded digit may make two formerly distinct headers equal.
        try:
            cached = direct.get(CACHE, action, HEADER)
        except ValueError as err:
            if not reject or str(err) != "missing or duplicate selected file":
                raise
            cached = None
        ref = compile_one(self.ref, flags, False)
        run = compile_one(self.trial, flags, True)
        need(ref == run, "status, stdout, diagnostics, assembly or dependency mismatch")
        status, stdout, stderr, asm, dep = run
        need(not stdout and status == int(error) and dep and (error or asm), ("status", status, stderr[:300]))
        need(diagnostic in stderr if diagnostic else not stderr, ("diagnostics", stderr[:300]))
        if changed is not None:
            need((asm != self.previous) == changed, "unexpected assembly transition")
        self.previous = asm
        raw, search = REGIONS.read_bytes(), SEARCH.read_bytes()
        check_regions(raw, (MAIN, HEADER, *records))
        check_search(search, flags, extra, reject)
        paths = list(dict.fromkeys(Path(n) for n in (MAIN, HEADER, *records) if not isinstance(n, tuple)))
        need(dependencies(dep) == paths, ("unexpected dependency list", dep))
        need((cached[0] if cached else None) == hit, ("unexpected direct decision", hit))
        if cached:
            need(cached[1:] == (asm, dep), "stale direct hit")
        if not reject and not error and not diagnostic and not cached:
            direct.put(CACHE, action, dep, HEADER, raw, search, asm)
        self.count += 1


def branches(p):
    def body(a, b, cond, alt):
        return f"""int choose() {{
#if {cond}
  return {a};
#elif {alt}
  return {b};
#else
  return 333;
#endif
#if 0
#define MUTED 456
  int ignored[] = {{ 0, 013, 0xab, 15u, 3.2, 1234567890123456789 }};
#endif
}}
"""
    for a, b, cond, alt, skipped, hit, changed in (
        (111, 222, 0, 1, (111, 333), None, None),
        (117, 222, 0, 1, (117, 333), "skipped", False),
        (117, 229, 0, 1, (117, 333), None, True),
        (117, 229, 0, 0, (117, 229), None, True),
        (117, 229, 1, 0, (229, 333), None, True),
        (111, 222, 0, 1, (111, 333), "exact", True),
    ):
        p.version(body(a, b, cond, alt), tuple((HEADER, n) for n in skipped), hit=hit, changed=changed)


def repeated(p):
    write(MAIN, "#define N 1\n" + START + "#undef N\n#define N 0\n" + START)
    for n in (111, 117):
        text = f"#if N\nint a(){{return {n};}}\n#else\nint b(){{return 222;}}\n#endif\n"
        p.version(text, ((HEADER, 222), HEADER, (HEADER, n)), changed=True)


def once(p):
    text = "#pragma once\n#if 0\nint x = 311;\n#endif\n#ifdef SEEN\n#define TWICE 1\n#endif\n#define SEEN\n"
    write("twin.h", text)
    write(MAIN, START + '#include "twin.h"\n#ifdef TWICE\nint n = 101;\n#else\nint n = 202;\n#endif\n')
    p.version(text, ((HEADER, 311), (MAIN, 101)), extra=(b"htwin.h",), reject=True)
    p.version(text.replace("311", "317"), ((HEADER, 317), "twin.h", ("twin.h", 311), (MAIN, 202)),
              extra=(b"htwin.h",), changed=True)
    p.version(text, ((HEADER, 311), (MAIN, 101)), extra=(b"htwin.h",), reject=True, changed=True)


def presence(p):
    text = '#if __has_include("feature.h")\nint n = 101;\n#else\nint n = 202;\n#endif\n'
    for present in (False, True, False):
        if present:
            write("feature.h", "// available\n")
        else:
            Path("feature.h").unlink(missing_ok=True)
        p.version(text, ((HEADER, 202 if present else 101),), extra=(b"hfeature.h",), changed=True)


def directory(p):
    Path("fallback").mkdir()
    write("fallback/choice.h", "#define VALUE 101\n")
    flags = ("-Igenerated", "-Ifallback")
    text = "#include <choice.h>\nint n = VALUE;\n"
    a, b = "generated/choice.h", "fallback/choice.h"
    p.version(text, (b,), flags=flags, extra=(b"hfallback/choice.h",))
    Path("generated").mkdir()
    p.version(text, (b,), flags=flags, extra=(b"hgenerated/choice.h", b"hfallback/choice.h"), changed=False)
    write(a, "#define VALUE 202\n")
    p.version(text, (a,), flags=flags, extra=(b"hgenerated/choice.h",), changed=True)


def diagnostics(p):
    text = "#if 0\nint n = 311;\n#endif\n"
    p.version(text + "#error expected\n", ((HEADER, 311),), error=True, diagnostic=b"error: #error expected")
    p.version(text + "int n = 222;\n", ((HEADER, 311),), changed=True)


def timestamp(p, joined=False):
    text = "#pragma GCC system_header\n"
    if joined:
        text += "#define JOIN(x,y) x##y\nconst char *stamp = JOIN(__TIME,STAMP__);\n"
        need("__TIMESTAMP__" not in text, "unexpected literal timestamp")
    else:
        text += "const char *stamp = __TIMESTAMP__;\n"
    for delta in (0, 2):
        p.version(text, delta=delta, changed=True, reject=True)


def clocks(p):
    for macro in ("__DATE__", "__TIME__"):
        p.version(f"#pragma GCC system_header\nconst char *stamp = {macro};\n", reject=True)


def dependency(p):
    text = '#pragma GCC dependency "stamp.h"\nint n = 101;\n'
    for delta in (0, 3):
        write("stamp.h", "// input\n", delta)
        p.version(text, extra=(b"hstamp.h",), reject=True, diagnostic=b"older than" if delta else b"")


def embed(p):
    write("resource.h", "bytes\n")
    text = '#if __has_embed("resource.h")\nint n = 101;\n#endif\n'
    p.version(text, extra=(b"hresource.h",), reject=True)


CASES = dict(branches=branches, repeated=repeated, once=once, presence=presence,
             directory=directory, diagnostics=diagnostics, timestamp=timestamp,
             joined=lambda p: timestamp(p, True), clocks=clocks, dependency=dependency, embed=embed)


def main():
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("reference", type=Path)
    cli.add_argument("trial", type=Path)
    cli.add_argument("--cases", nargs="+", choices=CASES, default=list(CASES))
    opt = cli.parse_args()
    ref, trial = (x.resolve(strict=True) for x in (opt.reference, opt.trial))
    need(not ref.samefile(trial), "need independent compilers")
    count = 0
    for name in opt.cases:
        with TemporaryDirectory() as folder, chdir(folder):
            p = Probe(ref, trial)
            CASES[name](p)
            count += p.count
            print(name, p.count, "matched", flush=True)
    print(count, "versions checked against fresh independent compilations")


if __name__ == "__main__":
    main()
