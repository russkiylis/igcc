#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Compare a group input checker with independent path-selection observations."""
from argparse import ArgumentParser
from contextlib import chdir
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from paths import select
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"featureindex"))
from precompute import packed,signature,need


def compare(checker):
    root = Path.cwd()
    selected = root/"selected.h"
    selected.write_bytes(b"#define QT_FEATURE_demo 1\n")
    left,right = root/"left.h",root/"next.h"
    left.write_bytes(b"const char *file = __FILE__;\n")
    os.link(left,right)
    alias = root/"alias.h"
    missing = root/"missing.h"
    alias.symlink_to("left.h")
    missing.symlink_to("absent.h")
    raw = [bytes(path) for path in (selected,left,alias,missing)]
    names = [b"h"+path for path in raw]
    payload = packed(selected,raw)

    def read():
        return signature(checker,payload),select(names,[bytes(selected),bytes(left)],frozen=True)

    before = read()
    values = {}

    def record(name):
        nonlocal before
        now = read()
        values[name] = dict(index_changed=before[0]!=now[0],route_changed=before[1]!=now[1])
        before = now

    alias.unlink()
    alias.symlink_to("next.h")
    record("different_canonical_name")
    alias.unlink()
    alias.symlink_to(right)
    record("same_destination_other_chain")
    missing.unlink()
    missing.symlink_to("still-missing.h")
    record("different_broken_link")
    (root/"still-missing.h").write_bytes(b"now present\n")
    record("previously_missing_appeared")
    left.write_bytes(b"edited header bytes\n")
    record("same_name_changed_contents")
    selected.write_bytes(b"#define QT_FEATURE_demo -1\n")
    record("permitted_edit")
    for name in ("different_canonical_name","previously_missing_appeared","same_name_changed_contents"):
        need(values[name]["index_changed"],"critical change missed")
    need(not values["permitted_edit"]["index_changed"],"selected header invalidated group")
    return values


if __name__=="__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("--checker",type=Path,required=True)
    cli.add_argument("--scratch",type=Path,required=True)
    args = cli.parse_args()
    try:
        os.umask(0o077)
        checker = args.checker.resolve(strict=True)
        with TemporaryDirectory(dir=args.scratch.resolve(strict=True),prefix="igcc-routes-") as tmp,chdir(tmp):
            print(json.dumps(compare(checker),sort_keys=True))
    except Exception as exc:
        print("Comparison refused",type(exc).__name__,file=sys.stderr)
        sys.exit(2)
