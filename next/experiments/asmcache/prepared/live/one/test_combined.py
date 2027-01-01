# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise the exact generated reader and trace writer in sibling processes."""
from pathlib import Path
from shutil import which
from subprocess import run
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
import importlib.util
import combined as c

spec = importlib.util.spec_from_file_location("combined_trace", c.HERE/"trace.py")
tracer = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tracer)


class Combined(TestCase):
    def test_gate_order(self):
        plan = c.p.encode([3, 5, 7], {3}, {2})
        raw = b"".join(c.WORD.pack(n) for n in (3, 5, 7))
        c.order(plan, raw)
        for bad in (raw[:8], raw+raw, raw[4:]+raw[:4]):
            with self.assertRaises(ValueError):
                c.order(plan, bad)

    def test_only_worker_reads_selection(self):
        source = c.generate()
        self.assertIn(b"igcc_read_plan(igcc_events_name, through)", source)
        self.assertNotIn(b"fopen(", source[source.index(b"int plugin_init("):])
        self.assertIn(b"fwrite(&number, sizeof(number), 1, positions)", source)
        self.assertIn(b"if (fresh) replay = rollback = allow_continue = false;", source)
        self.assertIn(b"guard partial assembly", source)

    @skipUnless(which("c++"), "C++17 compiler required")
    def test_native_trace_across_forks(self):
        with TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            plugin = c.generate()
            start = plugin.index(b"// Before the parser checkpoint")
            end = plugin.index(b"void begin() {", start)
            (root/"worker.inc").write_bytes(plugin[start:end])
            (root/"trace.inc").write_bytes(tracer.transform())
            (root/"events.plan").write_bytes(c.p.encode([3, 5, 7, 9], {4}, {3}))
            (root/"trial.cc").write_text(r'''
#include <cstdio>
#include <cstdlib>
#include <cerrno>
#include <vector>
#include <fcntl.h>
#include <unistd.h>
#include <sys/wait.h>
static FILE *state, *events, *positions;
static unsigned through;
#include "selector.inc"
#include "worker.inc"
using tree = unsigned;
static unsigned cfun = 1, current_function_decl = 100, current_function_funcdef_no = 3;
#define DECL_UID(x) (x)
#define DECL_P(x) ((x) != 0)
#include "trace.inc"

static void put_file(const char *name, const void *data, size_t n) {
    FILE *f = fopen(name, "wbx");
    if (!f || fwrite(data, n, 1, f) != 1 || fclose(f)) _exit(19);
}
static int worker(unsigned prefix) {
    pid_t child = fork();
    if (child < 0) return 9;
    if (!child) {
        bool fresh = false;
        if (!igcc_open_worker(fresh)) _exit(2);
        if (fresh != !prefix || through != prefix) _exit(3);
        if (fresh) {
            if (!igcc_selection.empty() || fputs("sample", state) < 0) _exit(4);
        } else if (igcc_selection.size() != 4 || fgetc(state) != 's') _exit(5);
        if (fclose(state) || fclose(events) || fclose(positions)) _exit(6);
        if (fresh) {
            IGCC_VA(5, 0, 0, 0);
            IGCC_VA(6, 0, 0, 0);
        }
        IGCC_VA(17, 0, 0, 0);
        IGCC_VA(18, 0, 0, 0);
        exit(0);
    }
    int rc;
    if (waitpid(child, &rc, 0) != child || !WIFEXITED(rc)) return 10;
    if (through || !igcc_selection.empty() || state || events || positions) return 11;
    return WEXITSTATUS(rc);
}

int main(int argc, char **argv) {
    if (argc != 3 || setenv("IGCC_VARASM_FIRST", argv[1], 1)
        || setenv("IGCC_VARASM_LOG", argv[2], 1)) return 1;
    if (!igcc_latch("state", "events")) return 2;
    igcc_va::start();
    for (unsigned i=0; i<513; ++i) IGCC_VA(10, 0, 0, 0);
    put_file("events.first", "A", 1);
    if (worker(0) || unlink("events.first")) return 3;
    if (unlink("events") || unlink("events.positions")) return 4;
    if (worker(1) != 2) return 5;
    for (unsigned i : {1u, 2u}) {
        put_file("events.through", &i, sizeof(i));
        if (worker(i) || unlink("events.through")) return 6;
        if (unlink("events") || unlink("events.positions")) return 7;
    }
    return 0;
}
''')
            command = ["c++", "-std=c++17", "-Wall", "-Wextra", "-Werror",
                       "-I", c.p.HERE, "trial.cc", "-o", "trial"]
            run(command, cwd=root, capture_output=True, check=True)
            run([root/"trial", root/"events.first", root/"trace.bin"],
                cwd=root, capture_output=True, check=True)
            self.assertEqual((root/"state").read_bytes(), b"sample")
            events = c.p.s.trace.decode((root/"trace.bin").read_bytes())
            self.assertEqual([event[0] for event in events], [10]*513+[5, 6, 17, 18])
