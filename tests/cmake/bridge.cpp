#include <concepts>
extern "C" int triple(int);
template<std::integral T>
T compute(T x) { return triple(x) + 3; }
int answer(int x) { return compute(x); }
