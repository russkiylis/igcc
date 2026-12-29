// SPDX-License-Identifier: GPL-3.0-or-later
// Unit test of exactly the embedded set. Tree labels here do not simulate GCC.
#include <cassert>
#include <climits>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <new>
#include <unordered_set>

struct node { std::uint64_t pad[3]; };
using tree = node *;
enum tree_code { VAR_DECL, PARM_DECL, RESULT_DECL, FIELD_DECL, FUNCTION_DECL,
                 INTEGER_CST, REAL_CST, FIXED_CST, STRING_CST, USING_DECL,
                 PTRMEM_CST, VECTOR_CST, COMPLEX_CST, CALL_EXPR, DECL_EXPR };
template<class P> class hash_set {
  std::unordered_set<P> values;
public:
  bool add (P k) { return !values.insert (k).second; }
  void empty () { values.clear (); }
};
#define XCNEWVEC(T,N) static_cast<T *>(calloc((N),sizeof(T)))
#define XDELETEVEC(p) free (p)
#define gcc_checking_assert(x) assert (x)
[[noreturn]] void xmalloc_failed (size_t) { abort (); }
#include "terminal.inc"
#include "visits.inc"

int main ()
{
  for (int s=VAR_DECL; s<=DECL_EXPR; ++s)
    assert (igcc_terminal_p (static_cast<tree_code>(s)) == (s <= STRING_CST));
  igcc_visit_set a;
  igcc_visit_set b;
  static node nodes[65536];
  std::unordered_set<tree> oracle;
  for (unsigned round = 0; round < 8; ++round)
    {
      a.empty ();
      a.empty ();
      oracle.clear ();
      std::uint32_t x = 0;
      for (int i=0; i<140000; ++i)
        {
          x = x * 1664525U + 1013904223U;
          unsigned j = (round & 1) ? x >> 16 : (x & 65535);
          tree key = &nodes[j];
          assert (a.add (key) == !oracle.insert (key).second);
          assert (a.add (key));
          assert (b.add (&nodes[0]) == !!(round || i));
        }
    }
  for (unsigned n=0; n<64; ++n)
    {
      igcc_visit_set s;
      for (unsigned i=0; i<n; ++i)
        {
          assert (!s.add (&nodes[i * 256]));
          assert (s.add (&nodes[i * 256]));
        }
      s.empty ();
      for (unsigned i=0; i<n; ++i)
        assert (!s.add (&nodes[i * 256]));
    }
  puts ("set exercise passed");
}
