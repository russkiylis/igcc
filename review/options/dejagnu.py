#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Replay the comparison of normalized DejaGNU records from installed packages."""
from argparse import ArgumentParser
from ast import literal_eval
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests"))
import reference

STOCK = ROOT / "releases/0.4.0/amd64/dejagnu/stock"


def check(directory):
    version = (directory/"build-info").read_text().splitlines()[0].split("~")[-1]
    files = (directory/(version+".sha256")).read_text().splitlines()
    expected = {line[66:]: line[:64] for line in files[:2]}
    path = directory/"dejagnu"
    programs = None
    for family in reference.FAMILIES:
        records = reference.read(STOCK, family)
        with reference.use(family):
            candidate = reference.compare_runs.load_records(path/(family+".tsv.gz"))
        if candidate != records:
            raise ValueError("different outcome records for "+family)
        counts = reference.summarize(records)
        lines = (path/("compare-"+family+".log")).read_text().splitlines()
        if len(lines) != 4 + 2 * len(records) or lines[2] != "Reference inputs and toolchain match":
            raise ValueError("incomplete reference check")
        if f"{family} {counts}" not in lines[:2]:
            raise ValueError("different reference totals")
        for index, (name, outcomes) in enumerate(records.items()):
            header, summary = lines[3+index*2:5+index*2]
            expected_totals = reference.summarize({name: outcomes})
            if (not re.fullmatch("[a-f0-9]{64} " + re.escape(name) + r"/[^/ ]+\.sum", header) or
                    summary != " ".join(f"{k}={v}" for k, v in expected_totals.items())):
                raise ValueError("unexpected suite "+name)
        log = lines[-1]
        prefix = f"{family} same outcomes {counts} "
        if not log.startswith(prefix):
            raise ValueError("different comparison log for "+family)
        tools = literal_eval(log[len(prefix):])
        if len(tools) != 4 or (programs is not None and tools != programs):
            raise ValueError("tools differ between suites")
        tools_by_name = {Path(k).name: v for k, v in tools.items()}
        if (set(tools_by_name) != {"igcc", "ig++", "cc1", "cc1plus"} or
                tools_by_name["igcc"] != tools_by_name["ig++"] or
                not re.fullmatch("[0-9a-f]{64}", tools_by_name["igcc"]) or
                any(tools_by_name[k] != expected[k] for k in ("cc1", "cc1plus"))):
            raise ValueError("wrong candidate files")
        programs = tools
        print(version, family, len(records), "suites,", counts)
    return programs


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("directory", type=Path)
    check(p.parse_args().directory)
