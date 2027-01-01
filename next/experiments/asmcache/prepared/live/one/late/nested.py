# SPDX-License-Identifier: GPL-3.0-or-later
"""Two parser checkpoints with identical header boundaries. No UID adjustment or detached worker."""
from dataclasses import replace
from time import monotonic_ns as now

import session as s
from late_source import change
from driver import Parent
from session import live, require, c


def generate(raw):
    body = s.generate(raw).decode()
    marker = "void parse(void *arg,void *) {\n    if (started) return;"
    body = change(body, marker, """static pid_t inspector;
void request();
"""+marker+"""
    if (inspector) {
        if (getpid() == inspector) return;
        check(probe && getppid() == inspector, "late inspector parent");
        if (!early) {
            request();
            early = open_file("result", "wx");
        }
    }""")
    body = change(body, '''    if (probe) request();
    early = open_file(probe ? "result" : "facts", "wx");''',
                  '''    if (probe) inspector = getpid();
    else early = open_file("facts", "wx");''')
    body = change(body, "    pause_before_expansion();", """    check(igcc_parser_pid && getppid() == igcc_parser_pid
          && getpid() != igcc_parser_pid, "late header parent");
    igcc_parser_pid = getpid();
    pause_before_expansion();""")
    return body.encode()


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


def request(parent, source):
    packet = live.packet(source)
    require(parent.proc.stdin.write(packet) == len(packet), "prefix request")


def ready(parent):
    result = live.Parser.observe(parent)
    require(not parent.diagnostics(), "header diagnostics")
    return result


def success(parent):
    code, rss, faults, _, _ = parent.receive(b"done", 5)
    require(code == 0 and rss > 0 and faults >= 0 and not parent.diagnostics(), "header worker failed")
    return rss, faults


class Parser(s.Parser):
    """Hold one lab6 worker at expand. A separate matching lab6 session checks each small change."""
    def __enter__(self):
        start = now()
        super().__enter__()
        self.helper = None
        try:
            prefix = ready(self)
            request(self, self.trial.source)
            pid, tag, offset = self.receive(b"ready", 3)
            checkpoint = now()
            require(pid > 0 and pid != self.pid and tag == 1 and offset == self.job.asm.stat().st_size
                    and not self.diagnostics(), "lost post-IPA worker")
            self.pid, self.tokens, self.asm_offset = pid, tag, offset
            self.rss_kib = self.rss()
            self.setup_ns = checkpoint-start

            directory = self.trial.out/"inspector"
            directory.mkdir(mode=0o700)
            self.helper = Parent(replace(self.inspect, out=directory), self.driver).__enter__()
            actual = ready(self.helper)
            require(all(prefix[k] == actual[k] for k in ("tokens", "hits", "misses", "dirs", "path_bytes")),
                    "different prefix inputs")
            self.extra = dict(header_tokens=prefix["tokens"], header_kib=prefix["parent_kib"],
                              header_ns=prefix["parse_ns"], inspector_kib=actual["parent_kib"],
                              inspector_ns=now()-checkpoint)
            return self
        except BaseException:
            self.close_pair(True)
            raise

    def observe(self):
        return dict(**super().observe(), **self.extra)

    def probe(self):
        self.helper.job.reset()
        request(self.helper, self.trial.source)
        self.inspect_kib, self.inspect_faults = success(self.helper)

    def worker(self, cmd, cwd):
        fresh = (self.trial.out/"events.first").exists()
        result = super().worker(cmd, cwd)
        if not fresh:
            self.metrics.update(inspect_kib=self.inspect_kib, inspect_faults=self.inspect_faults)
        return result

    def close_pair(self, force):
        try:
            if self.helper is not None:
                self.helper.close(force=force)
        finally:
            self.close(force=force)

    def __exit__(self, kind, value, tb):
        done = False
        try:
            if kind is None:
                require(self.proc.stdin.write(b"q") == 1, "failed to release worker")
                success(self)
                done = True
        finally:
            self.close_pair(not done)
