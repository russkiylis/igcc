#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Check private timing records. Export a fixed set of numeric fields only."""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import stat
import sys


def need(ok):
    if not ok:
        raise ValueError("invalid report")


def valid_hash(x):
    return type(x) is str and re.fullmatch("[a-f0-9]{64}", x)


def number(x, low=0):
    need(type(x) is int and low <= x < 1 << 62)
    return x


def receipt(value, original=False):
    keys = {"obj", "deps", "status", "stderr"}
    if not original:
        keys.add("asm")
    need(type(value) is dict and set(value) == keys and number(value["status"]) == 0
         and value["stderr"] == sha256(b"").hexdigest()
         and all(valid_hash(value[k]) for k in keys-{"status"}))


def load(path, pin):
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW), "rb") as fp:
        st = os.fstat(fp.fileno())
        need(stat.S_ISREG(st.st_mode) and st.st_uid == os.getuid() and st.st_nlink == 1
             and 0 < st.st_size <= 1 << 20)
        raw = fp.read(st.st_size+1)
    need(len(raw) == st.st_size and (not pin or sha256(raw).hexdigest() == pin))
    doc = json.loads(raw)
    need((json.dumps(doc, sort_keys=True, separators=(",", ":"), allow_nan=False)+"\n").encode() == raw)
    return doc


def checked_rows(rows, frames, fresh, prior=None, first=1):
    need(type(rows) is list and 2 <= len(rows) <= 20 and len(rows) % 2 == 0)
    seen, public = {}, []
    for i, row in enumerate(rows):
        n = number(row["edits"], 1)
        need(n == first+(0, 1, 1, 0)[i % 4])
        receipt(row["receipt"])
        need(seen.setdefault(n, row["receipt"]) == row["receipt"])
        if prior:
            need(prior[n] == row["receipt"])
        out = {key: number(row[key], 1) for key in
               ("edits", "through", "skipped", "retained", "gaps", "prep_ns", "replay_ns",
                "check_ns", "compile_ns", "assemble_ns", "join_ns", "total_ns")}
        overlap = number(row.get("overlap_ns", 0))
        if "overlap_ns" in row:
            out.update({k: number(row[k]) for k in
                        ("checkpoint_ns", "launch_ns", "after_checkpoint_ns", "overlap_ns")})
            need(out["after_checkpoint_ns"] == max(0, out["compile_ns"]-out["checkpoint_ns"])
                 and overlap == min(out["assemble_ns"], max(0, out["compile_ns"]+out["join_ns"]
                                                            - out["checkpoint_ns"]-out["launch_ns"])))
        need(out["skipped"]+out["retained"] == out["gaps"]
             and out["through"]+out["gaps"] == frames
             and out["total_ns"] == out["prep_ns"]+out["replay_ns"]+out["check_ns"]
             and out["compile_ns"]+out["assemble_ns"]+out["join_ns"]-overlap <= out["replay_ns"])
        if fresh:
            need(row["control_first"] is bool(i % 2))
            out.update(control_first=i % 2, direct_ns=number(row["direct_ns"], 1))
        else:
            need("direct_ns" not in row and "control_first" not in row)
        public.append(out)
    need(seen[first]["obj"] != seen[first+1]["obj"])
    return public, seen


def summarize(doc, recording_path=None):
    need(number(doc["format"]) == 1 and valid_hash(doc["source"]) and valid_hash(doc["image"]))
    wall = number(doc["wall_ns"], 1)
    fresh, initial = True, 0
    late, prefix = doc.get("post_ipa", False), doc.get("prefix_probe", False)
    need(type(late) is bool and type(prefix) is bool and (late or not prefix))
    shared = doc.get("shared_header", False)
    need(type(shared) is bool and (prefix or not shared))
    need(late or "boolean_line" not in doc)
    parallel = doc.get("parallel_checks", False)
    need(type(parallel) is bool and (late or not parallel))
    first = 1
    if "boolean_count" in doc:
        first = number(doc["boolean_count"], 2)
        need(late and "boolean_line" in doc and parallel and first <= 15)
    streaming = doc.get("stream_first", False)
    need(type(streaming) is bool and (late or not streaming))
    prior = None
    if "baseline" in doc:
        a = doc["baseline"]
        kind = 1 if "plugin_ns" in doc else 3
        plugin = number(doc["plugin_ns" if kind == 1 else "engine_and_plugin_ns"], 1)
        receipt(a["receipt"], True)
        need(all(valid_hash(a[k]) for k in ("seal", "context", "witness", "plan")))
        initial = number(a["direct_ns"], 1)
        need(number(a["controls_ns"], 1) >= initial)
        capture = sum(number(a[k], 1) for k in ("compile_ns", "read_ns", "assemble_ns"))
        if kind == 1:
            need(number(a["capture_ns"]) >= capture)
            capture = a["capture_ns"]
        if "overlap_ns" in a or "scheduler_ns" in a:
            need(kind == 3 and number(a["overlap_ns"]) <= min(a["assemble_ns"], a["derive_ns"]))
            capture += number(a["scheduler_ns"])-a["overlap_ns"]
        stream_fields = {"stream_bytes", "early_bytes", "stream_start_ns", "stream_tail_ns",
                         "stream_overlap_ns", "derive_delay_ns"}
        if streaming:
            need(kind == 3 and stream_fields <= a.keys() and "overlap_ns" in a)
            values = {key:number(a[key]) for key in stream_fields}
            start = values["stream_start_ns"]
            end = start+a["assemble_ns"]
            loaded = a["compile_ns"]+a["read_ns"]
            derive_at = loaded+values["derive_delay_ns"]
            need(0 < values["early_bytes"] <= values["stream_bytes"] < 1 << 28
                 and start < a["compile_ns"] <= end and 0 < values["stream_tail_ns"] < a["assemble_ns"]
                 and values["stream_overlap_ns"] == min(loaded, end)-start
                 and a["overlap_ns"] == min(a["derive_ns"], max(0, end-derive_at))
                 and a["scheduler_ns"] >= max(0, derive_at-max(loaded, end)))
            capture -= values["stream_overlap_ns"]
        else:
            need(not stream_fields & a.keys())
        need(number(a["total_ns"]) == capture + sum(number(a[k], 1) for k in
                                                    ("prep_ns", "derive_ns", "check_ns", "save_ns")))
        setup = plugin+a["total_ns"]
        frames = number(a["frames"], 1)
        result = dict(plugin_ns=plugin, initial_ns=a["total_ns"], initial_direct_ns=initial,
                      derive_ns=a["derive_ns"], initial_compile_ns=a["compile_ns"],
                      initial_assemble_ns=a["assemble_ns"], initial_save_ns=a["save_ns"])
        if "overlap_ns" in a:
            result.update(initial_overlap_ns=a["overlap_ns"], initial_scheduler_ns=a["scheduler_ns"])
        if streaming:
            result.update(**values, initial_read_ns=a["read_ns"], initial_prep_ns=a["prep_ns"],
                          initial_check_ns=a["check_ns"])
        if "resident_ns" in a:
            need(kind == 3 and number(a["resident_ns"], 1) <= a["save_ns"])
            result.update(resident_ns=a["resident_ns"], payload_bytes=number(a["resident_bytes"], 1))
        if "omitted_reads" in a:
            need(kind == 3 and number(a["omitted_reads"], 1) < frames)
            result["omitted_reads"] = a["omitted_reads"]
        if {"eh_sites", "counter_receipt", "counter_bytes", "omitted_eh"} & a.keys():
            need(kind == 3 and number(a["counter_bytes"]) == frames*8 and valid_hash(a["counter_receipt"])
                 and number(a["omitted_eh"], 1) < frames and number(a["eh_sites"], 1) >= a["omitted_eh"])
            result.update(counter_bytes=a["counter_bytes"], eh_sites=a["eh_sites"], omitted_eh=a["omitted_eh"])
        if "sealed_bytes" in a or "seal_final_ns" in doc:
            need(kind == 3 and "resident_ns" in a and
                 number(a["sealed_bytes"], 1) < min(result["payload_bytes"], 1 << 27))
            audit = number(doc["seal_final_ns"], 1)
            result.update(sealed_bytes=a["sealed_bytes"], seal_final_ns=audit)
            setup += audit
    else:
        kind = 2
        fresh = doc["verified_fresh"]
        need(type(fresh) is bool and valid_hash(doc["recording"]) and recording_path is not None)
        recording = load(recording_path, doc["recording"])
        need("plugin_ns" in recording and "baseline" in recording)
        summarize(recording)
        prior = {row["edits"]: row["receipt"] for row in recording["rows"]}
        frames = number(recording["baseline"]["frames"], 1)
        setup = number(doc["setup_ns"], 1)
        result = dict(plugin_ns=number(doc["engine_and_plugin_ns"], 1))
        if "new_A_ns" in doc["parser"]:
            result["recapture_ns"] = number(doc["parser"]["new_A_ns"], 1)
    if late:
        need(kind == 3 and doc["overlap"] is True and "resident_ns" in a and "sealed_bytes" not in a)
        parser = doc["parser"]
        result.update(post_ipa=1, prefix_probe=int(prefix), parent_kib=number(parser["parent_kib"], 1),
                      to_first_expand_ns=number(parser["to_first_expand_ns"], 1),
                      preamble_bytes=number(parser["preamble_bytes"]), catalog_ns=number(a["catalog_ns"], 1))
        need(result["catalog_ns"]+result["resident_ns"] <= a["save_ns"])
        for name in ("candidates", "allowed", "foreign", "derived"):
            result[name] = number(parser[name])
        need(2 <= result["allowed"] <= result["candidates"] <= 4096
             and max(result["foreign"], result["derived"]) <= result["candidates"])
        need(("boolean_line" in doc) == ("boolean_sites" in parser))
        if "boolean_line" in doc:
            result.update(boolean_line=number(doc["boolean_line"], 1),
                          boolean_sites=number(parser["boolean_sites"], 1))
            need(result["boolean_sites"] < result["allowed"] and result["boolean_line"] != 403
                 and result["boolean_line"] <= 738)
            if first > 1:
                need(first <= result["boolean_sites"])
                result["boolean_count"] = first
        if prefix:
            for name in ("header_tokens", "header_kib", "header_ns"):
                result[name] = number(parser[name], 1)
            need(result["header_ns"] <= result["to_first_expand_ns"])
            if shared:
                need(not {"inspector_kib", "inspector_ns", "inspector_overlap_ns"} & parser.keys())
                result["shared_header"] = 1
            else:
                for name in ("inspector_kib", "inspector_ns"):
                    result[name] = number(parser[name], 1)
        if "inspector_overlap_ns" in parser:
            result["inspector_overlap_ns"] = number(parser["inspector_overlap_ns"])
            need(prefix and result["inspector_overlap_ns"] <= min(result["inspector_ns"],
                        result["to_first_expand_ns"]-result["header_ns"]))
        metrics = {"parked_processes", "parked_rss_kib", "parked_pss_kib", "parked_private_kib", "parked_sample_ns"}
        if metrics & parser.keys():
            need(prefix and metrics <= parser.keys())
            result.update({k:number(parser[k]) for k in metrics})
            need(result["parked_sample_ns"] > 0 and result["parked_processes"] == (2 if shared else 3)
                 and 0 < result["parked_private_kib"] <= result["parked_pss_kib"] <= result["parked_rss_kib"])
        startup = (result["to_first_expand_ns"]+result.get("inspector_ns", 0)
                   -result.get("inspector_overlap_ns", 0)+result.get("parked_sample_ns", 0))
        need(setup >= result["plugin_ns"]+startup)
        if shared or "parked_sample_ns" in result:
            need(a["prep_ns"] >= startup)
    elif kind in (2, 3):
        parser = doc["parser"]
        result.update(parent_kib=number(parser["parent_kib"], 1), tokens=number(parser["tokens"], 1),
                      parse_ns=number(parser["parse_ns"], 1))
        need(setup >= result["plugin_ns"]+result["parse_ns"]+result.get("recapture_ns", 0))
    scan = doc.get("baseline", doc).get("fast_scan", False)
    need(type(scan) is bool)
    result["fast_scan"] = int(scan)
    rows, seen = checked_rows(doc["rows"], frames, fresh, prior, first)
    if late:
        if parallel:
            result["parallel_checks"] = 1
        costs = ("input_headers_ns", "input_snapshot_ns", "input_shared_ns", "input_wait_ns",
                 "output_headers_ns", "output_snapshot_ns", "output_shared_ns")
        expected_frames = {}
        for row, raw in zip(rows, doc["rows"], strict=True):
            for name in ("probe_ns", "backend_ns", "prepare_edits_ns", "sites"):
                row[name] = number(raw[name], 1)
            need(row["probe_ns"]+row["backend_ns"]+row["prepare_edits_ns"] <= row["compile_ns"]
                 and row["probe_ns"]+row["prepare_edits_ns"] <= row["checkpoint_ns"]
                 and row["sites"] == row["edits"])
            need(("batch_frames" in raw) == (first > 1))
            if first > 1:
                ordinals = raw["batch_frames"]
                need(type(ordinals) is list and len(ordinals) == 1+row["sites"]-first
                     and all(number(n, 1) <= row["through"] and expected_frames.setdefault(i, n) == n
                             for i, n in enumerate(ordinals)) and len(set(ordinals)) == len(ordinals))
                row["functions"] = len(ordinals)
            if prefix:
                row.update(inspect_kib=number(raw["inspect_kib"], 1), inspect_faults=number(raw["inspect_faults"]))
            need(bool(set(costs).intersection(raw)) == parallel)
            if parallel:
                row.update({k:number(raw[k]) for k in costs})
                before = row["input_headers_ns"], row["input_snapshot_ns"]
                after = row["output_headers_ns"], row["output_snapshot_ns"]
                need(0 < min(*before, *after) and max(before) <= row["prep_ns"]+row["compile_ns"]
                     and max(after) <= row["check_ns"] and row["input_wait_ns"] <= row["prepare_edits_ns"]
                     and row["input_shared_ns"] <= min(sum(before), row["probe_ns"])
                     and row["output_shared_ns"] <= min(sum(after), row["check_ns"]))
    if kind == 3:
        concurrent = doc.get("overlap", False)
        need(type(concurrent) is bool
             and all(("overlap_ns" in row) == concurrent for row in rows)
             and (concurrent or not a.get("overlap_ns")))
        result["overlap"] = int(concurrent)
    if kind != 2:
        need(all(a["receipt"]["obj"] != row["obj"] for row in seen.values()))
    warm = sum(row["total_ns"] for row in rows)
    result.update(kind=kind, fresh=int(fresh), frames=frames, rows=rows, warm_ns=warm, validation_wall_ns=wall,
                  setup_ns=setup, candidate_ns=setup+warm)
    need(wall >= result["candidate_ns"])
    if fresh:
        direct = sum(row["direct_ns"] for row in rows)
        saved = direct-warm
        surcharge = setup-initial
        result.update(warm_direct_ns=direct, warm_saved_ns=saved, setup_extra_ns=surcharge,
                      direct_ns=direct+initial, net_saved_ns=saved-surcharge)
        if saved > 0:
            result["estimated_break_even_edits"] = (max(surcharge, 0)*len(rows)+saved-1)//saved
    return result


def main():
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("report", type=Path)
    cli.add_argument("--sha256")
    cli.add_argument("--recording", type=Path, help="original prepared.json for a live.json input")
    cli.add_argument("--out", type=Path, help="optional new numeric JSON file")
    a = cli.parse_args()
    os.umask(0o077)
    if a.sha256 is not None:
        need(valid_hash(a.sha256))
    output = summarize(load(a.report, a.sha256), a.recording)
    raw = json.dumps(output, indent=2, sort_keys=True)+"\n"
    if a.out:
        with a.out.open("x") as fp:
            fp.write(raw)
    else:
        sys.stdout.write(raw)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        t, lines = exc.__traceback__, []
        while t:
            if t.tb_frame.f_code.co_filename == __file__:
                lines.append(t.tb_lineno)
            t = t.tb_next
        print("declined", type(exc).__name__, lines, file=sys.stderr)
        sys.exit(2)
