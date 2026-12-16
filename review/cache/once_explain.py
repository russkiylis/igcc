#!/usr/bin/env python3
"""Verify private once recordings and emit only a bounded, path-free summary.

This is intentionally specific to the measured cases. Reject any new pattern
instead of classifying unfamiliar instruction changes as harmless.
"""
from argparse import ArgumentParser
from collections import Counter
import json
from pathlib import Path
import re

from once_elf import Object, compare, digest, require


HERE = Path(__file__).resolve().parent
ARCH = {"x86_64": b"\x90", "aarch64": bytes.fromhex("1f2003d5")}
LABELS = {
    "comma_ctor": ("CommaInitializer", "C1ERS2_"),
    "comma_insert": ("CommaInitializer", "cmERKi"),
    "comma_finished": ("CommaInitializer", "8finishedEv"),
    "redux": ("DenseBase", "5reduxIS"),
    "redux_impl": ("redux_impl", "3runIS"),
    "visit_transform": ("__do_visit", "9transform"),
    "visit_reset": ("__do_visit", "_M_reset"),
}


def listing(path, obj, selected):
    """Require an exact section payload match with the saved GNU objdump -drwC."""
    wanted = {obj.sections[i].name: i for i in selected}
    require(len(wanted) == len(selected), "ambiguous disassembly heading")
    decoded, section = {}, None
    for line in path.read_text().splitlines():
        if match := re.fullmatch(r"Disassembly of section (.+):", line):
            section = wanted.get(match[1])
            if section is not None:
                require(section not in decoded, "duplicate disassembly heading")
                decoded[section] = {}
        elif section is not None and re.match(r"^\s*[0-9a-f]+:\t", line):
            address, hexdump, op, *_ = line.split("\t")
            address = int(address.strip(" :"), 16)
            raw = bytes.fromhex(hexdump)
            if obj.machine == "aarch64":
                require(len(raw) == 4, "unexpected AArch64 instruction size")
                raw = raw[::-1]
            require(address not in decoded[section] and raw, "invalid instruction")
            decoded[section][address] = (op.split()[0], raw)
    require(set(decoded) == set(selected), "missing disassembly")
    for i, rows in decoded.items():
        at = 0
        for offset, (_, raw) in rows.items():
            require(at == offset, "gap in instruction listing")
            at += len(raw)
        require(b"".join(b for _, b in rows.values()) == obj.payload(i), "dump and ELF differ")
    return decoded


def branch(arch, offset, op, raw):
    """Return the fixed encoding and target of the local branches in this corpus."""
    if arch == "x86_64" and op.startswith("j"):
        require(len(raw) == 2 and (raw[0] == 0xeb or 0x70 <= raw[0] <= 0x7f),
                "unclassified x86 branch")
        return raw[0], offset+len(raw)+int.from_bytes(raw[1:], "little", signed=True)
    if arch == "aarch64" and (op == "b" or op.startswith("b.")):
        word = int.from_bytes(raw, "little")
        if op == "b":
            require(word >> 26 == 5, "unclassified AArch64 branch")
            shift, width = 0, 26
        else:
            require(word & 0xff000010 == 0x54000000, "unclassified AArch64 branch")
            shift, width = 5, 19
        mask = (1 << width)-1
        imm = (word >> shift) & mask
        if imm >> (width-1):
            imm -= 1 << width
        return word & ~(mask << shift), offset+4*imm
    require(op not in ("cbz", "cbnz", "tbz", "tbnz"), "unsupported conditional branch")
    return None


def back(offset, inserted, step):
    return offset-step*sum(q < offset for q in inserted)


def explain_body(obj, section, left, right, label):
    nop = ARCH[obj.machine]
    additions, matched = [], []
    old = iter(left.items())
    current = next(old, None)
    for pos, instruction in right.items():
        if current and instruction[0] == current[1][0]:
            matched.append((*current, pos, instruction))
            current = next(old, None)
        else:
            require(instruction == ("nop", nop), "new non-nop instruction")
            additions.append(pos)
    require(not current and additions, "unmatched original instruction or no extra nop")
    changes = []
    landings = Counter()
    branches = 0
    for before, (op, original), after, (_, candidate) in matched:
        require(back(after, additions, len(nop)) == before, "nonlinear instruction order")
        source = branch(obj.machine, before, op, original)
        target = branch(obj.machine, after, op, candidate)
        if not source:
            require(original == candidate, "changed non-branch bytes")
            continue
        branches += 1
        require(source[0] == target[0] and source[1] in left and target[1] in right
                and back(target[1], additions, len(nop)) == source[1], "different branch destination")
        if target[1] in additions:
            landings[target[1]] += 1
        if original != candidate:
            require(op in ("je", "jmp", "b.eq", "b"), "unexpected edited branch")
            changes.append(dict(op=op, before=[before, source[1]], after=[after, target[1]]))
    for q in additions:
        # Both the x86 rel32 field and the AArch64 CALL26 are four bytes
        # immediately before these nops. Verify the call via the relocation.
        entry, = [r for r in obj.relocations[section] if r[0] == q-4]
        require(entry[1] == (4 if obj.machine == "x86_64" else 283), "expected call relocation")
        addr = q-(5 if obj.machine == "x86_64" else 4)
        require(right[addr][0] in ("call", "bl"), "missing call before added nop")
        if label.startswith("visit_"):
            require("__gen_vtable_impl" in entry[2][0] and not landings[q], "unexpected visit call")
        else:
            require(entry[2][0] == "__assert_fail" and landings[q], "unexpected check call")
    return dict(nop_offsets=additions, jumps_to_nop=sum(landings.values()), branch_edits=changes,
                branches=branches, instruction_count=[len(left), len(right)])


def explain_objects(root, a, b):
    require(a.code == b.code and len(a.sections) == len(b.sections)
            and all(s.name == t.name for s, t in zip(a.sections, b.sections)),
            "section names or order differ")
    require(all(a.ids[i] == b.ids[i] and a.sections[i].align == b.sections[i].align
                and a.sections[i].flags == b.sections[i].flags for i in a.code), "different code identities")
    sections = [i for i in a.code if a.payload(i) != b.payload(i)]
    left = listing(root/"none.asm", a, sections)
    right = listing(root/"once.asm", b, sections)
    bodies = {}
    moved, resized, both, total = 0, 0, 0, 0
    for i in a.code:
        changes = []
        require(len(a.defined[i]) == len(b.defined[i]), "different symbol count")
        for sym, other in zip(a.defined[i], b.defined[i]):
            require(sym[:-1] == other[:-1], "changed code symbol beyond size")
            if sym.size != other.size:
                require(sym.info & 15 == 2 and sym.value == 0 and sym.size == a.sections[i].size
                        and other.size == b.sections[i].size, "unexpected function bounds")
                changes.append(sym.name)
        offsets = []
        if i in sections:
            label, = [k for k, words in LABELS.items() if any(all(w in s for w in words) for s in changes)]
            require(label not in bodies, "unexpected duplicate body")
            if label == "comma_ctor":
                require(len(changes) == 2 and changes[0].replace("C1ERS2_", "C2ERS2_")
                        == changes[1].replace("C1ERS2_", "C2ERS2_"), "unexpected aliases")
            else:
                require(len(changes) == 1, "unexpected aliases")
            entry = explain_body(b, i, left[i], right[i], label)
            offsets = entry["nop_offsets"]
            bodies[label] = dict(aliases=len(changes), symbols_sha256=digest("\n".join(sorted(changes)).encode()),
                                 size=[a.sections[i].size, b.sections[i].size], **entry)
        else:
            require(not changes, "changed size in an unchanged section")
        require(len(a.relocations[i]) == len(b.relocations[i]), "different relocation count")
        for x, y in zip(a.relocations[i], b.relocations[i]):
            require(x[1] == y[1] and x[2][:-1] == y[2][:-1] and x[3] == y[3],
                    "changed target, type, addend or ordering")
            require(back(y[0], offsets, len(ARCH[a.machine])) == x[0], "unexplained relocation offset")
            total += 1
            moved += x[0] != y[0]
            resized += x[2][-1] != y[2][-1]
            both += x[0] != y[0] and x[2][-1] != y[2][-1]
    require(set(bodies) == set(LABELS), "unclassified function set")
    data = {}
    for i, s in enumerate(a.sections):
        if s.flags & 2 and not s.flags & 4 and a.payload(i) != b.payload(i):
            group = s.name.split(".")[1]
            require(group in ("eh_frame", "gcc_except_table") and group not in data
                    and s.size == b.sections[i].size, "unclassified allocated data")
            data[group] = sum(x != y for x, y in zip(a.payload(i), b.payload(i)))
    return dict(bodies=bodies, allocated_data_byte_deltas=data,
                relocations=dict(total=total, offset=moved, target_size=resized, overlap=both))


def historical_experiment_hash(source):
    # The zlib stamp reader was replaced after recording, and is never called
    # here. Reconstruct that one function to verify *all* other source bytes.
    start = source.index(b"def stamps(out):\n")
    end = source.index(b"def snapshot(out):\n", start)
    old = (b"def stamps(out):\n"
           b'    return {p.name: p.stat().st_ctime_ns for p in (out/"CMakeFiles").glob("*.dir/*.o")}\n\n\n')
    sha = digest(source[:start]+old+source[end:])
    require(sha == "d07a006d04612ea38ff135a927c548dc5a5eac1500d7c0459a1785ca9d9b367b",
            "unknown historical experiment source")
    return sha


def verify(path):
    raw = (path/"report.json").read_bytes()
    report = json.loads(raw)
    require(report["schema"] == "igcc-once-code-1" and report["unit"] == "channel00007.cpp.o"
            and report["control_ok"] is True and report["debug"] == (path.name == "once-g"), "bad control")
    require(report["machine"] in ARCH, "unknown architecture")
    files = [HERE/x for x in ("once_code.py", "once_elf.py", "qt.py", "experiment.py")]
    files.append(HERE.parents[1]/"bench/edit/fixture.py")
    hashes = {f.name: digest(f.read_bytes()) for f in files}
    if report["scripts"].get("experiment.py") != hashes["experiment.py"]:
        hashes["experiment.py"] = historical_experiment_hash((HERE/"experiment.py").read_bytes())
    require(report["scripts"] == hashes, "source hashes differ")
    modes = report["modes"]
    payload = {m: (path/(m+".o")).read_bytes() for m in ("none", "cpp", "once")}
    for m, artifact in payload.items():
        expected = dict(miss=m != "none", run_second_cpp=None if m == "none" else m == "cpp",
                        preprocessed_input=m == "once")
        require(modes[m]["cache"] == expected and digest(artifact) == modes[m]["object"], "bad cache or object")
        require(modes[m]["diagnostic"] == digest(b"") and modes[m]["dependencies"] == modes["none"]["dependencies"],
                "different saved diagnostics or dependencies")
    require(payload["none"] == payload["cpp"]
            and modes["none"]["stripped"] == modes["cpp"]["stripped"] != modes["once"]["stripped"],
            "bad stripped hashes")
    actual = compare(payload["none"], payload["once"])
    require(actual == report["comparison"] and actual["machine"] == report["machine"], "replay mismatch")
    for side in ("left", "right"):
        require(not actual[side]["ambiguous_references"] and not actual[side]["ambiguous_sections"],
                "ambiguous identities")
    body = explain_objects(path, Object(payload["none"]), Object(payload["once"]))
    require(len(body["bodies"]) == actual["changes"]["exec_payloads"]["left_only"]
            and sum(v["aliases"] for v in body["bodies"].values()) == actual["changed_unique_functions"],
            "body count differs")
    refs = body["relocations"]
    require(refs["total"] == actual["left"]["exec_relocations"], "unexpected relocation count")
    require(refs["offset"]+refs["target_size"]-refs["overlap"]
            == actual["changes"]["exec_relocations"]["left_only"], "relocation accounting failed")
    evidence = dict(report_sha256=digest(raw), objects={m: digest(o) for m, o in payload.items()},
                    other_relocations_left_only=actual["changes"]["other_relocations"]["left_only"])
    return report, evidence, body


def summarize(root):
    g, first, body = verify(root/"once-g")
    g0, second, other = verify(root/"once-g0")
    require(body == other and all(g[k] == g0[k] for k in ("compiler", "tools", "initial", "scripts", "machine"))
            and g["command"]+["-g0"] == g0["command"], "series differ beyond debug flag")
    require(all(g["modes"][m]["stripped"] == g0["modes"][m]["stripped"] for m in g["modes"]),
            "stripped hashes disagree across runs")
    for mode in ("none", "once"):
        require((root/"once-g"/(mode+".asm")).read_bytes() == (root/"once-g0"/(mode+".asm")).read_bytes(),
                "saved disassemblies differ across runs")
    core = g["comparison"]
    result = dict(schema="igcc-once-delta-1", machine=g["machine"], initial=g["initial"],
                  compiler=g["compiler"]["cc1plus"], qcustomplot=g["compiler"]["qcustomplot"],
                  inputs=dict(debug=first, g0=second), exec_bytes=[core[k]["exec_bytes"] for k in ("left", "right")],
                  exec_sections=core["left"]["exec_sections"], function_symbols=core["left"]["functions"], **body)
    for field in ("initial", "compiler", "qcustomplot"):
        require(re.fullmatch("[0-9a-f]{64}", result[field]), "invalid input digest")
    return result


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path, help="private directory containing once-g and once-g0")
    args = parser.parse_args()
    print(json.dumps(summarize(args.root), indent=2, sort_keys=True))
