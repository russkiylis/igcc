# SPDX-License-Identifier: GPL-3.0-or-later
"""Small C++20 checks for the distinction between a rewritten != and its own overload."""
from bool_catalog import IF, require

KINDS = ("equal", "overload", "proxy", "macro", "constant", "templates", "direct", "standard")


def pair(kind):
    require(kind in KINDS, "unknown Boolean test")
    equality = """bool operator==(const Key &left, const char *name) {
    return left.value == int(*name);
}
"""
    text = "struct Key { int value; };\n"
    if kind in ("constant", "direct"):
        text += "constexpr "+equality
    else:
        text += "bool operator==(const Key &, const char *);\n"
    if kind == "standard":
        text = '#include <string>\nusing Key = std::string;\n'
    if kind == "overload":
        # The language permits != to have its own behavior. Inverting the
        # old Boolean would return 13. The ordinary compiler returns 27.
        text += "bool operator!=(const Key &, const char *) { return true; }\n"
    if kind == "proxy":
        text = """struct Key { int value; };
struct Flag { bool value; operator bool() const { return value; } };
Flag operator==(const Key &a, const char *s) { return {a.value == int(*s)}; }
bool operator!=(const Key &a, const char *s) { return a.value != int(*s); }
"""
    text += "int sentinel(int x) { return x < 0; }\n"
    text += {"macro":"#define key alias_key\n", "constant":"constexpr ",
             "templates":"template<class T> "}.get(kind, "")
    text += """int allowed(const Key &key) {
    if (key == "value")
        return 27;
    return 13;
}
int untouched(int x) { return x+1; }
int final_check(int x) { return x >= 2; }
int main() {
"""
    text += {
        "constant":"    constexpr int result = allowed(Key{'v'});\n    return result;\n",
        "templates":"    Key arg{'v'};\n    return allowed<int>(arg) == allowed<long>(arg) ? allowed<int>(arg) : 5;\n",
        "standard":'    return allowed(Key{"value"});\n',
    }.get(kind, "    return allowed(Key{'v'});\n")
    text += "}\n"
    if kind in ("equal", "overload", "macro", "templates"):
        # In a PIE executable GCC can see the local definition and prove a
        # trivial equality cannot throw. That removes the copy tested here.
        # Keep a genuinely throwing path for other inputs. The independent
        # "direct" case exercises refusal when no Boolean copy survives.
        text += equality.replace("return left.value", "if (!name) throw 1;\n    return left.value")
    return text.encode(), text.replace('key == "value"', 'key != "value"').encode()


def versions(original, line):
    """The same known A. B changes one equality. C additionally changes the loop."""
    require(1 <= line <= len(original["A"].splitlines()) and line != 403, "unknown source line")
    def change(source):
        rows = source.split(b"\n")
        match = IF.fullmatch(rows[line-1])
        require(match and match[2] == b"key", "not an eligible test line")
        rows[line-1] = rows[line-1][:match.start(3)]+b"!="+rows[line-1][match.end(3):]
        return b"\n".join(rows)
    return dict(A=original["A"], B=change(original["A"]), C=change(original["B"]))
