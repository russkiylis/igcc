
template<typename... Ts>
concept All = (requires(Ts x) { x + 1; requires sizeof(x)>1; } && ...);
template<class... Ts> requires All<Ts...>
long sum(Ts... xs) { return [xs...] { return (xs + ... + 0); }(); }
long f() { return sum(1,2L,3); }
