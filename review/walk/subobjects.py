#!/usr/bin/env python3
"""Compare two cc1plus directories on the same C++ body in a .cc and a header."""
from argparse import ArgumentParser
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile

DRIVER = Path("/usr/bin/g++-14")
READELF = Path("/usr/bin/readelf")
SOURCE = Path(__file__).with_suffix(".cc")
FLAGS = ["-std=c++20", "-O0", "-fPIC", "-fvisibility=default", "-Wsubobject-linkage",
         "-Wattributes", "-fdiagnostics-color=never", "-fdiagnostics-show-option",
         "-frandom-seed=igcc", "-MMD", "-MF", "test.d", "-c", "test.cc", "-o", "test.o"]


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def trial(folder, tmp, header):
    tmp.mkdir()
    env = {"PATH": "/usr/bin:/bin", "LC_ALL": "C", "HOME": str(tmp), "TMPDIR": str(tmp),
           "COMPILER_PATH": str(folder), "SOURCE_DATE_EPOCH": "1760000000"}
    options = dict(cwd=tmp, env=env, capture_output=True, check=True, timeout=60)
    chosen = subprocess.run([DRIVER, "-print-prog-name=cc1plus"], **options).stdout
    if not (folder / "cc1plus").samefile(chosen.decode().strip()):
        raise ValueError("Driver selected the wrong cc1plus")
    (tmp / ("api.hpp" if header else "test.cc")).write_bytes(SOURCE.read_bytes())
    if header:
        (tmp / "test.cc").write_text('#include "api.hpp"\n')
    run = subprocess.run([DRIVER, *FLAGS], **options)
    table = subprocess.run([READELF, "-Ws", "-C", "test.o"], **options).stdout
    raw = {"stdout": run.stdout, "stderr": run.stderr, "symbols": table,
           "object": (tmp / "test.o").read_bytes(), "deps": (tmp / "test.d").read_bytes()}
    tags = []
    for line in table.decode().splitlines():
        fields = line.split(None, 7)
        if (len(fields) == 8 and fields[3] == "FUNC"
                and ("tag<" in fields[7] or fields[7].startswith("_Z3tagI"))):
            tags.append(dict(name=fields[7], bind=fields[4], visibility=fields[5]))
    warnings = [line for line in run.stderr.decode().splitlines() if "[-Wsubobject-linkage]" in line]
    return dict(sha256={k: hashlib.sha256(v).hexdigest() for k, v in raw.items()},
                warnings=warnings, tags=tags, deps=raw["deps"].decode().split())


def sensitive(main, header):
    tags = header["tags"]
    return (len(header["warnings"]) > len(main["warnings"])
            and "api.hpp" in header["deps"] and "api.hpp" not in main["deps"]
            and len({t["name"] for t in tags}) == 4
            and len({(t["bind"], t["visibility"]) for t in tags}) > 1)


def compare(base, candidate):
    folders = {"base": base, "candidate": candidate}
    frontends = {key: sha(folder / "cc1plus") for key, folder in folders.items()}
    if frontends["base"] == frontends["candidate"]:
        raise ValueError("Expected two different cc1plus binaries")
    results = {}
    with tempfile.TemporaryDirectory(prefix="walk-subobjects-") as root:
        for key, folder in folders.items():
            results[key] = {mode: trial(folder, Path(root) / (key + mode), mode == "header")
                            for mode in ("main", "header")}
    matched = results["base"] == results["candidate"]
    return dict(matched=matched, sensitive={k: sensitive(**v) for k, v in results.items()},
                frontends=frontends, driver=sha(DRIVER), readelf=sha(READELF), flags=FLAGS,
                source=sha(SOURCE), script=sha(Path(__file__)),
                results={"both": results["base"]} if matched else results)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("base", type=Path)
    parser.add_argument("candidate", type=Path)
    args = parser.parse_args()
    try:
        report = compare(args.base.resolve(strict=True), args.candidate.resolve(strict=True))
    except subprocess.CalledProcessError as exc:
        print(f"{exc.cmd[0]} failed (exit {exc.returncode})", file=sys.stderr)
        sys.stderr.write((exc.stderr or b"").decode(errors="replace"))
        raise SystemExit(2)
    print(json.dumps(report, indent=2))
    raise SystemExit(0 if report["matched"] and all(report["sensitive"].values()) else 1)
