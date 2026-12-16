// C++20 smoke cases for a specialization-key experiment. No includes or PCH.
template<class...> using empty = void;
template<class T, class = void> inline constexpr bool has_value = false;
template<class T> inline constexpr bool has_value<T, empty<typename T::value>> = true;
struct named { using value = long; };
static_assert(has_value<named> && !has_value<int>);

template<class T> inline constexpr int kind = 0;
template<class T> requires (sizeof(T) == 1) inline constexpr int kind<T> = 1;
template<class T> requires (sizeof(T) > 1) inline constexpr int kind<T> = 2;
static_assert(kind<char> == 1 && kind<char[2]> == 2);

template<class T> struct outer {
  enum value { first = 7, second = outer<T>::first + 1 };
  template<class U> struct member { static constexpr int id = 0; };
};
template<> template<> struct outer<int>::member<long> { static constexpr int id = 1; };
static_assert(outer<int>::member<long>::id == 1 && outer<char>::member<long>::id == 0);
static_assert(outer<int>::second == 8);

struct a { int n; };
struct b { int n; };
template<auto> struct key;
template<> struct key<a{17}> { static constexpr int id = 1; };
template<> struct key<b{17}> { static constexpr int id = 2; };
template<> struct key<a{18}> { static constexpr int id = 3; };
static_assert(key<a{17}>::id == 1 && key<b{17}>::id == 2 && key<a{18}>::id == 3);
#ifdef IGCC_REDEFINITION_TEST
template<> struct key<a{17}> {};
#endif

struct object {
  constexpr int f() const { return 11; }
  constexpr int g() const { return 13; }
};
template<auto F> constexpr int invoke() { return (object{}.*F)(); }
static_assert(invoke<&object::f>() + invoke<&object::g>() == 24);

template<int I, class T> constexpr auto pick(T t) { return t + I; }
template<class T> using picked = decltype(pick<1>(T{}));
template<class... T> struct pack { static constexpr int n = sizeof...(T); };
template<class... T> using mapped = pack<picked<T>...>;
static_assert(mapped<>::n == 0 && mapped<int, long>::n == 2);
