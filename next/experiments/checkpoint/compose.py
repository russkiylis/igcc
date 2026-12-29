#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Extend the pinned one-change plugin without changing the older measurements."""
from hashlib import sha256
from pathlib import Path

HERE=Path(__file__).resolve().parent
ORIGINAL=HERE.parent/"functions"
PIN="db9d95da4f39f9a9e66d8907f42b9505cce4d16d21f6e10a32090f2daeb4fffa"


def change(s,before,after):
    if s.count(before)!=1:
        raise ValueError("expected exactly one "+repr(before[:60]))
    return s.replace(before,after)


def generate(data):
    if sha256(data).hexdigest()!=PIN:
        raise ValueError("expected the reviewed delta plugin")
    s=change(data.decode(),"#include <cstdio>", """#include <cstdio>
#include <cerrno>
#include <sys/stat.h>
#include <sys/wait.h>
#include <unistd.h>""")
    s=change(s,"void begin() {",(HERE/"checkpoint.inc").read_text()+"\nvoid begin() {")
    s=change(s,"        // Keep the complete prefix of the real output. After the edit we\n"
               "        // accept no further changes and will never enter a second RTL pipeline.\n"
               "        if (!changed) return;",
             """        // Never omit work until the last predicted edit has been compiled.
        if (!changed || index_ <= through) return;
        if (!skipped && rollback && !checkpoint()) return;
        if (!skipped && rollback)
            check(fprintf(events, "checkpoint %u\\n", index_) > 0, "checkpoint report");""")
    s=change(s,'if (!consistent(++changed == 1, "more than one GIMPLE difference")) return;',
             """if (!consistent(!skipped && ++changed <= (through ? 32u : 1u),
                        "more than one GIMPLE difference")) return;""")
    s=change(s,"        current.next = max_label_num();","        span();\n        current.next = max_label_num();")
    s=change(s,'&& changed == 1, "incomplete replay"',
             '&& changed > 0 && skipped, "incomplete replay"')
    s=change(s,"info->argc != 2 ||","(info->argc != 2 && info->argc != 3) ||")
    s=change(s,'    allow_continue = !strcmp(info->argv[0].key, "continue");',
             """    rollback = !strcmp(info->argv[0].key, "rollback");
    if (rollback != (info->argc == 3)) return 1;
    if (rollback) {
        const auto &option = info->argv[2];
        if (!option.value || strcmp(option.key, "through") || !*option.value) return 1;
        char *tail = nullptr;
        unsigned long n = strtoul(option.value, &tail, 10);
        if (*tail || n > 1000000) return 1;
        through = static_cast<unsigned>(n);
    }
    allow_continue = rollback || !strcmp(info->argv[0].key, "continue");""")
    return s.encode()


def source():
    return generate((ORIGINAL/"delta.cc").read_bytes())
