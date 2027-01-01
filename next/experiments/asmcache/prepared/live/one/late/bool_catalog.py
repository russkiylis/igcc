# SPDX-License-Identifier: GPL-3.0-or-later
"""An additional, closed edit grammar for the optional Boolean call experiment."""
from dataclasses import replace
import re

import session as original
from session import require, sem, tokens

ID = rb"[a-zA-Z_][a-zA-Z0-9_]{0,95}"
IF = re.compile(rb' *(?:(?:} )?else )?(if) \(('+ID+rb') (==) "('+ID+rb')"\)(?: \{)? *')


def change(line, before, after):
    """Return one exact operator replacement. No spelling or line ending may move."""
    found = IF.fullmatch(before) if len(before) <= 512 else None
    if found:
        require(after == before[:found.start(3)]+b"!="+before[found.end(3):], "other tokens changed")
        return tokens.Edit(line, "boolean", found.start(1)+1, found[2], found[4])
    return tokens.compare(line, before, after)


def edits(before, after):
    for source in (before, after):
        require(len(source) <= 1 << 20 and b"\r" not in source and b"\0" not in source, "bad file")
    pairs = zip(before.split(b"\n"), after.split(b"\n"), strict=True)
    result = [change(i, a, b) for i, (a, b) in enumerate(pairs, 1) if a != b]
    require(1 <= len(result) <= 16, "edit count")
    return result


def typed(fact, match):
    if not match or not fact.decl or fact.key[2] != match.start(1)+1:
        return False
    observed = fact.word.encode().split(b".")
    return (len(observed) == 4 and observed[0] == str(match.start(3)+1).encode()
            and re.fullmatch(rb"[1-9][0-9]{0,9}", observed[1]) is not None
            and observed[2:] == [match[2], match[4]])


class Catalog(original.Catalog):
    @classmethod
    def load(cls, work, source, index):
        catalog = super().load(work, source, index)
        rows = source.split(b"\n")
        selected = {}
        for key, (fact, site) in catalog.allowed.items():
            line, _ = key
            if fact.code == "eq_call":
                if (site[2] != "eq_copy" or not 1 <= line <= len(rows)
                        or len(rows[line-1]) > 512 or not typed(fact, IF.fullmatch(rows[line-1]))):
                    continue
            selected[key] = fact, site
        return replace(catalog, allowed=selected)

    def select(self, edited, through):
        chosen = []
        for edit in edits(self.source, edited):
            key = edit.line, edit.column
            require(key in self.allowed, "no unique body")
            fact, site = self.allowed[key]
            require(site[0] <= through and (fact.code == "eq_call") == (edit.kind == "boolean"),
                    "different expression or range")
            chosen.append((edit, fact, site))
        require(len({site[0] for _, _, site in chosen}) == len(chosen), "duplicate function")
        return chosen

    def prove(self, chosen, observations):
        require(len(observations) == len(chosen), "typed count")
        result = []
        for edit, fact, site in chosen:
            key = edit.line, edit.column
            require(key in observations, "no typed match")
            fresh = sem.single(observations[key], "typed sample")
            if edit.kind != "boolean":
                result.append(sem.patch(edit, fact, fresh, site, self.codes))
                continue
            match = IF.fullmatch(self.source.split(b"\n")[edit.line-1])
            require(fact.key == fresh.key and fact.key[1:] == key and fact.code == "eq_call"
                    and fresh.code == "negated_eq_call" and site[2] == "eq_copy"
                    and site[1] == fact.decl == fresh.decl and fact.word == fresh.word
                    and typed(fact, match) and (match[2], match[4]) == (edit.before, edit.after),
                    "different equality call")
            result.append((*fact.key, site[0], fact.decl, fact.decl, -1, -2))
        return result
