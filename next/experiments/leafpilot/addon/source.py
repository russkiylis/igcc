#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Assemble an offline local source plan or bind it to one tested Debian add-on."""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import tarfile
from tempfile import TemporaryDirectory

if __package__:
    from . import package
else:
    import package
from stage import BOLT, UNITS, digest, need, variant_of, verify, wrapper

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[3]
EXP2 = "igcc_0.5.0~exp2_amd64_source"
BASE = "b4425842b9987be18ff9e380de6674cded10fb2bb2d7cb34255a7ee0dfe06f28"
EPOCH = 1750000000
EXPERIMENTS = Path("next/experiments")
EXTRA = ("frontend.inc", "specializations/trial.mk", "seen/visit.py", "seen/terminal.inc",
         "foldreuse/build", "foldreuse/generate.py", "foldreuse/rows.inc",
         "heap/defer/build", "heap/defer/generate.py", "heap/defer/budget.inc",
         "heap/defer/gate.inc", "heap/defer/probe.inc")
PILOT = ("build", "generate.py", "guard.inc", "stage.py", "smoke.py", "bolt.py",
         "pair/build", "pair/trial.mk", "slots/generate.py", "slots/trial.mk",
         "addon/package.py", "addon/README.md",
         "addon/rebuild", "addon/source.py", "addon/SOURCE.md")


def sums(root):
    return "".join(f"{digest(p)}  ./{p.relative_to(root)}\n"
                   for p in sorted(root.rglob("*"), key=lambda item: str(item.relative_to(root)))
                   if p.is_file() and p != root / "SHA256SUMS")


def unpack(base, root):
    need(digest(base) == BASE, "expected the original exp2 amd64 source archive")
    with tarfile.open(base, "r|xz") as archive:
        for member in archive:
            rel = Path(member.name).relative_to(EXP2)
            need(".." not in rel.parts and (member.isfile() or member.isdir()), "bad archive entry")
            if member.isdir():
                continue
            dst = root / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            with archive.extractfile(member) as stream, dst.open("xb") as out:
                shutil.copyfileobj(stream, out)
            dst.chmod(member.mode & 0o755)
    need((root / "SHA256SUMS").read_text() == sums(root), "wrong exp2 contents")
    for name in ("rebuild", "binary.sha256", "build-info"):
        (root / name).rename(root / ("exp2-" + name))


def pilot_prepare(original):
    # Older add-ons pin the shared script byte-for-byte. Only the offline
    # pilot bundle gets the extended range for parallel compiler builds.
    need(sha256(original).hexdigest() ==
         "a06f1543905d553c1556b786376da9c3ac3867e3eb719b8147140f08fcf8f6dc",
         "unexpected base build script")
    base = b"[[ $jobs == 1 || $jobs == 2 ]]"
    need(original.count(base) == 1, "unknown parallelism limit")
    result = original.replace(base, b"[[ $jobs =~ ^([1-9]|1[0-2])$ ]]")
    need(sha256(result).hexdigest() ==
         "5c3753726c02829b3343da258453c806e60da0667866c97de1e98ed2c2391076",
         "unexpected pilot build script")
    return result


def overlay(root):
    files = [Path("next/lab/prepare"), *(EXPERIMENTS / p for p in EXTRA),
             *(EXPERIMENTS / "leafpilot" / p for p in PILOT)]
    for name in files:
        src, dst = REPO / name, root / name
        need(src.is_file() and not src.is_symlink() and not dst.exists(), "missing pilot recipe")
        dst.parent.mkdir(parents=True, exist_ok=True)
        if name == Path("next/lab/prepare"):
            dst.write_bytes(pilot_prepare(src.read_bytes()))
        else:
            shutil.copyfile(src, dst)
        dst.chmod(0o755 if src.stat().st_mode & 0o111 else 0o644)
    for name in ("next/tools/tune", "next/tools/standard.cc", "next/patches/after.sha256"):
        need(digest(root / name) == digest(REPO / name), "exp2 recipe drift")
    shutil.copyfile(HERE / "rebuild", root / "rebuild")
    (root / "rebuild").chmod(0o755)
    shutil.copyfile(HERE / "SOURCE.md", root / "README.md")


def bind(a, root, version):
    kit = a.kit.resolve(strict=True)
    _, hashes = verify(kit)
    need(variant_of(hashes) == a.variant, "source and kit variants differ")
    candidate = hashes["leaf"]
    need(candidate["compiler.profdata"] == digest(root / "profiles/compiler.profdata"),
         "unknown PGO profile")
    signature = candidate["cc1plus"]
    with TemporaryDirectory(dir=root.parent) as work:
        tree, control = Path(work) / "data", Path(work) / "control"
        old = os.umask(0o022)
        try:
            package.tool("dpkg-deb", "--control", a.deb, control)
            package.tool("dpkg-deb", "--extract", a.deb, tree)
        finally:
            os.umask(old)
        package.contents(control, {p.relative_to("DEBIAN"): m for p, m in package.CONTROL.items()})
        package.contents(tree, {**package.FILES, package.ALIAS: None})
        size = package.tool("dpkg-deb", "--field", a.deb, "Installed-Size").strip()
        need(size.isdigit() and (control / "control").read_text() == package.control(version, int(size))
             and (control / "md5sums").read_text() == package.md5sums(tree),
             "unexpected package control or checksums")
        metadata = tree / package.DOC / "build-info.json"
        info = json.loads(metadata.read_text())
        need(info["version"] == version and info["variant"] == a.variant
             and info["package"] == package.NAME and info["cc1plus"] == signature
             and info.get("postlink", {}) == {k: candidate[k] for k in BOLT if k in candidate}
             and digest(tree / package.FRONTEND) == signature
             and (tree / package.DRIVER_PATH).read_text() == wrapper(signature)
             and info["driver"] == digest(tree / package.DRIVER_PATH)
             and (tree / package.DOC / "copyright").read_text() == package.COPYRIGHT
             and digest(tree / package.DOC / "README.md") == digest(HERE / "README.md"),
             "package does not match the recipe and selected frontend")
        shutil.copyfile(metadata, root / "build-info.json")
    filename = f"{package.NAME}_{version}_amd64.deb"
    (root / "binary.sha256").write_text(f"{digest(a.deb)}  {filename}\n")
    (root / "pilot-images.json").write_text(json.dumps(hashes, indent=2, sort_keys=True) + "\n")
    if "training" in candidate:
        (root / "profiles/pilot").mkdir()
        for side, data in hashes.items():
            name = "profiles/" + side + ".fdata"
            dst = root / "profiles/pilot" / Path(name).name
            shutil.copyfile(kit / name, dst)
            need(digest(dst) == data["fdata"], "profile changed while copying")
    return candidate.get("training", "none")


def pack(root, output):
    with tarfile.open(output, mode="x:xz", format=tarfile.GNU_FORMAT, preset=2) as archive:
        for path in sorted(p for p in root.rglob("*") if p.is_file()):
            need(not path.is_symlink(), "unexpected source symlink")
            info = tarfile.TarInfo(str(path.relative_to(root.parent)))
            info.mode = 0o755 if path.stat().st_mode & 0o111 else 0o644
            info.size = path.stat().st_size
            info.mtime = EPOCH
            with path.open("rb") as source:
                archive.addfile(info, source)
    expected = {str(p.relative_to(root.parent)): digest(p) for p in root.rglob("*") if p.is_file()}
    with tarfile.open(output, "r|xz") as archive:
        for info in archive:
            need(info.isfile() and info.name in expected and info.uid == info.gid == 0,
                 "unexpected packed entry")
            h = sha256()
            with archive.extractfile(info) as stream:
                for chunk in iter(lambda: stream.read(1 << 20), b""):
                    h.update(chunk)
            need(h.hexdigest() == expected.pop(info.name), "corrupt packed file")
    need(not expected, "incomplete packed archive")


def main(a):
    os.umask(0o077)
    need((a.plan and not a.kit and not a.deb) or (not a.plan and a.kit and a.deb),
         "use --plan or supply both --kit and --deb")
    version = package.version_of(a.revision)
    label = package.NAME + "_" + version.replace("~", ".") + "_amd64"
    if a.plan:
        label += "_plan_" + a.variant
    label += "_source"
    a.out.mkdir(mode=0o700)
    with TemporaryDirectory(dir=a.out) as temp:
        root = Path(temp) / label
        root.mkdir()
        unpack(a.base, root)
        overlay(root)
        layout = "none" if a.plan else bind(a, root, version)
        (root / "pilot.conf").write_text(f"{a.variant} {a.revision} {layout}\n")
        (root / "SHA256SUMS").write_text(sums(root))
        archive = root.parent / (label + ".tar.xz")
        pack(root, archive)
        checksum = digest(archive)
        checksum_file = root.parent / (archive.name + ".sha256")
        checksum_file.write_text(checksum + "  " + archive.name + "\n")
        for path in (archive, checksum_file):
            path.rename(a.out / path.name)
    print(checksum, archive.name)


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("base", type=Path)
    cli.add_argument("out", type=Path)
    cli.add_argument("--variant", choices=tuple(UNITS), required=True)
    cli.add_argument("--revision", type=int, default=1)
    cli.add_argument("--plan", action="store_true")
    cli.add_argument("--kit", type=Path)
    cli.add_argument("--deb", type=Path)
    main(cli.parse_args())
