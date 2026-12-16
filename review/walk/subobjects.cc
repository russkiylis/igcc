// Compile this body both as the primary input and as a user header.
namespace { struct L {}; enum class E : unsigned { item }; }
struct __attribute__((visibility("hidden"))) H {};

template<class> using Drop = int;
template<class T> using Fn = Drop<L>(T const *const *volatile &) noexcept;

struct API {
  L local;
};

template<class T> __attribute__((used, noinline)) int tag() { return 0; }
int f() {
  // The class argument takes the direct route, the enum needs the full walk.
  return tag<Fn<L>>() + tag<Fn<E>>() + tag<Fn<H>>() + tag<Fn<int>>();
}
