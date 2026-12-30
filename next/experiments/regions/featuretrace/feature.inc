// SPDX-License-Identifier: GPL-3.0-or-later
// Inside libcpp/files.cc, where the physical file identity is available.
// This experiment never touches NODE_USED, source locations or callback tables.
namespace {
struct igcc_feature_log
{
  FILE *stream = nullptr;
  unsigned long count = 0;

  igcc_feature_log ()
  {
    const char *p = getenv ("IGCC_EXPERIMENT_FEATURES");
    if (p && *p)
      {
        stream = fopen (p, "wx");
        if (stream)
          fputs ("features 1\n", stream);
      }
  }

  ~igcc_feature_log ()
  {
    if (stream)
      {
        if (!ferror (stream))
          fprintf (stream, "end %lu\n", count);
        fclose (stream);
      }
  }
};
}

void
igcc_feature (cpp_reader *pfile, char kind, const cpp_hashnode *node)
{
  const size_t prefix = sizeof ("QT_FEATURE_") - 1;
  if (NODE_LEN (node) <= prefix
      || memcmp (NODE_NAME (node), "QT_FEATURE_", prefix))
    return;

  int saved = errno;
  static igcc_feature_log log;
  if (log.stream)
    {
      const cpp_buffer *buf = pfile->buffer;
      const _cpp_file *file = buf ? buf->file : nullptr;
      fprintf (log.stream, "%c %llu %llu ", kind,
               file ? (unsigned long long) file->st.st_dev : 0ULL,
               file ? (unsigned long long) file->st.st_ino : 0ULL);
      fwrite (NODE_NAME (node), 1, NODE_LEN (node), log.stream);
      fputc ('\n', log.stream);
      ++log.count;
    }
  errno = saved;
}
