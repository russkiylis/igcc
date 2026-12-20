#!/usr/bin/env python3
"""Extract the cgroup reader and the GC fallback from the real amd64 compiler patch."""
from pathlib import Path
import os
import shutil
import subprocess as sp
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
LEGACY = HERE.parents[1]/"patches/amd64-memory.patch"
NATIVE = HERE.parents[1]/"next/patches/memory.patch"


def harness(patch=LEGACY):
    added = "\n".join(line[1:] for line in patch.read_text().splitlines()
                      if line.startswith("+") and not line.startswith("+++ "))
    start = added.index("/* Read one short line")
    reader = added[start:added.index("#endif", start)]
    advise = added.index("  if (madvise")
    reject = added[added.rindex("  int saved_errno = errno;", 0, advise):added.index("\n}", advise)]
    fallback = added[added.index("  size_t initial_heap"):added.index(";", added.index("  float allocated_last_gc"))+1]
    return r"""
#include <algorithm>
#include <cerrno>
#include <cstdio>
#include <cstring>
#include <fcntl.h>
#include <unistd.h>
#define ONE_K 1024
#define MAX(a,b) std::max(a,b)
#define IGCC_EARLY_RETURN 1
#define MADV_DONTNEED 4
static bool igcc_reclaim_failed;
static int rc;
static int madvise(void *,size_t,int){errno=EINVAL; return rc;}
struct {bool x_param_ggc_min_heapsize;} global_options_set;
struct {size_t allocated_last_gc;} G;
static void mock_free(void *p, size_t size) {
""" + reject + """
}
static float heap(unsigned param_ggc_min_heapsize){
""" + fallback + """
return allocated_last_gc;
}
""" + reader + r"""
int main(int argc,char **argv){
    if(argc!=3) return 2;
    if (heap(320*1024)!=320*1048576) return 3;
    mock_free(nullptr,1);
    if (heap(320*1024)!=320*1048576) return 4;
    rc=-1;
    errno=ERANGE;
    mock_free(nullptr,2);
    if (errno!=ERANGE) return 9;
    if (heap(320*1024)!=256*1048576 || heap(310*1024)!=310*1048576) return 5;
    rc=0;
    mock_free(nullptr,3);
    if (heap(320*1024)!=256*1048576) return 6;
    G.allocated_last_gc=301*1048576;
    if (heap(320*1024)!=301*1048576) return 7;
    global_options_set.x_param_ggc_min_heapsize=true;
    if (heap(320*1024)!=320*1048576) return 8;
    double bytes=32.*1024*1024*1024;
    bool ok=igcc_memory_budget(argv[1],argv[2],&bytes);
    printf("%d %.0f\n",ok,bytes);
}
"""


GiB = 1024**3


class Cgroup(unittest.TestCase):
    patch = LEGACY

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.binary = Path(cls.tmp.name)/"test"
        cc = os.environ.get("CXX") or shutil.which("c++")
        sp.run([cc,"-std=c++17","-Werror","-Wall","-Wextra","-O2","-x","c++","-","-o",cls.binary],
               text=True, input=harness(cls.patch), check=True)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)/"root"
        self.group = Path(temp.name)/"cgroup"
        self.root.mkdir()
        self.group.write_text("0::/team/child\n")

    def limit(self, group, hard="max", soft="max"):
        p = self.root/group
        p.mkdir(exist_ok=True, parents=True)
        (p/"memory.max").write_text(str(hard)+"\n")
        (p/"memory.high").write_text(str(soft)+"\n")

    def budget(self):
        return tuple(map(int, sp.check_output([self.binary,self.group,self.root], timeout=4).split()))

    def test_parent_and_leaf(self):
        self.limit("team/child", 32*GiB, 18*GiB)
        self.limit("team", 14*GiB, 20*GiB)
        self.assertEqual(self.budget(), (1,14*GiB))
        self.limit("team", "max", 23*GiB)
        self.assertEqual(self.budget(), (1,18*GiB))
        self.limit("team/child")
        self.limit("team")
        self.assertEqual(self.budget(), (1,32*GiB))

    def test_root_and_namespace(self):
        self.group.write_text("0::/\n")
        self.assertEqual(self.budget(), (0,32*GiB))
        for n in (0, 1, 32768, 16*GiB-1, 16*GiB, 24*GiB, 32*GiB+1, 2**64-1):
            self.limit(".", n)
            self.assertEqual(self.budget(), (1,min(n,32*GiB)))
        self.limit(".", 2*GiB, GiB)
        self.limit("team")
        self.limit("team/child")
        self.group.write_text("0::/team/child\n")
        self.assertEqual(self.budget(), (1,GiB))

    def test_malformed_membership(self):
        self.limit("team")
        self.limit("team/child")
        for item in ["", "0::", "3:cpu:/team", "0::/team\n0::/x","0:://team", "0::/team/",
                     "0::/./team","0::/team/../team","0::/team/.", "0::/team/..",
                     "0::/team//child", "0::/team\0suffix", "0::/"+"x"*1100, "0::"+"/t"*34]:
            with self.subTest(item=item[:30]):
                self.group.write_text(item+"\n")
                self.assertEqual(self.budget()[0], 0)
        self.group.write_text("0::/team")
        self.assertEqual(self.budget()[0], 0)

    def test_bad_values(self):
        self.limit("team")
        for entry in ("", " ", "-1", "+1", "3G", "max\n0", "0\0max", "18446744073709551616", "9"*80):
            self.limit("team/child", entry)
            self.assertEqual(self.budget()[0], 0)

    def test_incomplete_child_cannot_hide_parent(self):
        self.limit("team", 4*GiB, GiB)
        self.assertEqual(self.budget(), (0,GiB))
        self.limit("team/child", "broken", 22*GiB)
        self.assertEqual(self.budget(), (0,GiB))
        self.limit("team/child", "2\nnot a number")
        self.assertEqual(self.budget(), (0,GiB))
        (self.root/"team/child/memory.max").unlink()
        self.assertEqual(self.budget(), (0,GiB))
        self.limit("team/child", 2*GiB, 20*GiB)
        (self.root/"team/child/memory.high").unlink()
        self.assertEqual(self.budget(), (0,GiB))

    def test_missing_or_symlink(self):
        self.limit("team")
        self.assertEqual(self.budget()[0], 0)
        self.limit("team/child", GiB, 2*GiB)
        p = self.root/"team/memory.max"
        p.unlink()
        self.assertEqual(self.budget(), (0,GiB))
        p.symlink_to(self.root/"team/child/memory.max")
        self.assertEqual(self.budget(), (0,GiB))
        p.unlink()
        os.mkfifo(p)
        self.assertEqual(self.budget()[0], 0)


class GCC16Cgroup(Cgroup):
    patch = NATIVE


if __name__=="__main__":
    unittest.main()
