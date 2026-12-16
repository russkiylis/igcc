// A forward declaration can be completed after a pointer has been used.
struct incomplete;
template<class T, int N> struct tag { T *value; };
tag<incomplete, 0> before;
struct incomplete { long n; incomplete *next; void method(int); };
tag<incomplete, 1> after;
tag<incomplete, 2> after_again;
tag<long incomplete::*, 3> member;
tag<void (incomplete::*)(int), 4> method;
union result { incomplete item; long n; };
tag<result, 5> one;
tag<const result, 6> two;

unsigned test(unsigned n)
{
  if (!n || n > 2048) return 0;
  using array = unsigned char[n];
  array a = {};
  array *b = &a;
  struct local { long n; };
  tag<local, 7> v{nullptr};
  return v.value == nullptr ? sizeof *b : 0;
}

int main()
{
  return test(13) == 13 && test(31) == 31 && sizeof(incomplete) >= sizeof(long) ? 0 : 1;
}
