// g++-14 -std=c++23 -Wbidi-chars=unpaired,ucn -fsyntax-only bidi.cc
// Each pair is balanced. Spell both forms using ASCII source only.
constexpr auto embedding_named = U"\N{LEFT-TO-RIGHT EMBEDDING}\N{POP DIRECTIONAL FORMATTING}";
constexpr auto embedding_hex = U"\u202A\u202C";
constexpr auto isolate_named = U"\N{LEFT-TO-RIGHT ISOLATE}\N{POP DIRECTIONAL ISOLATE}";
constexpr auto isolate_hex = U"\u2066\u2069";

static_assert(embedding_named[0] == embedding_hex[0] && embedding_named[1] == embedding_hex[1]);
static_assert(isolate_named[0] == isolate_hex[0] && isolate_named[1] == isolate_hex[1]);
