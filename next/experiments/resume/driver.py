# SPDX-License-Identifier: GPL-3.0-or-later
"""Harness for one fixed GCC 16.2 C++ input, in a private experiment directory."""
from dataclasses import dataclass
from hashlib import sha256
import os
from pathlib import Path
import select
import signal
import subprocess
from tempfile import TemporaryFile
from time import monotonic, monotonic_ns

ENV = dict(PATH="/usr/bin:/bin", LC_ALL="C", HOME="/nonexistent", SOURCE_DATE_EPOCH="1735689600",
           IGCC_CACHE="0", IGCC_PIPE="0", CCACHE_DISABLE="1")
TIMEOUT = 240


def require(ok, description):
    if not ok:
        raise ValueError(description)


def digest(data):
    return sha256(data).hexdigest()


def run(cmd, cwd):
    return subprocess.run(cmd, cwd=cwd, env=ENV, stdin=subprocess.DEVNULL,
                          capture_output=True, timeout=TIMEOUT)


def compiler(tool):
    def query(arg):
        proc = run([tool, arg], Path.cwd())
        proc.check_returncode()
        return proc.stdout.decode().strip()

    cc = Path(query("-print-prog-name=cc1plus"))
    require(cc.is_absolute() and cc.is_file() and query("-dumpfullversion") == "16.2.0", "compiler")
    return dict(cc1plus=digest(cc.read_bytes()), target=query("-dumpmachine"))


@dataclass
class Product:
    status: int
    diagnostics: bytes
    obj: bytes | None
    deps: bytes | None
    elapsed: int
    detail: dict

    def signatures(self):
        return dict(status=self.status, stderr=digest(self.diagnostics),
                    obj=digest(self.obj) if self.obj else None,
                    deps=digest(self.deps) if self.deps else None)

    def check(self, other):
        for k in ("status", "diagnostics", "obj", "deps"):
            if getattr(self, k) != getattr(other, k):
                raise ValueError(f"{k} mismatch, {self.signatures()} vs {other.signatures()}\n"
                                 f"{self.diagnostics[-500:]!r} vs {other.diagnostics[-500:]!r}")

    def success(self):
        require(self.status == 0 and self.obj and self.deps,
                f"failed compile ({self.status}): {self.diagnostics[-800:]!r}")
        return self


@dataclass
class Job:
    # Only use an owned scratch directory. Do not pass real build tree paths.
    cwd: Path
    source: Path
    out: Path
    flags: list
    cut: int
    target: str = "sample.o"

    def __post_init__(self):
        self.asm = self.out/"sample.s"
        self.obj = self.out/"sample.o"
        self.dep = self.out/"sample.d"
        require(all(p.is_absolute() for p in (self.cwd, self.source, self.out)), "absolute paths")

    def write(self, source):
        with TemporaryFileName(self.source) as tmp:
            tmp.write_bytes(source)
            # Deterministic __TIMESTAMP__ on the mutable file.
            os.utime(tmp, (1735689600, 1735689600))
            tmp.replace(self.source)

    def command(self, driver, assembly=False):
        return [driver, *self.flags, "-MD", "-MF", self.dep, "-MT", self.target,
                "-S" if assembly else "-c", self.source, "-o", self.asm if assembly else self.obj]

    def reset(self):
        for file in (self.dep, self.obj):
            file.unlink(missing_ok=True)

    def result(self, status, stderr, elapsed, **detail):
        def read(path):
            return path.read_bytes() if path.is_file() else None

        return Product(status, stderr, read(self.obj), read(self.dep), elapsed, detail)

    def direct(self, driver):
        self.reset()
        cmd = self.command(driver)
        start = monotonic_ns()
        proc = run(cmd, self.cwd)
        elapsed = monotonic_ns() - start
        require(not proc.stdout, "compiler wrote unexpected stdout")
        return self.result(proc.returncode, proc.stderr, elapsed)


class TemporaryFileName:
    def __init__(self, destination):
        self.path = destination.with_name(destination.name + ".next")

    def __enter__(self):
        self.path.touch(exist_ok=False)
        return self.path

    def __exit__(self, *exc):
        self.path.unlink(missing_ok=True)


class Parent:
    """Pipe to a single local -S process. No listening endpoint. One child at a time."""

    def __init__(self, job, driver):
        self.job = job
        self.driver = driver
        self.err = None
        self.proc = None
        self.offset = 0

    def diagnostics(self):
        size = os.fstat(self.err.fileno()).st_size
        new = os.pread(self.err.fileno(), size - self.offset, self.offset)
        self.offset = size
        return new

    def receive(self, keyword, fields):
        buf = b""
        end = monotonic() + TIMEOUT
        fd = self.proc.stdout.fileno()
        while not buf.endswith(b"\n"):
            if not select.select([fd], [], [], max(end - monotonic(), 0))[0]:
                raise TimeoutError(f"timeout waiting for {keyword!r}")
            chunk = os.read(fd, 512)
            if not chunk or len(buf) + len(chunk) > 512:
                raise ValueError(f"lost {keyword!r}: {buf[:128]!r} {self.diagnostics()[-800:]!r}")
            buf += chunk
        row = buf.split()
        require(len(row) == fields + 1 and row[0] == keyword, f"unexpected response: {buf[:128]!r}")
        return tuple(map(int, row[1:]))

    def __enter__(self):
        job = self.job
        job.reset()
        self.err = TemporaryFile()
        try:
            command = job.command(self.driver, assembly=True)
            env = dict(ENV, IGCC_EXPERIMENT_CUT=str(job.cut))
            start = monotonic_ns()
            self.proc = subprocess.Popen(command, env=env, cwd=job.cwd, start_new_session=True,
                                         stdin=subprocess.PIPE, stdout=subprocess.PIPE, bufsize=0,
                                         stderr=self.err)
            pid, tokens, offset = self.receive(b"ready", 3)
            self.setup_ns = monotonic_ns() - start
            self.prefix_diagnostics = self.diagnostics()
            require(pid > 0 and tokens > 0 and offset == job.asm.stat().st_size, "checkpoint")
            self.pid = pid
            self.tokens = tokens
            self.asm_offset = offset
            self.rss_kib = self.rss()
            return self
        except BaseException:
            self.close(force=True)
            raise

    def rss(self):
        for line in Path(f"/proc/{self.pid}/status").read_text().splitlines():
            if line.startswith("VmRSS:"):
                return int(line.split()[1])
        raise ValueError("missing resident set size")

    def compile(self):
        job = self.job
        job.reset()
        start = monotonic_ns()
        self.proc.stdin.write(b"c")
        code, rss, faults, user, system = self.receive(b"done", 5)
        split = monotonic_ns()
        asm_stderr = b""
        if not code:
            # Same driver and host default assembler. These fixed inputs have
            # no custom -Wa options. Include this extra process in elapsed.
            proc = run([self.driver, "-c", job.asm, "-o", job.obj], job.cwd)
            code = proc.returncode
            asm_stderr = proc.stderr
            require(not proc.stdout, "assembler output")
        end = monotonic_ns()
        return job.result(code, self.prefix_diagnostics + self.diagnostics() + asm_stderr,
                          end - start, frontend_ns=split - start, assemble_ns=end - split,
                          maxrss_kib=rss, minor_faults=faults, user_us=user, system_us=system)

    def close(self, force=False):
        try:
            if self.proc:
                p = self.proc
                try:
                    if not force:
                        p.stdin.write(b"q")
                        require(p.wait(timeout=10) == 0, "parent exit")
                finally:
                    if p.poll() is None:
                        try:
                            os.killpg(p.pid, signal.SIGKILL)
                        except ProcessLookupError:
                            pass
                        p.wait()
                    p.stdin.close()
                    p.stdout.close()
        finally:
            if self.err:
                self.err.close()

    def __exit__(self, kind, value, tb):
        self.close(force=kind is not None)
