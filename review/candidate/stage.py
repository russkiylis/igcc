#!/usr/bin/env python3
"""Stage a reproducible local RC against the shipped 0.3.1 tree. Never modify the checkout."""
from argparse import ArgumentParser
from pathlib import Path
import hashlib
import io
import subprocess as sp
import tarfile

ROOT = Path(__file__).resolve().parents[2]
BASE = "890b44d5873e3a63bd56cf7561c1a2cc1f51e676"
VERSION = "0.3.2~rc1"
PATCHES = {
    "dispatch-v2": ("simd", "b7edda20aedf3caee68fe2c197010f03eaf1b3d5388662403414d0855cf6e75b"),
    "budget": ("gc", "82bd5084b388502bd42be2dde6d4d8c32c55947d8e0d0b3f775c1cad60b640d0"),
}
DIGESTS = {
    "gcc/ggc-page.cc": "64da1434951e221273abeb6e27e614b88fbcdb606e225efe2e3171f5f062981e",
    "gcc/ggc-common.cc": "d940bafa8665caa36774d47fe9ffd03fea6e980037f2855e2240e9484e670993",
    "libcpp/lex.cc": "29e8263995a379321901ecc05eb1f404827e75bbec2a5ed1bb473415e39e6db9",
}
NEWS = """igcc (0.3.2~rc1) unstable; urgency=medium

  * Experimental amd64 build. Select the AVX2 or SSE2 input scanner
    at startup without changing target flags.
  * Return large explicitly freed pages on amd64 Linux. Allow a 320 MiB
    GGC initial heap on hosts with at least 16 GiB and 2 GiB per CPU.
  * Keep the original 0.3.1 patch set on arm64.

 -- igcc local builds <igcc@localhost.invalid>  Wed, 16 Dec 2026 18:15:00 +0300

"""
NOTICE = """# igcc 0.3.2~rc1

Лабораторный кандидат для Debian 13 amd64 на основе 0.3.1. Для возврата
на предыдущий пакет используй apt install --allow-downgrades ./igcc_0.3.1_amd64.deb.
Внутри один исполняемый файл на язык с выбором SSE2 или AVX2 по процессору.
Расширение кучи на крупных машинах можно ограничить явно через
--param=ggc-min-heapsize=262144. В контейнере видимый объём физической
памяти может превышать лимит группы процессов. Параметры разработки и
документация базового выпуска приведены ниже. Тесты и более новые результаты
хранятся в репозитории проекта.

"""


def edit(path, old, new):
    text = path.read_text()
    if text.count(old) != 1:
        raise ValueError(f"unexpected original text in {path}")
    path.write_text(text.replace(old, new))


def stage(dest):
    archive = sp.check_output(["git", "archive", BASE], cwd=ROOT)
    dest.mkdir(parents=True)
    with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
        tar.extractall(dest, filter="data")
    if (dest/"VERSION").read_text().strip() != "0.3.1":
        raise ValueError("unexpected release base")
    (dest/"VERSION").write_text(VERSION+"\n")
    for rel, prefix in [("packaging/changelog", NEWS), ("README.md", NOTICE)]:
        p = dest/rel
        p.write_text(prefix+p.read_text())
    for key, (folder, expected) in PATCHES.items():
        data = (ROOT/"review"/folder/(key+".patch")).read_bytes()
        if hashlib.sha256(data).hexdigest() != expected:
            raise ValueError(key+" patch has changed")
        (dest/"patches"/(key+".patch")).write_bytes(data)
    entries = {path: h for h,path in (s.split() for s in
               (dest/"patches/gcc14.sha256").read_text().splitlines())}
    entries.update(DIGESTS)
    (dest/"patches/gcc14-amd64.sha256").write_text("".join(
        f"{v}  {k}\n" for k, v in sorted(entries.items())))
    edit(dest/"tools/build-gcc",
         '    (cd src && sha256sum -c "$tools/../patches/gcc14.sha256")',
         """    local manifest=gcc14.sha256
    if [[ $arch == amd64 ]]; then
        manifest=gcc14-amd64.sha256
        for change in dispatch-v2 budget; do
            if [[ ! -f stamps/igcc-$change ]]; then
                if [[ -d instrumented || -d build ]]; then
                    igcc_fail "Use a fresh WORK for the amd64 candidate"
                fi
                patch --batch --forward --fuzz=0 -d src -p1 <"$tools/../patches/$change.patch"
                touch "stamps/igcc-$change"
            fi
        done
    fi
    (cd src && sha256sum -c "$tools/../patches/$manifest")""")
    for tool in ("tools/package", "tools/source-bundle"):
        edit(dest/tool, '(cd "$work/src" && sha256sum -c -) <patches/gcc14.sha256',
             """manifest=patches/gcc14.sha256
if [[ $arch == amd64 ]]; then
    manifest=patches/gcc14-amd64.sha256
    test -f "$work/stamps/igcc-budget" && test -f "$work/stamps/igcc-dispatch-v2" || exit 1
fi
(cd "$work/src" && sha256sum -c -) <"$manifest" """.rstrip())
    edit(dest/"tools/check-source",
         '    (cd "$WORK/src" && sha256sum -c -) <patches/gcc14.sha256',
         """    manifest=patches/gcc14.sha256
    if [[ $(dpkg --print-architecture) == amd64 ]] && dpkg --compare-versions "$version" ge 0.3.2~rc1; then
        manifest=patches/gcc14-amd64.sha256
        test -f "$WORK/stamps/igcc-budget"
        test -f "$WORK/stamps/igcc-dispatch-v2"
    fi
    (cd "$WORK/src" && sha256sum -c -) <"$manifest" """.rstrip())
    edit(dest/"tests/integration.py", "self.assertLessEqual(threshold(), 262144)",
         """self.assertLessEqual(threshold(), 327680 if os.uname().machine == "x86_64" else 262144)
            for size in (262144, 327680):
                self.assertEqual(threshold(flags=[f"--param=ggc-min-heapsize={size}"]), size)""")
    mock = dest/"tests/amd64_package.py"
    edit(mock, 'VERSION = "0.3.1"', f'VERSION = "{VERSION}"')
    edit(mock, 'if [[ $VERSION == 0.3.1 ]]; then',
         'if [[ $VERSION == 0.3.2~rc1 ]]; then touch "$WORK"/stamps/igcc-{budget,dispatch-v2}; fi\n'
         'if [[ $VERSION == 0.3.1 || $VERSION == 0.3.2~rc1 ]]; then')
    edit(mock, '        (self.work / "stamps/igcc-pch-defns").touch()',
         """        for stamp in ("pch-defns", "budget", "dispatch-v2"):
            (self.work / ("stamps/igcc-"+stamp)).touch()
        (self.repo / "patches/gcc14-amd64.sha256").write_text(checksum(source, "gcc/ggc-common.cc"))""")
    print(VERSION, len([p for p in dest.rglob("*") if p.is_file()]), "files")


if __name__ == "__main__":
    args = ArgumentParser(description=__doc__)
    args.add_argument("destination", type=Path)
    stage(args.parse_args().destination.resolve())
