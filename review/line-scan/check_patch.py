#!/usr/bin/env python3
"""Exercise the two GCC functions in isolation with a simulated file cache."""
from pathlib import Path
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
PRELUDE = r"""
#include <algorithm>
#include <cassert>
#include <cstdio>
#include <cstdint>
#include <cstring>
#include <string>
#include <vector>
#include <sys/types.h>
#define gcc_assert assert
"""
# Replace the file reader and GCC's vector only. The tested routine is extracted verbatim.
CLASS = r"""
struct file_cache_slot {
    struct line_info { size_t a,b,c; line_info(size_t x,size_t y,size_t z):a(x),b(y),c(z){} };
    struct record {
        std::vector<line_info> list;
        size_t length() const {return list.size();}
        void safe_push(line_info x) {list.push_back(x);}
    } m_line_record;
    const size_t line_record_size = 7;
    size_t m_nb_read=0, m_line_start_idx=0, m_line_num=0, m_total_lines=73;
    char *m_data=nullptr;
    bool m_missing_trailing_newline=false;
    FILE *m_fp=nullptr;
    std::vector<char> buf;
    std::string input;
    size_t cap;
    bool relocate, eof=false;
    file_cache_slot(const std::string &s,size_t c,bool move):
        buf(s.size()+1),input(s),cap(c),relocate(move) {m_data=buf.data();}
    bool maybe_read_data() {
        if (eof) return false;
        if (m_nb_read && m_nb_read<cap && m_line_start_idx<m_nb_read-1) return false;
        if (m_nb_read==cap) cap*=2;
        // Allocate before freeing the old buffer. Always change its address on refill.
        if (relocate) {
            std::vector<char> next(buf);
            buf.swap(next);
            m_data=buf.data();
        }
        const size_t old=m_nb_read;
        m_nb_read=std::min(cap,input.size());
        std::memcpy(m_data+old,input.data()+old,m_nb_read-old);
        eof=m_nb_read<cap;
        return m_nb_read!=old;
    }
    bool get_next_line(char**,ssize_t*);
};
"""

TESTS = r"""
static unsigned checks;
void check(const std::string& s, size_t cap) {
    control::file_cache_slot x(s,cap,false);
    candidate::file_cache_slot y(s,cap,true);
    for (;;) {
        char *a=nullptr, *b=nullptr;
        ssize_t m=-1, n=-1;
        bool ok=x.get_next_line(&a,&m);
        assert(ok==y.get_next_line(&b,&n));
        if (!ok) break;
        assert(m==n && m>=0 && size_t(m)<=s.size());
        assert(x.m_line_num==y.m_line_num && x.m_line_start_idx==y.m_line_start_idx);
        assert(x.m_missing_trailing_newline==y.m_missing_trailing_newline);
        assert(a-x.m_data==b-y.m_data);
        assert(std::memcmp(a,b,m)==0);
    }
    auto& old=x.m_line_record.list;
    auto& now=y.m_line_record.list;
    assert(old.size()==now.size());
    for(size_t i=0;i<old.size();++i) {
        assert(old[i].a==now[i].a && old[i].b==now[i].b && old[i].c==now[i].c);
    }
    ++checks;
}
void enumerate(const std::string& s, int remaining) {
    for(size_t cap: {1,2,3,4,7,8}) check(s,cap);
    if(remaining) for (char b: {'x','\r','\n','\0'}) enumerate(s+b,remaining-1);
}
int main() {
    enumerate("",7);
    for(int size: {4095,4096,4097,8191,8192,8193,16383,16384,16385,1048575,1048576}) {
        for(const char* end: {"","\r","\n","\r\n","\r\nsecond\n"}) {
            check(std::string(size,'z')+end,4096);
            check("abc\n"+std::string(size-4,'z')+end,4096);
        }
    }
    std::printf("Compared %u cases, byte content, offsets, trailing-newline state and line records\n",checks);
}
"""


def snippet(data):
    start = data.index("static char *\nfind_end_of_line (char *")
    end = data.index("\n}", data.index("bool\nfile_cache_slot::get_next_line (", start))
    return data[start:end+2]


def main():
    orig = Path(sys.argv[1]) / "gcc/input.cc"
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / "gcc").mkdir()
        dest = root / "gcc/input.cc"
        shutil.copyfile(orig, dest)
        subprocess.run(["patch", "-p1", "-i", HERE/"resume.patch"], cwd=root, check=True)
        old, new = map(lambda f: snippet(f.read_text()), (orig, dest))
        assert new != old and "line_start + resume" in new
        print("GCC input.cc SHA-256", hashlib.sha256(orig.read_bytes()).hexdigest())
        print("Patch SHA-256", hashlib.sha256((HERE/"resume.patch").read_bytes()).hexdigest())
        (root / "verify.cpp").write_text(PRELUDE + "\nnamespace control {\n" + CLASS + old
            + "\n}\nnamespace candidate {\n" + CLASS + new + "\n}\n" + TESTS)
        compiler = os.environ.get("CXX", "c++")
        print(subprocess.check_output([compiler, "--version"], text=True).splitlines()[0])
        subprocess.run([compiler, "-std=c++17", "-O2", "verify.cpp", "-o", "verify"], cwd=root, check=True)
        sys.stdout.flush()
        subprocess.run([root/"verify"], cwd=root, check=True)


if __name__ == "__main__":
    main()
