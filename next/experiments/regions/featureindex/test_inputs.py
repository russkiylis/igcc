#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Independent wire and digest oracle for the private, frozen input helper."""
import errno
from hashlib import sha256
import os
from pathlib import Path
import shlex
import shutil
import stat
import struct
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

MAGIC = b"igcc-inputs-1\0"
BOM = b"\xef\xbb\xbf"
BINARY = os.environ.get("IGCC_INPUTS_BINARY")


def setUpModule():
    global BINARY
    if BINARY:
        BINARY = Path(BINARY).resolve(strict=True)
        return
    tmp = TemporaryDirectory()
    unittest.addModuleCleanup(tmp.cleanup)
    BINARY = Path(tmp.name).resolve() / "inputs"
    libs = ["-lcrypto"]
    if shutil.which("pkg-config"):
        flags = subprocess.run(["pkg-config", "--cflags", "--libs", "libcrypto"],
                               text=True, capture_output=True)
        if not flags.returncode:
            libs = shlex.split(flags.stdout)
    subprocess.run([*shlex.split(os.environ.get("CXX","c++")), "-std=c++17", "-O3",
                    str(Path(__file__).with_name("inputs.cc")), "-o", str(BINARY), *libs], check=True)


def wire(header, paths):
    return MAGIC + os.fsencode(header) + b"\0" + b"".join(p+b"\0" for p in sorted(map(os.fsencode,paths)))


def expected(header, paths):
    # Deliberately assemble the reference bytes differently from the streaming C++.
    def word(x):
        return struct.pack(">Q", x % (1 << 64))

    def string(b):
        return word(len(b)) + b

    h = os.stat(header)
    buf = bytearray(MAGIC + string(os.fsencode(header)))
    for path in sorted(map(os.fsencode,paths)):
        buf += string(path)
        try:
            s = os.stat(path)
        except OSError as exc:
            buf += {errno.ENOENT:b"N", errno.ENOTDIR:b"T"}[exc.errno]
            continue
        selected = (s.st_dev,s.st_ino) == (h.st_dev,h.st_ino)
        tag = b"S" if selected else b"D" if stat.S_ISDIR(s.st_mode) else b"F"
        buf += tag
        for number in (s.st_mode,s.st_uid,s.st_gid,s.st_dev,s.st_ino):
            buf += word(number)
        buf += string(os.path.realpath(path))
        if tag == b"F":
            sec, ns = divmod(s.st_mtime_ns, 1_000_000_000)
            buf += word(s.st_size) + word(sec) + word(ns)
            with open(path, "rb") as file:
                buf += sha256(file.read()).digest()
    return sha256(buf).hexdigest().encode() + b"\n"


class Inputs(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.header = self.root/"chosen.h"
        self.src = self.root/"main.cpp"
        self.header.write_bytes(b"#define FEATURE 1\n")
        self.src.write_bytes(b"int main() {}\n")
        self.paths = [self.header,self.src]

    def accepted(self, paths=None, header=None):
        paths = self.paths if paths is None else paths
        header = header or self.header
        p = subprocess.run([BINARY],input=wire(header,paths),capture_output=True,timeout=15)
        self.assertEqual((p.returncode,p.stderr),(0,b""))
        self.assertEqual(p.stdout,expected(header,paths))
        return p.stdout

    def refused(self, data=None):
        if data is None:
            data = wire(self.header,self.paths)
        p = subprocess.run([BINARY],input=data,capture_output=True,timeout=15)
        self.assertEqual((p.returncode,p.stdout,p.stderr),(1,b"",b""))

    def test_wire(self):
        h, s = map(os.fsencode,self.paths)
        good = wire(self.header,self.paths)
        for bad in (b"",good[:-1],good+b"\0",good+b"xyz",good.replace(MAGIC,b"v2\0"),
                    MAGIC+h+b"\0",MAGIC+b"\0"+s+b"\0",MAGIC+h+b"\0"+s+b"\0"+h+b"\0",
                    wire(self.header,[self.header,self.header]),wire(self.header,[self.src]),
                    wire("chosen.h",self.paths),wire(self.header,[self.header,"main.cpp"]),
                    wire(self.header,[self.header,b"/"+b"x"*8192])):
            self.refused(bad)

    def test_large_requests_and_delimiter_boundaries(self):
        # Terminate a name just before, at and after a 64 KiB boundary.
        prefix = bytes(self.root/"absent")
        for blocks in (1, 2, 4):
            for delta in (-2, -1, 0, 1, 2):
                total = blocks*65536 + delta
                paths = [self.header]
                left = total - len(wire(self.header, paths))
                while left > 990:
                    name = (prefix+b"/%07d/"%len(paths)).ljust(629, b"z")
                    paths.append(name)
                    left -= len(name)+1
                paths.append((prefix+b"/zz/").ljust(left-1, b"x"))
                data = wire(self.header, paths)
                self.assertEqual(len(data), total)
                self.accepted(paths=paths)
                self.refused(data[:-1])
                self.refused(data+b"\0")
                self.accepted(paths=paths+[prefix+b"/zzz"])
                self.refused(data+b"/"+b"z"*4097+b"\0")

    def test_name_bytes_and_spelling(self):
        special = self.root/"проба \n file.h"
        special.write_bytes(b"int id;")
        self.paths += [special,self.root,self.root/"negative"]
        if sys.platform.startswith("linux"):
            name = os.fsencode(self.root)+b"/\xff"
            with open(name,"wb") as out:
                out.write(b"\0\xff\x80")
            self.paths.append(name)
        base = self.accepted()
        self.paths[1] = os.fsencode(self.root)+b"//./main.cpp"
        self.assertNotEqual(base,self.accepted())

    def test_negative_kinds(self):
        missing = self.root/"probe"
        self.paths.append(missing/"nested")
        absent = self.accepted()
        missing.write_bytes(b"not a directory")
        not_dir = self.accepted()
        self.assertNotEqual(absent,not_dir)
        missing.unlink()
        missing.mkdir()
        self.assertEqual(absent,self.accepted())
        (missing/"nested").write_bytes(b"new")
        self.assertNotEqual(absent,self.accepted())

    def test_selected_alias_and_content(self):
        alias = self.root/"via-link.h"
        alias.symlink_to(self.header.name)
        self.paths.append(alias)
        before = self.accepted()
        self.assertNotEqual(before,self.accepted(header=alias))
        self.refused(wire(self.header,[self.src,alias]))
        self.header.write_bytes(b"valid edit of another length")
        self.assertEqual(before,self.accepted())
        self.header.chmod(self.header.stat().st_mode ^ stat.S_IXUSR)
        self.assertNotEqual(before,self.accepted())
        os.link(self.header,self.root/"other.h")
        self.refused()

    def test_inode_replacement(self):
        before = self.accepted()
        new = self.root/"new"
        new.write_bytes(self.header.read_bytes())
        os.replace(new,self.header)
        self.assertNotEqual(before,self.accepted())

    def test_regular_file_content_mtime_and_permissions(self):
        old = self.src.stat()
        before = self.accepted()
        self.src.write_bytes(b"int zain() {}\n")
        os.utime(self.src,ns=(old.st_atime_ns,old.st_mtime_ns))
        edited = self.accepted()
        self.assertNotEqual(before,edited)
        os.utime(self.src,ns=(old.st_atime_ns,old.st_mtime_ns+1234567))
        touched = self.accepted()
        self.assertNotEqual(edited,touched)
        self.src.chmod(old.st_mode ^ stat.S_IXUSR)
        self.assertNotEqual(touched,self.accepted())

    def test_canonical_name_matters_for_hard_linked_ordinary_files(self):
        link = self.root/"alias"
        duplicate = self.root/"same-inode"
        os.link(self.src,duplicate)
        link.symlink_to(self.src.name)
        self.paths.append(link)
        before = self.accepted()
        link.unlink()
        link.symlink_to(duplicate.name)
        self.assertNotEqual(before,self.accepted())

    def test_directory_contents_are_not_enumerated(self):
        d = self.root/"inc"
        d.mkdir()
        self.paths.append(d)
        before = self.accepted()
        (d/"unlisted").write_bytes(self.header.read_bytes())
        self.assertEqual(before,self.accepted())
        d.chmod(d.stat().st_mode ^ stat.S_IWUSR)
        try:
            self.assertNotEqual(before,self.accepted())
        finally:
            d.chmod(0o700)

    def test_duplicates_and_selected_directives(self):
        plain = self.header.read_bytes()
        for prefix in (b"",BOM):
            self.src.write_bytes(prefix+plain)
            self.refused()
        self.src.write_bytes(BOM+BOM+plain)
        self.accepted()
        for text in (BOM+plain, b"\0__TIMESTAMP__\0"):
            self.header.write_bytes(text)
            self.refused()
        self.header.write_bytes(b"")
        self.accepted()
        self.src.write_bytes(BOM)
        self.refused()

    def test_hidden_inputs(self):
        for file in self.paths:
            before = file.read_bytes()
            for marker in (b".incbin",b".include ",b"pragma GCC dependency"):
                file.write_bytes(b"\0"*65532+marker)
                self.refused()
            file.write_bytes(before)

    def test_nonregular_and_ambiguous(self):
        path = self.root/"unusable"
        self.paths.append(path)
        os.mkfifo(path)
        self.refused()
        path.unlink()
        path.symlink_to(path.name)
        self.refused()
        self.refused(wire(self.root,[self.root]))

    def test_oversize(self):
        for file in self.paths:
            with file.open("wb") as out:
                out.truncate((64 << 20)+1)
            self.refused()
            file.write_bytes(b"other data")


class IndexInputs(unittest.TestCase):
    """Exercise the native process, sealed store and two independent lookup paths."""
    def test_group_against_individual_checks(self):
        import precompute as fast
        from precompute import h, m

        # Trace paths have a narrower alphabet than the helper protocol.
        tmp = TemporaryDirectory(dir="/tmp")
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name).resolve()
        sources = [root/"a.cpp", root/"b.cpp"]
        header = root/"config.h"
        original = b"#define QT_FEATURE_A 1\n#define QT_FEATURE_B -1\n"
        header.write_bytes(original)
        dep, alias, alt = root/"external.h", root/"seen.h", root/"alt.h"
        dep.write_bytes(b"extern int x;\n")
        os.link(dep, alt)
        alias.symlink_to(dep)
        missing, pch, blocked = root/"higher.h", root/"config.h.gch", root/"not_dir"
        blocked.write_bytes(b"")
        via = root/"alias.h"
        via.symlink_to(header)
        plan = SimpleNamespace(header=header, target=lambda src, data, restore: data)
        action = patch.object(h, "action", lambda test, src: src.name)
        action.start()
        self.addCleanup(action.stop)
        cache = h.Store(root/"objects", create=True)
        reference = {}
        for i, src in enumerate(sources):
            src.write_bytes(b"int x%d;\n"%i)
            files = [src, dep, alias, header, via, missing, blocked/"header.h"]
            names = [b"i"+bytes(root), *(b"h"+bytes(p) for p in files), b"p"+bytes(pch)]
            search = b"lookups 1\0"+b"\0".join(names)+b"\0end %d\0"%len(names)
            listing = b"file.o: %s %s %s\n"%(bytes(src), bytes(header), bytes(alias))
            selected, stamp, origin = m.direct.inspect(m.direct.queries(search), listing, header)
            events = b"regions 1\nf %d %d %d\nend 1 0\n"%(*origin, len(original))
            # Each translation unit observes the opposite switch.
            history = (b"features 1\nd %d %d QT_FEATURE_A\nd %d %d QT_FEATURE_B\n"
                       b"n 0 0 QT_FEATURE_%s\nend 3\n")%(*origin, *origin, b"A" if i else b"B")
            parts = dict(product=b"\x7fELF%d"%i, dep=listing, search=search,
                         events=events, selected=selected)
            parts["features.log"] = history
            pins = {key:cache.put(value) for key, value in parts.items()}
            cache.entries[src.name] = dict(origin=list(origin), stamp=stamp, parts=pins)
            reference[src.name] = [pins["product"], pins["dep"]]
        generation = cache.seal(plan, sources, reference)
        anchor, count = fast.build(cache, plan, sources, generation, BINARY, frozen=True)
        self.assertEqual(count, 10)

        def check(label, hits=(), individual=None):
            with self.subTest(label=label):
                current, images = fast.choose(cache, plan, sources, generation,
                                              anchor, BINARY, frozen=True)
                slow = h.lookup(cache, plan, sources, generation, frozen=True)
                def indices(result):
                    return tuple(i for i, src in enumerate(sources) if result[src][1] is not None)
                self.assertEqual(indices(current), hits)
                self.assertEqual(indices(slow), hits if individual is None else individual)
                for i in hits:
                    src = sources[i]
                    self.assertEqual(current[src][1], slow[src][1])
                    product, listing = current[src][1]
                    self.assertEqual(images.get(product), b"\x7fELF%d"%i)
                    self.assertEqual(m.dependencies(listing)[0], src)

        check("unchanged", (0, 1))
        for i, name in enumerate(("QT_FEATURE_A", "QT_FEATURE_B")):
            header.write_bytes(h.flip(original, name))
            check(name, (i,))
        header.write_bytes(h.flip(header.read_bytes(), "QT_FEATURE_A"))
        check("two flips")
        header.write_bytes(h.flip(original, "QT_FEATURE_A"))
        for path in (dep, *sources):
            data, st = path.read_bytes(), path.stat()
            times = st.st_atime_ns, st.st_mtime_ns
            path.write_bytes(b"X"+data[1:])
            os.utime(path, ns=times)
            check("same size and time "+path.name, individual=(0,) if path==sources[1] else ())
            path.write_bytes(data)
            os.utime(path, ns=times)
        for path in (missing, pch):
            path.write_bytes(b"")
            check("new "+path.name)
            path.unlink()
        blocked.unlink()
        check("ENOTDIR becomes ENOENT")
        blocked.write_bytes(b"")
        alias.unlink()
        alias.symlink_to(alt)
        check("canonical path changed for the same inode", individual=(0,))
        alias.unlink()
        alias.symlink_to(dep)
        check("alias restored", (0,))
        st = sources[0].stat()
        os.utime(sources[0], ns=(st.st_atime_ns, st.st_mtime_ns+10_000_000_000))
        check("main file touched", individual=(0,))
        os.utime(sources[0], ns=(st.st_atime_ns, st.st_mtime_ns))
        check("main time restored", (0,))
        new = root/"replacement.h"
        new.write_bytes(header.read_bytes())
        new.replace(header)
        check("selected header replaced")


if __name__ == "__main__":
    unittest.main()
