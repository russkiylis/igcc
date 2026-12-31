#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Print only aggregate phase and child lifetime medians from a verified parallel run."""
from argparse import ArgumentParser
from json import dumps
from pathlib import Path
from statistics import median

from jobs import linked, need
from parallel import load
from verify_parallel import validate


def phases(sample):
    batch = sample["results"]["batch"]
    row = batch["row"]
    spans = batch["group"]["intervals"]
    durations = {name:end-start for name,(start,end) in spans.items()}
    need(len(durations)==6 and linked.CHANGED<=set(durations),"different miss set")
    changed = max(durations[name] for name in linked.CHANGED)
    other = max(value for name,value in durations.items() if name not in linked.CHANGED)
    return dict(setup=row["setup_lookup_ns"],lookup=batch["lookup"]["lookup_ns"],
                build=row["compile_restore_ns"],longest_changed=changed,longest_other=other,
                archive_link=row["archive_ns"]+row["link_ns"])


def summarize(report):
    validate(report)
    result = {}
    for case,rows in report["cases"].items():
        for jobs in report["jobs"]:
            data = [phases(r) for r in rows if r["jobs"]==jobs]
            result[f"{case}-j{jobs}"] = {
                key+"_ms":round(median(x[key] for x in data)/1e6,3) for key in data[0]}
    return result


if __name__=="__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("report",type=Path)
    args = cli.parse_args()
    try:
        print(dumps(summarize(load(args.report)),sort_keys=True))
    except Exception:
        cli.exit(2,"Parallel report refused\n")
