#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Download selected pinned inputs. Does not execute downloaded files."""
import argparse
from hashlib import file_digest
import json
from pathlib import Path
import subprocess
import tempfile


def check(path, spec):
    with path.open("rb") as f:
        if file_digest(f, "sha256").hexdigest() != spec["sha256"]:
            raise ValueError("archive digest mismatch for " + spec["name"])


def main():
    projects = json.loads(Path(__file__).with_name("sources.json").read_text())
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("archives", type=Path)
    p.add_argument("--project", choices=[s["name"] for s in projects], action="append")
    args = p.parse_args()
    args.archives.mkdir(exist_ok=True, parents=True)
    for spec in projects:
        if args.project and spec["name"] not in args.project:
            continue
        path = args.archives / spec["archive"]
        if not path.exists():
            url = f"https://codeload.github.com/{spec['repo']}/tar.gz/refs/tags/{spec['tag']}"
            with tempfile.TemporaryDirectory(dir=args.archives) as tmp:
                temp = Path(tmp) / path.name
                subprocess.run(["curl", "--proto", "=https", "-fLsS", "--retry", "3",
                                "-o", str(temp), url], check=True)
                check(temp, spec)
                temp.rename(path)
        check(path, spec)
        print(spec["name"], spec["tag"], "SHA-256 OK")


if __name__ == "__main__":
    main()
