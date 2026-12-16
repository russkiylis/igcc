#!/usr/bin/env python3
"""Compare one Qt channel under full or directives-only preprocessing, with optional ccache."""
import argparse
import json
from pathlib import Path
import re
import shlex
import shutil
import sys
import tempfile

import experiment as e
from experiment import call, digest, require
import once_code as probe
from once_elf import compare


DIRECTIVES = "-fdirectives-only"
MANUAL = ("direct", "full", "partial")
CACHED = ("cache_full", "cache_partial")


def split_command(tokens, intermediate, partial):
    """Only handle the checked Ninja command, never try to act as a general GCC driver."""
    pre = list(tokens)
    pre[pre.index("-c")] = "-E"
    pre[pre.index("-o")+1] = str(intermediate)
    extra = [DIRECTIVES] if partial else []
    # Macro and search flags already applied by -E. Generate .d there using
    # the original -MT and -MF. Preserve all code generation and ABI flags.
    args = iter(tokens[1:])
    code = [tokens[0]]
    sources = 0
    for arg in args:
        if arg in ("-MT", "-MF", "-isystem"):
            next(args)
        elif arg == "-MD" or arg.startswith(("-D", "-I")):
            continue
        elif arg.endswith("/"+probe.CHANNEL[:-2]):
            code.append(str(intermediate))
            sources += 1
        else:
            code.append(arg)
    require(sources == 1 and "-MT" in tokens and "-MF" in tokens and "-MD" in tokens,
            "unexpected Qt channel command")
    return pre+extra, code+extra


def audit(log, counts, partial):
    cache = probe.audit_cache("once", log, counts)
    cmds = [shlex.split(c) for c in re.findall(r"\] Executing:?\s+([^\n]+)", log)]
    first, = [c for c in cmds if "-E" in c]
    second, = [c for c in cmds if "-c" in c and "-E" not in c]
    seen = [DIRECTIVES in c for c in (first, second)]
    require(seen == [partial, partial], "expected preprocessing flags were not used on both passes")
    return cache | {"directives_only": seen}


def record(out, dest, env, tokens, mode):
    obj, dep = (out/tokens[tokens.index(k)+1] for k in ("-o", "-MF"))
    require(obj.is_relative_to(out) and ".." not in obj.parts and obj.name == probe.CHANNEL
            and dep == Path(str(obj)+".d"), "unexpected object path")
    obj.parent.mkdir(parents=True, exist_ok=True)
    obj.unlink(missing_ok=True)
    dep.unlink(missing_ok=True)
    local = env | {"IGCC_CACHE": "0"}
    doc = {}
    with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
        if mode in CACHED:
            local = e.fresh_cache(local, tmp) | {"IGCC_CACHE": "cpp", "CCACHE_NOCPP2": "1"}
            log = dest/(mode+".log")
            partial = mode == "cache_partial"
            messages = call(out, local | {"CCACHE_LOGFILE": str(log)}, *tokens,
                            *([DIRECTIVES] if partial else []))
            doc["cache"] = audit(log.read_text(), e.stats(out, local), partial)
        elif mode == "direct":
            messages = call(out, local, *tokens)
        else:
            intermediate = Path(tmp)/"channel.ii"
            pre, code = split_command(tokens, intermediate, mode == "partial")
            first = call(out, local, *pre)
            raw = intermediate.read_bytes()
            definitions = len(re.findall(rb"(?m)^#define ", raw))
            require((definitions > 0) == (mode == "partial"), "unexpected macro stream")
            doc["intermediate"] = dict(size=len(raw), definitions=definitions, sha256=digest(raw))
            second = call(out, local, *code)
            messages = "\n".join(filter(None, (first, second)))
        require(obj.is_file() and dep.is_file() and "cache-gain.hpp" in dep.read_text(),
                "missing channel output")
        shutil.copyfile(obj, dest/(mode+".o"))
        shutil.copyfile(dep, dest/(mode+".d"))
        if messages:
            (dest/(mode+".diagnostics")).write_text(messages+"\n")
        stripped = Path(tmp)/"stripped.o"
        call(out, env, "objcopy", "--strip-debug", obj, stripped)
        doc.update(object=digest(obj.read_bytes()), stripped=digest(stripped.read_bytes()),
                   dependencies=digest(dep.read_bytes()), diagnostic=digest(messages.encode()))
    return doc


def check_pair(dest, modes, mode):
    fields = ("object", "stripped", "dependencies", "diagnostic")
    delta = [k for k in fields if modes["direct"][k] != modes[mode][k]]
    result = compare((dest/"direct.o").read_bytes(), (dest/(mode+".o")).read_bytes(), limit=0)
    require(result["object_equal"] == ("object" not in delta), "object changed during inspection")
    return dict(different=delta, changed_unique_functions=result["changed_unique_functions"],
                exec_bytes=[result[k]["exec_bytes"] for k in ("left", "right")],
                changes={k: [v["left_only"], v["right_only"]] for k, v in result["changes"].items()
                         if v["left_only"] or v["right_only"]})


def capture(dest, plot, cached):
    require((plot/"qcustomplot.h").is_file(), "qcustomplot.h missing")
    dest.mkdir(mode=0o700)
    with tempfile.TemporaryDirectory(dir=dest, prefix="work-") as tmp:
        out, env, command, info = probe.prepare(Path(tmp), plot, True)
        info["schema"] = "igcc-once-partial-1"
        del info["debug"]
        info["scripts"]["once_partial.py"] = digest(Path(__file__).read_bytes())
        info["runs"] = {}
        info["errors"] = []
        for label, extra in (("g0", ["-g0"]), ("g", [])):
            target = dest/label
            target.mkdir()
            group = info["runs"][label] = dict(extra_flags=extra, modes={}, comparisons={})
            modes = group["modes"]
            for mode in MANUAL+(CACHED if cached else ()):
                try:
                    modes[mode] = record(out, target, env, command+extra, mode)
                    if mode != "direct":
                        diff = check_pair(target, modes, mode)
                        group["comparisons"][mode] = diff
                        print(label, mode, diff["different"], diff["changed_unique_functions"], flush=True)
                except (OSError, RuntimeError, ValueError) as exc:
                    # Keep independently successful records. Do not call a
                    # fallback with unverified flags a successful cache test.
                    info["errors"].append([label, mode])
                    (target/(mode+".error")).write_text(str(exc)+"\n")
                    print(label, mode, "failed, see private .error file", file=sys.stderr)
                    if mode == "direct":
                        break
        e.check_inputs(out)
        (dest/"report.json").write_text(json.dumps(info, indent=2)+"\n")
    return 1 if info["errors"] else 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path, help="new directory")
    parser.add_argument("plot", type=Path, help="directory containing qcustomplot.h")
    parser.add_argument("--ccache", action="store_true", help="also verify both actual ccache misses")
    args = parser.parse_args()
    try:
        sys.exit(capture(args.out.resolve(), args.plot.resolve(), args.ccache))
    except (OSError, RuntimeError, ValueError) as exc:
        print(exc, file=sys.stderr)
        sys.exit(1)
