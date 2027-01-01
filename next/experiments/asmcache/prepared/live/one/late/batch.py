# SPDX-License-Identifier: GPL-3.0-or-later
"""Several independent Boolean inversions in a single function, optionally plus one loop edit."""
from bool_catalog import Catalog as Single, IF, edits, require

MAX = 15  # The C++ request also has room for the independent loop change.
SAMPLE = 8
KINDS = ("batch", "cross", "overload")


def versions(original, first, count):
    """Choose by source spelling before A runs. No inspection of control objects."""
    require(type(count) is int and 2 <= count <= MAX and type(first) is int and 0 < first != 403,
            "batch size or line")
    def change(data):
        rows = data.split(b"\n")
        changes = []
        for i, row in enumerate(rows, 1):
            if i < first:
                continue
            match = IF.fullmatch(row) if len(row) <= 512 else None
            if match and match[2] == b"key":
                changes.append(i)
                rows[i-1] = row[:match.start(3)]+b"!="+row[match.end(3):]
                if len(changes) == count:
                    break
        require(len(changes) == count and changes[0] == first and 403 not in changes,
                "different input lines")
        return b"\n".join(rows), changes
    b, left = change(original["A"])
    c, right = change(original["B"])
    require(left == right and len(edits(original["A"], b)) == count
            and len(edits(original["A"], c)) == count+1, "different edits")
    return dict(A=original["A"], B=b, C=c)


def check_frames(mapped, frames, count):
    """Associate every changed line with one concrete function before grouping."""
    require(type(frames) is list and len(frames) in (1, 2) and len(set(frames)) == len(frames)
            and all(type(n) is int and n > 0 for n in frames), "frame list")
    lines = set(mapped)-{403}
    require(len(lines) == count and (403 in mapped) == (len(frames) == 2)
            and all(frames[0] in mapped[line] for line in lines)
            and (len(frames) == 1 or frames[1] in mapped[403]), "unmapped line")
    return {i:(i,) for i in sorted(frames)}


def catalog(count):
    require(type(count) is int and 2 <= count <= MAX, "batch count")

    class Batch(Single):
        def select(self, edited, through):
            selected, owners, other = [], set(), []
            for edit in edits(self.source, edited):
                key = edit.line, edit.column
                require(key in self.allowed, "no unique mapping")
                fact, site = self.allowed[key]
                require(fact.key[1:] == key and 0 < site[0] <= through, "changed location")
                if edit.kind == "boolean":
                    parts = fact.word.split(".")
                    require(edit.before == b"key" and fact.code == "eq_call" and site[2] == "eq_copy"
                            and len(parts) == 4 and int(parts[1]) > 0 and parts[2] == "key"
                            and parts[3].encode() == edit.after, "not an equality copy")
                    owners.add((site[0], fact.key[0], fact.decl, int(parts[1])))
                else:
                    require(edit.kind == "compare" and edit.line == 403 and fact.code != "eq_call",
                            "only the loop may be added")
                    other.append((site[0], fact.key[0]))
                selected.append((edit, fact, site))
            require(len(owners) == 1 and len(other) <= 1 and len(selected)-len(other) == count,
                    "different owners or batch size")
            frame, uid, _, _ = owners.pop()
            require(not other or (other[0][0] != frame and other[0][1] != uid), "mixed body")
            return selected

        def group(self, edited, through, mapped):
            selected = self.select(edited, through)
            require({e.line for e, _, _ in selected} == set(mapped), "source lines")
            frame = next(s[0] for e, _, s in selected if e.kind == "boolean")
            frames = [frame]+[s[0] for e, _, s in selected if e.kind != "boolean"]
            return check_frames(mapped, frames, count), frames

        def validate(self, requested, delta, backend):
            # The native hook checks each edit exactly once and refuses a
            # nonzero remaining count. Only the assembly range is shared.
            boolean = [entry for entry in requested if entry[6:] == (-1, -2)]
            require(len(boolean) == count and len(requested) in (count, count+1)
                    and len({t[:3] for t in requested}) == len(requested)
                    and len({(t[0], t[3], t[4]) for t in boolean}) == 1
                    and all(t[4] == t[5] > 0 for t in boolean), "different requests")
            for entry in requested:
                require(entry[1:3] in self.allowed, "lost typed mapping")
                fact, site = self.allowed[entry[1:3]]
                require(entry[:3] == fact.key and entry[3:5] == site[:2]
                        and ((entry in boolean and fact.code == "eq_call" and site[2] == "eq_copy")
                             or (entry not in boolean and entry[1] == 403 and not fact.decl)),
                        "different mapping")
            distinct = {entry[3]:entry for entry in requested}
            require(len(distinct) == 1+len(requested)-count, "other owner")
            super().validate(list(distinct.values()), delta, backend)

    return Batch


def pair(kind):
    """Every changed predicate contributes to the result. Crossing owners must decline."""
    require(kind in KINDS, "unknown batch")
    text = """struct Key { int value; };
bool operator==(const Key &, const char *);
"""
    if kind == "overload":
        text += "bool operator!=(const Key &, const char *) { return true; }\n"
    text += """int sentinel(int x) { return x < 0; }
int first(const Key &key) {
    int result = 13;
"""
    for i in range(SAMPLE):
        if kind == "cross" and i == 4:
            text += """    return result;
}
int second(const Key &key) {
    int result = first(key);
"""
        text += f'    if (key == "value{i}")\n        result += {1 if i < SAMPLE-1 else 7};\n'
    selected = "second" if kind == "cross" else "first"
    text += """    return result;
}
int untouched(int x) { return x+1; }
int final_check(int x) { return x >= 2; }
""" + f"int main() {{ return {selected}(Key{{'v'}}); }}\n" + """bool operator==(const Key &left, const char *name) {
    if (!name) throw 1;
    return left.value == int(*name);
}
"""
    return text.encode(), text.replace('key == "', 'key != "').encode()
