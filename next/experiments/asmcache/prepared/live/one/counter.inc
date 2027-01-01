// SPDX-License-Identifier: GPL-3.0-or-later
// Private GNU 16.2 probe. The only operation on a skipped function is a
// bounded advance from the exact previously observed DWARF call site base.
extern "C" __attribute__ ((visibility ("default"), used, noinline))
int
igcc_eh_counter_16 (int expected, unsigned int count)
{
  if (!cfun || !current_function_decl || optimize || call_site_base < 0
      || targetm_common.except_unwind_info (&global_options) != UI_DWARF2)
    return -1;
  if (expected == -1)
    return count ? -1 : call_site_base;
  if (expected != call_site_base || count >= (1u << 20)
      || count > (unsigned int) (INT_MAX - call_site_base))
    return -1;
  call_site_base += count;
  return call_site_base;
}
