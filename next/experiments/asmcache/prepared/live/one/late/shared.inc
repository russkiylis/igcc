// SPDX-License-Identifier: GPL-3.0-or-later
// Relay one post-IPA worker's replies. The header parent is also the only
// origin of all typed probes. Only one request can be in flight at a time.
struct igcc_shared_header
{
  pid_t child;
  int commands[2], replies[2];
  bool recorded, inspected, retired;

  void open_channels ()
  {
    if (child || retired || pipe (commands) || pipe (replies))
      igcc_refuse ("cannot open private channels");
    for (int i = 0; i < 2; ++i)
      if (commands[i] < 3 || replies[i] < 3)
        igcc_refuse ("missing standard descriptor");
  }

  void start_child ()
  {
    if (dup2 (commands[0], STDIN_FILENO) != STDIN_FILENO
        || dup2 (replies[1], STDOUT_FILENO) != STDOUT_FILENO
        || close (commands[0]) || close (commands[1])
        || close (replies[0]) || close (replies[1]))
      igcc_refuse ("checkpoint relay");
    igcc_late_role = 1;
  }

  void start_probe (int fd)
  {
    // igcc_select_sibling regenerates the file-start directive. The
    // ordinary assembly descriptor must remain owned by the IPA worker.
    if (!child || !recorded || inspected || fd <= 2
        || close (commands[1]) || close (replies[0]))
      igcc_refuse ("invalid probe");
#ifdef __linux__
    int copy = memfd_create ("igcc-inspect.s", MFD_CLOEXEC);
    if (copy < 3 || copy == fd || dup2 (copy, fd) != fd || close (copy))
      igcc_refuse ("cannot isolate probe assembly");
#else
    FILE *scratch = tmpfile ();
    if (!scratch || fileno (scratch) < 3 || fileno (scratch) == fd
        || dup2 (fileno (scratch), fd) != fd || fclose (scratch))
      igcc_refuse ("cannot isolate probe assembly");
#endif
    igcc_late_role = 2;
  }

  void forward (const char *keyword)
  {
    // No diagnostic or arbitrary text is forwarded to the protocol.
    char line[128];
    unsigned n = 0, fields = 0, digits = 0;
    const unsigned length = strlen (keyword);
    for (;;)
      {
        char c;
        ssize_t got;
        do
          got = read (replies[0], &c, 1);
        while (got < 0 && errno == EINTR);
        if (got != 1 || n >= sizeof line)
          igcc_refuse ("missing checkpoint reply");
        line[n++] = c;
        if (n <= length)
          {
            if (c != keyword[n-1])
              igcc_refuse ("wrong checkpoint reply");
          }
        else if (c == ' ')
          {
            if ((fields && !digits) || (!fields && n != length + 1)
                || ++fields > 3)
              igcc_refuse ("invalid checkpoint fields");
            digits = 0;
          }
        else if (c == '\n')
          {
            if (fields != 3 || !digits)
              igcc_refuse ("incomplete checkpoint reply");
            break;
          }
        else if (c < '0' || c > '9' || !fields || ++digits > 19)
          igcc_refuse ("invalid checkpoint number");
      }
    if (fwrite (line, 1, n, stdout) != n || fflush (stdout))
      igcc_refuse ("cannot forward checkpoint reply");
  }

  void adopt (pid_t pid)
  {
    if (child || pid <= 0 || close (commands[0]) || close (replies[1]))
      igcc_refuse ("bad checkpoint process");
    child = pid;
    forward ("ready");
  }

  void resume (char mode)
  {
    if (!child || (recorded ? (!inspected || mode != 'e') : mode != 'b'))
      igcc_refuse ("unchecked replay");
    ssize_t sent;
    do
      sent = write (commands[1], &mode, 1);
    while (sent < 0 && errno == EINTR);
    if (sent != 1)
      igcc_refuse ("lost checkpoint");
    forward ("done");
    recorded = true;
    inspected = false;
  }

  void retire ()
  {
    if (!child || !recorded || close (commands[1]))
      igcc_refuse ("missing recorded worker");
    int status = 0;
    struct rusage usage = {};
    pid_t pid;
    do
      pid = wait4 (child, &status, 0, &usage);
    while (pid < 0 && errno == EINTR);
    char extra;
    if (pid != child || !WIFEXITED (status) || WEXITSTATUS (status)
        || read (replies[0], &extra, 1) != 0 || close (replies[0])
        || printf ("retired %ld %ld\n", long (pid), usage.ru_maxrss) <= 0
        || fflush (stdout))
      igcc_refuse ("checkpoint shutdown");
    child = 0;
    retired = true;
  }
};
