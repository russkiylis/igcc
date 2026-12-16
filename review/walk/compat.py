#!/usr/bin/env python3
"""Compare focused template diagnostics, objects, dependencies and execution on Debian."""
import argparse
from collections import Counter
from hashlib import sha256
from pathlib import Path
import subprocess
import tempfile

from build import HERE, limit

DRIVER = "/usr/bin/g++-14"


def symbols(obj, env):
    lines = subprocess.check_output(["readelf", "-Ws", obj], text=True, env=env)
    entries = []
    for line in lines.splitlines():
        fields = line.split()
        if len(fields) == 8 and fields[3] == "FUNC" and "visible_case" in fields[-1]:
            entries.append((fields[-1], fields[4], fields[5]))
    if len(entries) != 18 or len({r[0] for r in entries}) != 18:
        raise ValueError("Missing visibility cases")
    return sorted(entries)


def verify(folder, tmp, abi, bad, visibility=None):
    env = {"PATH": "/usr/bin:/bin", "LC_ALL": "C", "HOME": str(tmp), "TMPDIR": str(tmp),
           "COMPILER_PATH": str(folder), "SOURCE_DATE_EPOCH": "1760000000"}
    chosen = subprocess.check_output([DRIVER, "-print-prog-name=cc1plus"], env=env, text=True)
    if not (folder/"cc1plus").samefile(chosen.strip()):
        raise ValueError("Wrong frontend")
    paths = [tmp/name for name in ("case.o", "case.d", "case")]
    for f in paths:
        f.unlink(missing_ok=True)
    common = [DRIVER, "-std=c++20", "-frandom-seed=igcc", "-fdiagnostics-color=never",
              "-Wabi-tag", f"-fabi-version={abi}", f"-DWALK_BAD={bad}"]
    if visibility:
        common.extend(["-fPIC", "-fvisibility="+visibility])
    fixture = "visibility.cc" if visibility else "cases.cc"
    options = ["-fsyntax-only"] if bad else ["-O0", "-g", "-MD", "-MF", "case.d", "-c", "-o", "case.o"]
    p = subprocess.run([*common, *options, HERE/fixture], env=env, cwd=tmp,
                       capture_output=True, timeout=60)
    if p.returncode != int(bool(bad)) or (bad and b"pack" not in p.stderr):
        raise ValueError(f"Unexpected result with ABI {abi}, test {bad}, exit {p.returncode}")
    outputs = [p.stdout, p.stderr]
    if not bad:
        outputs += [f.read_bytes() for f in paths[:2]]
        subprocess.run([DRIVER, "case.o", "-o", "case"], env=env, cwd=tmp, check=True, timeout=60)
        subprocess.run([tmp/"case"], env=env, cwd=tmp, check=True, timeout=10)
    return tuple(sha256(data).digest() for data in outputs), symbols(paths[0], env) if visibility else []


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("base", type=Path)
    p.add_argument("candidate", type=Path)
    p.add_argument("--visibility", action="store_true", help="run the separate ELF visibility cases")
    args = p.parse_args()
    limit()
    base = args.base.resolve(strict=True)
    candidate = args.candidate.resolve(strict=True)
    if (base/"cc1plus").samefile(candidate/"cc1plus"):
        raise ValueError("Expected two distinct frontends")
    with tempfile.TemporaryDirectory(prefix="walk-check-", dir=candidate.parent) as temp:
        for abi in (0, 14):
            if args.visibility:
                for vis in ("default", "hidden"):
                    original = verify(base, Path(temp), abi, 0, vis)
                    if verify(candidate, Path(temp), abi, 0, vis) != original:
                        raise ValueError(f"Visibility mismatch, ABI {abi} {vis}")
                    counts = Counter((bind, access) for name, bind, access in original[1])
                    print("ABI", abi, vis, "matched", sorted(counts.items()))
                continue
            for bad in range(5):
                check = lambda folder: verify(folder, Path(temp), abi, bad)
                if check(base) != check(candidate):
                    raise ValueError(f"Mismatch with ABI {abi}, test {bad}")
    if not args.visibility:
        print("2 valid and 8 invalid pairs matched, both executables ran for both ABIs")
