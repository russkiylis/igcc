// SPDX-License-Identifier: GPL-3.0-or-later
// Shadow, overload and resolve a single spelling in several kinds of scope.
template<int N> struct tag { static constexpr int index = N; };
namespace sample {
  using token = tag<1>;
  struct parent {
    using token = tag<2>;
    static constexpr int f(int) { return 1; }
    static constexpr int f(long) { return 2; }
  };
  struct child : parent {
    using parent::f;
    static constexpr int f(char) { return 3; }
    static constexpr int f(double) { return 4; }
    using token = tag<3>;
    struct data { int first; int second; };
    friend constexpr int local(child) { return token::index; }
    template<typename T> static constexpr int probe(T value) {
      using token = tag<4>;
      struct nested : parent {
        using parent::f;
        using token = tag<5>;
        static constexpr int test(int arg) {
          using token = tag<6>;
          return f(arg) + token::index + nested::token::index;
        }
      };
      constexpr data v{.first = tag<7>::index, .second = tag<8>::index};
      return token::index + child::token::index + nested::test(1)
           + f(value) + v.first + v.second;
    }
  };
  static_assert(child::probe(0L) == 36);
  static_assert(child::probe('x') == 37);
  static_assert(child::probe(0.0) == 38);
  static_assert(local(child{}) == 3 && token::index == 1);
  struct root { virtual int x() const { return token::index; } };
  struct left : virtual root { int x() const override { return tag<9>::index; } };
  struct right : virtual root {};
  struct leaf : left, right { using token = tag<10>; };
}
int main() {
  sample::leaf obj;
  const sample::root& base = obj;
  return base.x() == 9 && sample::leaf::token::index == 10 ? 0 : 1;
}
