# SPDX-License-Identifier: GPL-3.0-or-later
"""Bounds, replay and descriptor lifetime tests. No GCC sources or cache required."""
import fcntl
import os
from pathlib import Path
from shutil import which
from subprocess import run
from tempfile import TemporaryDirectory, TemporaryFile
from unittest import TestCase, skipUnless

import combined
import sealed
from boundary import FRAME


def fixture():
    return b"".join(FRAME.pack(3, 0, 1, i, 0, 3, 1, 2, 0, 0, 0, 0)+b"abc" for i in (1, 2))


class Disk(TestCase):
    def test_map_replaces_only_the_old_state_reader(self):
        raw = combined.pipeline.instrument(sealed.generate(combined.generate()))
        self.assertNotIn(b"baseline.resize", raw)
        self.assertNotIn(b"fread(&current", raw)
        for marker in (b"dump_function_header(capture,", b"dump_function_to_file(current_function_decl,",
                       b"igcc_next_frame(current) && current.index == index_",
                       b"size == current.size && !memcmp(data, baseline, size)",
                       b"igcc_cursor == igcc_mapping_size && !ferror(state)",
                       b"check(igcc_unmap()", b"guard partial assembly"):
            self.assertEqual(raw.count(marker), 1)
        with self.assertRaises(ValueError):
            sealed.generate(raw)

    def test_disk_changed_or_stale(self):
        with TemporaryDirectory() as folder, TemporaryFile() as fp:
            data = fixture()
            path = Path(folder)/"state.bin"
            path.write_bytes(data)
            fp.write(data)
            fp.flush()
            state = sealed.State()
            # Exercise the independent disk audit even on hosts without memfd.
            state.confirm = lambda: None
            state.fd, state.size, state.recording, state.binding = fp.fileno(), len(data), data, None
            with self.assertRaises(ValueError):
                state.bind(path, data[:-1])
            state.bind(path, data)
            state.attest(path)
            alt = path.with_suffix(".tmp")
            alt.write_bytes(data[:-1]+b"!")
            alt.replace(path)
            with self.assertRaises(ValueError):
                state.verify(path)
            state.binding = path, sealed.stamp(path.lstat(), 1)
            with self.assertRaises(ValueError):
                state.attest(path)
            path.unlink()
            alt.write_bytes(data)
            path.symlink_to(alt)
            with self.assertRaises(ValueError):
                state.verify(path)


@skipUnless(which("c++"), "C++17 compiler required")
class Native(TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.root = Path(tmp.name).resolve()
        plugin = combined.generate()
        frame = plugin[plugin.index(b"struct Frame {"):plugin.index(b"FILE *state, *events;")]
        (cls.root/"frame.inc").write_bytes(frame)
        (cls.root/"test.cc").write_text(r'''
#include <climits>
#include <initializer_list>
#include <cstdio>
#include <cstring>
#include <fcntl.h>
#include <sys/mman.h>
#include <sys/stat.h>
#include <unistd.h>
#include "frame.inc"
#include "sealed.inc"
int main(int argc, char **argv) {
    if (argc != 3) return 1;
    for (const auto *bad : {"/proc/self/fd/0", "/proc/self/fd/2", "/proc/self/fd/03",
                             "/proc/self/fd/3/", "/proc/self/fd/2147483648", "/tmp/fd/3"})
        if (igcc_descriptor(bad) != -1) return 2;
    int fd = igcc_descriptor(argv[1]);
    if (fd < 3 || igcc_take(1)) return 3;
    constexpr size_t length = 2 * (sizeof(Frame) + 3);
    FILE *stream = nullptr;
    if (!strcmp(argv[2], "map")) {
        if (!igcc_map(fd, length)) return 4;
    }
#ifdef __linux__
    else if (!strcmp(argv[2], "record")) {
        stream = igcc_open_bound(argv[1], true);
        if (!stream) return 5;
        for (unsigned i = 1; i <= 2; ++i) {
            Frame frame{3, 0, 1, i, 0, 3, 1, 2, 0, 0, 0, 0};
            if (fwrite(&frame, sizeof(frame), 1, stream) != 1 || fputs("abc", stream) < 0) return 6;
        }
        return fclose(stream) ? 7 : 0;
    } else if (!strcmp(argv[2], "reject"))
        return igcc_open_bound(argv[1], false) ? 8 : 0;
    else if (!strcmp(argv[2], "replay")) {
        if (igcc_open_bound(argv[1], true)) return 9;
        stream = igcc_open_bound(argv[1], false);
        if (!stream) return 10;
    }
#endif
    else return 11;
    if (igcc_take(0) || igcc_take((size_t)-1) || igcc_map(fd, length)) return 12;
    Frame frame;
    for (unsigned i = 1; i <= 2; ++i) {
        if (!igcc_next_frame(frame) || frame.index != i || frame.size != 3) return 13;
        const auto *part = igcc_take(frame.size);
        if (!part || memcmp(part, "abc", 3)) return 14;
    }
    if (igcc_cursor != length || igcc_next_frame(frame) || igcc_take(1) || !igcc_unmap()) return 15;
    if (igcc_take(1) || igcc_unmap() || (stream && fclose(stream))) return 16;
    return 0;
}
''')
        command = ["c++", "-std=gnu++17", "-Wall", "-Wextra", "-Werror",
                   "-I", combined.HERE, "test.cc", "-o", "test"]
        run(command, cwd=cls.root, capture_output=True, check=True)

    def call(self, fd, mode):
        cmd = [self.root/"test", f"/proc/self/fd/{fd}", mode]
        run(cmd, cwd=self.root, pass_fds=(fd,), capture_output=True, check=True)

    def test_unaligned_frames_exact_end_and_shared_offset(self):
        with TemporaryFile() as fp:
            fp.write(fixture())
            fp.flush()
            for _ in range(2):
                self.call(fp.fileno(), "map")
                self.assertEqual(fp.tell(), len(fixture()))

    @skipUnless(hasattr(os, "memfd_create"), "Linux memfd required")
    def test_sealed_across_processes(self):
        with sealed.State() as state:
            self.call(state.fd, "reject")
            self.call(state.fd, "record")
            self.call(state.fd, "reject")
            data = state.lock()
            self.assertEqual(data, fixture())
            path = self.root/"state.bin"
            path.write_bytes(data)
            state.bind(path, data)
            for _ in range(2):
                self.call(state.fd, "replay")
                state.verify(path)
            state.attest(path)

    @skipUnless(hasattr(os, "memfd_create"), "Linux memfd required")
    def test_denied_changes_preserve_bytes_and_seals(self):
        with sealed.State() as state:
            self.call(state.fd, "record")
            data = state.lock()
            self.assertEqual(data, fixture())
            with self.assertRaises(PermissionError):
                os.write(state.fd, b"?")
            with self.assertRaises(PermissionError):
                os.ftruncate(state.fd, len(data)-1)
            with self.assertRaises(PermissionError):
                os.ftruncate(state.fd, len(data)+1)
            self.assertEqual(os.pread(state.fd, len(data)+1, 0), data)
            self.assertEqual(fcntl.fcntl(state.fd, fcntl.F_GET_SEALS), state.required)
            self.call(state.fd, "replay")
            # Some kernels update timestamps on a denied operation. In that case
            # our stricter snapshot check must still reject the changed stamp.
            current = sealed.stamp(os.fstat(state.fd), 0)
            self.assertEqual(current[:-2], state.immutable[:-2])
            if current == state.immutable:
                state.confirm()
            else:
                with self.assertRaises(ValueError):
                    state.confirm()

    @skipUnless(hasattr(os, "memfd_create"), "Linux memfd required")
    def test_changed_mode_blocks_reuse(self):
        with sealed.State() as state:
            self.call(state.fd, "record")
            state.lock()
            os.fchmod(state.fd, (os.fstat(state.fd).st_mode & 0o777) ^ 0o040)
            with self.assertRaises(ValueError):
                state.confirm()
