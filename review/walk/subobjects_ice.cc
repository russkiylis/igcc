// Compile this body both as the primary input and as a user header.
namespace { struct L {}; enum class E : unsigned { item }; }
struct __attribute__((visibility("hidden"))) H {};

template<class> using Drop = int;
template<class T> using Fn = Drop<L>(T const *const *volatile &) noexcept;

struct API {
  Fn<L>* fast;
  Fn<E>* slow;
  Fn<H>* hidden;
  Fn<int>* discarded;
};

template<class T> __attribute__((used, noinline)) int tag() { return 0; }
int f() {
  return tag<Fn<L>>() + tag<Fn<E>>() + tag<Fn<H>>() + tag<Fn<int>>();
}
