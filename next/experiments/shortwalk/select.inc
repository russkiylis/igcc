// SPDX-License-Identifier: GPL-3.0-or-later
extern const bool igcc_shortwalk_enabled = [] {
  const char *s = getenv ("IGCC_TEST_SHORTWALK");
  if (!s)
    return false;
  if (strcmp (s, "0") && strcmp (s, "1"))
    abort ();
  fprintf (stderr, "igcc-shortwalk-mode=%c\n", *s);
  return *s == '1';
} ();
