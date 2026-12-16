"""Byte-exact C++20 inputs for cpp_directive_only_process."""
from dataclasses import dataclass
import json

EOL = {"lf": b"\n", "crlf": b"\r\n", "cr": b"\r"}
PREFIX = (b"R", b"LR", b"uR", b"UR", b"u8R")
LONG = b"0123456789abcdef"
MARK = b"constexpr int igcc_directives_guard = 7;\n"
KEEP = b"IGCC_TEXT_MUST_SURVIVE"
INCLUDE = b'#include "literal.inc"\n'
MAIN = b"int main() { return igcc_directives_guard != 7; }"


@dataclass(frozen=True)
class Case:
    name: str
    kind: str
    source: bytes
    header: bytes = b""

    def write(self, directory):
        (directory / "test.cc").write_bytes(self.source)
        if self.header:
            (directory / "literal.inc").write_bytes(self.header)

    def expected(self):
        # A missing line ending is completed with LF. A final CR is already complete.
        def terminated(data):
            return data if data.endswith((b"\n", b"\r")) else data + b"\n"
        if self.header:
            return self.source.replace(INCLUDE, terminated(self.header))
        return terminated(self.source)

    def predicted(self, version):
        # The control reproduces two bugs. Both versions still repeat CR at
        # a physical EOF. Keep that known deviation separate from expected().
        if self.kind == "invalid" or (version == "before" and self.kind in {"error", "digits", "eof"}):
            return None
        data = self.expected()
        if self.kind == "lost" and version == "before":
            return data.replace(b"#if 0\n" + KEEP + b"\r#endif\r\n", b"")
        if self.kind == "extra-cr":
            return data.replace(self.header, self.header + b"\r") if self.header else data + b"\r"
        return data


def literal(prefix, splice, delim, body):
    return prefix + splice + b'"' + delim + b"(" + body + b")" + delim + b'"'


def translation_unit(expression, body):
    # Compare all characters, including newlines and the terminator, in C++ itself.
    normalized = body.replace(b"\r\n", b"\n").replace(b"\r", b"\n")
    expected = json.dumps(normalized.decode("ascii")).encode("ascii")
    return (MARK + b"constexpr auto actual =\n" + expression + b";\n"
            + b"constexpr char expected[] = " + expected + b";\n"
            + b"static_assert([] { for (unsigned i = 0; i < sizeof(expected); ++i)\n"
            + b'  if (actual[i] != expected[i]) return false; return true; }(), "raw text changed");\n'
            + MAIN + b"\n")


def cases():
    # The two inner quotes make a mistaken ordinary string look well-formed.
    # Processing #if 0 would silently delete text from the raw literal.
    body = b'head "\r\n#if 0\n' + KEEP + b'\r#endif\r\n" tail'
    for i, prefix in enumerate(PREFIX):
        delim = (b"", b"x", LONG)[i % 3]
        for name, eol in EOL.items():
            text = literal(prefix, b"\\" + eol, delim, body)
            yield Case(f"splice-{prefix.decode()}-{name}", "lost" if name == "cr" else "ok",
                       translation_unit(text, body))
    for i, eol in enumerate((b"\\\n\\\r", b"\\\r\\\r\n")):
        text = literal(b"R", eol, b"tag", body)
        yield Case(f"chain-{i}", "lost", translation_unit(text, body))

    body = b'prefix " text\n#error INSIDE_LITERAL\r\n" suffix'
    for name, eol in EOL.items():
        text = literal(b"R", b"\\" + eol, b"tag", body)
        yield Case("error-" + name, "error" if name == "cr" else "ok",
                   translation_unit(text, body))
        digits = b"static_assert(1\\" + eol + b"'234 == 1234);\n"
        yield Case("digits-" + name, "digits" if name == "cr" else "ok",
                   MARK + digits + MAIN + b"\n")

    # A raw string at true EOF is a valid translation unit fragment. Its
    # containing source supplies the semicolon after the include.
    for length in range(17):
        delim = LONG[:length]
        body = b"value)" + delim[:-1] + b"?more"
        header = literal(PREFIX[length % len(PREFIX)], b"", delim, body)
        yield Case(f"eof-{length:02}", "eof", translation_unit(INCLUDE, body), header)
    for name, eol in EOL.items():
        header = literal(b"R", b"", LONG, b"value") + eol
        yield Case("header-" + name, "extra-cr" if name == "cr" else "ok",
                   translation_unit(INCLUDE, b"value"), header)
    for name, eol in {**EOL, "none": b""}.items():
        source = MARK + b'constexpr auto s = "a\\rb";\rstatic_assert(s[1] == 13);\r\n' + MAIN + eol
        yield Case("terminal-" + name, "extra-cr" if name == "cr" else "ok", source)

    # All remaining lengths from zero through the delimiter length itself
    # are insufficient, as a closing quote still has to follow.
    head = MARK + b'constexpr auto broken = R"' + LONG + b"(x)"
    for n in range(17):
        yield Case(f"truncated-{n:02}", "invalid", head + LONG[:n])
    yield Case("wrong-quote", "invalid", head + LONG + b"!")
    yield Case("wrong-delimiter", "invalid", head + LONG[:-1] + b'X"')
    yield Case("overlong", "invalid", MARK + b'constexpr auto bad = R"' + LONG + b'x(y)"')
    yield Case("outside", "invalid", MARK + b'constexpr auto valid = R"(x)";\n#error OUTSIDE_LITERAL\n')
