# SPDX-License-Identifier: GPL-3.0-or-later
"""Only ignore short, strictly printable copyright lines in the grouping key."""

MARK=b"// Copyright (C) "


def normalized(banner):
    def line(s):
        if (len(MARK)<len(s)<100 and s.startswith(MARK) and not s.endswith(b" ") and
                all(32<=c<=126 and c not in (63,92) for c in s)):
            return b"\x01"
        return s
    return b"\n".join(map(line,banner.split(b"\n")))
