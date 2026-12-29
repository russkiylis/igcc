# SPDX-License-Identifier: GPL-3.0-or-later
"""Append private build measurements, keeping the file valid JSON between commands."""
import json


class Progress:
    """Only the last delimiter and the final timing change between completed steps.

    Own neither the descriptor nor the session. The caller opens a new exclusive
    file, appends immutable step records, and supplies close_ns only at shutdown.
    """
    def __init__(self, output):
        self.stream = output
        self.body = None
        self.count = 0
        self.finished = False

    def save(self, report):
        stream = self.stream
        rows = report["steps"]
        if self.finished or len(rows) < self.count:
            raise ValueError("invalid session history")
        # This prefix is small and immutable. No commands, diagnostic text or
        # filenames are passed to the report by the session.
        head = json.dumps({k:v for k,v in report.items() if k not in ("steps","close_ns")},
                          sort_keys=True, ensure_ascii=True)
        if self.body is None:
            if stream.tell() != 0:
                raise ValueError("expected new report")
            stream.write(head[:-1] + (", " if len(head)>2 else "") + '"steps": [\n')
            self.head = head
            self.body = stream.tell()
        if self.head != head:
            raise ValueError("changed session metadata")
        stream.seek(self.body)
        for row in rows[self.count:]:
            if self.count:
                stream.write(",\n")
            stream.write(json.dumps(row, sort_keys=True, ensure_ascii=True))
            self.count += 1
        self.body = stream.tell()
        stream.write("\n]")
        if "close_ns" in report:
            stream.write(', "close_ns": ' + json.dumps(report["close_ns"]))
            self.finished = True
        stream.write("}\n")
        stream.truncate()
        stream.flush()
