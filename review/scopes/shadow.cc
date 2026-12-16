// SPDX-License-Identifier: GPL-3.0-or-later
// One file to exercise repeated entry and exit from local and class scopes.
namespace external {
  struct key { int x; };
  template<int N> struct item {
    using key = int;
    static constexpr int value = N;
    friend constexpr int hidden(item, key x) { return value + x; }
  };
  template<class T> constexpr int read(T t) { return hidden(t, 4); }
}

namespace outer {
inline namespace first {
namespace inner {
  using external::key;
  using external::item;
  template<class T, int I = sizeof(T)> struct host {
    using key = T;
    using alias = item<I>;
    template<int N> static constexpr int get() {
      using key = item<N>;
      auto by_adl = []<class K>(K k) constexpr { return read(k); };
      struct local : key {
        using inherited = typename key::key;
        constexpr inherited result() const { return key::value; }
      };
      static_assert(sizeof(typename local::inherited) == sizeof(int));
      static_assert(sizeof(typename alias::key) == sizeof(int));
      return by_adl(key{}) + local{}.result() + alias::value;
    }
  };
  template<int... N> constexpr int sum() {
    using key = long;
    return (host<key, 3>::template get<N>() + ...);
  }
  static_assert(sum<2, 4, 8>() == 49);
  static_assert(sizeof(key) == sizeof(int));
  template<class T> concept HasField = requires(T v) { v.x; };
  static_assert(HasField<key> && !HasField<item<42>>);
  template<class T> constexpr int probe(T v) {
    if constexpr (HasField<T>) return v.x;
    else return external::read(v);
  }
}
}
}
namespace outer::inner {
  static_assert(probe(key{7}) == 7);
  static_assert(probe(item<14>{}) == 18);
  static_assert(host<short, 2>::get<3>() == 12);
}

int main() {
  using key = external::item<5>;
  constexpr int expected = outer::inner::sum<2, 4, 8>() + 9;
  return expected == 58 && outer::inner::probe(key{}) == 9 ? 0 : 1;
}
