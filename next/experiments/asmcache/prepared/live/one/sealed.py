# SPDX-License-Identifier: GPL-3.0-or-later
"""Share one immutable A state in one parser family. Linux experiment only."""
import fcntl
import os
from pathlib import Path
import stat
import subprocess
from tempfile import TemporaryFile
from time import monotonic_ns as now

from driver import ENV
from snapshot import LIMIT, read, require


def generate(raw):
    def replace(old, new):
        nonlocal raw
        require(raw.count(old) == 1, "sealed plugin template")
        raw = raw.replace(old, new)

    replace(b"#include <cstdio>", b"#include <cstdio>\n#include <climits>\n#include <fcntl.h>\n"
                                 b"#include <sys/mman.h>")
    replace(b"std::vector<char> baseline;", b"")
    helper = Path(__file__).with_suffix(".inc").read_bytes()
    replace(b"static pid_t igcc_parser_pid;", helper+b"\nstatic pid_t igcc_parser_pid;")
    replace(b'state = fopen(igcc_input_name, fresh ? "wbx" : "rb");',
            b"state = igcc_open_bound(igcc_input_name, fresh);")
    replace(b"fread(&current, sizeof(current), 1, state) == 1", b"igcc_next_frame(current)")
    replace(b"baseline.resize(current.size);", b"const auto *baseline = igcc_take(current.size);")
    replace(b"fread(baseline.data(), 1, current.size, state) == current.size", b"baseline")
    replace(b"memcmp(data, baseline.data(), size)", b"memcmp(data, baseline, size)")
    replace(b"fgetc(state) == EOF", b"igcc_cursor == igcc_mapping_size")
    replace(b"    check(!ferror(events) && !fclose(events) && !fclose(state),",
            b'    if (replay) check(igcc_unmap(), "mapped state");\n'
            b"    check(!ferror(events) && !fclose(events) && !fclose(state),")
    return raw


def stamp(st, links):
    require(stat.S_ISREG(st.st_mode) and st.st_uid == os.getuid() and st.st_nlink == links,
            "wrong state file")
    return (st.st_dev, st.st_ino, st.st_mode, st.st_uid, st.st_nlink,
            st.st_size, st.st_ctime_ns, st.st_mtime_ns)


class State:
    """Only the anonymous sealed file is consumed on replay. Audit disk separately."""
    def __enter__(self):
        self.required = fcntl.F_SEAL_SEAL | fcntl.F_SEAL_WRITE | fcntl.F_SEAL_GROW | fcntl.F_SEAL_SHRINK
        self.fd = os.memfd_create("igcc-A", os.MFD_ALLOW_SEALING | os.MFD_CLOEXEC)
        try:
            self.path = Path(f"/proc/self/fd/{self.fd}")
            self.initial = stamp(os.fstat(self.fd), 0)
            self.immutable = self.binding = self.recording = None
            require(self.fd >= 3 and self.empty() and self.path.is_file(), "bad empty file")
            return self
        except BaseException:
            os.close(self.fd)
            raise

    def __exit__(self, kind, value, tb):
        os.close(self.fd)

    def empty(self):
        return (self.immutable is None and os.fstat(self.fd).st_size == 0
                and stamp(os.fstat(self.fd), 0) == self.initial
                and fcntl.fcntl(self.fd, fcntl.F_GET_SEALS) == 0)

    def lock(self):
        require(self.immutable is None and not fcntl.fcntl(self.fd, fcntl.F_GET_SEALS),
                "already locked")
        fcntl.fcntl(self.fd, fcntl.F_ADD_SEALS, self.required)
        info = os.fstat(self.fd)
        self.immutable = stamp(info, 0)
        self.size = info.st_size
        require(self.initial[:5] == self.immutable[:5] and 0 < self.size < LIMIT, "invalid size")
        self.confirm()
        self.recording = os.pread(self.fd, self.size+1, 0)
        require(len(self.recording) == self.size, "short sealed state")
        return self.recording

    def confirm(self):
        require(self.immutable is not None and stamp(os.fstat(self.fd), 0) == self.immutable
                and fcntl.fcntl(self.fd, fcntl.F_GET_SEALS) == self.required, "lost seal")

    def bind(self, path, saved):
        self.confirm()
        require(self.binding is None and saved == self.recording, "recording mismatch")
        self.binding = path, stamp(path.lstat(), 1)
        self.recording = None
        self.verify(path)

    def verify(self, path):
        self.confirm()
        require(self.binding == (path, stamp(path.lstat(), 1)), "disk state changed")

    def attest(self, path):
        self.verify(path)
        require(read(path, self.size+1) == os.pread(self.fd, self.size+1, 0), "different disk state")
        self.verify(path)


def start(parser, state):
    """Use the ordinary lab6 startup protocol, passing only our one extra descriptor."""
    job = parser.job
    job.reset()
    parser.err = TemporaryFile()
    try:
        cmd = job.command(parser.driver, assembly=True)
        env = dict(ENV, IGCC_EXPERIMENT_CUT=str(job.cut))
        start_at = now()
        parser.proc = subprocess.Popen(cmd, cwd=job.cwd, env=env, start_new_session=True, bufsize=0,
                                       stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=parser.err,
                                       pass_fds=(state.fd,))
        pid, tokens, offset = parser.receive(b"ready", 3)
        parser.setup_ns = now() - start_at
        parser.prefix_diagnostics = parser.diagnostics()
        require(pid > 0 and tokens > 0 and offset == job.asm.stat().st_size and state.empty(),
                "parser checkpoint")
        parser.pid, parser.tokens, parser.asm_offset = pid, tokens, offset
        parser.rss_kib = parser.rss()
        return parser
    except BaseException:
        parser.close(force=True)
        raise
