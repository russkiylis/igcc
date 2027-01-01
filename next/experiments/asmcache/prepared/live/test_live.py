# SPDX-License-Identifier: GPL-3.0-or-later
"""Check worker lifetimes, the lab6 request shape, and independent fixture trust."""
from io import BytesIO
from pathlib import Path
from shutil import which
from subprocess import run
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase, skipUnless

import live as l
from boundary import FRAME
from driver import Job


class Lifetime(TestCase):
    def test_no_stdio_opened_in_plugin_init(self):
        raw = l.generate()
        init = raw[raw.index(b"int plugin_init("):]
        self.assertIn(b"!igcc_latch(", init)
        self.assertNotIn(b"fopen(", init)
        self.assertNotIn(b"igcc_read_plan(", init)
        self.assertIn(b"check(igcc_open_worker(fresh)", raw)
        self.assertIn(b"check(state && events && positions && index_", raw)

    def test_fixed_request(self):
        self.assertEqual(l.packet(Path("dir/settings.cpp")), b"s\x0csettings.cppc")
        with self.assertRaises(ValueError):
            l.packet(Path("dir/Settings.cpp"))

    def test_numeric_refusal(self):
        self.assertEqual(l.diagnose.refusal(b"continued 3 initial UID\n"),
                         dict(reason="initial_uid", frame=3, failed_at=0))
        self.assertEqual(l.diagnose.refusal(b"continued 2 rolled back\nrollback 2 4 71\n"),
                         dict(reason="rollback", frame=2, failed_at=4))
        self.assertEqual(l.diagnose.refusal(b"continued 1 private-contents\n")["reason"], "other")
        self.assertIsNone(l.diagnose.refusal(b"done 3 0\n"))

    def test_compare_identifies_counter_drift(self):
        def make(uid, text):
            return FRAME.pack(len(text), 1, 4, 1, 3, 19, uid, uid+1, 1, 1, 0, 0) + text

        old = make(10, b"header\n\nfirst\n")
        self.assertEqual(l.diagnose.compare(old, old), {})
        diff = l.diagnose.compare(old, make(12, b"second\n\nfirst\n"))
        self.assertEqual(diff["delta_initial_uid"], 2)
        self.assertEqual(diff["first_gimple"], 1)
        self.assertNotIn("body", diff)
        self.assertEqual(l.diagnose.compare(old, make(10, b"header\n\nother\n"))["first_body"], 1)
        with self.assertRaises(ValueError):
            l.diagnose.compare(old, old+old)

    def test_worker_result_isolated_from_join(self):
        with TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            job = Job(root, root/"settings.cpp", root, ["-O0"], 7)
            plugin = root/"delta.so"
            parser = l.Parser(job, root/"cxx", plugin, root, 4)
            parser.proc = SimpleNamespace(stdin=BytesIO())
            parser.diagnostics = lambda: b""
            cmd = job.command(l.r.TOOL, assembly=True)
            cmd[1:1] = l.options(job, plugin, root, 4)
            with self.assertRaises(ValueError):
                parser.worker([*cmd, "-Os"], root)
            self.assertEqual(parser.proc.stdin.getvalue(), b"")
            parser.job.asm.write_bytes(b"checkpoint")
            inode = parser.job.asm.stat().st_ino
            for i in (1, 2):
                def receive(key, size):
                    self.assertEqual((key, size), (b"done", 5))
                    self.assertFalse(parser.job.dep.exists())
                    parser.job.asm.write_bytes(bytes([i]))
                    parser.job.dep.write_bytes(b"dep")
                    (root/"events").write_bytes(b"done 3 1\n")
                    return 0, 122, 2, 1, 3

                parser.receive = receive
                proc = parser.worker(cmd, root)
                self.assertEqual(proc.returncode, 0)
                self.assertEqual(job.asm.read_bytes(), bytes([i]))
                self.assertEqual(job.dep.read_bytes(), b"dep")
                l.r.reset(job)
                (root/"events").unlink()
                self.assertEqual(parser.job.asm.stat().st_ino, inode)
            self.assertEqual(parser.proc.stdin.getvalue(), l.packet(job.source)*2)
            (root/"events").write_bytes(b"stale")
            with self.assertRaises(ValueError):
                parser.worker(cmd, root)

    def test_recording_pin(self):
        with TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            base = dict(source=l.digest(l.p.generate()), image="c"*64, format=1, baseline={},
                        rows=[dict(edits=i, receipt=dict(obj="f"*64), direct_ns=1) for i in (1, 2)])
            data = l.canonical(base)
            (root/"prepared.json").write_bytes(data)
            (root/"baseline.json").write_bytes(l.canonical({}))
            self.assertEqual(l.read_report(root, l.digest(data))[0], base)
            with self.assertRaises(ValueError):
                l.read_report(root, "0"*64)
            (root/"baseline.json").write_bytes(b"[]\n")
            with self.assertRaises(ValueError):
                l.read_report(root, l.digest(data))

    @skipUnless(which("c++"), "C++17 compiler required")
    def test_native_forks_start_at_zero(self):
        """The same parent gets two good workers separated by rejected attempts."""
        with TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            (root/"events.plan").write_bytes(l.p.encode([4, 5, 7], {3}, {2}))
            (root/"state").write_bytes(b"same-first-byte")
            (root/"fork.cc").write_text(r'''
#include <cerrno>
#include <cstdio>
#include <vector>
#include <sys/wait.h>
#include <unistd.h>
static unsigned through = 1;
static bool fresh;
static FILE *state, *events, *positions;
#include "selector.inc"
#include "worker.inc"
static int attempt() {
    pid_t pid = fork();
    if (pid < 0) return 10;
    if (!pid) {
        if (!igcc_open_worker(fresh)) _exit(2);
        if (igcc_open_worker(fresh) || igcc_selection.size() != 3 || fgetc(state) != 's') _exit(3);
        if (fputs("ok", events) < 0 || fputs("ok", positions) < 0) _exit(4);
        _exit(fclose(events) || fclose(positions) || fclose(state) ? 5 : 0);
    }
    int code;
    if (waitpid(pid, &code, 0) != pid || !WIFEXITED(code)) return 11;
    return WEXITSTATUS(code);
}
int main() {
    if (!igcc_latch("state", "events") || igcc_latch("state", "events")) return 20;
    if (igcc_open_worker(fresh) || attempt() != 0) return 21;
    if (attempt() != 2) return 22;
    if (unlink("events") || unlink("events.positions")) return 23;
    if (rename("events.plan", "hold") || attempt() != 2) return 24;
    if (rename("hold", "events.plan") || attempt() != 0) return 25;
    if (state || events || positions || !igcc_selection.empty()) return 26;
    if (unlink("events") || unlink("events.positions")) return 27;
    FILE *f = fopen("events.first", "wbx");
    if (!f || fputc('A', f) != 'A' || fclose(f)) return 28;
    if (attempt() != 2 || unlink("events.first")) return 29;
    if (attempt() != 0) return 30;
}
''')
            run(["c++", "-std=c++17", "-Wall", "-Wextra", "-Werror", "-I", l.HERE,
                 "-I", l.HERE.parent, "fork.cc", "-o", "fork"], cwd=root, check=True,
                capture_output=True)
            run([root/"fork"], cwd=root, check=True, capture_output=True)
            self.assertEqual((root/"state").read_bytes(), b"same-first-byte")
            self.assertEqual((root/"events").read_bytes(), b"ok")
            self.assertEqual((root/"events.positions").read_bytes(), b"ok")
