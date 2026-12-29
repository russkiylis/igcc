#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Check the bounded overlap transport without requiring an installed compiler."""
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryFile
from threading import Thread
from time import monotonic
from types import SimpleNamespace
from unittest import TestCase, main

from pipeline import CHUNK, assembler, complete, stop, transfer


class Reader:
    def __init__(self,pipe):
        self.proc=SimpleNamespace(stdout=pipe)

    def receive(self,label,fields):
        if label!=b"done" or fields!=5:
            raise ValueError("unexpected response")
        return int(self.proc.stdout.readline()),123,456,678,910


class Transport(TestCase):
    def test_assembler_mode(self):
        flags=["-std=c++20","-g","-O0","-gdwarf-4","-g0","-ggdb","-Wall"]
        job=SimpleNamespace(flags=flags,obj=Path("test.o"))
        cmd=assembler(job,"gcc")
        self.assertEqual(cmd,["gcc","-g","-gdwarf-4","-g0","-ggdb","-x","assembler","-","-c","-o",job.obj])

    def test_check_final_file(self):
        with TemporaryFile() as fp:
            f=fp.fileno()
            before=bytearray(b"ab"*CHUNK)
            os.write(f,before)
            self.assertTrue(complete(f,before))
            os.pwrite(f,b"x",CHUNK+1)
            self.assertFalse(complete(f,before))
            os.ftruncate(f,CHUNK)
            self.assertFalse(complete(f,before))

    def test_transfer(self):
        with TemporaryFile() as inp, TemporaryFile() as out:
            fd=inp.fileno()
            block=bytes(range(256))*997
            r,w=os.pipe()
            with os.fdopen(r,"rb",buffering=0) as read_end, os.fdopen(w,"wb",buffering=0) as write_end:
                def writer():
                    for _ in range(4):
                        os.write(fd,block)
                    write_end.write(b"0\n")
                proc=subprocess.Popen([sys.executable,"-c",
                                      "import sys;sys.stdout.buffer.write(sys.stdin.buffer.read())"],
                                      stdin=subprocess.PIPE,stdout=out,start_new_session=True,bufsize=0)
                t=Thread(target=writer)
                t.start()
                try:
                    code,end,sent,stage=transfer(Reader(read_end),fd,proc,0.002,monotonic()+30)
                finally:
                    stop(proc)
                    t.join()
            self.assertEqual(code,0)
            self.assertEqual(proc.returncode,0)
            self.assertTrue(complete(fd,sent))
            self.assertGreater(end,0)
            self.assertEqual(stage["minor_faults"],456)
            out.seek(0)
            self.assertEqual(out.read(),block*4)


if __name__=="__main__":
    main()
