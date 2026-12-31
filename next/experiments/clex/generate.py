#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Generate a private two-object C++ lexer trial, including an unchanged control entry."""
from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path

LEXER = "gcc/c-family/c-lex.cc"
PARSER = "gcc/cp/parser.cc"
TOKENS = "libcpp/include/cpplib.h"
PINS = {
    LEXER: "32f099226e7b5a684f65c5d0e9628b010a9d441d97b077b6be6aee7c64affb35",
    PARSER: "ceafcd2ad836728eff4861eae016710dfefe8d83ec6539c47309d9b22871eb7e",
    TOKENS: "f5730bda92674f1f8b1d21b445c311219e7492bd8be4ff84f6da66e6974dfdaf",
}
PROTOTYPE = """enum cpp_ttype c_lex_resume_token (tree *, location_t *, unsigned char *,
                                   int, const cpp_token *);
"""


def line(source, pos):
    return "#line " + str(source.count("\n", 0, pos) + 1) + "\n"


def lexer(source):
    # Keep c_lex_with_flags intact.  Only the enabled path needs a continuation
    # for a token that was already read.  Do not rewind the macro stream.
    start = source.index("enum cpp_ttype\nc_lex_with_flags")
    body = source.index("  const cpp_token *tok;", start)
    retry = source.index(" retry:", body)
    stop = source.index("\n}", retry) + 2
    entry = source[start:body].replace("c_lex_with_flags", "c_lex_resume_token")
    entry = entry.replace("int lex_flags)", "int lex_flags, const cpp_token *first)")
    resume = """  tok = first;
  type = tok->type;
  goto retry_after_at;
"""
    return (source + "\n" + PROTOTYPE + line(source, start) + entry + source[body:retry]
            + resume + line(source, retry) + source[retry:stop] + "\n")


def parser(source):
    # Extract a shared finalizer.  Both paths must see the same static
    # is_extern_c and run keyword warnings before fetching another token.
    start = source.index("static void\ncp_lexer_get_preprocessor_token (unsigned flags")
    fetch = source.index("  token->type\n", start)
    finish = source.index("  token->keyword = RID_MAX;", fetch)
    wrapper = """static void
cp_lexer_get_preprocessor_token (unsigned flags, cp_token *token)
{
"""
    split = """  cp_lexer_finish_token (token);
}

static inline void
cp_lexer_finish_token (cp_token *token)
{
  static int is_extern_c = 0;

"""
    source = (source[:start] + wrapper + line(source, fetch) + source[fetch:finish]
              + split + line(source, finish) + source[finish:])
    start = source.index("static cp_lexer *\ncp_lexer_new_main (void)")
    remaining = source.index("  /* Get the remaining tokens from the preprocessor.  */", start)
    call = source.index("      cp_lexer_get_preprocessor_token (C_LEX_STRING_NO_JOIN, tok);", remaining)
    end = source.index("\n", call) + 1
    return (source[:start] + PROTOTYPE + TRY_TOKEN + line(source, start) + source[start:remaining]
            + SELECT + line(source, remaining) + source[remaining:call] + LOOP
            + line(source, end) + source[end:])


# The token enum is pinned because punctuation occupies two disjoint ranges.
# The first PCH-capable read and all preprocessing-only callers stay unchanged.
TRY_TOKEN = """static inline void cp_lexer_finish_token (cp_token *);

static inline bool
cp_lexer_try_token (cp_token *token)
{
  const cpp_token *first;
  do
    first = cpp_get_token_with_location (parse_in, &token->location);
  while (first->type == CPP_PADDING);
  enum cpp_ttype code = first->type;
  bool ordinary = true;
  if (code == CPP_NAME)
    token->u.value = HT_IDENT_TO_GCC_IDENT (HT_NODE (first->val.node.node));
  else if (code < CPP_HASH || (code > CPP_PASTE && code < CPP_ATSIGN))
    token->u.value = NULL_TREE;
  else
    ordinary = false;
  if (ordinary)
    {
      token->type = code;
      token->flags = first->flags;
    }
  else
    token->type = c_lex_resume_token (&token->u.value, &token->location, &token->flags,
                                      C_LEX_STRING_NO_JOIN, first);
  cp_lexer_finish_token (token);
  return ordinary && code != CPP_EOF;
}

"""
SELECT = """  const char *mode = getenv ("IGCC_TEST_CLEX");
  bool enable = mode && mode[0] == '1';
  if (mode)
    fprintf (stderr, "igcc-clex-mode=%d\\n", enable ? 1 : 0);
  bool batch = enable && !filter && !flag_preprocess_only && !g_timer
               && !modules_p () && !c_dialect_objc ();
"""
LOOP = """      if (batch && !raw_data_tokens)
        {
          while (cp_lexer_try_token (tok) && lexer->buffer->space (1))
            tok = lexer->buffer->quick_push (cp_token ());
        }
      else
        cp_lexer_get_preprocessor_token (C_LEX_STRING_NO_JOIN, tok);
"""


def render(root, base=False):
    outputs = {}
    for unit, pin in PINS.items():
        data = (root / unit).read_bytes()
        if sha256(data).hexdigest() != pin:
            raise ValueError(f"expected GCC 16.2 input {unit}")
        if unit != TOKENS:
            source = data.decode()
            if not base:
                source = (lexer if unit == LEXER else parser)(source)
            outputs[unit] = f'#line 1 "{root / unit}"\n' + source
    return outputs


if __name__ == "__main__":
    args = ArgumentParser(description=__doc__)
    args.add_argument("source", type=Path)
    args.add_argument("output", type=Path)
    args.add_argument("--base", action="store_true")
    options = args.parse_args()
    if options.output.name != "parser.cc":
        args.error("expected a private parser.cc output")
    results = render(options.source, options.base)
    for path in results:
        with options.output.with_name(Path(path).name).open("x") as out:
            out.write(results[path])
