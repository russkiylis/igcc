# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify language, time, independent Qt and fallback results of the final installation."""
from unittest.mock import patch

import app_checks as app
from app_checks import old, machine, transport
from stage import VERSION, need
import debug_cases


def compiler(doc,info):
    need(doc["engine"]==machine(info["cc1plus"]) and doc["reference"]==machine(info["reference"])
         and doc["client"]==info["client"],"wrong C++ driver")


def dialects(data,info):
    a,b=data["dialects"],data["edit-dialects"]
    clock=data["clock"]
    compiler(a,info)
    compiler(b,info)
    need(a["report"]["version"]==VERSION and all(item["report"]["version"]==VERSION
         for item in clock["series"]),"wrong versions")
    old.test_clock.check(clock)
    old.languages.check(a)
    debug_cases.validate(b,"dialects")
    streams=0
    for trial in b["sessions"]:
        for i,row in enumerate(trial["report"]["steps"]):
            for e in row["events"]:
                transport(e)
                if e.get("overlap"):
                    need(i==1,"stream on initial build")
                    streams+=1
    # With two sources ready together, the idle slot is not guaranteed.
    need(streams<=4,"streaming on a shared route")
    print(streams,"streamed edits across dialect sessions")


def tasks(doc,info,checked):
    compiler(doc,info)
    debug_cases.validate(doc,"checked" if checked else "balanced")
    with patch.object(old,"VERSION",VERSION):
        count=old.concurrent(doc,checked)
    for trial in debug_cases.sessions(doc,doc["test"]):
        for s in trial["report"]["steps"]:
            for e in s["events"]:
                transport(e)
    for k,n,cold,edits,all_time in old.summarize(doc):
        print("tasks",k,n,"runs, clean/edits/total",*(round(a,4) for a in (cold,edits,all_time)))
    return count
