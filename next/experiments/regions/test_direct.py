#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise direct lookup on real files with synthetic GNU libcpp reports."""
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
try:
    import direct
finally:
    sys.path.pop(0)


ACTION = direct.digest(b"g++ -Imissing -Ifirst -Iinc -c main.cpp")
CONFIG = (b"#pragma once\n#if ACTIVE\n#define LIMIT 311\n"
          b"int reserve = 421;\n#else\n#define LIMIT 101\n#endif\n")
DEP = b"file.o: main.cpp config.h \\\n inc/feature.h\n"
OUTPUT = b"\x7fELF\x00first"
BOM = b"\xef\xbb\xbf"


def search_log(*rows):
    return b"\0".join((b"lookups 1", *rows, b"end %d" % len(rows), b""))


def events(header, visits):
    st = header.stat()
    key = b"%d %d" % (st.st_dev, st.st_ino)
    opened = b"f %s %d\n" % (key, st.st_size)
    skipped = b"d %s %d 3\n" % (key, header.read_bytes().index(b"421"))
    return (b"regions 1\n" + opened + skipped + opened * (visits - 1)
            + b"end %d 1\n" % visits)


class Reports(unittest.TestCase):
    def test_queries_preserve_kind_and_check_count_before_deduplication(self):
        self.assertEqual(direct.queries(search_log(b"pfoo.gch", b"hfoo", b"idir", b"hfoo")),
                         [b"hfoo", b"idir", b"pfoo.gch"])
        row = b"h" + b"a" * 4096
        self.assertEqual(direct.queries(search_log(row)), [row])

    def test_incomplete_and_unsupported_searches(self):
        good = search_log(b"hmain.cpp")
        for log in (b"", search_log(), good[:-1], good[:-6], good + b"\0",
                    good.replace(b"end 1", b"end 2"), good.replace(b"lookups 1", b"lookups 2"),
                    search_log(b"h"), search_log(b"x"), search_log(b"hspace here"),
                    search_log(b"h" + b"a" * 4097), search_log(b"hfoo\0hbar")):
            with self.subTest(prefix=log[:35]), self.assertRaises(ValueError):
                direct.queries(log)


class Direct(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(os.chdir, Path.cwd())
        os.chdir(tmp.name)
        self.cache = Path("build/.igcc-regions")
        self.cache.mkdir(mode=0o700, parents=True)
        Path("first").mkdir()
        Path("inc").mkdir()
        self.main = Path("main.cpp")
        self.main.write_bytes(b'#include "config.h"\n#include <feature.h>\n'
                              b'#if __has_include(<optional.h>)\nint optional;\n#endif\n')
        self.header = Path("config.h")
        self.header.write_bytes(CONFIG)
        self.feature = Path("inc/feature.h")
        self.feature.write_bytes(b"constexpr int feature = 1;\n")
        self.optional = Path("inc/optional.h")
        self.optional.write_bytes(b"// queried only\n")
        # The nonexistent -Imissing was visited but discarded before lookups.
        # optional.h affects preprocessing without appearing in the depfile.
        self.rows = [b"imissing", b"ifirst", b"iinc", b"hmain.cpp", b"pconfig.h.gch",
                     b"hconfig.h", b"hfirst/feature.h", b"hinc/feature.h",
                     b"hfirst/optional.h", b"hinc/optional.h"]

    def put(self, product=OUTPUT, visits=1):
        direct.put(self.cache, ACTION, DEP, self.header, events(self.header, visits),
                   search_log(*self.rows), product)

    def get(self, action=ACTION):
        return direct.get(self.cache, action, self.header)

    def assert_refused(self):
        # Unsupported inputs can stop the controlled trial, or miss cleanly.
        try:
            value = self.get()
        except (ValueError, FileNotFoundError):
            return
        self.assertIsNone(value)

    def test_multiple_versions_and_first_state_after_a_different_build(self):
        self.assertIsNone(self.get())
        self.put()
        self.assertIsNone(self.get(direct.digest(b"other options")))
        self.header.write_bytes(CONFIG.replace(b"421", b"501"))
        self.assertEqual(self.get(), ("skipped", OUTPUT, DEP))
        second = CONFIG.replace(b"101", b"102")
        self.header.write_bytes(second)
        self.assertIsNone(self.get())
        self.put(product=b"second")
        self.assertEqual(self.get(), ("exact", b"second", DEP))
        self.header.write_bytes(second.replace(b"421", b"612"))
        self.assertEqual(self.get(), ("skipped", b"second", DEP))
        self.header.write_bytes(CONFIG)
        self.assertEqual(self.get(), ("exact", OUTPUT, DEP))

    def test_no_reuse_outside_the_single_certified_decimal(self):
        self.put()
        for n in (b"041", b"42u", b"1234", b" 21"):
            with self.subTest(n=n):
                self.header.write_bytes(CONFIG.replace(b"421", n))
                self.assertIsNone(self.get())
        self.header.write_bytes(CONFIG.replace(b"311", b"312"))
        self.assertIsNone(self.get())

    def test_repeated_visit_disables_mask_but_not_exact_reuse(self):
        repeatable = CONFIG.removeprefix(b"#pragma once\n")
        self.header.write_bytes(repeatable)
        self.main.write_bytes(self.main.read_bytes() + b'#undef LIMIT\n#define ACTIVE 1\n#include "config.h"\n')
        self.put(visits=2)
        self.assertEqual(self.get(), ("exact", OUTPUT, DEP))
        self.header.write_bytes(repeatable.replace(b"421", b"422"))
        self.assertIsNone(self.get())

    def test_mask_is_bound_to_selected_header(self):
        self.put()
        other = Path("second.h")
        other.write_bytes(CONFIG.replace(b"421", b"422"))
        self.assertIsNone(direct.get(self.cache, ACTION, other))
        self.assertEqual(self.get(), ("exact", OUTPUT, DEP))

    def test_absent_include_directory_appears_even_if_empty(self):
        self.put()
        Path("missing").mkdir()
        self.assertIsNone(self.get())

    def test_new_shadow_header_with_identical_bytes(self):
        self.put()
        Path("first/feature.h").write_bytes(self.feature.read_bytes())
        self.assertIsNone(self.get())

    def test_unobserved_file_in_search_directory_is_irrelevant(self):
        self.put()
        Path("first/unrelated.h").write_bytes(b"// new\n")
        self.assertEqual(self.get(), ("exact", OUTPUT, DEP))

    def test_new_pch_file_or_directory_blocks_reuse(self):
        self.put()
        pch = Path("config.h.gch")
        pch.write_bytes(b"placeholder")
        self.assert_refused()
        pch.unlink()
        pch.mkdir()
        self.assert_refused()

    def test_has_include_disappears_then_reappears_without_a_dependency(self):
        self.assertNotIn(b"optional.h", DEP)
        self.put()
        self.optional.unlink()
        self.assertIsNone(self.get())
        self.put(product=b"no optional header")
        self.assertEqual(self.get(), ("exact", b"no optional header", DEP))
        self.optional.write_bytes(b"// queried only\n")
        self.assertIsNone(self.get())

    def test_symlink_retargeted_between_equivalent_existing_files(self):
        for name in ("a.h", "b.h"):
            Path("inc", name).write_bytes(self.feature.read_bytes())
        self.feature.unlink()
        self.feature.symlink_to("a.h")
        self.main.write_bytes(self.main.read_bytes() + b"#if __has_include(<a.h>) && __has_include(<b.h>)\n#endif\n")
        self.rows.extend((b"hinc/a.h", b"hinc/b.h"))
        self.put()
        self.assertEqual(self.get(), ("exact", OUTPUT, DEP))
        self.feature.unlink()
        self.feature.symlink_to("b.h")
        self.assertIsNone(self.get())

    def test_other_input_change_even_after_restoring_mtime(self):
        self.put()
        st = self.feature.stat()
        self.feature.write_bytes(self.feature.read_bytes().replace(b"1", b"2"))
        os.utime(self.feature, ns=(st.st_atime_ns, st.st_mtime_ns))
        self.header.write_bytes(CONFIG.replace(b"421", b"517"))
        self.assertIsNone(self.get())
        self.header.write_bytes(CONFIG)
        self.assertIsNone(self.get())
        self.feature.unlink()
        self.assert_refused()

    def test_main_input_bytes_checked_even_under_same_action(self):
        self.put()
        self.main.write_bytes(self.main.read_bytes() + b"int added;\n")
        self.assertIsNone(self.get())

    def test_missing_observation_of_real_dependency_blocks_publication(self):
        self.rows.remove(b"hinc/feature.h")
        with self.assertRaises(ValueError):
            self.put()
        self.assertIsNone(self.get())

    def test_excluded_implicit_inputs(self):
        for path in (self.main, self.header):
            original = path.read_bytes()
            for extra in (b"auto t = __TIMESTAMP__;\n", b'#pragma GCC dependency "hidden.h"\n',
                          b'asm(".incbin hidden");\n'):
                with self.subTest(path=path, extra=extra), self.assertRaises(ValueError):
                    path.write_bytes(original + extra)
                    self.put()
            path.write_bytes(original)
        self.assertIsNone(self.get())

    def test_duplicate_once_header_is_not_a_supported_start_state(self):
        self.feature.write_bytes(CONFIG)
        with self.assertRaises(ValueError):
            self.put()
        self.assertIsNone(self.get())

    def check_once_collision(self, prefix):
        # GNU libcpp compares the converted sizes and buffers, after dropping
        # the UTF-8 BOM. Equal mtime plus equal contents can suppress an include.
        changed = CONFIG.replace(b"421", b"529")
        self.feature.write_bytes(prefix + changed)
        self.put()
        self.assertEqual(self.get(), ("exact", OUTPUT, DEP))
        self.header.write_bytes(changed)
        modified = self.feature.stat().st_mtime_ns
        os.utime(self.header, ns=(modified, modified))
        self.assert_refused()

    def test_new_decimal_creates_once_duplicate(self):
        self.check_once_collision(b"")

    def test_new_decimal_creates_once_duplicate_after_bom_removal(self):
        self.check_once_collision(BOM)

    def test_selected_header_with_bom_is_unsupported(self):
        self.header.write_bytes(BOM + CONFIG)
        with self.assertRaises(ValueError):
            self.put()
        self.assertIsNone(self.get())

    def test_corrupt_cached_artifacts_and_reference(self):
        self.put()
        ptr = self.cache / (ACTION + "-" + direct.digest(CONFIG))
        entry = self.cache / ptr.read_text()
        for name in ("search", "dep", "selected", "output", "meta"):
            item = entry / name
            original = item.read_bytes()
            item.write_bytes(original[:-1])
            with self.subTest(item=name), self.assertRaises(ValueError):
                self.get()
            item.write_bytes(original)
        ptr.write_bytes(b"../other")
        with self.assertRaises(ValueError):
            self.get()


if __name__ == "__main__":
    unittest.main()
