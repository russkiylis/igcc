// SPDX-License-Identifier: GPL-3.0-or-later
// Read exactly one network-order byte offset from the private stdin pipe.
// No second level of promotion. Only a sequence of 'c' requests can follow.
static unsigned
igcc_read_cut ()
{
  unsigned cut = 0;
  for (unsigned i = 0; i < 4; ++i)
    {
      unsigned char v;
      if (read (STDIN_FILENO, &v, 1) != 1)
        igcc_refuse ("missing second offset");
      cut = (cut << 8) | v;
    }
  if (!cut || cut >= 8388608)
    igcc_refuse ("unsupported second offset");
  return cut;
}
