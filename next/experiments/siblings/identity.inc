// SPDX-License-Identifier: GPL-3.0-or-later
// Included in the siblings-only parser. No paths are accepted from a socket.
// The controlling test supplies a single ASCII basename via a private pipe.
static off_t igcc_initial_asm;
static bool igcc_prefix_messages;

static void
igcc_read_name (char *name)
{
  unsigned char size;
  if (read (STDIN_FILENO, &size, 1) != 1 || size <= 4)
    igcc_refuse ("bad sibling length");
  for (unsigned i = 0; i < size; ++i)
    {
      if (read (STDIN_FILENO, &name[i], 1) != 1)
        igcc_refuse ("incomplete sibling name");
      unsigned char c = name[i];
      if (!(ISALNUM (c) || c == '-' || c == '_' || (c == '.' && i)))
        igcc_refuse ("unsafe sibling name");
    }
  char command;
  if (read (STDIN_FILENO, &command, 1) != 1 || command != 'c')
    igcc_refuse ("missing compile request");
  name[size] = 0;
  if (strcmp (name + size - 4, ".cpp"))
    igcc_refuse ("expected a C++ filename");
}

static void
igcc_select_sibling (const char *base, int fd, off_t offset)
{
  if (!igcc_single_include () || igcc_prefix_messages)
    igcc_refuse ("siblings require one literal include and no prefix diagnostics");
  if (write_symbols != NO_DEBUG || flag_verbose_asm || flag_record_gcc_switches
      || offset != igcc_initial_asm || !main_input_filename
      || main_input_filename[0] != '/' || flag_syntax_only)
    igcc_refuse ("unsupported assembly or file state");
  const char *old = main_input_filename;
  size_t prefix = lbasename (old) - old;
  char *path = XNEWVEC (char, prefix + strlen (base) + 1);
  memcpy (path, old, prefix);
  strcpy (path + prefix, base);
  if (!igcc_sibling (parse_in, old, path))
    igcc_refuse ("cannot switch input or prefix used __BASE_FILE__");
  main_input_filename = path;
  main_input_basename = path + prefix;
  main_input_baselength = strlen (base) - 4;
  DECL_NAME (DECL_CONTEXT (global_namespace)) = get_identifier (path);

  // The original .file directive contains the parent's basename. Regenerate
  // it via the normal target hook, never patch generated assembly or ELF.
  if (ftruncate (fd, 0) || lseek (fd, 0, SEEK_SET) != 0)
    igcc_refuse ("cannot reset assembly output");
  targetm.asm_out.file_start ();
}
