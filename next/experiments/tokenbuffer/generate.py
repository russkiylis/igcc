#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Grow only the main C++ lexer buffer past intermediate GC size classes."""
from argparse import ArgumentParser
from difflib import unified_diff
from hashlib import sha256
from pathlib import Path

UNIT = "gcc/cp/parser.cc"
PIN = "ceafcd2ad836728eff4861eae016710dfefe8d83ec6539c47309d9b22871eb7e"
PUSH = "      tok = vec_safe_push (lexer->buffer, cp_token ());"
NEXT = "      cp_lexer_get_preprocessor_token (C_LEX_STRING_NO_JOIN, tok);"
STEP = """      /* Keep the initial allocation and the normal large-buffer policy.
         At intermediate sizes skip one GC allocation and its full copy.
         This main lexer already has a non-null buffer and its first token.  */
      if (!lexer->buffer->space (1))
        {
          unsigned n = lexer->buffer->length ();
          vec_safe_reserve (lexer->buffer,
                            n >= 16 * 1024 && n < 512 * 1024 ? 2 * n : 1);
        }
      tok = lexer->buffer->quick_push (cp_token ());"""


def render(data, baseline=False, filename=None):
    if sha256(data).hexdigest() != PIN:
        raise ValueError("expected pristine GNU GCC 16.2 gcc/cp/parser.cc")
    text = data.decode()
    if not baseline:
        start = text.index("cp_lexer_new_main (void)\n{")
        end = text.index("  XDELETEVEC (raw_data_buf);", start)
        if text[start:end].count(PUSH + "\n" + NEXT) != 1:
            raise ValueError("unexpected main lexer append")
        pos = text.index(PUSH, start, end)
        line = text.count("\n", 0, pos) + 2
        reset = f"\n#line {line}" if filename else ""
        text = text[:pos] + STEP + reset + text[pos + len(PUSH):]
    return f'#line 1 "{filename}"\n' + text if filename else text


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--base", action="store_true")
    parser.add_argument("--diff", action="store_true")
    args = parser.parse_args()
    path = args.source / UNIT
    data = path.read_bytes()
    result = render(data, args.base, None if args.diff else path)
    if args.diff:
        result = "".join(unified_diff(data.decode().splitlines(True), result.splitlines(True),
                                      "a/" + UNIT, "b/" + UNIT))
    with args.output.open("xb") as f:
        f.write(result.encode())
