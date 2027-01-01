#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Check the public numeric export offline. It contains no compiler input or output bytes."""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
import sys

DEFAULT = Path(__file__).with_name("results")/"combined-amd64.json"
PIN = "5286bb97be47ffbb475ebb17cc2c5278027bb513a8a86ff70b34d3b736398a39"
LATE = DEFAULT.with_name("late-amd64.json")
LATE_PIN = "17a6bdee5a8cf7be6c58604c0c88022a6b03779b4c83aede726457b34dd76f81"
PREFIX = DEFAULT.with_name("prefix-amd64.json")
PREFIX_PIN = "2a03be3f0571b77847e91157cd4deb94236accdbb99401c5d9abe5bb21f3605a"
BOOLEAN = DEFAULT.with_name("bool-amd64.json")
BOOLEAN_PIN = "6f93e95ae62a01bf36e9985fc6f63ed5004518a4b1438a0ab2a6c5fd8bfd8970"
STREAM = DEFAULT.with_name("stream-amd64.json")
STREAM_PIN = "b848ea53373783edc10f268af03461dee22c864f8ca55268ac6c88ef44c881d2"
EH = DEFAULT.with_name("eh-amd64.json")
EH_PIN = "a06ca1ba28ac089a77056c341cbd6247078b0d35efdf7e8968aaf5086949f87c"
EH_REPEAT = DEFAULT.with_name("eh-repeat-amd64.json")
EH_REPEAT_PIN = "84cde71284bb9f47e43757fb2c6afb8a04d9adb81d0d8377dda8afc85c0cc674"
BATCH = DEFAULT.with_name("batch-amd64.json")
BATCH_PIN = "83333592e33e6df0216f5e967ea8bceb2f56b6cfad388eb7158e604edfac31a8"
PUBLISHED = {DEFAULT: PIN, LATE: LATE_PIN, PREFIX: PREFIX_PIN, BOOLEAN: BOOLEAN_PIN,
             STREAM: STREAM_PIN, EH: EH_PIN, EH_REPEAT: EH_REPEAT_PIN, BATCH: BATCH_PIN}
BASE = set("""kind fresh frames controls events tokens plan_bytes assembly_bytes state_bytes
              parent_kib fast_scan overlap parse_ns plugin_ns initial_ns initial_direct_ns
              initial_compile_ns initial_assemble_ns initial_save_ns derive_ns setup_ns setup_extra_ns
              warm_ns warm_direct_ns warm_saved_ns candidate_ns direct_ns net_saved_ns
              validation_wall_ns rows""".split())
ROW = set("""edits through retained skipped gaps prep_ns replay_ns check_ns total_ns compile_ns
             join_ns assemble_ns direct_ns control_first""".split())
PARALLEL = {"after_checkpoint_ns", "checkpoint_ns", "launch_ns", "overlap_ns"}
CHECKS = {"input_headers_ns", "input_snapshot_ns", "input_shared_ns", "input_wait_ns",
          "output_headers_ns", "output_snapshot_ns", "output_shared_ns"}
SIGNED = {"setup_extra_ns", "warm_saved_ns", "net_saved_ns"}
SHAPE = ("edits", "control_first", "through", "retained", "skipped", "gaps")


def check(ok):
    if not ok:
        raise ValueError("inconsistent numeric report")


def unique(pairs):
    obj = dict(pairs)
    check(len(obj) == len(pairs))
    return obj


def integers(row, skip=()):
    check(type(row) is dict)
    for key, val in row.items():
        if key not in skip:
            check(type(val) is int and abs(val) < 1 << 62 and (key in SIGNED or val >= 0))


def edit(row, index, frames, overlap, late, prefix, parallel, first=1):
    integers(row)
    keys = ROW | PARALLEL if overlap else ROW.copy()
    if late:
        keys.update(("probe_ns", "backend_ns", "prepare_edits_ns", "sites"))
        check(row["sites"] == row["edits"] and min(row["probe_ns"], row["backend_ns"]) > 0
              and row["probe_ns"]+row["prepare_edits_ns"] <= row["checkpoint_ns"]
              and row["probe_ns"]+row["prepare_edits_ns"]+row["backend_ns"] <= row["compile_ns"])
        if prefix:
            keys.update(("inspect_kib", "inspect_faults"))
            check(row["inspect_kib"] > 0)
        if parallel:
            keys.update(CHECKS)
            before = row["input_headers_ns"], row["input_snapshot_ns"]
            after = row["output_headers_ns"], row["output_snapshot_ns"]
            check(0 < min(*before, *after) and max(before) <= row["prep_ns"]+row["compile_ns"]
                  and max(after) <= row["check_ns"] and row["input_wait_ns"] <= row["prepare_edits_ns"]
                  and row["input_shared_ns"] <= min(sum(before), row["probe_ns"])
                  and row["output_shared_ns"] <= min(sum(after), row["check_ns"]))
    if first > 1:
        keys.add("functions")
        check(row["functions"] == 1+row["sites"]-first)
    check(set(row) == keys)
    check(row["control_first"] == index % 2 and row["edits"] == first+(0, 1, 1, 0)[index % 4])
    check(all(row[k] > 0 for k in ROW-{"control_first"}))
    check(row["through"]+row["gaps"] == frames and row["retained"]+row["skipped"] == row["gaps"])
    check(row["prep_ns"]+row["replay_ns"]+row["check_ns"] == row["total_ns"])
    frontend, join, assembler = row["compile_ns"], row["join_ns"], row["assemble_ns"]
    shared = 0
    if overlap:
        cut = row["checkpoint_ns"]
        shared = min(assembler, max(0, frontend+join-cut-row["launch_ns"]))
        check(row["after_checkpoint_ns"] == max(0, frontend-cut) and row["overlap_ns"] == shared)
    check(frontend+join+assembler-shared <= row["replay_ns"])


def measurement(data, rerun):
    integers(data, ("rows", "repeat"))
    keys = BASE.copy()
    check(data["kind"] == 3 and data["fresh"] == 1 and data["fast_scan"] in (0, 1)
          and data["overlap"] in (0, 1))
    frames = data["frames"]
    check(frames == 30706 and data["events"] == 136228)
    late = "post_ipa" in data
    prefix = data.get("prefix_probe", 0)
    shared = "shared_header" in data
    parallel = "parallel_checks" in data
    if late:
        keys -= {"parse_ns", "tokens"}
        keys.update(("post_ipa", "prefix_probe", "to_first_expand_ns", "preamble_bytes", "catalog_ns",
                     "allowed", "candidates", "foreign", "derived"))
        check(data["post_ipa"] == data["overlap"] == data["fast_scan"] == 1 and prefix in (0, 1)
              and 2 <= data["allowed"] <= data["candidates"] <= 4096
              and max(data["foreign"], data["derived"]) <= data["candidates"]
              and 0 < data["catalog_ns"] <= data["initial_save_ns"]-data["resident_ns"])
        if "boolean_line" in data:
            keys.update(("boolean_line", "boolean_sites"))
            check(0 < data["boolean_line"] <= 738 and data["boolean_line"] != 403
                  and 0 < data["boolean_sites"] < data["allowed"])
            if "boolean_count" in data:
                keys.add("boolean_count")
                check(parallel and 2 <= data["boolean_count"] <= min(15, data["boolean_sites"]))
        if parallel:
            keys.add("parallel_checks")
            check(data["parallel_checks"] == 1)
        if prefix:
            keys.update(("header_tokens", "header_ns", "header_kib"))
            check(data["header_tokens"] == 1203094 and 0 < data["header_ns"] <= data["to_first_expand_ns"]
                  and data["header_kib"] > 0)
            if shared:
                keys.add("shared_header")
                check(data["shared_header"] == 1 and "inspector_overlap_ns" not in data)
            else:
                keys.update(("inspector_kib", "inspector_ns"))
                check(min(data["inspector_ns"], data["inspector_kib"]) > 0)
            if "parked_processes" in data:
                keys.update(("parked_processes", "parked_rss_kib", "parked_pss_kib", "parked_private_kib",
                             "parked_sample_ns"))
                check(data["parked_processes"] == (2 if shared else 3) and data["parked_sample_ns"] > 0
                      and 0 < data["parked_private_kib"] <= data["parked_pss_kib"] <= data["parked_rss_kib"])
            if "inspector_overlap_ns" in data:
                keys.add("inspector_overlap_ns")
                check(data["inspector_overlap_ns"] <= min(data["inspector_ns"],
                      data["to_first_expand_ns"]-data["header_ns"]))
    else:
        check(data["tokens"] == 1203094)
    check(data["parent_kib"] > 0 and data["assembly_bytes"] > 0 and data["state_bytes"] > 0)
    if data["overlap"]:
        keys.update(("initial_overlap_ns", "initial_scheduler_ns"))
        check(data["initial_overlap_ns"] <= min(data["initial_assemble_ns"], data["derive_ns"]))
    if "resident_ns" in data:
        keys.update(("resident_ns", "payload_bytes"))
        check(0 < data["resident_ns"] <= data["initial_save_ns"] and
              data["payload_bytes"] > data["state_bytes"]+data["assembly_bytes"])
    if "sealed_bytes" in data:
        keys.update(("seal_final_ns", "sealed_bytes"))
        check("resident_ns" in data and data["seal_final_ns"] > 0 and data["sealed_bytes"] == data["state_bytes"])
    if "omitted_reads" in data:
        keys.add("omitted_reads")
        check(0 < data["omitted_reads"] < frames)
    if "eh_sites" in data:
        keys.update(("omitted_eh", "counter_bytes", "eh_sites"))
        check(0 < data["omitted_eh"] <= data["eh_sites"] and data["counter_bytes"] == frames*8)
    check(data["plan_bytes"] == 8+frames*(12 if "eh_sites" in data else 8))
    first = [data[k] for k in ("initial_compile_ns", "initial_assemble_ns", "initial_save_ns", "derive_ns")]
    first.append(data["to_first_expand_ns"] if late else data["parse_ns"])
    if prefix and not shared:
        first.append(data["inspector_ns"])
    if "parked_sample_ns" in data:
        first.append(data["parked_sample_ns"])
    if "stream_bytes" in data:
        keys.update(("stream_bytes", "early_bytes", "stream_start_ns", "stream_tail_ns", "stream_overlap_ns",
                     "derive_delay_ns", "initial_read_ns", "initial_prep_ns", "initial_check_ns"))
        check(late and 0 < data["early_bytes"] <= data["stream_bytes"] == data["assembly_bytes"] < 1 << 28)
        start = data["stream_start_ns"]
        end = start+data["initial_assemble_ns"]
        loaded = data["initial_compile_ns"]+data["initial_read_ns"]
        derive_at = loaded+data["derive_delay_ns"]
        check(start < data["initial_compile_ns"] <= end and 0 < data["stream_tail_ns"] < data["initial_assemble_ns"]
              and min(data["initial_check_ns"], data["initial_read_ns"]) > 0
              and min(loaded, end)-start == data["stream_overlap_ns"]
              and min(data["derive_ns"], max(0, end-derive_at)) == data["initial_overlap_ns"]
              and data["initial_scheduler_ns"] >= max(0, derive_at-max(loaded, end))
              and data["initial_prep_ns"] >= sum(first[4:])-data.get("inspector_overlap_ns", 0)
              and data["initial_ns"] == sum(first[:4])+data["initial_scheduler_ns"]+data["initial_check_ns"]
              +data["initial_read_ns"]+data["initial_prep_ns"]-data["initial_overlap_ns"]-data["stream_overlap_ns"])
    check(min(first) > 0 and min(data["initial_direct_ns"], data["plugin_ns"]) > 0)
    check(data["initial_ns"] >= sum(first)+data.get("initial_scheduler_ns", 0)
          -data.get("initial_overlap_ns", 0)-data.get("inspector_overlap_ns", 0)-data.get("stream_overlap_ns", 0))
    rows = data["rows"]
    check(type(rows) is list and 2 <= len(rows) <= 20 and not len(rows) % 2
          and data["controls"] == len(rows)+1)
    observed = {}
    for i, row in enumerate(rows):
        edit(row, i, frames, data["overlap"], late, prefix, parallel, data.get("boolean_count", 1))
        shape = tuple(row[k] for k in SHAPE[2:])
        check(observed.setdefault(row["edits"], shape) == shape)
    setup = data["plugin_ns"]+data["initial_ns"]+data.get("seal_final_ns", 0)
    warm = sum(v["total_ns"] for v in rows)
    controls = sum(v["direct_ns"] for v in rows)
    extra = setup-data["initial_direct_ns"]
    saved = controls-warm
    check((setup, warm, controls, extra, saved) ==
          tuple(data[k] for k in ("setup_ns", "warm_ns", "warm_direct_ns", "setup_extra_ns", "warm_saved_ns")))
    check(data["candidate_ns"] == setup+warm and data["direct_ns"] == data["initial_direct_ns"]+controls
          and data["net_saved_ns"] == saved-extra
          and data["validation_wall_ns"] >= data["candidate_ns"]+data["direct_ns"])
    if saved > 0:
        keys.add("estimated_break_even_edits")
        check(data["estimated_break_even_edits"] == (max(extra, 0)*len(rows)+saved-1)//saved)
    if rerun:
        keys.add("repeat")
        other = data["repeat"]
        measurement(other, False)
        check(set(other)-{"estimated_break_even_edits"} == keys-{"repeat", "estimated_break_even_edits"})
        for key in ("controls", "overlap", "fast_scan", "frames", "events", "tokens", "state_bytes",
                    "assembly_bytes", "plan_bytes", "sealed_bytes", "omitted_reads", "omitted_eh", "eh_sites",
                    "prefix_probe", "allowed", "candidates", "foreign", "derived", "header_tokens",
                    "boolean_line", "boolean_count", "boolean_sites", "parallel_checks", "shared_header",
                    "parked_processes"):
            check(other.get(key) == data.get(key))
        for left, right in zip(rows, other["rows"], strict=True):
            check(all(left[k] == right[k] for k in SHAPE))
    check(set(data) == keys)


def verify(data):
    check(type(data) is dict and set(data) == {"format", "reports", "rerun"})
    integers(data, ("reports",))
    check(data["format"] == 1 and data["rerun"] in (0, 1)
          and type(data["reports"]) is list and 1 <= len(data["reports"]) <= 32)
    try:
        for item in data["reports"]:
            measurement(item, data["rerun"])
    except KeyError as exc:
        raise ValueError("missing report field") from exc


def load(path, pin):
    check(0 < path.stat().st_size <= 1 << 20)
    raw = path.read_bytes()
    check(sha256(raw).hexdigest() == pin)
    data = json.loads(raw, object_pairs_hook=unique)
    verify(data)
    return data


def main():
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("file", nargs="?", type=Path, help="default checks all published reports")
    cli.add_argument("--sha256", help="pin for another numeric export")
    a = cli.parse_args()
    files = PUBLISHED
    if a.file is not None:
        pin = a.sha256 if a.sha256 is not None else PUBLISHED.get(a.file.resolve())
        check(pin is not None)
        files = {a.file: pin}
    else:
        check(a.sha256 is None)
    for path, pin in files.items():
        data = load(path, pin)
        for i, item in enumerate(data["reports"], 1):
            print("post_ipa", item.get("post_ipa", 0), "prefix_probe", item.get("prefix_probe", 0),
                  "boolean_sites", item.get("boolean_sites", 0), "run", i,
                  "warm_compilations", len(item["rows"]),
                  "distinct_revisions", len({row["edits"] for row in item["rows"]}),
                  "max_changed_sites", max(row["edits"] for row in item["rows"]),
                  "warm_saved_ns", item["warm_saved_ns"], "net_saved_ns", item["net_saved_ns"],
                  "rerun", data["rerun"])


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print("declined", type(exc).__name__, file=sys.stderr)
        sys.exit(2)
