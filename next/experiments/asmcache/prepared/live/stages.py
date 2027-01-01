# SPDX-License-Identifier: GPL-3.0-or-later
"""Split the interval before expand without collecting source, names or diagnostics."""
from pathlib import Path
import re

from prepare import require

FIELDS = ("unit_start_ns", "eof_seen_ns", "templates_done_seen_ns", "frontend_done_seen_ns",
          "last_parse_ns", "last_deferred_ns", "parse_count", "deferred_count",
          "after_count", "first_pass_ns", "ipa_start_ns", "ipa_end_ns", "all_start_ns",
          "gc_count", "gc_front_ns", "gc_ipa_ns", "gc_after_ns",
          "loop_count", "loop_first_ns", "loop_flags",
          "value_count", "value_first_ns", "value_flags")


def instrument(raw):
    def change(marker, value):
        nonlocal raw
        require(raw.count(marker) == 1, "bad stage template")
        raw = raw.replace(marker, value)

    change(b'#include "tree.h"', b'#include "tree.h"\n#include "cp/cp-tree.h"\n'
           b'#include "stringpool.h"\n#include "attribs.h"')
    marker = b"static void igcc_measurements() {"
    change(marker, Path(__file__).with_suffix(".inc").read_bytes()+b"\n"+marker)
    marker = b"          && !ferror(out) && !fclose(out), \"metrics\");"
    change(marker, b"          && igcc_write_stages(out)\n"+marker)
    marker = b"    igcc_started = igcc_clock();"
    change(marker, marker+b"\n    igcc_stages_register(info->base_name);")
    return raw


def decode(data, first_expand):
    require(re.fullmatch(rb"[0-9]{1,18}( [0-9]{1,18}){22}\n", data), "phase metrics")
    row = dict(zip(FIELDS, map(int, data.split()), strict=True))
    start, end = row["ipa_start_ns"], row["ipa_end_ns"]
    require(0 < row["unit_start_ns"] <= start < end <= first_expand
            and 0 < row["all_start_ns"] <= first_expand
            and 0 < row["first_pass_ns"] <= first_expand, "phase order")
    require(all(value <= first_expand for name, value in row.items() if name.endswith("_ns")),
            "phase window")
    for scope in ("parse", "deferred"):
        require(bool(row[scope+"_count"]) == bool(row["last_"+scope+"_ns"]), "function count")
    for key in ("loop", "value"):
        require(row[key+"_flags"] < 128 and bool(row[key+"_count"]) == bool(row[key+"_first_ns"])
                and (row[key+"_count"] or not row[key+"_flags"]), "candidate count")
    row.update(pre_ipa_ns=start, ipa_ns=end-start, post_ipa_ns=first_expand-end)
    for stage, span in (("front", "pre_ipa"), ("ipa", "ipa"), ("after", "post_ipa")):
        require(row["gc_"+stage+"_ns"] <= row[span+"_ns"], "GC outside phase")
    return row
