# SPDX-License-Identifier: GPL-3.0-or-later
"""One lab6 header parent for the post-IPA checkpoint and all fresh typed probes."""
import os
import stat
from time import monotonic_ns as now

import nested
import session
from late_source import change
from session import c, live, require


def generate(raw):
    text = session.generate(raw).decode()
    point = "int plugin_is_GPL_compatible;"
    text = change(text, point, point+'\nextern "C" int igcc_late_role_16(int);')
    point = '''    if (probe) request();
    early = open_file(probe ? "result" : "facts", "wx");'''
    text = change(text, point, '''    if (probe || early || igcc_late_role_16(1) != 0)
        return false;''')
    point = "void parse(void *arg,void *) {\n    if (started) return;"
    text = change(text, point, "void request();\n"+point+'''
    const int role = igcc_late_role_16(0);
    if (!role) return;
    check((role == 1 || role == 2) && igcc_parser_pid == getppid(),
          "unexpected header child");
    if (!early) {
        probe = role == 2;
        if (probe) request();
        early = open_file(probe ? "result" : "facts", "wx");
    }
    check(probe == (role == 2), "probe role changed");''')
    point = "    pause_before_expansion();"
    text = change(text, point, '''    check(igcc_late_role_16(0) == 1 && igcc_parser_pid == getppid()
          && igcc_parser_pid != getpid(), "shared header parent");
    igcc_parser_pid = getpid();
    pause_before_expansion();''')
    return text.encode()


def build(work, image, eh_counter, *, bool_calls=False):
    def source():
        raw = c.generate()
        if eh_counter:
            import counter
            raw = counter.generate(raw)
        raw = generate(raw)
        if bool_calls:
            import bool_source
            raw = bool_source.extend(raw)
        return c.pipeline.instrument(raw)
    return live.build(work, image, generator=source, traced=True)


def stamp(path):
    meta = path.lstat()
    require(stat.S_ISREG(meta.st_mode) and meta.st_nlink == 1 and meta.st_uid == os.getuid(),
            "wrong checkpoint file")
    return meta.st_dev, meta.st_ino, meta.st_size, meta.st_mtime_ns, meta.st_ctime_ns


class Parser(session.Parser):
    def __enter__(self):
        start = now()
        super().__enter__()
        try:
            prefix = nested.ready(self)
            self.header_pid = self.pid
            self.guard = tuple(prefix[k] for k in ("dirs", "hits", "misses", "path_bytes"))
            packet = b"a"+live.packet(self.trial.source)[1:]
            require(self.proc.stdin.write(packet) == len(packet), "start primary")
            pid, tag, offset = self.receive(b"ready", 3)
            require(pid > 0 and pid != self.header_pid and tag == 1
                    and offset == self.job.asm.stat().st_size and not self.diagnostics(),
                    "primary checkpoint")
            self.pid, self.tokens, self.asm_offset = pid, tag, offset
            self.rss_kib = self.rss()
            self.setup_ns = now()-start
            self.extra = dict(header_tokens=prefix["tokens"], header_kib=prefix["parent_kib"],
                              header_ns=prefix["parse_ns"])
            return self
        except BaseException:
            self.close(force=True)
            raise

    def observe(self):
        return dict(**super().observe(), **self.extra)

    def verify_header(self):
        require(self.proc.stdin.write(b"w") == 1 and self.receive(b"inputs", 4) == self.guard
                and not self.diagnostics(), "header state drift")

    def probe(self):
        before = stamp(self.job.asm)
        self.verify_header()
        nested.request(self, self.trial.source)
        self.inspect_kib, self.inspect_faults = nested.success(self)
        self.verify_header()
        require(before == stamp(self.job.asm) and not self.job.dep.exists(), "probe touched original output")

    def worker(self, cmd, cwd):
        fresh = (self.trial.out/"events.first").exists()
        result = super().worker(cmd, cwd)
        if not fresh:
            self.metrics.update(inspect_kib=self.inspect_kib, inspect_faults=self.inspect_faults)
        return result

    def __exit__(self, kind, value, tb):
        done = False
        try:
            if kind is None:
                self.verify_header()
                require(self.proc.stdin.write(b"r") == 1, "release primary")
                pid, kib = self.receive(b"retired", 2)
                require(pid == self.pid and kib > 0 and not self.diagnostics(), "primary exit")
                done = True
        finally:
            self.close(force=not done)
