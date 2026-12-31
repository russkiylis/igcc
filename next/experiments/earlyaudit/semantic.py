#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Require a known answer from constant evaluation on a cross compiler."""
from audit import options, measure, require

SOURCE = r"""
struct Record {
  struct Item { int n; };
  static constexpr int Item = 7;
  constexpr int score() const {
    struct Item x{3};
    return Item + x.n;
  }
};
struct Header { int n; friend constexpr int score(Header h) { return h.n * 3; } };
struct Base { constexpr int read() const { return 9; } };
struct Derived : Base {
  using Base::read;
  constexpr int read(int v) const { return v + 1; }
};
struct A { static constexpr int key = 3; };
struct B { static constexpr int key = 4; };
struct Selection : A, B { using B::key; };
struct Convert {
  constexpr operator int() const { return 31; }
  constexpr operator long() const { return 73; }
};
struct Active {
  union { int n; char c; };
  constexpr Active(int v) : n(v) {}
  constexpr int read() const { return n; }
};
template<class T> struct Parent {
  using alias = T;
  struct Child { using alias = char; };
  static constexpr int compute() {
    return int(sizeof(alias) * 2 + sizeof(typename Child::alias));
  }
};
constexpr int answer() {
  return Record{}.score() + score(Header{5}) + Derived{}.read()
       + Derived{}.read(2) + Selection::key + Convert{}.operator long()
       + Convert{}.operator int() + Active{6}.read() + Parent<int>::compute();
}
static_assert(sizeof(int) == 4, "expected Linux x86-64 ABI");
static_assert(answer() == EXPECTED, "igcc-evaluated-value");
int observable() { return answer(); }
"""
EXPECTED = (7+3) + 5*3 + 9 + (2+1) + 4 + 73 + 31 + 6 + (4*2+1)


def jobs():
    for prefix in ("c++","gnu++"):
        for year in ("14","17","20","23","26"):
            dialect = prefix+year
            for valid in (True,False):
                name = ("known/" if valid else "wrong/")+dialect
                body = SOURCE.replace("EXPECTED", str(EXPECTED+int(not valid)))
                yield name, body.encode(), ("-std="+dialect,)


def check(name, reference, counts):
    status, diagnostic, *_ = reference
    require(counts["hits"]>0 and counts["bases"]>0,name+" expected both lookup paths")
    if name.startswith("wrong/"):
        require(status==1 and b"igcc-evaluated-value" in diagnostic,name+" missed expected failure")
    else:
        require(status==0,name+" unexpected constant value")


if __name__ == "__main__":
    measure(options().parse_args(),list(jobs()),check)
