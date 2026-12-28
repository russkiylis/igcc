// SPDX-License-Identifier: GPL-3.0-or-later
// In libcpp/files.cc. Track the search, including misses. A final .d file
// alone cannot tell us that a higher-priority header has since appeared.
// Research build for Linux, one translation unit per process, stable mounts
// and toolchain, no file changes during a single compilation.
namespace {
enum igcc_kind { igcc_directory, igcc_header, igcc_pch };

struct igcc_input
{
  igcc_input *next;
  const char *path;
  struct stat state;
  igcc_kind kind;
  int error;
};

static igcc_input *igcc_inputs;
static unsigned igcc_dirs, igcc_hits, igcc_misses, igcc_bytes;
static bool igcc_unsupported;
static bool igcc_recording = getenv ("IGCC_EXPERIMENT_CUT") != nullptr;

static bool
igcc_matches (const igcc_input *record)
{
  struct stat st;
  if (stat (record->path, &st) != 0)
    return record->error && errno == record->error;
  if (record->error)
    return false;
  const struct stat &old = record->state;
  if (st.st_dev != old.st_dev || st.st_ino != old.st_ino
      || st.st_mode != old.st_mode || st.st_uid != old.st_uid
      || st.st_gid != old.st_gid)
    return false;
  // Saving a .cpp beside a header often changes the directory timestamp.
  // Individual positive and negative lookups below it are checked separately.
  return record->kind == igcc_directory
    || (st.st_size == old.st_size
        && st.st_mtim.tv_sec == old.st_mtim.tv_sec
        && st.st_mtim.tv_nsec == old.st_mtim.tv_nsec
        && st.st_ctim.tv_sec == old.st_ctim.tv_sec
        && st.st_ctim.tv_nsec == old.st_ctim.tv_nsec);
}

static void
igcc_observe (const char *path, igcc_kind kind)
{
  if (!igcc_recording || igcc_unsupported)
    return;
  size_t n = strlen (path) + 1;
  if (n > (8u << 20) - igcc_bytes
      || igcc_hits + igcc_misses + igcc_dirs >= 65536)
    {
      igcc_unsupported = true;
      return;
    }
  int saved = errno;
  igcc_input *rec = XNEW (igcc_input);
  rec->next = igcc_inputs;
  rec->path = xstrdup (path);
  rec->kind = kind;
  rec->error = 0;
  if (stat (path, &rec->state) != 0)
    {
      rec->error = errno;
      if (errno != ENOENT && errno != ENOTDIR)
        igcc_unsupported = true;
      ++igcc_misses;
    }
  else if (kind == igcc_directory && S_ISDIR (rec->state.st_mode))
    ++igcc_dirs;
  else if (kind == igcc_header && S_ISREG (rec->state.st_mode))
    ++igcc_hits;
  else
    igcc_unsupported = true;
  igcc_inputs = rec;
  igcc_bytes += n;
  errno = saved;
}
}

// Called even for user-supplied directories which GCC is about to discard.
void
igcc_watch_directory (const char *path)
{
  igcc_observe (path, igcc_directory);
}

bool
igcc_inputs_unchanged ()
{
  int saved = errno;
  bool ok = !igcc_unsupported;
  for (igcc_input *p = igcc_inputs; ok && p; p = p->next)
    ok = igcc_matches (p);
  errno = saved;
  return ok;
}

bool
igcc_seal_inputs ()
{
  igcc_recording = false;
  return igcc_dirs && igcc_hits && igcc_inputs_unchanged ();
}

void
igcc_describe_inputs ()
{
  printf ("inputs %u %u %u %u\n", igcc_dirs, igcc_hits, igcc_misses,
          igcc_bytes);
}
