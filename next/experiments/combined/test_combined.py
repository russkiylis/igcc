#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase,main

import combined
from run_combined import SIDES,order,scripts

HEADER=r"""
#include <cstdio>
#include <cstdlib>
unsigned index_,changed,through;
bool replay,rollback,allow_continue;
FILE *state,*events;
void check(bool b,const char *) {if (!b) std::_Exit(125);}
"""
BODY=r"""
int main() {
    plan_path="selection";
    events_path="events";
    input_path="state";
    open_request();
    if (replay) {
        check(rollback && allow_continue && fgetc(state)=='R' && fgetc(state)==EOF, "replay");
    } else {
        check(!through && !rollback && !allow_continue && fputc('R',state)=='R', "record");
    }
    return !(fprintf(events,"%u\n",through)>0 && !fclose(events) && !fclose(state));
}
"""


class Combined(TestCase):
    def test_schedule(self):
        rows=[order(i) for i in range(4)]
        self.assertTrue(all(set(seq)==set(SIDES) for seq in rows))
        self.assertTrue(all(set(col)==set(SIDES) for col in zip(*rows)))
        self.assertEqual(len({(x,y) for row in rows for x,y in zip(row,row[1:])}),12)

    def test_builder(self):
        src=combined.source()
        self.assertEqual(src.count(b"open_request();"),1)
        self.assertNotIn(b"fopen(info->",src)
        self.assertIn(b"if (!index_) open_request();",src)
        self.assertIn(b"guard partial assembly",src)
        self.assertIn(b"rollback && !checkpoint()",src)
        self.assertIn("../checkpoint/compose.py",scripts())

    def test_streams(self):
        with TemporaryDirectory() as tmp:
            base=Path(tmp)
            (base/"probe.cc").write_text(HEADER+(combined.HERE/"begin.inc").read_text()+BODY)
            subprocess.run(["c++","-std=c++17","-Wall","-Wextra","-Werror","probe.cc","-o","test"],
                           cwd=base,check=True,timeout=60)
            def attempt(cmd,ok=False):
                (base/"selection").write_bytes(cmd)
                r=subprocess.run([base/"test"],cwd=base,timeout=10)
                self.assertEqual(r.returncode,0 if ok else 125)
                marker=base/"events"
                if ok:
                    self.assertEqual(marker.read_bytes(),cmd[1:])
                marker.unlink(missing_ok=True)
            for cmd in (b"R\n",b"R1\n",b"R00\n",b"M-1\n",b"M1000001\n",b"M1\n\n",b"M1",b"M0\n",
                        b"M12x\n",b"X0\n",b"M1\n",b"M999999999999999\n"):
                attempt(cmd)
            self.assertFalse((base/"state").exists())
            attempt(b"R0\n",True)
            attempt(b"R0\n")
            for cmd in (b"M901\n",b"M713\n",b"M1000000\n"):
                attempt(cmd,True)
            self.assertEqual((base/"state").read_bytes(),b"R")


if __name__=="__main__":
    main()
