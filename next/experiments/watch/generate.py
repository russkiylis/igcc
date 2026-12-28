#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Add a checked include-search history to the single-source checkpoint in lab1."""
from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]/"lab"))
import compiler

INCPATH = "7929b14f494ae8a1aa39f0077604e4e36a962aeae1e1ff675665310d2a4d701d"
before = compiler.before
change = compiler.change


def observe(src):
    src = before(src, "static bool open_file (_cpp_file *file);", (HERE/"inputs.inc").read_text()+"\n")
    src = before(src, "  if (CPP_OPTION (pfile, remap) && (path = remap_filename (pfile, file)))",
                 """  if (igcc_recording && (CPP_OPTION (pfile, remap) || file->dir->construct))
    igcc_unsupported = true;
""")
    src = before(src, "      if ((file->path = func (pfile, header, &file->dir)) != NULL)",
                 """      if (igcc_recording)
        igcc_unsupported = true;
""")
    # The main input has a separate prefix comparison. Save the original
    # spelling before maybe_shorter_path can canonicalize a system header.
    src = before(src, "      /* We try to canonicalize system headers.", """      if (pfile->main_file && igcc_recording)
        igcc_observe (path, igcc_header);

""")
    src = before(src, "  if (stat (pchname, &st) == 0)", """  if (pfile->main_file)
    igcc_observe (pchname, igcc_pch);
""")
    # The explicit, no-search main-file lookup in igcc_sibling is not a
    # dependency. We reread that input and validate its prefix on each edit.
    # Keep the old/new private headers and any other lookups of this path.
    main = "  _cpp_file *next = _cpp_find_file (r, to, &r->no_search_path, 0, _cpp_FFK_NORMAL, where);"
    src = change(src, main, """  bool recording = igcc_recording;
  igcc_recording = false;
""" + main + """
  igcc_recording = recording;""")
    return src + """
void
igcc_extend_inputs ()
{
  igcc_recording = true;
}
"""


def lexer(src):
    src = before(src, "static void\nigcc_release_source ()",
                 "static char *igcc_first_source;\nstatic bool igcc_hook_installed;\n\n")
    src = before(src, "  free (igcc_replacement);", "  free (igcc_first_source);\n")
    src = change(src, "if (!outer || atexit (igcc_release_source))",
                 "if (!outer || (!igcc_hook_installed && atexit (igcc_release_source)))")
    src = before(src, "  igcc_replacement = src.to_free;", "  igcc_hook_installed = true;\n")
    return src+"\n"+(HERE/"deeper.inc").read_text()


def parser(src):
    src = before(src, "extern bool igcc_arm (cpp_reader *, size_t);",
                 """extern bool igcc_arm_deeper (cpp_reader *, size_t);
extern void igcc_extend_inputs ();
extern bool igcc_seal_inputs ();
extern bool igcc_inputs_unchanged ();
extern void igcc_describe_inputs ();
""")
    src = before(src, '    printf ("ready %ld %u %lld\\n",', """    if (!igcc_seal_inputs ())
      igcc_refuse ("unsupported or changing include search");

""")
    src = before(src, "        if (n != 1 || (request != 's'", """        if (n == 1 && request == 'w')
          {
            igcc_describe_inputs ();
            if (fflush (stdout))
              _exit (125);
            continue;
          }
""")
    # Fail in the child before re-entering the parser. The controller
    # discards the parent and starts from the changed headers on this input.
    src = before(src, "            if (request == 's')", """            if (!igcc_inputs_unchanged ())
              igcc_refuse ("include search changed");
""")
    src = before(src, "static void\nigcc_read_name (char *name)", (HERE/"request.inc").read_text()+"\n")
    src = before(src, "        if (n != 1 || (request != 's'", """        const bool promote = n == 1 && request == 'p';
        if (promote)
          {
            if (!igcc_inside_header)
              igcc_refuse ("expected one private header");
            request = 's';
          }
        if (n == 1 && request == 's' && igcc_deep)
          igcc_refuse ("expected a body edit");
""")
    src = before(src, "  bool igcc_reading_suffix;", "  bool igcc_deep;\n")
    src = before(src, "        pid_t pid = fork ();",
                 "        unsigned cut = promote ? igcc_read_cut () : 0;\n")
    src = before(src, "            if (request == 's')",
                 "            if (promote)\n              igcc_extend_inputs ();\n")
    src = change(src, "            igcc_reading_suffix = true;", """            if (promote && !igcc_arm_deeper (parse_in, cut))
              igcc_refuse ("unusable second boundary");
            if (promote)
              igcc_deep = true;
            igcc_reading_suffix = !promote;""")
    src = before(src, "            // Ordinary GCC lexes the suffix", """            if (promote && !igcc_paused ())
              igcc_refuse ("missed second boundary");
""")
    src = change(src, "  if (!resume && igcc_requested)\n    igcc_finish_prefix_lex ();",
                 "  if (igcc_requested && (!resume || !igcc_reading_suffix))\n"
                 "    igcc_finish_prefix_lex ();")
    return src


def generate(source, output):
    path = source/"gcc/incpath.cc"
    if sha256(path.read_bytes()).hexdigest() != INCPATH:
        raise ValueError("expected GCC 16.2.0 incpath.cc")
    inc = before(path.read_text(), "      if (HOST_STAT_FOR_64BIT_INODES (cur->name, &st))",
                 """      extern void igcc_watch_directory (const char *);
      igcc_watch_directory (cur->name);
""")
    with TemporaryDirectory() as scratch:
        stage = Path(scratch)
        compiler.generate(source, stage)
        units = {p.name: p.read_text() for p in stage.glob("*.cc")}
        units["files.cc"] = observe(units["files.cc"])
        units["lex.cc"] = lexer(units["lex.cc"])
        units["incpath.cc"] = inc
        units["parser.cc"] = parser(units["parser.cc"])
        for name, body in sorted(units.items()):
            with (output/name).open("x") as f:
                f.write(body)


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("source", type=Path)
    cli.add_argument("out", type=Path)
    args = cli.parse_args()
    generate(args.source, args.out)
