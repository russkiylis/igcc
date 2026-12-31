# SPDX-License-Identifier: GPL-3.0-or-later
"""Read the ordered members of this fixture's ordinary GNU ar archive in memory."""


def require(ok):
    if not ok:
        raise ValueError("unexpected archive layout")


def objects(raw):
    require(raw.startswith(b"!<arch>\n"))
    pos = 8
    symbols = table = None
    previous = set()
    while pos<len(raw):
        hdr = raw[pos:pos+60]
        require(len(hdr)==60 and hdr[58:]==b"\x60\n" and hdr[48:58].rstrip().isdigit())
        name = hdr[:16].rstrip()
        size = int(hdr[48:58])
        start,end = pos+60,pos+60+size
        require(end<=len(raw) and (size%2==0 or raw[end:end+1]==b"\n"))
        body = memoryview(raw)[start:end]
        pos = end+size%2
        if name in (b"/",b"/SYM64/"):
            require(symbols is None and table is None and not previous)
            symbols = True
            continue
        if name==b"//":
            require(table is None and not previous)
            table = bytes(body)
            continue
        if name.startswith(b"/"):
            require(table is not None and name[1:].isdigit())
            n = int(name[1:])
            require(n<len(table) and (n==0 or table[n-2:n]==b"/\n"))
            end_name = table.find(b"/\n",n)
            require(end_name>n)
            name = table[n:end_name]
        else:
            require(name.endswith(b"/"))
            name = name[:-1]
        require(name.endswith(b".o") and b"/" not in name and name not in previous
                and body[:4]==b"\x7fELF")
        previous.add(name)
        yield name,body
    require(previous and pos==len(raw))


def match(raw,products):
    """Reject extra, reordered or different objects, including non-candidates."""
    count = 0
    for observed,want in zip(objects(raw),products,strict=True):
        require(observed==want)
        count += 1
    return count
