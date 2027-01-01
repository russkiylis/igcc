// SPDX-License-Identifier: GPL-3.0-or-later
// Standalone single-threaded laboratory driver. The children run sequentially.
// Each child owns a private copy of the compiler state and compiles just once.
#include <sys/wait.h>

static void
igcc_batch (int &argc, char **&argv, bool fresh)
{
  int result = 0;
  for (int start = 3; start < argc;)
    {
      int end = start;
      while (end < argc && strcmp (argv[end], "--igcc-next"))
        ++end;
      if (end == start || end == argc - 1)
        _exit (120);
      pid_t pid = fork ();
      if (pid < 0)
        _exit (121);
      if (!pid)
        {
          // Only the child edits the argument vector.
          argv[start - 1] = argv[0];
          argv[end] = nullptr;
          argc = end - start + 1;
          argv += start - 1;
          if (fresh)
            {
              execv (argv[0], argv);
              _exit (122);
            }
          return;
        }

      int status = 0;
      while (waitpid (pid, &status, 0) < 0)
        if (errno != EINTR)
          _exit (123);
      if (!WIFEXITED (status))
        _exit (124);
      result = MAX (result, WEXITSTATUS (status));
      if (fprintf (stdout, "igcc-status %d\n", WEXITSTATUS (status)) < 0
          || fflush (stdout))
        _exit (125);
      start = end + 1;
    }
  _exit (result);
}
