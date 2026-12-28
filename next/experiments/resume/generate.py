#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Generate the two replacement units against the checked 0.5.0~exp2 tree."""
from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path

HERE = Path(__file__).resolve().parent
SOURCE = {
    "gcc/cp/parser.cc": "ceafcd2ad836728eff4861eae016710dfefe8d83ec6539c47309d9b22871eb7e",
    "libcpp/lex.cc": "aff3d5604a17fdb8d18740a5fc7fc2edaf9c84e60f13086d2fe64d9a33f63190",
}


def change(text, old, new):
    if text.count(old) != 1:
        raise ValueError(f"unexpected context near {old!r}")
    return text.replace(old, new)


def before(text, marker, code):
    return change(text, marker, code + marker)


def libcpp(text):
    text = before(text, "/* Returns true if a fresh line has been loaded.  */",
                  (HERE/"boundary.inc").read_text() + "\n")
    text = before(text, "\t  _cpp_clean_line (pfile);\n\t  return true;",
                  "\t  if (!lexing_raw_string && igcc_main && igcc_at_boundary (pfile, buffer))\n"
                  "\t    return false;\n")
    return change(text, "/* Now pop the buffer that _cpp_get_fresh_line did not.  */\n"
                  "\t      _cpp_pop_buffer (pfile);",
                  "/* A checkpoint must not leave the main file.  */\n"
                  "\t      if (!igcc_pending)\n\t\t_cpp_pop_buffer (pfile);")


def frontend(text):
    text = change(text, "static cp_lexer *cp_lexer_new_main\n  (void);",
                  "static cp_lexer *cp_lexer_new_main\n  (bool resume = false);")
    text = before(text, "/* Handle early pragmas such as #pragma GCC diagnostic, which needs to be done",
                  "static void igcc_note_pragma (unsigned int);\n\n")
    text = before(text, "  if (id >= PRAGMA_FIRST_EXTERNAL)\n    c_invoke_early_pragma_handler (id);",
                  "  igcc_note_pragma (id);\n")
    text = before(text, "  c_reset_target_pragmas ();",
                  "  if (!resume && igcc_requested)\n    igcc_finish_prefix_lex ();\n")
    text = before(text, "/* Create a new main C++ lexer, the lexer that gets tokens from the",
                  (HERE/"session.inc").read_text() + "\n")
    text = change(text, "cp_lexer_new_main (void)\n{", "cp_lexer_new_main (bool resume)\n{")
    text = change(text, """  cp_parser_initial_pragma (&token);
  c_common_no_more_pch ();

  cp_lexer *lexer = cp_lexer_alloc ();
  /* Put the first token in the buffer.  */
  cp_token *tok = lexer->buffer->quick_push (token);""",
                  """  unsigned start = 0;
  cp_lexer *lexer;
  cp_token *tok;
  if (resume)
    {
      lexer = the_parser->lexer;
      start = lexer->buffer->length () - 1;
      tok = lexer->last_token;
      *tok = token;
      lexer->next_token = lexer->last_token = nullptr;
    }
  else
    {
      cp_parser_initial_pragma (&token);
      c_common_no_more_pch ();
      lexer = cp_lexer_alloc ();
      tok = lexer->buffer->quick_push (token);
    }""")
    text = change(text, "  gcc_assert (!the_parser);\n  the_parser = cp_parser_new (lexer);",
                  """  if (!resume)
    {
      gcc_assert (!the_parser);
      the_parser = cp_parser_new (lexer);
    }""")
    # No reallocating an already parsed token array.  Some positions are
    # raw pointers. Reserve before parsing and decline a too-large suffix.
    text = before(text, "      tok = vec_safe_push (lexer->buffer, cp_token ());\n"
                  "      cp_lexer_get_preprocessor_token (C_LEX_STRING_NO_JOIN, tok);\n    }\n\n  XDELETEVEC (raw_data_buf);",
                  "      if (resume && !vec_safe_space (lexer->buffer, 1))\n"
                  '        igcc_refuse ("suffix token limit");\n')
    text = change(text, """  lexer->next_token = lexer->buffer->address ();
  lexer->last_token = lexer->next_token
                      + lexer->buffer->length ()
\t\t      - 1;""",
                  """  if (!resume && igcc_requested)
    {
      if (!igcc_paused () || lexer->buffer->length () <= 1)
        igcc_refuse ("did not reach a nonempty prefix");
      vec_safe_reserve_exact (lexer->buffer, 131072);
      tok = lexer->buffer->address () + lexer->buffer->length () - 1;
    }
  lexer->next_token = lexer->buffer->address () + start;
  lexer->last_token = tok;""")
    text = change(text, "      if (token->type == CPP_EOF)\n\tbreak;\n\n      if (modules_p ())",
                  """      if (token->type == CPP_EOF)
        {
          if (!igcc_requested || !igcc_paused ())
            break;
          igcc_checkpoint (parser);
          continue;
        }

      if (modules_p ())""")
    return before(text, "  cp_lexer_new_main ();\n\n  cp_parser_translation_unit (the_parser);",
                  "  igcc_begin ();\n")


def generate(source, output, mode):
    result = {}
    for path, expected in SOURCE.items():
        data = (source/path).read_bytes()
        if sha256(data).hexdigest() != expected:
            raise ValueError(f"unexpected source {path}")
        text = data.decode()
        if mode == "resume":
            text = (libcpp if path.startswith("libcpp/") else frontend)(text)
        result[Path(path).name] = text
    for name, text in result.items():
        with (output/name).open("x") as f:
            f.write(text)


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("mode", choices=("control", "resume"))
    cli.add_argument("source", type=Path)
    cli.add_argument("output", type=Path)
    args = cli.parse_args()
    generate(args.source, args.output, args.mode)
