#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Run the source-range probe inside a fresh child of the lab4 parser."""
from pathlib import Path
import sys

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/"checkpoint"))
import compose
from compose import change


def source():
    base=compose.source().decode()
    begin="void begin() {"
    inc=(HERE/"begin.inc").read_text()
    code=change(base,begin,inc+"\n"+begin+"\n    if (!index_) open_request();")
    first="    if (!plugin_default_version_check"
    last="    register_callback(info->base_name, PLUGIN_OVERRIDE_GATE"
    if code.count(first)!=1 or code.count(last)!=1:
        raise ValueError("unexpected initialization")
    start=code.index(first)
    stop=code.index(last,start)
    # The option strings belong to GCC. Keep copies until the compiler exits.
    activate="""    if (!plugin_default_version_check(v, &gcc_version) || info->argc != 3)
        return 1;
    const char *keys[] = {"input", "events", "plan"};
    const char **destinations[] = {&input_path, &events_path, &plan_path};
    for (int i = 0; i < 3; ++i) {
        if (!info->argv[i].value || info->argv[i].value[0] != '/'
            || strcmp(keys[i], info->argv[i].key)) return 1;
        *destinations[i] = xstrdup(info->argv[i].value);
    }
"""
    return (code[:start]+activate+code[stop:]).encode()
