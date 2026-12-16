#!/usr/bin/env python3
"""Check the local 0.2.3 distribution and subsequent evidence against Git."""
from argparse import ArgumentParser
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from archive_checks import ROOT, compare_snapshot, digest, published_digest, require  # noqa: E402

sys.path[:0] = [str(ROOT / "tests"), str(ROOT / "bench")]
import compare_runs  # noqa: E402
import report  # noqa: E402

VERSION = "0.2.3"
SNAPSHOT = "2bf29535f1f891469fe93dcc9862cf4ea227c651"
DATA = ROOT / "docs/results" / VERSION
HISTORICAL = DATA.parent / "0.2.2-1"
SHA256 = {
    "arm64.deb": "781aeda65b2e9b8fa6bbaa595df195212056d436d447cb8ba86e3d554a717712",
    "source.tar.gz": "9ea1db62f9a8680b642659fba55bc975ad89dc5e1ed030a6536fb6170639cfe6",
}


def archive(dist):
    for suffix, expected in SHA256.items():
        target = dist / f"igcc_{VERSION}_{suffix}"
        with target.open("rb") as stream:
            actual = digest(stream)
            expected = published_digest(target.name, expected, actual)
            require(actual == expected, f"Wrong SHA-256 for {target.name}")
        require(target.with_name(target.name + ".sha256").read_text()
                == f"{expected}  {target.name}\n", f"Wrong checksum file for {target.name}")
        print(target.name, "OK")
    compare_snapshot(dist / f"igcc_{VERSION}_source.tar.gz", SNAPSHOT, VERSION, 296)
    text = (HERE / "from-archive.log").read_text()
    require(all(s in text for s in (*SHA256.values(), "Identical package bytes (cmp)",
                                     "bolt/final/cc1: OK", "bolt/final/cc1plus: OK")),
            "Missing repackaging evidence")


def check_gomp():
    compare_runs.GROUPS = {"c-gomp": ("gcc", "gomp.exp"), "cxx-gomp": ("g++", "gomp.exp")}
    old, new = [compare_runs.load_records(HERE / "gomp" / f"{k}.tsv.gz")
                for k in ("debian", "igcc")]
    require(old == new, "DejaGNU gomp outcomes differ")
    total = Counter()
    for name, records in new.items():
        sha = hashlib.sha256(b"".join(x + b"\n" for x in sorted(records.elements())))
        log = (DATA / (name + ".log")).read_text()
        require(log.count(sha.hexdigest() + " " + name + "/") == 2, "Gomp digest mismatch")
        total.update(x.partition(b":")[0].decode() for x in records.elements())
    require(total == {"PASS": 29008, "XFAIL": 67, "FAIL": 24, "UNSUPPORTED": 119},
            "Gomp totals differ")
    print("OpenMP identical outcomes including multiplicities:", sum(total.values()), dict(total))


def installed():
    info = (HERE / "installed-package.log").read_text()
    require(SHA256["arm64.deb"] in info and "igcc 0.2.3" in info, "Wrong installation")
    require("frontend=system" in info and "frontend=/usr/libexec/igcc/14" in info,
            "Missing GCC routing traces")
    for path in ("user-tests.log", "root-tests.log"):
        text = (HERE / path).read_text()
        require(len(re.findall(r"^test_.* \.\.\. ok$", text, re.M)) == 33 and
                text.rstrip().endswith("\nOK"), path)
    for path in (HERE / "offload-installed.log", DATA / "offload-staged.log"):
        raw = path.read_text()
        lines = raw.splitlines()
        seeded = [i for i, row in enumerate(lines) if "-frandom-seed=igcc " in row]
        require(len(seeded) == 6 and all(
            re.fullmatch(r"Assembly identical [0-9a-f]{64}", lines[i+3]) for i in seeded
        ), f"Seeded assembly mismatch in {path.name}")
        require(raw.count(".ifcvt identical ") == 4 and raw.count(".gimple identical ") == 8
                and raw.count("Identical .offload_var_table with .xword: g d b c f e") == 8,
                f"Missing compiler comparisons in {path.name}")
    run = (HERE / "openmp-installed.log").read_bytes()
    require(run == (HERE / "openmp-staged.log").read_bytes()
            and run.count(b"threads=2 sum=919307") == 4
            and run.count(b"Offload LTO sections in") == 8, "OpenMP mixed client failed")
    print("OpenMP metadata, fixed-seed probes and 2 x 33 installed tests checked")


def laboratory(dist):
    package = dist / "experimental/igcc-lab_0.1.0_arm64.deb"
    expected = "1bcae2cde8ff8d262dd8389de61883c804d6ea2fe20776fd9ae60bd7cb9bf37b"
    with package.open("rb") as stream:
        require(digest(stream) == expected, "Wrong laboratory package")
    checksum = f"{expected}  {package.name}\n"
    log = (HERE / "experimental/lab-installed.log").read_text()
    require(checksum == package.with_suffix(".deb.sha256").read_text() and checksum in log,
            "Lab checksum")
    require(all(x in log for x in ("Ran 7 tests", "\nOK\n", "Matched 227328 return values",
                                   "C++20 client passed", "10 negative tests")), "Lab tests")
    require("PASS CMake compile failure, link failure, repaired build" in
            (HERE / "experimental/log-cmake.log").read_text(), "Log collector integration")
    review = ROOT / "review"
    with (review / "line-scan/resume.patch").open("rb") as stream:
        checksum = digest(stream)
    for name in ("patch-check.log", "patch-host.log"):
        text = (review / "data" / name).read_text()
        require(checksum in text and "Compared 131180 cases" in text, name)
    print("Optional laboratory package, test logs and isolated GCC patch checked")


def current_report():
    from unittest.mock import patch
    sections = {
        "ninja": ("Ninja 1.12.1 · чистая сборка",
                  "Все варианты используют mold без кеша и автоматического -pipe. "
                  "Для Unity CMake объединяет до четырёх исходников в один файл. "
                  "У проекта остаётся 10 объектов из 29. Проверена работа собранного Ninja."),
        "compare": ("Запуск драйвера и узкое подмножество C",
                    "Первые две группы измеряют цену запуска. Дальше компилируются функции "
                    "целочисленной арифметики. У igcc-rs нет поддержки C++, заголовков или "
                    "общего оптимизатора GCC. Plain отключает объединение инструкций. "
                    "Эти цифры нельзя переносить на проекты или считать выигрышем языка Rust."),
        "line-confirm": ("Поиск конца строки · C++ и Rust",
                         "Сканирование в памяти. Вариант original повторяет поиск с начала "
                         "строки при пополнении буфера. Resume оставляет один байт для CRLF. "
                         "Указано время одного прохода, в каждой точке их три. "
                         "Во второй группе первая строка искусственно растянута до 1 МиБ."),
    }
    # Timeout during round 3. Retain the complete pairs as raw evidence only.
    partial, = json.loads((HERE / "experimental/paired.json").read_text())["trials"]
    require(partial["rounds"] == 2 and all(len(v) == 2 for v in partial["ms"].values()),
            "Unexpected partial trial")
    report.trial(partial)
    inputs = [HERE / "experimental/ninja.json", HERE / "experimental/compare.json",
              ROOT / "review/data/line-confirm.json"]
    info = (HERE / "installed-package.log").read_text()
    for path in inputs:
        data = json.loads(path.read_text())
        compiler = data["versions"]["installed_igcc"]
        require(compiler[0] == "igcc " + VERSION and "\n".join(compiler) in info, path.name)
        for row in data["trials"]:
            require(row["rounds"] >= 3, "Missing benchmark rounds")
            require(row["warmup"] == (path.stem != "ninja"), "Warmup flag")
            require(len(row["order"]) == row["rounds"] and all(
                sorted(keys) == sorted(row["ms"]) for keys in row["order"]), "Trial order")
        if path.stem == "line-confirm":
            require(data["checks"] == 32790 and len(data["trials"]) == 2, "Line checks")
    with patch.dict(report.SECTIONS, sections):
        page = report.render(inputs)
    banner = ("<p><strong>Исследование на Debian 13, ARM64.</strong> "
              "При сборке Ninja и проверке прототипа нагрузка хоста сильно менялась. "
              "Смотри на разброс отдельных запусков. Поиск строк повторён отдельно. "
              "Прототип и патч поиска строк не входят в основной пакет igcc.</p>")
    return (page.replace("</h1>", "</h1>" + banner)
            .replace("Прогрев исключён.", "У Ninja нет отдельного прогрева. "
                     "В остальных сериях прогрев исключён."))


def reports(dist):
    study = report.render([HISTORICAL / (key + ".json") for key in report.SECTIONS],
                          research=HISTORICAL.parent)
    for name, contents in (("report", current_report()), ("study-0.2.2-1", study)):
        file = dist / f"igcc_{VERSION}_{name}.html"
        require(contents.encode() == file.read_bytes(), f"Cannot reproduce {file.name}")
        print(file.name, "matches recorded measurements")
    require((HERE / "verification.txt").read_bytes() ==
            (dist / f"igcc_{VERSION}_verification.txt").read_bytes(), "Wrong verification file")


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("dist", type=Path, nargs="?", default=ROOT / "dist")
    dest = p.parse_args().dist
    archive(dest)
    check_gomp()
    installed()
    laboratory(dest)
    reports(dest)
    older = HERE.parent / "0.2.2-1"
    proof = subprocess.check_output([sys.executable, older / "extra_tests.py", "verify"])
    require(proof == (older / "extra-verification.txt").read_bytes(),
            "Archived supplementary 0.2.2-1 outcomes differ")
    print("igcc", VERSION, "local verification complete")
