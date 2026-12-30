// SPDX-License-Identifier: GPL-3.0-or-later
// Included in GCC 16.2 libcpp/files.cc. A trace is a hint for an offline
// experiment. It never controls preprocessing or changes a cpp_token.
namespace {
class igcc_region_trace
{
public:
  igcc_region_trace ()
  {
    const char *path = getenv ("IGCC_EXPERIMENT_REGIONS");
    if (path && *path)
      {
        stream = fopen (path, "wx");
        if (stream)
          fputs ("regions 1\n", stream);
      }
  }

  ~igcc_region_trace ()
  {
    if (stream)
      {
        if (!ferror (stream))
          fprintf (stream, "end %lu %lu\n", files, ranges);
        fclose (stream);
      }
  }

  void opened (const _cpp_file *file)
  {
    if (!stream) return;
    // Multiple visits through different include names are still multiple
    // visits to the same inode. The consumer refuses such a candidate.
    fprintf (stream, "f %llu %llu %llu\n",
             (unsigned long long) file->st.st_dev,
             (unsigned long long) file->st.st_ino,
             (unsigned long long) file->st.st_size);
    ++files;
  }

  void skipped (const cpp_buffer *buf, const cpp_token *tok)
  {
    if (!stream || !buf || !buf->file || buf->from_stage3
        || !buf->buf || buf->buf != buf->file->buffer
        || buf->buf != buf->file->buffer_start)
      return;
    const unsigned int n = tok->val.str.len;
    if (n == 0 || n > 18 || buf->cur < buf->buf || buf->cur > buf->rlimit
        || (size_t) (buf->cur - buf->buf) < n)
      return;
    const unsigned char *start = buf->cur - n;
    if (memcmp (start, tok->val.str.text, n) != 0 || start[0] == '0')
      return;
    for (unsigned int i = 0; i < n; ++i)
      if (start[i] < '0' || start[i] > '9')
        return;
    fprintf (stream, "d %llu %llu %llu %u\n",
             (unsigned long long) buf->file->st.st_dev,
             (unsigned long long) buf->file->st.st_ino,
             (unsigned long long) (start - buf->buf), n);
    ++ranges;
  }

private:
  FILE *stream = nullptr;
  unsigned long files = 0, ranges = 0;
};

igcc_region_trace &
igcc_regions ()
{
  static igcc_region_trace log;
  return log;
}
}

void
igcc_skipped_decimal (const cpp_buffer *buf, const cpp_token *tok)
{
  igcc_regions ().skipped (buf, tok);
}
