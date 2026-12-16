#!/usr/bin/env python3
"""Track manual review coverage against exact definitions from the GCC 14 index."""
from argparse import ArgumentParser
from collections import Counter
from dataclasses import dataclass
from hashlib import sha256
import csv
import gzip
from pathlib import Path
import re
import tarfile

from source import original

HERE = Path(__file__).resolve().parent
STATUS = HERE/"STATUS.md"
STAGES = {
    "partial": "Прочитан участок",
    "read": "Прочитана функция",
    "proposal": "Есть гипотеза",
    "prototype": "Написан опытный вариант",
    "tested": "Проверено изменение",
    "shipped": "Изменение в пакете",
}
HEADER = ["path", "start", "end", "name", "sha256", "stage", "observation", "decision", "detail"]


@dataclass(frozen=True)
class Note:
    path: str
    start: int
    end: int
    name: str
    digest: str
    stage: str
    observation: str
    decision: str
    detail: str
    parse_error: bool


def load(root=HERE):
    root = root.resolve()
    requested = {}
    for f in sorted((root / "notes").glob("*.tsv")):
        with f.open(newline="") as stream:
            rows = csv.reader(stream, delimiter="\t", quoting=csv.QUOTE_NONE)
            if next(rows, None) != HEADER:
                raise ValueError(f"bad header: {f}")
            for i, row in enumerate(rows, 2):
                if len(row) != len(HEADER) or not all(x.strip() == x and x for x in row):
                    raise ValueError(f"bad fields: {f}:{i}")
                path, start, end, name, digest, stage, obs, fix, detail = row
                key = (path, int(start), int(end), name)
                if key in requested:
                    raise ValueError(f"duplicate definition {key}")
                if stage not in STAGES or not re.fullmatch(r"[0-9a-f]{64}", digest):
                    raise ValueError(f"unknown status or checksum {key}")
                if not (root/detail).is_file() or not (root/detail).resolve().is_relative_to(root.parent):
                    raise ValueError(f"missing local reference: {detail}")
                requested[key] = row[4:]
    if not requested:
        raise ValueError("empty review ledger")
    totals, notes, errors = Counter(), [], 0
    with gzip.open(root/"data/definitions.tsv.gz", "rt") as stream:
        for line in stream:
            path, a, b, name, error, digest = line.rstrip("\n").split("\t")
            totals[path] += 1
            errors += int(error)
            key = (path, int(a), int(b), name)
            if key not in requested:
                continue
            values = requested.pop(key)
            if values[0] != digest:
                raise ValueError(f"changed definition {key}")
            notes.append(Note(*key, *values, bool(int(error))))
    if requested:
        raise ValueError(f"missing definitions: {list(requested)}")
    return notes, totals, errors


def check_archive(path, notes):
    files = {n.path for n in notes}
    bodies = {}
    with tarfile.open(path) as archive:
        for entry in archive:
            if entry.name in files:
                if not entry.isfile() or entry.name in bodies:
                    raise ValueError("expected one regular source file "+entry.name)
                file = original(entry.name, archive.extractfile(entry).read())
                bodies[entry.name] = file.split(b"\n")
    for n in notes:
        lines = bodies[n.path][n.start-1:n.end]
        if not lines or sha256(b"\n".join(lines).strip()).hexdigest() != n.digest:
            raise ValueError(f"Source span does not match {n.path}:{n.start} {n.name}")


def render(notes, totals, errors):
    def number(n):
        return format(n, ",").replace(",", " ")

    overall = Counter(n.stage for n in notes)
    tab = str.maketrans({"|": "\\|", "\n": " "})
    checked = len(notes)-overall["partial"]
    lines = ["# Ручное ревью GCC 14.2.0-19", "",
             f"Прочитаны целиком **{checked}** определений из {number(sum(totals.values()))} записей "
             f"в [индексе](data/definitions.tsv.gz). Ещё **{overall['partial']}** рассмотрены частично. "
             f"В {number(errors)} записях индексатор обнаружил ошибки разбора. "
             "База ограничена выбранными каталогами и типами файлов. "
             "Число записей не задаёт точное число функций во всей поставке GCC.",
             "",
             "Одна строка соответствует конкретному телу функции. "
             "Отметка † означает, что границы определения дополнительно проверялись вручную из-за ошибки разбора. "
             "Статус относится только к самой функции. Проверка вызывающего кода не переводит всех его помощников в статус проверенных.",
             "",
             "| Состояние | Число |", "|---|---:|"]
    lines.extend(f"| {label} | {overall[k]} |" for k, label in STAGES.items())
    lines += ["", "Первичные записи находятся в [каталоге notes](notes). "
              "Команда @python3 review/ledger.py@ сверяет их с индексом и этой страницей. "
              "Ключ @--archive build/compiler-review.tar@ дополнительно проверяет SHA-256 каждого тела в исходниках. "
              "Для обновления страницы после ревью используй @--write@.",
              "", "## Файлы", "", "| Файл | Целиком | Частично | В индексе |", "|---|---:|---:|---:|"]
    by_path = {}
    for n in notes:
        by_path.setdefault(n.path, []).append(n)
    for path, group in by_path.items():
        partial = sum(n.stage == "partial" for n in group)
        lines.append(f"| @{path}@ | {len(group)-partial} | {partial} | {totals[path]} |")
    for path, group in by_path.items():
        lines += ["", f"## {path}", "", "| Строки и функция | Статус | Наблюдение | Решение или проверка |",
                  "|---|---|---|---|"]
        for n in group:
            mark = " †" if n.parse_error else ""
            lines.append(f"| {n.start}–{n.end} @{n.name.translate(tab)}@{mark} "
                         f"| [{STAGES[n.stage]}]({n.detail}) | {n.observation.translate(tab)} "
                         f"| {n.decision.translate(tab)} |")
    return ("\n".join(lines)+"\n").replace("@", chr(96))


def main():
    p = ArgumentParser(description=__doc__)
    p.add_argument("--archive", type=Path)
    p.add_argument("--write", action="store_true")
    opts = p.parse_args()
    notes, totals, errors = load()
    text = render(notes, totals, errors)
    if opts.archive:
        check_archive(opts.archive, notes)
    if opts.write:
        STATUS.write_text(text)
    if STATUS.read_text() != text:
        raise ValueError("Review page is stale, run review/ledger.py --write")
    print(len(notes), "records", len({n.path for n in notes}), "files",
          dict(Counter(n.stage for n in notes)), "of", sum(totals.values()), "indexed definitions")


if __name__ == "__main__":
    main()
