# SPDX-License-Identifier: GPL-3.0-or-later
"""C++98 to C++26 examples and differential tests for parser recovery."""

VALID = {
    "single": ("98", "template<class T> T id(T x){return x;} int use(){return id(9);}"),
    "nested": ("98", """template<class A> struct Box {typedef A type;};
        template<template<class> class C, class T, int N, class U = typename C<T>::type>
        struct Table { U v[N]; };
        int use(Table<Box, int, 3> t) {return t.v[2];}"""),
    "dependent": ("11", """template<class T, T N, T M = N + 7, class U = T>
        struct A { static constexpr U value = M; };
        static_assert(A<int, 3>::value == 10, "bad parameter index");"""),
    "shadowed_scopes": ("11", """template<class T> struct A {
          template<class U, class V = T> V f(U);
        };
        template<class X> template<class Y, class Z> Z A<X>::f(Y a) {return Z(a);}
        int use() {return A<int>().f(7);}"""),
    "pack": ("14", """template<class T, class... Rest> int f(T, Rest... r) {
          auto op = [](auto v) {return int(v);}; return op(sizeof...(r)); }
        int use() {return f(1,2,3);}"""),
    "mixed": ("17", """template<class, int, auto... V> struct Seq {
            static constexpr int n = sizeof...(V); };
        static_assert(Seq<void, 7, 'x', 17, true>::n == 3);"""),
    "concept": ("20", """template<class T> concept Big = sizeof(T) >= 2;
        template<Big T, int N, Big U = T> requires (sizeof(U) >= N)
        int f(T a, U b) {return a+b;}
        int use() {return f<int, 2>(1, 3);}"""),
    "explicit_implicit": ("20", """auto f = []<class T, class... U>(T a, auto b, U... rest) {
          return a + b + sizeof...(rest); };
        int use(){return f(1, 2, 3, 4);}"""),
    "member": ("23", """template<class T, T V> struct A { T value = V;
        template<class Self, class U> auto get(this Self&& s, U v) {return s.value + v;} };
        int use(){return A<int, 4>{}.get(3);}"""),
    "index": ("26", """template<int N, class... Ts> using Pick = Ts...[N];
        static_assert(sizeof(Pick<1, char, int, double>) == sizeof(int));"""),
}
# An omitted parameter can recover as an anonymous declaration.  The
# unknown type in missing_type exercises the distinct error_mark_node path.
INVALID = {
    "first": ", class A, class B",
    "middle": "class A, , class B",
    "last": "class A, class B,",
    "two_holes": "class A, , , class B, int N",
    "nested_hole": "template<class X, , class Y> class TT, int N",
    "bad_type": "void x, int N, class U",
    "duplicate": "class T, int T, class U",
    "default": "class T = int, int N, class U",
    "bad_pack": "class... A, int N",
    "missing_type": "class T, Missing N, T M",
    "many_then_hole": ", ".join(f"class P{i}" for i in range(256)) + ", , class U, int N",
}
AFTER = "template<class U, int N> struct Recovered { U data[N]; }; Recovered<int, 3> witness;"


def probes():
    for key, (std, body) in VALID.items():
        yield key, std, body + "\n", True
    for key, parameters in INVALID.items():
        yield key, "20", f"template<{parameters}> struct Bad {{}};\n{AFTER}\n", False


def exercise(cc, images, plain, work):
    result = {}
    for name, std, text, good in probes():
        path = work / (name + ".cc")
        path.write_text(text)
        opts = [x for x in plain if not x.startswith("-std=")]
        opts += ["-std=c++" + std, "-Wall", "-Wextra", "-pedantic"]
        products = [cc.compile_one(image, path, opts, work, good)[1] for image in images.values()]
        if products[0] != products[1]:
            raise ValueError(("different diagnostics or output", name))
        result[name] = dict(std=std, input=cc.digest(path), products=products[0])
    return result
