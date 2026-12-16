"""Input text is preprocessed only. No claim about the type checker or codegen."""


def cases():
    yield "simple", """#define EMPTY
#define NO_ARGS()
#define ID(x) x
#define D(x) x + x
#define X 9
#define T EMPTY EMPTY NO_ARGS()
int v = T ID(D(ID(X)));
int n = D(__COUNTER__) + __COUNTER__;
#undef X
#define X 17
int w = ID(X);
""", "cxx17", 0
    yield "recursive", """#define ID(x) x
#define A B
#define B A
#define SELF(x) SELF(x)
#define PAIR(x,y) x + y
#define DEFER PAIR
int A(int);
int v = ID(A(7)) + ID(SELF(5)) + DEFER(1, ID(2));
""", "cxx17", 0
    yield "splice", r"""#define P(a,b) a ## b
#define CHAIN(a,b,c) a ## b ## c
#define OBJECT foo ## bar
#define FIRST(x) #x
#define BOTH(x) #x, #x
int P(foo,bar) = CHAIN(,10,);
int P(z,) = P(,1);
int w = OBJECT;
P(,) CHAIN(,,)
const char *s[] = { BOTH(a + b), FIRST("quote" '\\' /* gap */ q) };
""", "c17", 0
    yield "va", """#define OMIT
#define F(first,...) first __VA_OPT__(+) __VA_ARGS__
#define S(...) #__VA_OPT__(value (__VA_ARGS__))
#define JOIN(...) X ## __VA_OPT__(Y)
#define PREFIX(...) __VA_OPT__(pre) ## fix
#define OPTIONAL(...) __VA_OPT__(a ## b)
int a = F(4);
int b = F(4,);
int c = F(4, OMIT);
int d = F(4, (1 + 2));
const char *s[] = { S(), S(x, y), S(OMIT), S((x, y)) };
int JOIN(), JOIN(x), PREFIX(), PREFIX(0), OPTIONAL(1);
OPTIONAL()
""", "cxx20", 0
    yield "pragma", """#define DO(x) _Pragma(#x)
#define ID(x) x
#define P(x) ID(x)
DO(message("standalone"))
P(_Pragma("message x"))
int x = ID(42);
""", "cxx17", 0
    yield "pragma-multiline", """#define ID(x) x
_Pragma(
  "message x"
)
int a = ID(4);
""", "c17", 0
    yield "pragma-error", """_Pragma(4)
int a;
""", "cxx17", 1
    yield "multi-va", """#define NONE
#define PART(...) __VA_OPT__(+1) __VA_OPT__(+2)
#define TEXT(...) #__VA_OPT__(x ## y)
#define MULTI(a,b) #a, a ## b, a
int v = 0 PART() PART(NONE) PART(ok);
const char *s[] = { TEXT(), TEXT(x) };
MULTI(foo,bar)
""", "cxx20", 0
    yield "builtin", """#define ID(x) x
#define APPLY(x,y) x y
#line 73 "unit-a"
const char *a = ID(__FILE__);
int b = ID(__LINE__) + ID(ID(__COUNTER__));
#line 900 "unit-b"
int c = ID(__LINE__);
#if ID(__LINE__ > 100)
int d = ID(18);
#endif
""", "c17", 0
    yield "paste-error", """#define BAD(x,y) x ## y
int i = BAD(+,*);
""", "c17", 1
    yield "missing-close", """#define ID(x) x
int v = ID(3
""", "cxx17", 1
    yield "too-many", """#define F(a) a
int v = F(1, 2, 3, 4);
""", "c17", 1
    yield "too-few", """#define F(a,b,c) a + b + c
int v = F(1);
""", "cxx17", 1
    yield "bad-va", """#define BROKEN(...) __VA_OPT__(x ##)
BROKEN(x)
""", "cxx20", 1
    yield "raw-string", '''#define STR(x) #x
#define OUT(x) STR(x)
#define LINE(x) x
const char *a = OUT(R"x(a, "b"
c)x");
int b = LINE(3 + /* comment */ 4);
''', "cxx20", 0
    yield "lookahead", """#define ID(x) x
#define FUN(x) x
#define PRODUCE FUN
#define OPEN (
#define CLOSE )
int FUN;
int n = ID(PRODUCE)(4);
int f = (ID(FUN))(4);
int k = ID(FUN OPEN 3 CLOSE);
""", "cxx17", 0
    yield "comma", """#define G(x, ...) x , ## __VA_ARGS__
#define V(...) __VA_ARGS__
int a[] = { G(4) };
int b[] = { G(4,) };
int c[] = { V(G(4, 5, 6)) };
""", "c17", 0
    yield "redefinition", """#define A 2
#define STR(x) #x
#define ID(x) x
#define MULTI(x) STR(x), #x
const char *v[] = { MULTI(A) };
int i = ID(A);
#undef A
#define A 5
int j = ID(A);
""", "cxx17", 0
    yield "deep", "".join(["#define V0 1\n"]+[f"#define V{i} V{i-1}\n" for i in range(1, 600)])+\
        "int v = V599;\n", "cxx17", 0
    for n in (0, 1, 7, 8, 9, 31, 32, 33, 48, 49, 50, 51, 255, 256, 257, 999, 1000, 1001, 4097):
        # Exactly n raw tokens. The object list may be empty. Function argument
        # expansion and pasting are tested with the same independent list.
        tokens = " ".join("x" for _ in range(n))
        source = f"""#define OBJECT {tokens}
#define ID(x) x
#define TWICE(x) x x
#define CAT(x,y) x ## y
#define OPT(...) __VA_OPT__(__VA_ARGS__)
OBJECT
ID({tokens})
ID(OBJECT)
TWICE({tokens})
CAT(prefix, {tokens})
CAT({tokens}, suffix)
OPT({tokens})
"""
        yield f"length-{n}", source, "cxx20", 0
