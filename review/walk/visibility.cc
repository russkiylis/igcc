// Focused GCC/ELF cases. The hidden type argument must not affect aliases which discard it.
#define VIS(v) __attribute__((visibility(v)))
struct VIS("default") Public {};
struct VIS("hidden") Hidden {};
struct VIS("protected") Protected {};
union VIS("hidden") HiddenUnion { int n; };
enum class VIS("hidden") HiddenEnum { item };
namespace { struct Local {}; }

template<class T> using Identity = T;
template<class> using Discard = int;
template<class T> using Ref = T const&;
using HiddenAlias = Identity<Hidden>;
typedef HiddenAlias* HiddenPtr;
using Signature = Public(HiddenPtr, Ref<Protected>, HiddenPtr);
using Member = Hidden* (Public::*)(Protected const&) const noexcept;
using Nested = Public (*)(Signature*, int);
using Array = Hidden[3];
using Wrapped = HiddenPtr const* const* const*;
template<class T> struct Wrapper { T value; };
template<class T> struct [[gnu::abi_tag("walk")]] Tagged { T value; };

// An explicit visibility attribute on this template would suppress GCC's
// propagation from its template arguments in determine_visibility.
template<class T> __attribute__((used,noinline))
int visible_case() { return 1; }

int main() {
  return visible_case<Public>() + visible_case<HiddenAlias>() + visible_case<Protected>()
      + visible_case<Discard<Hidden>>() + visible_case<Local>() + visible_case<HiddenUnion>()
      + visible_case<HiddenEnum>() + visible_case<HiddenPtr>() + visible_case<Ref<HiddenAlias>>()
      + visible_case<Signature>() + visible_case<Member>() + visible_case<Nested>()
      + visible_case<Array>() + visible_case<Wrapped>() + visible_case<Wrapper<Hidden>>()
      + visible_case<Tagged<Hidden>>() + visible_case<Public Hidden::*>()
      + visible_case<decltype(nullptr)>() == 18 ? 0 : 1;
}
