# SPDX-License-Identifier: GPL-3.0-or-later
"""Bounded, numeric-only observations for discarded candidates. Never authorizes a replay."""
from enum import IntEnum
from bisect import bisect_right
import re
from time import monotonic_ns


class Stage(IntEnum):
    BUILD = 1
    INPUT = 2
    CHECKPOINT = 3
    RECORD = 4
    SNAPSHOT = 5
    CATALOG = 6
    EDIT = 7
    MAP = 8
    PROBE = 9
    PROOF = 10
    NATIVE = 11
    RANGES = 12
    JOIN = 13
    SUFFIX = 14
    CONTROL = 15
    CLOSE = 16
    RECEIPT = 17


LABELS = (
    ("Unknown stage", "Неизвестная стадия"),
    ("Building the plugin", "Сборка плагина"),
    ("Checking compiler and headers", "Проверка компилятора и заголовков"),
    ("Starting the parser", "Запуск парсера"),
    ("Recording A", "Запись A"),
    ("Opening A", "Загрузка снимка A"),
    ("Mapping source expressions", "Привязка исходных выражений"),
    ("Checking the edit", "Предварительная проверка правки"),
    ("Selecting the changed bodies", "Выбор изменённых функций"),
    ("Parsing the new C++", "Разбор новой версии C++"),
    ("Comparing typed expressions", "Сравнение типизированных выражений"),
    ("Running the GCC backend", "Работа бэкенда GCC"),
    ("Checking the edited body ranges", "Проверка границ изменённых функций"),
    ("Joining and checking assembly", "Склейка и проверка ассемблера"),
    ("Checking later functions and gaps", "Проверка следующих функций и промежутков"),
    ("Comparing with a fresh GCC", "Сравнение со свежей сборкой GCC"),
    ("Stopping the compiler processes", "Завершение процессов компилятора"),
    ("Final verification", "Итоговая проверка"),
)

REASONS = (
    ("no unique body", "no unique mapping", "no typed match"),
    ("different owners or batch size", "mixed body", "duplicate function", "two edits in one body"),
    ("different equality call", "different declaration", "different expression or range",
     "different locus", "C++ predicate", "C++ static value"),
    ("typed count", "typed edit count", "changed observation"),
    ("edit beyond checkpoint", "changed location"),
    ("different dependencies", "changed inputs", "different state", "source drift during proof",
     "changed source after replay", "different identity", "snapshot bytes changed", "post-check"),
    ("unobserved tail", "edited ranges", "backend range", "wrong updated frame"),
    ("worker failed", "compiler resumed", "header worker failed"),
    ("stream integrity or timing", "truncated or late input", "assembler status", "tentative assembly"),
    ("changed interval or retained function",),
    ("independent assembly mismatch", "fresh control mismatch", "new control mismatch"),
)


FIELDS = set("""selected_sites selected_bodies first_body last_body probe_sites verified_sites through
                worker_status worker_frame worker_gate body_count gap_count first_bad_body first_bad_gap
                body_expected_bytes body_observed_bytes gap_expected_bytes gap_observed_bytes
                status_diff diagnostics_diff dependencies_diff object_diff assembly_diff
                expected_bytes observed_bytes difference_offset difference_region changed_body
                body_offset object_expected_bytes object_observed_bytes object_offset
                ordinary_scan_ns ordinary_changed ordinary_offset ordinary_end_bytes
                ordinary_a_span ordinary_new_span ordinary_covered ordinary_bodies
                ordinary_first_body ordinary_last_body ordinary_body_offset
                body_kind_a body_kind_new body_kind_count gap_kind_a gap_kind_new gap_kind_count
                gap_missing_text gap_extra_text gap_missing_section gap_extra_section""".split())

# Fixed vocabulary of section/probe.py. Emit no arbitrary portion of the report.
KINDS = ("other", "end", "LC", "LFB", "LFE", "LLSDA", "L", "LVL", "LHOTB", "LEHB", "LEHE",
         "LFSB", "LF", "LBB", "LBE", "LASF", "LFBH", "LFEH", "LANCHOR", "cfi", "section",
         "align", "type", "text", "byte", "long", "string", "quad", "size")

GATES = (b"initial label", b"initial UID", b"entry nothrow", b"exit nothrow", b"new decls", b"new labels",
         b"stack alignment", b"function order", b"boolean shape", b"boolean request", b"inconsistent match",
         b"late unfinished request", b"exception base", b"exception count", b"exception movement")


def clean(raw):
    """Use a closed field list even if an exception contains an arbitrary compiler message."""
    if type(raw) is not dict:
        return {}
    return {k:v for k, v in raw.items() if type(k) is str and k in FIELDS
            and type(v) is int and 0 <= v < 1 << 40}


def worker(code, stderr):
    note = {"worker_status": code}
    if type(stderr) is bytes:
        match = re.fullmatch(rb"igcc experiment refused at ([0-9]{1,8}): ([^\n]{1,80})\n?", stderr[:256])
        if match:
            note["worker_frame"] = int(match[1])
            if match[2] in GATES:
                note["worker_gate"] = 1+GATES.index(match[2])
    return clean(note)


def rollback(declined):
    from diagnose import CAUSES
    reason = next((key for key, tag in CAUSES.items() if tag == declined["reason"]), None)
    note = {"worker_frame": declined["failed_at"] or declined["frame"]}
    if reason in GATES:
        note["worker_gate"] = 1+GATES.index(reason)
    return clean(note)


def suffix(retained, gaps):
    out = {}
    for section, data, index in (("body", retained, "index"), ("gap", gaps, "after")):
        out[section+"_count"] = sum(data["differences"].values())
        first = data["first"]
        if first is not None:
            out["first_bad_"+section] = first[index]
            out[section+"_expected_bytes"] = first["expected_bytes"]
            out[section+"_observed_bytes"] = first["actual_bytes"]
        if data["differences"]:
            key, count = max(data["differences"].items(), key=lambda x:x[1])
            a, _, b = key.partition("-")
            if a in KINDS and b in KINDS:
                out[section+"_kind_a"] = KINDS.index(a)
                out[section+"_kind_new"] = KINDS.index(b)
                out[section+"_kind_count"] = count
    for kind in ("missing_text", "extra_text", "missing_section", "extra_section"):
        if kind in gaps.get("counts", {}):
            out["gap_"+kind] = gaps["counts"][kind]
    return clean(out)


def offset(a, b, x=0, y=0):
    """Find the first unequal byte or the end of the shorter side, without copying an entire file."""
    size, step = min(len(a)-x, len(b)-y), 1 << 16
    for start in range(0, size, step):
        stop = min(size, start+step)
        if a[x+start:x+stop] == b[y+start:y+stop]:
            continue
        for i in range(start, stop):
            if a[x+i] != b[y+i]:
                return i
    return size


def _envelope(old, new, left):
    """Rightmost common suffix without overlapping the unchanged prefix."""
    count, same, step = min(len(old), len(new))-left, 0, 1 << 16
    while same < count:
        stop = min(same+step, count)
        if old[len(old)-stop:len(old)-same] == new[len(new)-stop:len(new)-same]:
            same = stop
            continue
        while same < stop and old[-1-same] == new[-1-same]:
            same += 1
        break
    return dict(ordinary_end_bytes=same, ordinary_a_span=len(old)-left-same,
                ordinary_new_span=len(new)-left-same)


def _bodies(old, new, index, left):
    # Only use the exact assembly grammar already used for edited functions.
    # No guess about a new symbol, no alignment by line numbers or hashes.
    from ranges import one_body, require
    a = b = 0
    first = last = count = 0
    while a+left < len(old) or b+left < len(new):
        at = a+left
        i = bisect_right(index, (at, len(old)+1))
        require(last < i <= len(index) and count < 256, "unmapped control difference")
        lo, hi = index[i-1]
        require(a <= lo <= at < hi, "difference outside a recorded frame")
        start = b+lo-a
        name, prefix, before, tail = one_body(old[lo:hi])
        marker = b"\n\t.size\t"+name+b","
        stop = min(len(new), start+(8 << 20))
        pos = new.find(marker, start, stop)
        require(pos >= start, "missing matching size")
        end = new.find(b"\n", pos+len(marker), stop)
        require(end > pos and end+1+len(tail) <= len(new), "truncated size")
        end += len(tail)+1
        replacement, header, after, rest = one_body(new[start:end])
        require(name == replacement and prefix == header and tail == rest and before != after,
                "different surroundings")
        if not count:
            first = i
        last = i
        count += 1
        a, b = hi, end
        left = offset(old, new, a, b)
    return dict(ordinary_covered=1, ordinary_bodies=count, ordinary_first_body=first,
                ordinary_last_body=last)


def ordinary(anchor, assembly):
    """Optional diagnosis of a discarded edit using ordinary GCC's complete assembly."""
    if anchor is None:
        return {}
    start = monotonic_ns()
    note = {}
    try:
        old, index = anchor.assembly, anchor.index
        left = offset(old, assembly)
        changed = left < max(len(old), len(assembly))
        note["ordinary_changed"] = int(changed)
        if changed:
            note.update(ordinary_offset=left, ordinary_covered=0, **_envelope(old, assembly, left))
            i = bisect_right(index, (left, len(old)+1))
            if 0 < i <= len(index) and index[i-1][0] <= left < index[i-1][1]:
                note.update(ordinary_first_body=i, ordinary_body_offset=left-index[i-1][0])
                note.update(_bodies(old, assembly, index, left))
    except Exception:
        # Incomplete coverage is informative on its own. Never mask fallback status.
        pass
    note["ordinary_scan_ns"] = monotonic_ns()-start
    return clean(note)


def compare(control, ordinary, product, joined, stats):
    out = {name+"_diff": int(getattr(control, key) != getattr(product, key))
           for name, key in (("status", "status"), ("diagnostics", "diagnostics"),
                             ("dependencies", "deps"), ("object", "obj"))}
    if out["object_diff"] and type(control.obj) is bytes and type(product.obj) is bytes:
        out.update(object_offset=offset(control.obj, product.obj), object_expected_bytes=len(control.obj),
                   object_observed_bytes=len(product.obj))
    out["assembly_diff"] = int(ordinary != joined)
    if out["assembly_diff"] and type(ordinary) is bytes and type(joined) is bytes:
        at = offset(ordinary, joined)
        out.update(difference_offset=at, expected_bytes=len(ordinary), observed_bytes=len(joined))
        # All offsets here refer to the candidate, never the original A.
        region = 1
        for item in stats.get("changes", ()):
            start, end = item["trial_start"], item["trial_end"]
            if at < start:
                break
            if at < end:
                out.update(changed_body=item["index"], body_offset=at-start)
                region = 2
                break
            region = 3
        if region == 3 and at >= stats["new_cut"]:
            region = 4
        out["difference_region"] = region
    return clean(out)


def annotate(error, stage, collect, *args):
    """A failure to collect metadata must never replace the original error or inhibit the fallback."""
    try:
        error.igcc_detail = clean(collect(*args))
        error.igcc_stage = stage
    except Exception:
        pass


def summary(error, phase, parser):
    info = {}
    if phase == Stage.EDIT and parser is not None:
        info.update(clean(getattr(parser, "decline_info", None)))
        phase = getattr(parser, "decline_phase", phase)
    info.update(clean(getattr(error, "igcc_detail", None)))
    stage = getattr(error, "igcc_stage", phase)
    text = error.args[0] if error.args and type(error.args[0]) is str else ""
    code = next((i for i, names in enumerate(REASONS, 1) if text in names), 0)
    return dict(stage=int(stage) if isinstance(stage, Stage) else 0, reason=code, **info)



MESSAGES = (
    ("", ""),
    ("No unique mapping", "Не найдено однозначное соответствие"),
    ("Unsuitable group of edits", "Неподходящее сочетание правок"),
    ("The selected declaration or operation changed", "Изменилось объявление или операция"),
    ("Observation count or contents changed", "Изменились число или содержание наблюдений"),
    ("The source position is outside the checked range", "Позиция за проверенной границей"),
    ("A checked input changed", "Изменился проверенный входной файл"),
    ("Function ranges disagree", "Границы функций не совпали"),
    ("The worker declined the request", "Дочерний процесс отклонил запрос"),
    ("The assembler or its input failed verification", "Не прошла проверка ассемблера или его входа"),
    ("The regenerated suffix differs", "Повторно сгенерированный остаток файла отличается"),
    ("The fresh control differs", "Свежая контрольная сборка отличается"),
)


def explain(doc, russian=False):
    fixed = {"format", "accepted", "stage", "reason", "revision", "validated_edits",
             "elapsed_to_refusal_ns", "fallback_ok"}
    ordinary = {"direct_ns", "fallback_check_ns", "object_bytes", "asm_bytes"}
    if (type(doc) is not dict or not fixed <= doc.keys() or type(russian) is not bool
            or any(type(v) is not int or not 0 <= v < 1 << 62 for v in doc.values())
            or doc["format"] != 1 or doc["accepted"] or doc["fallback_ok"] > 1 or doc["revision"] > 2
            or doc["stage"] >= len(LABELS) or doc["reason"] >= len(MESSAGES)):
        raise ValueError("invalid refusal")
    fixed |= ordinary if doc["fallback_ok"] else {"fallback_elapsed_ns"}
    if not fixed <= doc.keys() or set(doc)-fixed != set(clean(doc)):
        raise ValueError("unrecognized fields")
    slot = "ABC"[doc["revision"]]
    parts = [f"{slot} · {LABELS[doc['stage']][russian]}"]
    if doc["reason"]:
        parts.append(MESSAGES[doc["reason"]][russian])
    info = clean(doc)
    if info:
        parts.append(" ".join(f"{key}={value}" for key, value in sorted(info.items())))
    if doc["fallback_ok"]:
        seconds = doc["direct_ns"]/1e9
        parts.append(f"Обычный GCC успешно собрал объект за {seconds:.3f} с"
                     if russian else f"Ordinary GCC compiled the object in {seconds:.3f} s")
    else:
        parts.append("Обычная сборка не прошла проверку" if russian else "Ordinary fallback did not verify")
    return "\n".join(parts)


def main():
    from argparse import ArgumentParser
    import json
    import os
    from pathlib import Path
    import stat
    import sys

    cli = ArgumentParser(description=__doc__)
    cli.add_argument("declined", type=Path)
    cli.add_argument("--ru", action="store_true")
    args = cli.parse_args()
    try:
        fd = os.open(args.declined, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as fp:
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or not 0 < info.st_size < 4096:
                raise ValueError("invalid report")
            raw = fp.read(info.st_size+1)
        doc = json.loads(raw)
        if (json.dumps(doc, sort_keys=True, separators=(",", ":"))+"\n").encode() != raw:
            raise ValueError("noncanonical report")
        print(explain(doc, args.ru))
    except Exception:
        print("Некорректный отчёт" if args.ru else "Invalid refusal report", file=sys.stderr)
        sys.exit(2)


if __name__ == "__main__":
    main()
