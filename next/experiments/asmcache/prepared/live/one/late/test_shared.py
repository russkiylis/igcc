# SPDX-License-Identifier: GPL-3.0-or-later
"""The primary and inspector share one header parent, never one assembly stream."""
from pathlib import Path
from shutil import which
import subprocess
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase, skipUnless
from unittest.mock import patch

import single
import shared_parser
import resident
import publish
import counter
import bool_source


class Shared(TestCase):
    def test_parser_pin_and_protocol(self):
        raw = shared_parser.render()
        for marker in (b"igcc_late_role_16 (int arm)", b"igcc_shared_header shared = {}",
                       b"shared.adopt (pid)", b"shared.start_probe (fd)", b"shared.retire ()",
                       b"shared.resume (request)", b"if (!igcc_inputs_unchanged ())",
                       b"if (!igcc_reload (parse_in))"):
            self.assertEqual(raw.count(marker), 1)
        with TemporaryDirectory() as tmp:
            source = Path(tmp)/"parser.cc"
            source.write_bytes(raw)
            with self.assertRaises(ValueError):
                shared_parser.render(source)

    def test_plugin_on_shared_parent(self):
        for eh in (False, True):
            raw = single.c.generate()
            if eh:
                raw = counter.generate(raw)
            model = single.generate(raw)
            for boolean in (False, True):
                plugin = single.c.pipeline.instrument(bool_source.extend(model) if boolean else model)
                data = dict(post_ipa=True, prefix_probe=True, shared_header=True, overlap=True,
                            baseline={"eh_sites":4} if eh else {})
                if boolean:
                    data["boolean_line"] = 101
                self.assertEqual(plugin, publish.plugin(data))
                for marker in (b"igcc_late_role_16(1)", b"probe = role == 2",
                               b"const int role = igcc_late_role_16(0)",
                               b"igcc_late_role_16(0) == 1", b"igcc_parser_pid = getpid();\n    pause_before"):
                    self.assertEqual(plugin.count(marker), 1)

    def test_memory_rollup(self):
        raw = "Rss: 45 kB\nPss: 30 kB\nPrivate_Clean: 3 kB\nPrivate_Dirty: 20 kB\n"
        parser = SimpleNamespace(pid=11, header_pid=10, proc=SimpleNamespace(pid=9),
                                 helper=SimpleNamespace(pid=20, proc=SimpleNamespace(pid=19)))
        with patch.object(resident, "parent", lambda pid: pid-1), patch.object(Path, "read_text", return_value=raw):
            for same, count in ((True, 2), (False, 3)):
                record = resident.sample(parser, same)
                self.assertEqual(record["parked_processes"], count)
                self.assertEqual(record["parked_private_kib"], count*23)
                self.assertEqual(record["parked_pss_kib"], count*30)
                self.assertEqual(record["parked_rss_kib"], count*45)
            parser.header_pid = 7
            with self.assertRaises(ValueError):
                resident.sample(parser, True)
        for value in (raw+raw, raw.replace("kB", "MB"), raw.replace("30", "-1"), "Pss: 2 kB"):
            with self.assertRaises(ValueError):
                resident.fields(value, {"Pss", "Rss"})

    def test_probe_isolation(self):
        with TemporaryDirectory() as tmp:
            source, assembly = Path(tmp)/"settings.cpp", Path(tmp)/"current.s"
            assembly.write_bytes(b"private\n")
            parser = SimpleNamespace(job=SimpleNamespace(asm=assembly, dep=Path(tmp)/"dep"),
                                     trial=SimpleNamespace(source=source), verify_header=lambda: None)
            with patch.object(single.nested, "request"), patch.object(single.nested, "success", return_value=(4, 5)):
                single.Parser.probe(parser)
                self.assertEqual((parser.inspect_kib, parser.inspect_faults), (4, 5))
                parser.verify_header = lambda: assembly.write_bytes(b"other")
                with self.assertRaisesRegex(ValueError, "probe touched"):
                    single.Parser.probe(parser)


@skipUnless(which("c++"), "C++17 compiler required")
class Native(TestCase):
    def test_relay_and_refusals(self):
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder/"test.cc").write_text(r'''
#include <cstdio>
#include <cerrno>
#include <cstring>
#include <sys/resource.h>
#include <sys/wait.h>
#include <sys/mman.h>
#include <unistd.h>
static int igcc_late_role;
[[noreturn]] void igcc_refuse(const char *) { _exit(125); }
#include "shared.inc"

int main(int argc, char **argv) {
    if (argc != 2) return 1;
    const char kind = argv[1][0];
    FILE *file = tmpfile();
    if (!file || fwrite("base", 1, 4, file) != 4 || fflush(file)) return 2;
    igcc_shared_header route{};
    route.open_channels();
    pid_t pid = fork();
    if (pid < 0) return 3;
    if (!pid) {
        route.start_child();
        if (igcc_late_role != 1) _exit(4);
        if (kind == 'x') {
            printf("ready 11 1 ?\n");
            fflush(stdout);
            _exit(0);
        }
        printf("ready %ld 1 4\n", long(getpid()));
        fflush(stdout);
        char code;
        int i = 0;
        while (read(STDIN_FILENO, &code, 1) == 1) {
            if (code != (i++ ? 'e' : 'b')) _exit(5);
            printf("done 0 42 3\n");
            fflush(stdout);
        }
        _exit(kind == 'r' ? 1 : 0);
    }
    route.adopt(pid);
    if (kind == 'a') route.resume('e');
    route.resume('b');
    if (kind == 'e') route.resume('e');
    for (int i = 0; i < 2; ++i) {
        int fd = fileno(file);
        pid_t inspector = fork();
        if (inspector < 0) return 6;
        if (!inspector) {
            route.start_probe(fd);
            if (igcc_late_role != 2 || ftruncate(fd, 0) || write(fd, "new", 3) != 3)
                _exit(7);
            _exit(0);
        }
        int status = 0;
        char data[4];
        if (waitpid(inspector, &status, 0) != inspector || status || igcc_late_role
            || lseek(fd, 0, SEEK_CUR) != 4 || pread(fd, data, 4, 0) != 4 || memcmp(data, "base", 4))
            return 8;
        route.inspected = true;
        route.resume('e');
    }
    route.retire();
    return !route.retired || route.child || fclose(file) ? 9 : 0;
}
''')
            subprocess.run(["c++", "-Wall", "-Wextra", "-Werror", "-std=gnu++17", "-I", shared_parser.HERE,
                            "test.cc", "-o", "test"], check=True, cwd=folder, capture_output=True)
            for case in ("ok", "x", "a", "e", "r"):
                p = subprocess.run([folder/"test", case], cwd=folder, capture_output=True, timeout=8)
                self.assertEqual((p.returncode, p.stderr), (0 if case == "ok" else 125, b""), case)
                if case == "ok":
                    rows = p.stdout.splitlines()
                    self.assertEqual(rows[1:4], [b"done 0 42 3"]*3)
                    self.assertEqual(rows[0].split()[1], rows[4].split()[1])
