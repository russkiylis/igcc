# SPDX-License-Identifier: GPL-3.0-or-later
"""One active editor child per compiler slot. Closing the child restores its original parent."""
import os
from pathlib import Path
import select
import sys
from time import monotonic, monotonic_ns

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent/"resume"))
from driver import Job, Parent, TIMEOUT, compiler, digest, require

REFERENCE = Path("/usr/lib/igcc/toolchains/16/bin/g++")


def packet(source, first):
    raw = source.name.encode("ascii")
    require(4 < len(raw) < 256 and raw.endswith(b".cpp")
            and all(c in b"_-." or chr(c).isalnum() for c in raw), "source name")
    return first+bytes([len(raw)])+raw


def rss(pid):
    lines = Path(f"/proc/{pid}/status").read_text().splitlines()
    return int(next(line.split()[1] for line in lines if line.startswith("VmRSS:")))


class Branch(Parent):
    active = None

    def send(self, data):
        require(self.proc.stdin.write(data) == len(data), "short request")

    def observe(self):
        self.send(b"w")
        dirs, hits, misses, size = self.receive(b"inputs", 4)
        require(dirs > 0 and hits > 0 and misses >= 0 and size > 0, "incomplete input history")
        return dict(dirs=dirs, hits=hits, misses=misses, path_bytes=size)

    def sibling(self, source):
        require(self.active is None and source.parent == self.job.source.parent, "expected a sibling")
        self.send(packet(source, b"s"))
        return self.compile()

    def promote(self, source, boundary):
        require(self.active is None and source.parent == self.job.source.parent, "unexpected promotion")
        require(0 < boundary < 8388608, "bad offset")
        self.job.reset()
        start = monotonic_ns()
        self.send(packet(source, b"p")+b"c"+boundary.to_bytes(4, "big"))
        # Either 'ready' from a new child or 'done' from the existing
        # parent after reaping a child which could not stop at this boundary.
        data = b""
        fd = self.proc.stdout.fileno()
        deadline = monotonic()+TIMEOUT
        while not data.endswith(b"\n"):
            require(select.select([fd], [], [], max(deadline-monotonic(), 0))[0], "promotion timeout")
            block = os.read(fd, 512)
            require(block and len(data)+len(block) <= 512, "lost promotion response")
            data += block
        elapsed = monotonic_ns() - start
        line = data.split()
        message = self.diagnostics()
        if line[0] == b"done":
            require(len(line) == 6 and line[1] == b"125" and b"igcc-resume:" in message
                    and not self.job.obj.exists(), f"unexpected exit {line[1:2]} {message[-300:]!r}")
            return dict(status=125, ns=elapsed, stderr=digest(message))
        require(line[0] == b"ready" and len(line) == 4, "unexpected promotion response")
        self.active = source
        child, tokens, offset = map(int, line[1:])
        require(child > 0 and child != self.pid and tokens > self.tokens
                and self.job.asm.stat().st_size == offset, "invalid child checkpoint")
        # This study uses clean prefixes. Do not silently hide warnings.
        require(not self.prefix_diagnostics and not message, f"prefix diagnostics: {message[-300:]!r}")
        return dict(status=0, ns=elapsed, tokens=tokens, rss_kib=rss(child), search=self.observe())

    def edit(self, path):
        require(self.active == path, "editing the wrong source")
        return self.compile()

    def leave(self):
        require(self.active is not None, "no editor child")
        start = monotonic_ns()
        self.send(b"q")
        status, *_ = self.receive(b"done", 5)
        self.active = None
        require(status == 0 and not self.diagnostics(), "closing child")
        return monotonic_ns()-start

    def close(self, force=False):
        try:
            if self.active is not None and not force:
                self.leave()
        except BaseException:
            super().close(force=True)
            raise
        super().close(force=force)
