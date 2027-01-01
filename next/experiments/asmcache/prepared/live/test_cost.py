# SPDX-License-Identifier: GPL-3.0-or-later
from pathlib import Path
from shutil import which
from subprocess import run
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
import cost
import stages


class Costs(TestCase):
    def test_phase_timings(self):
        observed = cost.generate(True, False, stages=True)
        self.assertIn(b"igcc_write_stages(out)", observed)
        self.assertIn(b"igcc_stages_register(info->base_name)", observed)
        self.assertEqual(observed.count(b"PLUGIN_PRE_GENERICIZE"), 1)
        def candidate(**replace):
            fields = dict.fromkeys(stages.FIELDS, 0)
            fields.update(unit_start_ns=1, first_pass_ns=5, ipa_start_ns=10, ipa_end_ns=15,
                          all_start_ns=16, loop_count=1, loop_first_ns=4, gc_count=1, gc_front_ns=2)
            fields.update(replace)
            return (" ".join(map(str, fields.values()))+"\n").encode()
        values = stages.decode(candidate(), 20)
        self.assertEqual((values["pre_ipa_ns"], values["ipa_ns"], values["post_ipa_ns"]), (10, 5, 5))
        for bad in (candidate()[:-1], candidate(loop_flags=128), candidate(value_flags=4),
                    candidate(ipa_end_ns=10), candidate(gc_front_ns=11), candidate(loop_first_ns=0)):
            with self.assertRaises(ValueError):
                stages.decode(bad, 20)

    def test_fork_modes(self):
        for overlap in (False, True):
            for local in (False, True):
                source = cost.generate(overlap, local)
                self.assertEqual(source.count(b"pid_t pid = fork();"), int(not local))
                self.assertEqual(source.count(b'!fflush(events), "checkpoint report"'), int(overlap))
                self.assertIn(b"guard partial assembly", source)
                self.assertIn(b'check(allow_continue && !skipped, why)', source)
                self.assertIn(b'check(!fflush(nullptr), "flush");', source)
                self.assertNotIn(b"if (skipped) return true", source)

    def test_format(self):
        good = b"10 50 7 10 2 4 3 1 1 31 84\n"
        self.assertEqual(cost.metrics(good)["dump_body_ns"], 3)
        for broken in (good[:-1], good+b"extra\n", good.replace(b" 50 ", b" 10 "),
                       good.replace(b" 4 ", b" 7 "), good.replace(b" 7 ", b" 44 ")):
            with self.assertRaises(ValueError):
                cost.metrics(broken)

    @skipUnless(which("c++"), "C++17 compiler required")
    def test_native_timer(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            (root/"cost.cc").write_text(r'''
#include <time.h>
#include <cstdio>
#include <cstdlib>
static unsigned index_ = 10;
void check(bool ok, const char *) { if (!ok) abort(); }
#include "cost.inc"
int main() {
    snprintf(igcc_metrics_name, sizeof(igcc_metrics_name), "%s", "metrics");
    igcc_started = igcc_clock();
    do { igcc_front = igcc_clock() - igcc_started; } while (!igcc_front);
    igcc_bytes = 10;
    {
        IgccCost begin(igcc_begin);
        { IgccCost header(igcc_header); }
        { IgccCost body(igcc_body); }
        igcc_at_cut = igcc_clock() - igcc_started;
        { IgccCost fork_cost(igcc_boundary); }
    }
    { IgccCost end(igcc_end); }
    igcc_measurements();
}
''')
            run(["c++", "-std=c++17", "-Wall", "-Wextra", "-Werror", "-I", cost.HERE,
                 "cost.cc", "-o", "cost"], cwd=root, capture_output=True, check=True)
            run([root/"cost"], cwd=root, capture_output=True, check=True)
            self.assertEqual(cost.metrics((root/"metrics").read_bytes())["frames"], 10)
