#!/usr/bin/env python3
"""Download pinned GitHub archives and, separately, prepare an offline source tree."""
import argparse
from hashlib import file_digest
import json
from pathlib import Path
import shutil
import subprocess
import tarfile
from tempfile import TemporaryDirectory


def verify(archive, spec):
    with archive.open("rb") as f:
        if file_digest(f, "sha256").hexdigest() != spec["sha256"]:
            raise ValueError(f"SHA-256 mismatch: {archive.name}")
    with tarfile.open(archive, mode="r:gz") as t:
        top = t.next()
        if (not top.isdir() or len(Path(top.name).parts) != 1
                or top.name in (".", "..", "/") or t.pax_headers.get("comment") != spec["commit"]):
            raise ValueError(f"Unexpected archive: {archive.name}")
    return top.name


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("mode", choices=("fetch", "check", "extract"))
    ap.add_argument("archives", type=Path)
    ap.add_argument("--root", type=Path)
    ap.add_argument("--only", choices=("real", "ide"))
    opts = ap.parse_args()
    if (opts.mode == "extract") != (opts.root is not None):
        ap.error("Use --root only with extract, specifying a fresh directory")
    rows = json.loads(Path(__file__).with_name("sources.json").read_text())
    if opts.mode == "fetch":
        opts.archives.mkdir(exist_ok=True, parents=True)
    if opts.root:
        opts.root.mkdir()
    for row in rows:
        if opts.only and (row["dest"] == "ide") != (opts.only == "ide"):
            continue
        arc = opts.archives / row["archive"]
        if opts.mode == "fetch" and not arc.exists():
            url = f"https://codeload.github.com/{row['repo']}/tar.gz/refs/tags/{row['tag']}"
            with TemporaryDirectory(dir=opts.archives) as tmp:
                blob = Path(tmp) / arc.name
                subprocess.run(["curl", "--proto", "=https", "-fLSs", "--retry", "3",
                                "-o", str(blob), url], check=True)
                verify(blob, row)
                blob.rename(arc)
        top = verify(arc, row)
        if opts.root:
            dest = opts.root / row["dest"]
            with TemporaryDirectory(dir=opts.root) as tmp:
                with tarfile.open(arc, mode="r:gz") as t:
                    t.extractall(tmp, filter="data")
                if dest.exists():
                    dest.rmdir()  # Empty gitlink in the Qt superproject.
                shutil.move(Path(tmp) / top, dest)
            if not (dest / "CMakeLists.txt").is_file():
                raise ValueError(dest)
        print(row["repo"], row["commit"], row["sha256"])


if __name__ == "__main__":
    main()
