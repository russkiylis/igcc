#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Measure full cc1plus runs with wait4, including each input's first pair."""
from argparse import ArgumentParser
from hashlib import sha256
from importlib.util import module_from_spec, spec_from_file_location
import json
import os
from pathlib import Path
import sys
from time import monotonic_ns

spec = spec_from_file_location("tokenbuffer_helpers", Path(__file__).resolve().parents[1] / "exprstack/compare.py")
cc = module_from_spec(spec)
spec.loader.exec_module(cc)
QT, options = cc.QT, cc.options


def digest(path):
    h = sha256()
    with path.open("rb") as file:
        for block in iter(lambda: file.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def sample(image, path, flags, work):
    asm, dep, diag, out = (work / ("probe." + ext) for ext in ("s", "d", "err", "out"))
    for file in (asm, dep):
        file.unlink(missing_ok=True)
    argv = [str(image), *map(str, flags), "-MD", str(dep), "-MT", "probe.o", str(path), "-o", str(asm)]
    env = dict(PATH="/usr/bin:/bin", LC_ALL="C", SOURCE_DATE_EPOCH="1750000000", TMPDIR=str(work / "tmp"))
    redirect = [(os.POSIX_SPAWN_OPEN, fd, str(file), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
                for fd, file in ((1, out), (2, diag))]
    start = monotonic_ns()
    pid = os.posix_spawn(argv[0], argv, env, file_actions=redirect)
    _, status, usage = os.wait4(pid, 0)
    wall = monotonic_ns() - start
    cpu = round((usage.ru_utime + usage.ru_stime) * 1e9)
    rss = usage.ru_maxrss // (1024 if sys.platform == "darwin" else 1)
    if (status or out.stat().st_size or b"internal compiler error" in diag.read_bytes()
            or not asm.stat().st_size or not dep.stat().st_size):
        raise ValueError((path.name, status, diag.read_bytes()[:240]))
    return [wall, cpu, rss, usage.ru_minflt], [digest(f) for f in (asm, dep, diag)]


def main():
    cli = ArgumentParser(description=__doc__)
    for key in ("control", "trial", "work"):
        cli.add_argument(key, type=Path)
    cli.add_argument("--sysroot", type=Path, default=Path("/"))
    cli.add_argument("--source", type=Path, required=True, help="Qt Creator qmlcomm")
    cli.add_argument("--private", type=Path, help="extracted Qt private headers")
    cli.add_argument("--rounds", type=int, default=8)
    cli.add_argument("--reverse", action="store_true")
    args = cli.parse_args()
    if sys.platform not in ("linux", "darwin") or args.rounds not in range(2, 65, 2):
        cli.error("need Linux or macOS and even 2..64 rounds")
    work = args.work.resolve()
    source = args.source.resolve(strict=True)
    if work.is_relative_to(source):
        cli.error("choose a fresh output directory outside the inputs")
    images = {"base": args.control.resolve(strict=True), "step": args.trial.resolve(strict=True)}
    for image in images.values():
        with image.open("rb") as stream:
            if stream.read(4) not in (b"\x7fELF", b"\xcf\xfa\xed\xfe"):
                cli.error("pass cc1plus images directly")
    hashes = {side: digest(image) for side, image in images.items()}
    if hashes["base"] == hashes["step"]:
        cli.error("need two distinct cc1plus images")
    flags = options(args.sysroot.resolve(), source, args.private.resolve() if args.private else None)
    work.mkdir(mode=0o700)
    (work / "tmp").mkdir(mode=0o700)
    report = dict(images=hashes, platform=sys.platform, reverse=args.reverse, cases={})
    for name in reversed(QT) if args.reverse else QT:
        path = source / QT[name]
        before, rows, expected = digest(path), [], None
        for i in range(args.rounds):
            row = {}
            for side in reversed(images) if (i % 2) ^ args.reverse else images:
                row[side], product = sample(images[side], path, flags, work)
                if expected is None:
                    expected = product
                if product != expected:
                    raise ValueError(("different assembly, dependencies or diagnostics", name, side, i))
            rows.append(row)
        if before != digest(path):
            raise ValueError(("input changed", name))
        report["cases"][name] = dict(input=before, products=expected, rows=rows)
        print(name, "matched", args.rounds, "pairs", flush=True)
    if hashes != {side: digest(image) for side, image in images.items()}:
        raise ValueError("compiler changed")
    with (work / "report.json").open("x") as file:
        json.dump(report, file, indent=2)


if __name__ == "__main__":
    main()
