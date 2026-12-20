#!/usr/bin/env python3
"""Exercise packaging privately. No install, real GCC rebuild or root required."""
from hashlib import sha256
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
TARGETS = {"amd64": "x86_64-linux-gnu", "arm64": "aarch64-linux-gnu"}
LEGACY = ROOT / "packaging/VERSION"
VERSION = (LEGACY if LEGACY.is_file() else ROOT / "VERSION").read_text().strip()
NATIVE = all(shutil.which(t) for t in (
    "dpkg-shlibdeps", "dpkg-deb", "dpkg-gencontrol", "gcc-14", "g++-14", "readelf",
))

# The small source fixtures use mock package metadata and profile data. Run
# the actual archive, hash and target checks on each architecture.
FIXTURE = r"""
dpkg() {
    if [[ $1 == --print-architecture ]]; then echo "$ARCH"; return; fi
    command dpkg "$@"
}
dpkg-query() { [[ $2 != -f=* ]] && echo "$*"; }
dpkg-parsechangelog() { echo 14.2.0-19; }
llvm-profdata-19() { [[ $1 == show && -s $2 ]]; }
"""
if sys.platform == "darwin":
    # BSD compatibility for local runs. Tests use single-digit triples with an optional pre-release.
    FIXTURE += r"""
dpkg() {
    case $1 in
        --print-architecture) echo "$ARCH" ;;
        --validate-version) [[ $2 =~ ^[0-9]\.[0-9]\.[0-9](~(exp|rc)[0-9]+)?$ ]] ;;
        --compare-versions)
            # In these fixtures the RHS is a release. A tilde sorts below it.
            if [[ $3 == lt ]]; then
                [[ $2 < $4 || $2 == "$4"~* ]]
            else
                [[ $3 == ge && ! $2 < $4 && $2 != "$4"~* ]]
            fi ;;
        *) return 2 ;;
    esac
}
realpath() {
    if [[ $1 == -m ]]; then echo "$2"; else command realpath "$@"; fi
}
sha256sum() { /sbin/sha256sum "$@"; }
tar() {
    if [[ $1 == --sort=name ]]; then shift 5; fi
    if [[ $1 == --owner=0 ]]; then shift 3; fi
    command tar "$@"
}
"""

# Only create the inputs inspected by tools/check-source. Model earlier stamps.
PREPARE = r"""#!/bin/bash
set -eu
[[ $1 == prepare ]]
mkdir -p "$WORK/src/gcc" "$WORK/stamps" "$TRAIN_SRC/libjsoncpp-1/src/lib_json" "$TRAIN_SRC/libpng1.6-1"
echo 'igcc cap' >"$WORK/src/gcc/ggc-common.cc"
echo config >"$WORK/src/gcc/distro-defaults.h"
echo cpp >"$TRAIN_SRC/libjsoncpp-1/src/lib_json/json_reader.cpp"
echo c >"$TRAIN_SRC/libpng1.6-1/pngread.c"
touch "$WORK/stamps/igcc-ggc"
if [[ $VERSION != 0.2.3 ]]; then touch "$WORK/stamps/igcc-scope"; fi
if [[ $VERSION != 0.2.3 && $VERSION != 0.3.0 ]]; then
    touch "$WORK"/stamps/igcc-{line-resume,pch-close,pch-defns}
    if [[ ${ARCH:-} == amd64 ]]; then
        touch "$WORK"/stamps/igcc-{amd64-scanner,amd64-memory}
        echo scanner >"$WORK/src/gcc/tag"
    fi
fi
"""


def checksum(path, name):
    return f"{sha256(path.read_bytes()).hexdigest()}  {name}\n"


class Packaging(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="igcc-package-")
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name).resolve()
        self.repo = base / "repo"
        self.work = base / "work"
        self.env = dict(PATH="/usr/bin:/bin:/usr/sbin:/sbin", HOME=str(base), TMPDIR=str(base),
                        LC_ALL="C", WORK=str(self.work), IGCC_HOST="clang", COPYFILE_DISABLE="1")
        for name in ("tools", "packaging", "bench", "docs", "patches", "pilot", "src", "tests",
                     "review", "releases", "experimental", "feedback", "debian-source/debian", "corpus"):
            (self.repo / name).mkdir(parents=True, exist_ok=True)
        for name in ("tools/settings.sh", "tools/package", "tools/check-package", "tools/source-bundle",
                     "tools/check-source", "packaging/control", "packaging/changelog", "packaging/igcc.1"):
            shutil.copy2(ROOT / name, self.repo / name)
        for name in ("COPYING", "LICENSE", "NOTICE.md", "README.md", "GUIDE.ru.md", "CONTRIBUTING.md",
                     "ROADMAP.md", "pilot/igcc-pilot",
                     "debian-source/debian/changelog", "corpus/test.dsc", "corpus/test.tar.gz"):
            (self.repo / name).write_text("fixture\n")
        for name in ("debian", "profiles", "src/gcc", "build/gcc", "stamps"):
            (self.work / name).mkdir(parents=True)
        source = self.work / "src/gcc/ggc-common.cc"
        source.write_text("igcc cap\n")
        (self.repo / "patches/gcc14.sha256").write_text(checksum(source, "gcc/ggc-common.cc"))
        (self.repo / "Makefile").write_text("all:\n\t@true\n")
        (self.repo / "VERSION").write_text(VERSION + "\n")
        (self.repo / "tools/build-gcc").write_text(PREPARE)
        (self.repo / "tools/build-gcc").chmod(0o755)
        (self.work / "host").write_text("clang\n")
        for name in ("pch-defns", "amd64-scanner", "amd64-memory"):
            (self.work / ("stamps/igcc-"+name)).touch()
        tag = self.work / "src/gcc/tag"
        tag.write_text("scanner\n")
        (self.repo / "patches/gcc14-amd64.sha256").write_text(
            checksum(source, "gcc/ggc-common.cc")+checksum(tag, "gcc/tag"))

    def command(self, *args, arch=None, fail=None):
        env = self.env.copy()
        if arch:
            env["ARCH"] = arch
            args = ("/bin/bash", "-c", FIXTURE + '\nsource "$0"', *args)
        p = subprocess.run(args, cwd=self.repo, env=env, text=True, capture_output=True)
        if fail:
            self.assertNotEqual(p.returncode, 0)
            self.assertIn(fail, p.stderr)
        else:
            self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        return p.stdout.strip()

    def test_build_guards(self):
        self.command("tools/package", arch="amd64", fail="Expected a x86_64-linux-gnu")
        self.command("tools/package", arch="arm64", fail="build-gcc optimize")
        self.command("tools/package", arch="armhf", fail="Unsupported native Debian")
        (self.work / "target").write_text(TARGETS["amd64"])
        self.command("tools/package", arch="arm64", fail="Expected a aarch64-linux-gnu")
        self.command("tools/package", "--plain", arch="amd64", fail="build-gcc plain")
        self.command("tools/package", "--plain", "--bolt", arch="amd64", fail="Usage")
        (self.work / "plain.ok").touch()
        self.command("tools/package", arch="amd64", fail="build-gcc optimize")
        (self.work / "optimize.ok").touch()
        self.command("tools/package", "--plain", arch="amd64", fail="build-gcc plain")

    def bundle(self, arch, bolt):
        (self.work / "target").write_text(TARGETS[arch] + "\n")
        profiles = ["compiler.profdata", "profiles/gcc-1.profraw"]
        binaries = ["build/gcc/cc1", "build/gcc/cc1plus"]
        if bolt:
            (self.work / "bolt/final").mkdir(parents=True)
            profiles += ["bolt/cc1.fdata", "bolt/cc1plus.fdata"]
            binaries += ["bolt/final/cc1", "bolt/final/cc1plus"]
        for name in profiles + binaries:
            (self.work / name).write_text(name + "\n")
            if name in binaries:
                (self.work / name).chmod(0o755)
        local = ("CONTEXT.md", "review/CONTEXT.md", "docs/WORKLOG.md", "docs/X86-STAND.md",
                 "tools/dashboard/local.txt", "tools/stand.py", "tools/stand-box", "tests/stand.py")
        for name in local:
            (self.repo / name).parent.mkdir(exist_ok=True)
            (self.repo / name).write_text("private fixture\n")
        self.command("tools/source-bundle", arch=arch)
        suffix = "_amd64" if arch == "amd64" else ""
        path = self.repo / "dist" / f"igcc_{VERSION}{suffix}_source.tar.gz"
        with tarfile.open(path) as bundle:
            def read(name):
                return bundle.extractfile(f"igcc-{VERSION}/{name}").read().decode()
            self.assertEqual(read("target"), TARGETS[arch] + "\n")
            self.assertIn("fixture", read("pilot/igcc-pilot"))
            for name in local:
                self.assertNotIn(f"igcc-{VERSION}/{name}", bundle.getnames())
            self.assertEqual("bolt-19" in read("versions.txt"), bolt)
            self.assertEqual(f"igcc-{VERSION}/bolt-data.tar.gz" in bundle.getnames(), bolt)
            for manifest, files in [("profile.sha256", profiles), ("reference.sha256", binaries)]:
                self.assertEqual(read(manifest), "".join(checksum(self.work / f, f) for f in files))
        return path

    def test_bundle_and_prepare(self):
        for arch, bolt in [("amd64", False), ("arm64", True)]:
            with self.subTest(arch=arch):
                archive = self.bundle(arch, bolt)
                out = self.command("tools/check-source", archive, self.repo / arch, arch=arch)
                self.assertIn("Source preparation passed", out)

    def test_amd64_final_manifest(self):
        (self.work / "target").write_text(TARGETS["amd64"])
        marker = self.work / "stamps/igcc-amd64-scanner"
        marker.unlink()
        self.command("tools/source-bundle", arch="amd64", fail="Missing amd64-scanner")
        marker.touch()
        (self.work / "src/gcc/tag").write_text("incorrect source\n")
        self.command("tools/source-bundle", arch="amd64", fail="checksum")
        (self.work / "target").write_text(TARGETS["arm64"])
        self.assertTrue(self.bundle("arm64", False).is_file())

    def test_archive_guards(self):
        archive = self.bundle("amd64", False)
        tree = self.repo / "copy"
        with tarfile.open(archive) as bundle:
            bundle.extractall(tree, filter="data")
        root = tree / f"igcc-{VERSION}"
        (root / "target").unlink()
        for i, (version, suffix, error) in enumerate([
            (VERSION, "_amd64", "Missing profile target"),
            (VERSION, "", "Missing profile target"),
            ("0.3.0", "", None), ("0.2.3", "", None),
        ]):
            (root / "VERSION").write_text(version + "\n")
            if version == "0.2.3":
                (root / "patches/gcc14.sha256").unlink()
            path = tree / f"igcc_{version}{suffix}_source.tar.gz"
            with tarfile.open(path, "w:gz") as bundle:
                bundle.add(root, arcname=f"igcc-{version}")
            Path(str(path) + ".sha256").write_text(checksum(path, path.name))
            self.command("tools/check-source", path, tree / f"check{i}", arch="arm64", fail=error)
        renamed = tree / f"igcc_{VERSION}_source.tar.gz"
        shutil.copyfile(archive, renamed)
        Path(str(renamed) + ".sha256").write_text(checksum(renamed, renamed.name))
        self.command("tools/check-source", renamed, tree / "wrong", arch="arm64", fail="does not match")

    @unittest.skipUnless(NATIVE, "needs Debian 13 native GCC and dpkg-dev")
    def test_native_deb(self):
        # Native test ELFs exercise the real dpkg tools and driver build. They
        # print a version banner only. All packages live inside this fixture.
        arch = self.command("dpkg", "--print-architecture")
        other = "arm64" if arch == "amd64" else "amd64"
        gcc = self.command("dpkg-query", "-W", "-f=${Version}", "gcc-14")
        (self.work / "target").write_text(TARGETS[arch])
        changes = (self.repo / "packaging/changelog").read_text().splitlines(keepends=True)
        changes[0] = f"gcc-14 ({gcc}) unstable; urgency=medium\n"
        (self.work / "debian/changelog").write_text("".join(changes))
        shutil.copy2(ROOT / "src/igcc.c", self.repo / "src")
        shutil.copy2(ROOT / "Makefile", self.repo)
        (self.repo / "test.c").write_text(
            '#include <stdio.h>\nint main(void) {\n'
            f'puts("test compiler (Debian {gcc}) version 14.2.0 ({TARGETS[arch]})");\n'
            'puts("compiled by GNU C version clang fixture, test");\n}\n')
        front = self.work / "build/gcc"
        self.command("gcc-14", "test.c", "-o", front / "cc1")
        shutil.copy2(front / "cc1", front / "cc1plus")
        # The fixture has no GCC sources and its test ELF cannot emit GCC diagnostics.
        # Exercise both outcomes of the package hook. Real releases use the actual probe.
        probe = self.repo / "review/backtrace/smoke.py"
        probe.parent.mkdir()
        probe.write_text(
            "import sys\nfrom pathlib import Path\n"
            "assert sys.argv[2] == '--cc1plus'\n"
            "assert Path(sys.argv[3]).is_file() and Path(sys.argv[3]).name == 'cc1plus'\n"
            "sys.exit(1 if Path('fail-probe').exists() else 0)\n")
        for phase, arg, method in [("plain", ["--plain"], "plain"), ("optimize", [], "PGO + ThinLTO")]:
            version = VERSION + ("~plain" if phase == "plain" else "")
            package = self.repo / "dist" / f"igcc_{version}_{arch}.deb"
            stamp = self.work / f"{phase}.ok"
            stamp.touch()
            if not arg:
                marker = self.repo / "fail-probe"
                marker.touch()
                self.command("tools/package", *arg, fail="stack test")
                marker.unlink()
            self.command("tools/package", *arg)
            self.command("tools/check-package", package)
            self.assertEqual(self.command("dpkg-deb", "-f", package, "Version"), version)
            description = self.command("dpkg-deb", "-f", package, "Description")
            self.assertTrue(description.startswith("unprofiled " if arg else "profile-optimized "))
            if arg:
                self.command("dpkg", "--compare-versions", version, "lt", VERSION)
            tree = self.repo / phase
            self.command("dpkg-deb", "--raw-extract", package, tree)
            info = (tree / "usr/share/doc/igcc/build-info").read_text()
            for name in ("cc1", "cc1plus"):
                self.assertIn(f"{name}: {method}\n", info)
            if not arg:
                self.env["IGCC_BINARIES"] = str(front)
                self.command("tools/package", "--bolt", fail="no BOLT metadata")
            stamp.unlink()
        self.assertTrue((self.repo / "dist" / f"igcc_{VERSION}~plain_{arch}.deb").is_file())
        control = tree / "DEBIAN/control"
        control.write_text(control.read_text().replace(f"Architecture: {arch}", f"Architecture: {other}"))
        mapper = tree / "usr/libexec/igcc/14/g++-mapper-server"
        for error in ("Wrong G++ mapper", "Wrong ELF architecture"):
            if error.startswith("Wrong ELF"):
                mapper.unlink()
                mapper.symlink_to(f"../../gcc/{TARGETS[other]}/14/g++-mapper-server")
            self.command("dpkg-deb", "--root-owner-group", "--build", tree, package)
            self.command("tools/check-package", package, fail=error)


if __name__ == "__main__":
    unittest.main()
