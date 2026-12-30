# SPDX-License-Identifier: GPL-3.0-or-later
"""Release redundant inactive copies of a shared parser between builds."""


def compact(slots):
    with slots.lock:
        if any(s.busy for s in slots.all):
            raise RuntimeError("cannot release parsers while a build is running")
        found=set()
        drop=[]
        for lane in sorted(slots.all,key=lambda s:s.last,reverse=True):
            # A single-file parser has group=(task, prefix), owner=task.
            # A promoted worker has active state beyond the common prefix.
            if (lane.group is None or lane.parent is None or lane.owner!=lane.group
                    or lane.parent.active is not None):
                continue
            if lane.group in found:
                drop.append(lane)
            else:
                found.add(lane.group)
    # The controller runs here after every launcher has joined, before the
    # prompt. No workers can be assigned until the next build starts.
    for lane in drop:
        lane.close()
    return len(drop)
