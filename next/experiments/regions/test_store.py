#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Disk cache checks with synthetic libcpp traces, no compiler or Qt required."""
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

if __package__:
    from . import store
else:
    import store


HEADER = (b"#if ACTIVE\nint value = 311;\nint count = 411;\n"
          b"#else\nint value = 101;\n#endif\n#define UNUSED 123\n")
SLOTS = [(HEADER.index(n), 3) for n in (b"311", b"411")]
DEP = b"file.o: main.cpp \\\n a.h b.h\n"
PRE = b"int value = 101;\n"
ACTION = store.digest(b"g++ -DACTIVE=0 -c main.cpp")
OUTPUT = b"\x7fELF\x00fixture\n"


def trace(path, slots, visits=1):
    st = path.stat()
    key = b"%d %d" % (st.st_dev, st.st_ino)
    opened = b"f %s %d\n" % (key, st.st_size)
    body = b"".join(b"d %s %d %d\n" % (key, off, size) for off, size in slots)
    # The second visit can have no skipped tokens at all.
    return (b"regions 1\n" + opened + body + opened * (visits - 1)
            + b"end %d %d\n" % (visits, len(slots)))


class Formats(unittest.TestCase):
    def test_ranges_belong_to_one_visit_of_one_inode(self):
        data = (b"regions 1\nf 1 7 80\nd 1 7 12 3\nf 2 7 90\nd 2 7 23 2\n"
                b"f 1 7 80\nf 1 0 30\nd 1 0 13 1\nend 4 3\n")
        self.assertEqual(store.parse(data), {(2, 7): (90, [(23, 2)])})
        self.assertEqual(store.parse(b"regions 1\nf 1 7 80\nend 1 0\n"), {})

    def test_bad_records_and_unfinished_traces(self):
        good = b"regions 1\nf 1 7 80\nd 1 7 12 3\nend 1 1\n"
        cases = [b"", b"regions 1\nend 0 0\n", good[:-1], good[:-8], good + b"\n",
                 good.replace(b"regions 1", b"regions 2"),
                 good.replace(b"end 1 1", b"end 2 1"),
                 good.replace(b"end 1 1", b"end 1 0"),
                 good.replace(b"d 1 7", b"d 2 7"),
                 good.replace(b"12 3", b"12"), good.replace(b"12", b"-1"),
                 good.replace(b"12", b"7" * 21), good.replace(b"d ", b"x ")]
        for data in cases:
            with self.subTest(data=data), self.assertRaises(ValueError):
                store.parse(data)

    def test_dependency_syntax(self):
        self.assertEqual(store.dependencies(DEP), [Path(n) for n in ("main.cpp", "a.h", "b.h")])
        for dep in (b"foo.o: a.h\n", b"file.o: \n", DEP[:-1], DEP + b"b.h:\n",
                    b"file.o: a.h\n b.h\n", b"file.o: a\\ b.h\n", b"file.o: a.h.gch\n",
                    b"file.o: $(NAME)\n", b"file.o: " + b"a " * 50000 + b"\n"):
            with self.subTest(prefix=dep[:32]), self.assertRaises(ValueError):
                store.dependencies(dep)

    def test_decimal_limits_and_masked_bytes(self):
        src = b"(1), 123456789012345678\n"
        slots = [(1, 1), (5, 18)]
        self.assertEqual(store.mask(src, slots),
                         store.digest(b"(\0), " + b"\0" * 18 + b"\n"))
        self.assertEqual(store.mask(HEADER, SLOTS),
                         store.mask(HEADER.replace(b"311", b"345").replace(b"411", b"987"), SLOTS))

    def test_reject_misaligned_or_overlapping_slots(self):
        data = b" 123 456\n"
        for slots in ([(0, 1)], [(1, 0)], [(1, 2)], [(2, 2)], [(1, 9)],
                      [(1, 3), (1, 3)], [(5, 3), (1, 3)], [(True, 3)], [(1, 3.0)]):
            with self.subTest(slots=slots), self.assertRaises(ValueError):
                store.mask(data, slots)

    def test_only_plain_decimal_tokens(self):
        for token in (b"0", b"012", b"0x1", b"1234567890123456789"):
            with self.subTest(token=token), self.assertRaises(ValueError):
                store.mask(b" " + token + b"\n", [(1, len(token))])
        for data in (b" 123u\n", b" 123.4\n", b"v123\n", b"-123\n", b"#if 123\n",
                     b"%:if 123\n", b" 123", b" 123\r\n", b" 123\0\n", b"//??/\n 123\n",
                     b"\\\n 123\n", b" 123\n//\xc3\xa9\n"):
            with self.subTest(data=data), self.assertRaises(ValueError):
                store.mask(data, [(data.index(b"123"), 3)])


class Disk(unittest.TestCase):
    def setUp(self):
        # Use the literal relative names a compiler would put in its depfile.
        workspace = TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        self.addCleanup(os.chdir, Path.cwd())
        os.chdir(workspace.name)
        self.cache = Path(".igcc-regions")
        self.cache.mkdir(mode=0o700)
        self.a, self.b = Path("a.h"), Path("b.h")
        self.a.write_bytes(HEADER)
        self.b.write_bytes(b"#define HIDDEN 111\n")
        Path("main.cpp").write_bytes(b'#include "a.h"\n#include "b.h"\n')

    def save(self, events=None, product=OUTPUT):
        if events is None:
            events = trace(self.a, SLOTS)
        return store.save(self.cache, ACTION, PRE, DEP, self.a, events, product)

    def lookup(self, *, action=ACTION, pre=PRE, dep=DEP, source=None):
        return store.load(self.cache, action, pre, dep, source or self.a)

    def entry(self):
        item, = self.cache.iterdir()
        return item

    def test_new_edits_reuse_only_the_certified_slots(self):
        self.assertEqual(self.lookup(), ("miss", None))
        self.assertTrue(self.save())
        self.assertFalse(self.save(product=b"different"))
        self.assertEqual(self.lookup(), ("exact", OUTPUT))
        for n in (b"317", b"421", b"597"):
            self.a.write_bytes(HEADER.replace(b"311", n).replace(b"411", n))
            self.assertEqual(self.lookup(), ("skipped", OUTPUT))
        self.a.write_bytes(HEADER)
        self.assertEqual(self.lookup(), ("exact", OUTPUT))

    def test_equal_preprocessor_bytes_do_not_override_identity(self):
        self.save()
        self.assertEqual(self.lookup(action=store.digest(b"g++ -DOTHER -c main.cpp")), ("miss", None))
        self.assertEqual(self.lookup(pre=PRE.replace(b"101", b"103")), ("miss", None))
        for dep in (DEP.replace(b"a.h b.h", b"b.h a.h"), DEP.replace(b"a.h", b"./a.h"),
                    DEP.replace(b" b.h", b""), DEP.replace(b"\\\n", b" ")):
            with self.subTest(dep=dep):
                self.assertEqual(self.lookup(dep=dep), ("miss", None))

    def test_equal_preprocessor_bytes_outside_slots(self):
        self.save()
        for changed in (HEADER.replace(b"UNUSED 123", b"UNUSED 321"),
                        HEADER.replace(b"ACTIVE", b"ALTERN"),
                        HEADER.replace(b"311", b"1234"), HEADER.replace(b"311", b"017"),
                        HEADER.replace(b"311", b"31u"), HEADER.replace(b"311", b" 31"),
                        HEADER.replace(b"= 311;", b"=311 ;"),
                        HEADER.replace(b"311", b"312").replace(b"123", b"124")):
            with self.subTest(changed=changed):
                self.a.write_bytes(changed)
                self.assertEqual(self.lookup(), ("range-miss", None))

    def test_other_input_even_with_restored_mtime_and_same_size(self):
        self.save()
        old = self.b.stat()
        self.b.write_bytes(b"#define HIDDEN 112\n")
        os.utime(self.b, ns=(old.st_atime_ns, old.st_mtime_ns))
        self.assertEqual(self.lookup(), ("other-input", None))
        self.a.write_bytes(HEADER.replace(b"311", b"345"))
        self.assertEqual(self.lookup(), ("other-input", None))

    def test_slots_cannot_move_between_identical_headers(self):
        Path("main.cpp").write_bytes(b'namespace A {\n#include "a.h"\n}\n'
                                     b'namespace B {\n#include "b.h"\n}\n')
        self.b.write_bytes(HEADER)
        self.save()
        self.b.write_bytes(HEADER.replace(b"311", b"345"))
        self.assertEqual(self.lookup(source=self.b), ("other-input", None))

    def test_second_include_under_another_macro_environment(self):
        Path("main.cpp").write_bytes(b'#include "a.h"\n#undef ACTIVE\n#define ACTIVE 1\n'
                                     b'namespace Other {\n#include "a.h"\n}\n#include "b.h"\n')
        self.save(trace(self.a, SLOTS, visits=2))
        self.assertEqual(self.lookup(), ("exact", OUTPUT))
        self.a.write_bytes(HEADER.replace(b"311", b"345"))
        self.assertEqual(self.lookup(), ("range-miss", None))

    def test_no_skipped_tokens_for_selected_file(self):
        self.save(trace(self.a, []))
        self.a.write_bytes(HEADER.replace(b"311", b"345"))
        self.assertEqual(self.lookup(), ("range-miss", None))

    def test_one_invalid_range_disables_the_whole_mask(self):
        self.save(trace(self.a, [SLOTS[0], (SLOTS[1][0], 2)]))
        self.assertEqual(self.lookup(), ("exact", OUTPUT))
        self.a.write_bytes(HEADER.replace(b"311", b"345"))
        self.assertEqual(self.lookup(), ("range-miss", None))

    def test_dependency_boundaries_must_survive_concatenation(self):
        # The bytes concatenated across two other inputs are identical.
        main = Path("main.cpp")
        first, second = main.read_bytes(), self.b.read_bytes()
        main.write_bytes(first + b"\n")
        self.save()
        main.write_bytes(first)
        self.b.write_bytes(b"\n" + second)
        self.assertEqual(self.lookup(), ("other-input", None))

    def test_unsupported_source_keeps_exact_only(self):
        data = HEADER + b"//\xc3\xa9\n"
        self.a.write_bytes(data)
        self.save()
        self.assertEqual(self.lookup(), ("exact", OUTPUT))
        self.a.write_bytes(data.replace(b"311", b"345"))
        self.assertEqual(self.lookup(), ("range-miss", None))

    def test_incomplete_or_stale_trace_cannot_publish(self):
        events = trace(self.a, SLOTS)
        with self.assertRaises(ValueError):
            self.save(events[:-1])
        self.a.write_bytes(HEADER + b"\n")
        with self.assertRaises(ValueError):
            self.save(events)
        self.assertEqual(list(self.cache.iterdir()), [])

    def test_missing_duplicate_and_aliased_dependencies(self):
        alias = Path("alias.h")
        alias.symlink_to(self.a)
        for dep in (b"file.o: b.h\n", b"file.o: a.h a.h\n", b"file.o: a.h alias.h\n"):
            with self.subTest(dep=dep), self.assertRaises(ValueError):
                store.snapshot(dep, self.a)
        os.link(self.a, "link.h")
        with self.assertRaises(ValueError):
            self.save()

    def test_missing_header_prevents_even_exact_reuse(self):
        self.save()
        self.b.unlink()
        with self.assertRaises(FileNotFoundError):
            self.lookup()

    def test_tampering_or_partial_entry(self):
        self.save()
        for name in ("meta", "complete", "dep", "output", "input"):
            item = self.entry() / name
            original = item.read_bytes()
            item.write_bytes(original[:-1])
            with self.subTest(name=name), self.assertRaises(ValueError):
                self.lookup()
            item.write_bytes(original)
        (self.entry() / "complete").unlink()
        with self.assertRaises(FileNotFoundError):
            self.lookup()

    def test_private_directories_and_regular_outputs(self):
        self.save()
        for directory in (self.cache, self.entry()):
            directory.chmod(0o750)
            with self.subTest(directory=directory), self.assertRaises(ValueError):
                self.lookup()
            directory.chmod(0o700)
        output = self.entry() / "output"
        output.rename("copy")
        output.symlink_to(Path("copy").resolve())
        with self.assertRaises(ValueError):
            self.lookup()


if __name__ == "__main__":
    unittest.main()
