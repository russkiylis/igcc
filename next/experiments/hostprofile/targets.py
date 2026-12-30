#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Replay the unmodified ISA test on the four timed binaries, in SIDES order."""
from argparse import ArgumentParser, Namespace
from pathlib import Path
from tempfile import TemporaryDirectory

from time_host import SIDES, old, require, save
import target


def run(root,o):
    # Keep hostisa's path layout inside a temporary directory so that even
    # the version and supported-host tests are identical to the original run.
    plain = root/"plain"
    wide = root/"v3"
    plain.mkdir()
    wide.mkdir()
    for name in ("check-host","checksum-options","recipe"):
        (wide/name).symlink_to(o.v3/name)
    (plain/"original").symlink_to(o.plain/"previous")
    (wide/"cc1plus").symlink_to(o.v3/"bolt/cc1plus")
    (plain/"previous").symlink_to(o.plain/"current")
    (wide/"bolt").symlink_to(o.trained/"bolt")
    dest = root/"run"
    dest.mkdir()
    require(len(SIDES)==len(old.SIDES)==4,"image mapping")
    return target.run(dest,Namespace(work=o.work,plain=plain,v3=wide))


if __name__=="__main__":
    p = ArgumentParser(description=__doc__)
    for name in ("work","plain","v3","trained","output"):
        p.add_argument(name,type=lambda s:Path(s).resolve())
    o = p.parse_args()
    require(not o.output.exists(),"new report required")
    with TemporaryDirectory() as tmp:
        data = run(Path(tmp).resolve(),o)
    save(o.output,data)
