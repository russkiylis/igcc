#!/usr/bin/env python3
"""Reproduce a specific GCC 14 ICE. A passing report is evidence of a bug."""
from argparse import ArgumentParser
import json
from pathlib import Path
import re
import subprocess
import tempfile

from subobjects import DRIVER, FLAGS, sha

SOURCE = Path(__file__).with_suffix(".cc")
ORIGINAL = "2b3f207f7fc97e9475558b1a0065762af3a1b879c74b16df0f3cb48b45924ad2"
SITE = "api.hpp:8:8: internal compiler error: Segmentation fault"
ENV = {"PATH": "/usr/bin:/bin", "LC_ALL": "C", "SOURCE_DATE_EPOCH": "1760000000"}
FRAME = re.compile(r"(?m)^0x[0-9a-fA-F]+\s+(\w+)\(")


def diagnose(code, stderr, object_created, stdout_empty, require_trace):
    lines = stderr.splitlines()
    names = FRAME.findall(stderr)
    namespace = {"decl_namespace_context", "decl_anon_ns_mem_p"}
    finish = {"finish_struct", "finish_struct_1", "constrain_class_visibility"}
    # Inlining can remove individual frames. Do not compare addresses or whole traces.
    if any(name in namespace and finish.intersection(names[i+1:]) for i, name in enumerate(names)):
        trace = "confirmed"
    elif not names and not re.search(r"(?m)^0x[0-9a-fA-F]+ ", stderr):
        trace = "missing"
    else:
        trace = "unexpected"
    site = (lines[:2] == ["In file included from test.cc:1:", SITE]
            and stderr.count("internal compiler error") == 1 and "struct API {" in stderr)
    reproduced = (code == 1 and site and not object_created and stdout_empty
                  and (trace == "confirmed" or (trace == "missing" and not require_trace)))
    return dict(exit=code, site_matches=site, trace=trace, frames=names,
                object_created=object_created, stdout_empty=stdout_empty, reproduced=reproduced)


def trial(tmp, folder, target, require_trace):
    tmp.mkdir()
    env = ENV | {"HOME": str(tmp), "TMPDIR": str(tmp)}
    if folder is not None:
        env["COMPILER_PATH"] = str(folder)
    options = dict(cwd=tmp, env=env, capture_output=True, text=True, timeout=60)
    selected = subprocess.run([DRIVER, "-print-prog-name=cc1plus"], check=True, **options)
    cc1plus = Path(selected.stdout.strip())
    expected = folder or (Path("/usr/libexec/gcc") / target / "14")
    if not cc1plus.samefile(expected / "cc1plus"):
        raise ValueError("Wrong cc1plus")

    def compile_body(name, header):
        cwd = tmp / name
        cwd.mkdir()
        (cwd / ("api.hpp" if header else "test.cc")).write_bytes(SOURCE.read_bytes())
        if header:
            (cwd / "test.cc").write_text('#include "api.hpp"\n')
        run = subprocess.run([DRIVER, *FLAGS], **(options | {"cwd": cwd}))
        obj = cwd / "test.o"
        if header:
            return diagnose(run.returncode, run.stderr, obj.exists(), not run.stdout, require_trace)
        return dict(exit=run.returncode, object_created=obj.exists(),
                    ok=run.returncode == 0 and obj.is_file() and obj.stat().st_size > 0)

    return dict(cc1plus=sha(cc1plus), main=compile_body("main", False), header=compile_body("header", True))


def compare(base, candidate, require_candidate_trace):
    if sha(SOURCE) != ORIGINAL:
        raise ValueError("Expected the original subobjects_ice.cc")
    target = subprocess.check_output([DRIVER, "-dumpmachine"], env=ENV, text=True, timeout=15).strip()
    folders = {"system": None, "base": base, "candidate": candidate}
    with tempfile.TemporaryDirectory(prefix="walk-subobjects-ice-") as root:
        results = {key: trial(Path(root) / key, folder, target,
                              key == "system" or (key == "candidate" and require_candidate_trace))
                   for key, folder in folders.items()}
    if len({item["cc1plus"] for item in results.values()}) != len(results):
        raise ValueError("Expected three different cc1plus binaries")
    reproduced = all(item["main"]["ok"] and item["header"]["reproduced"] for item in results.values())
    return dict(expected_ice_reproduced=reproduced, site=SITE, source=ORIGINAL, driver=sha(DRIVER),
                script=sha(Path(__file__)), target=target, flags=FLAGS,
                require_candidate_trace=require_candidate_trace, results=results)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("base", type=Path)
    parser.add_argument("candidate", type=Path)
    parser.add_argument("--require-candidate-trace", action="store_true")
    args = parser.parse_args()
    report = compare(args.base.resolve(strict=True), args.candidate.resolve(strict=True),
                     args.require_candidate_trace)
    print(json.dumps(report, indent=2))
    raise SystemExit(0 if report["expected_ice_reproduced"] else 1)
