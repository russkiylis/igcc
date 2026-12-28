// SPDX-License-Identifier: GPL-3.0-or-later
// Included in gcc/cp/parser.cc. Single-threaded Linux experiment, one fixed
// translation unit and compiler invocation per parent, no socket or daemon.
extern bool igcc_arm (cpp_reader *, size_t);
extern bool igcc_paused ();
extern bool igcc_reload (cpp_reader *);
extern FILE *asm_out_file;

namespace {
  bool igcc_requested;
  bool igcc_reading_suffix;
  unsigned igcc_option_depth;
  off_t igcc_lex_end;

  off_t
  igcc_diagnostic_position ()
  {
    if (fflush (stderr))
      return -1;
    return lseek (STDERR_FILENO, 0, SEEK_CUR);
  }

  // 125 is a refused experiment, never a successful compilation.
  [[noreturn]] void
  igcc_refuse (const char *reason)
  {
    fprintf (stderr, "igcc-resume: %s\n", reason);
    fflush (stderr);
    _exit (125);
  }

  void
  igcc_begin ()
  {
    const char *arg = getenv ("IGCC_EXPERIMENT_CUT");
    if (!arg)
      return;
    char *end;
    unsigned long cut = strtoul (arg, &end, 10);
    if (!cut || *end || cut > 8388608 || modules_p ()
        || !igcc_arm (parse_in, cut))
      igcc_refuse ("unsupported input or boundary");
    igcc_requested = true;
  }

  void
  igcc_finish_prefix_lex ()
  {
    // GCC runs these pragmas twice. Resetting target flags between the
    // two parts of a push/pop pair can silently change generated code.
    if (igcc_option_depth || current_optimize_pragma || current_target_pragma)
      igcc_refuse ("active option pragma at boundary");
    igcc_lex_end = igcc_diagnostic_position ();
    if (igcc_lex_end < 0)
      igcc_refuse ("need an isolated seekable diagnostic stream");
  }

  // Keep the parent's parser untouched. A request forks a single worker,
  // which retains the prefix of the assembly stream and resumes lexing.
  // The parent never runs GCC finalizers on the incomplete translation unit.
  void
  igcc_checkpoint (cp_parser *parser)
  {
    struct stat st;
    // The harness records prefix diagnostics once and prepends them to
    // each child's diagnostics. The inherited warning count remains live.
    if (errorcount || sorrycount
        || cp_lexer_saving_tokens (parser->lexer)
        || parser->lexer != the_parser->lexer
        || parser->lexer->next_token != parser->lexer->last_token
        || !asm_out_file || asm_out_file == stdout || fflush (nullptr))
      igcc_refuse ("unsafe parser state, prefix errors or invalid assembly stream");
    const bool parser_diagnostics = igcc_diagnostic_position () != igcc_lex_end;
    int fd = fileno (asm_out_file);
    off_t offset = lseek (fd, 0, SEEK_CUR);
    if (offset < 0 || fstat (fd, &st) || !S_ISREG (st.st_mode)
        || st.st_size != offset)
      igcc_refuse ("need a regular assembly output");

    printf ("ready %ld %u %lld\n", long (getpid ()),
            parser->lexer->buffer->length () - 1, (long long) offset);
    if (fflush (stdout))
      _exit (125);
    for (;;)
      {
        char request;
        ssize_t n;
        do
          n = read (STDIN_FILENO, &request, 1);
        while (n < 0 && errno == EINTR);
        if (n == 0 || (n == 1 && request == 'q'))
          _exit (0);
        if (n != 1 || request != 'c')
          igcc_refuse ("unexpected command");

        pid_t pid = fork ();
        if (pid < 0)
          igcc_refuse ("fork failed");
        if (!pid)
          {
            if (ftruncate (fd, offset) || lseek (fd, offset, SEEK_SET) != offset)
              igcc_refuse ("cannot restore assembly offset");
            if (!igcc_reload (parse_in))
              igcc_refuse ("input changed before boundary or unreadable");
            override_libcpp_locations = false;
            igcc_reading_suffix = true;
            off_t before = igcc_diagnostic_position ();
            cp_lexer_new_main (true);
            // Ordinary GCC lexes the suffix BEFORE parsing the prefix.
            // Refuse a reorder instead of relaying a different transcript.
            if (parser_diagnostics
                && (before < 0 || before != igcc_diagnostic_position ()))
              igcc_refuse ("interleaved lexing and parsing diagnostics");
            return;
          }
        int status;
        struct rusage usage = {};
        pid_t got;
        do
          got = wait4 (pid, &status, 0, &usage);
        while (got < 0 && errno == EINTR);
        if (got != pid)
          igcc_refuse ("could not reap child");
        int result = WIFEXITED (status) ? WEXITSTATUS (status)
                                       : 128 + WTERMSIG (status);
        printf ("done %d %ld %ld %ld %ld\n", result, usage.ru_maxrss,
                usage.ru_minflt,
                long (usage.ru_utime.tv_sec * 1000000 + usage.ru_utime.tv_usec),
                long (usage.ru_stime.tv_sec * 1000000 + usage.ru_stime.tv_usec));
        if (fflush (stdout))
          _exit (125);
      }
  }
}

static void
igcc_note_pragma (unsigned int id)
{
  if (igcc_requested && !igcc_reading_suffix && id >= PRAGMA_FIRST_EXTERNAL)
    {
      const char *space, *name;
      c_pp_lookup_pragma (id, &space, &name);
      if (!space || strcmp (space, "GCC"))
        return;
      if (!strcmp (name, "push_options"))
        ++igcc_option_depth;
      if (!strcmp (name, "pop_options"))
        {
          if (!igcc_option_depth)
            igcc_refuse ("unmatched pop_options");
          --igcc_option_depth;
        }
    }
}
