# SPDX-License-Identifier: GPL-3.0-or-later
"""One pre-A Linux snapshot of stopped compiler processes. Excludes drivers and the harness."""
import os
from pathlib import Path
from time import monotonic_ns as now

from session import require


def fields(raw, wanted):
    values = {}
    for line in raw.splitlines():
        key, _, value = line.partition(":")
        if key not in wanted:
            continue
        items = value.split()
        require(key not in values and len(items) == 2 and items[0].isdecimal()
                and items[1] == "kB", "bad memory counter")
        values[key] = int(items[0])
    require(set(values) == wanted, "missing rollup fields")
    return values


def parent(pid):
    lines = (Path("/proc")/str(pid)/"status").read_text().splitlines()
    (ppid,) = [row.split()[1] for row in lines if row.startswith("PPid:")]
    (uids,) = [row.split()[1:] for row in lines if row.startswith("Uid:")]
    require(len(uids) == 4 and set(uids) == {str(os.getuid())} and int(ppid) > 0, "other owner")
    return int(ppid)


def sample(parser, shared):
    start = now()
    base = parent(parser.pid)
    require(parent(base) == parser.proc.pid, "primary parent")
    if shared:
        require(base == parser.header_pid, "different shared parent")
        processes = [parser.pid, base]
    else:
        require(parent(parser.helper.pid) == parser.helper.proc.pid, "inspector parent")
        processes = [parser.pid, base, parser.helper.pid]
    require(len(set(processes)) == len(processes), "duplicate process")
    rss = pss = private = 0
    for pid in processes:
        path = Path("/proc")/str(pid)/"smaps_rollup"
        info = fields(path.read_text(), {"Rss", "Pss", "Private_Clean", "Private_Dirty"})
        require(0 < info["Pss"] <= info["Rss"], "bad resident count")
        rss += info["Rss"]
        pss += info["Pss"]
        private += info["Private_Clean"]+info["Private_Dirty"]
    require(0 <= private <= pss, "inconsistent private pages")
    return dict(parked_processes=len(processes), parked_rss_kib=rss, parked_pss_kib=pss,
                parked_private_kib=private, parked_sample_ns=now()-start)
