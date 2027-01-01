# SPDX-License-Identifier: GPL-3.0-or-later
"""Start the second saved parser while the first worker is still processing C++ and IPA."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from time import monotonic_ns as now

import nested
import session
from session import require


class Parser(nested.Parser):
    def inspector(self):
        begin = now()
        directory = self.trial.out/"inspector"
        directory.mkdir(mode=0o700)
        self.helper = nested.Parent(replace(self.inspect, out=directory), self.driver).__enter__()
        actual = nested.ready(self.helper)
        return begin, now(), actual

    def __enter__(self):
        start = now()
        # Only the first (header) checkpoint. Starting the helper is the
        # difference from the sequential nested.Parser.__enter__ protocol.
        session.Parser.__enter__(self)
        self.helper = None
        try:
            prefix = nested.ready(self)
            nested.request(self, self.trial.source)
            with ThreadPoolExecutor(max_workers=1) as pool:
                helper = pool.submit(self.inspector)
                pid, tag, offset = self.receive(b"ready", 3)
                checkpoint = now()
                require(pid > 0 and pid != self.pid and tag == 1 and offset == self.job.asm.stat().st_size
                        and not self.diagnostics(), "lost post-IPA worker")
                begin, end, actual = helper.result()
            require(all(prefix[k] == actual[k] for k in ("tokens", "hits", "misses", "dirs", "path_bytes")),
                    "different prefix inputs")
            self.pid, self.tokens, self.asm_offset = pid, tag, offset
            self.rss_kib = self.rss()
            self.setup_ns = checkpoint-start
            self.extra = dict(header_tokens=prefix["tokens"], header_kib=prefix["parent_kib"],
                              header_ns=prefix["parse_ns"], inspector_kib=actual["parent_kib"],
                              inspector_ns=end-begin, inspector_overlap_ns=max(0, min(end, checkpoint)-begin))
            return self
        except BaseException:
            self.close_pair(True)
            raise
