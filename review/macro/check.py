#!/usr/bin/env python3
"""Cross-check saved pairs, hashes, native counter totals and trace results without a compiler."""
from hashlib import sha256
import json
from statistics import median
import sys

sys.dont_write_bytecode = True
import arguments
from build import BASE, HERE, MANIFEST, VARIANTS
from cases import cases
from native import digest, require, summarize, TRACK
from check_patch import MAP

MAC = HERE/"data/mac"
RYZEN = HERE/"data/ryzen"


def read(path):
    return json.loads(path.read_bytes())


def check_native():
    reference = read(MAC/"repeat.json")
    qt = reference["cases"]["qt"]
    require(reference["inputs"]["qt"] == "d432a8000e461983b30c8d6b429b46fdb15195325748d3163f81d164083e0d77",
            "unexpected replay")
    for name, variant, size in (("screen", "packed", 32), ("repeat", "packed", 48),
                               ("sized", "sized", 24), ("fused", "fused", 24)):
        r = read(MAC/(name+".json"))
        expected, patch = VARIANTS[variant]
        require(r["action"] == "screen" and r["inputs"] == reference["inputs"]
                and r["probe"] == digest(HERE/"probe.cc") and not r["sanitized"]
                and r["macro"]["base"] == BASE and r["macro"][variant] == expected
                and r["macro"]["meter"] == reference["macro"]["meter"]
                and r["config"] == reference["config"] and r["compiler"] == reference["compiler"]
                and (r.get("patch") or r["patches"][variant]) == patch == digest(HERE/(variant+".patch")),
                "inconsistent native run "+name)
        for key, row in r["cases"].items():
            pairs = row["pairs"]
            require(len(pairs) == size and all(len(pair) == 2 and
                    all(len(z) == 2 and min(z) > 0 for z in pair) for pair in pairs), "bad pairs")
            require(row["cpu"] == summarize(pairs, 0) and row["wall"] == summarize(pairs, 1),
                    "native summary differs "+name+"/"+key)
            if key in ("aa", "qt"):
                require(row["signature"] == qt["signature"], "native timing mismatch")
            if key == "qt":
                require(row["counts"] == qt["counts"], "counter mismatch")
            if key == "plain":
                require(not row["counts"]["tracked_lists"] and not row["counts"]["context_pops"],
                        "negative control has macro contexts")
        print("Mac", name, size, *[f"{100*(r['cases'][k]['cpu']['median']-1):+.3f}%"
                                   for k in ("qt", "aa", "plain")])
    c = qt["counts"]
    original = sum(c["tracked_"+field+"_bytes"] for field in ("fresh", "location", "metadata"))
    packed = c["packed_bytes_model"]
    require(c["tracked_location_bytes"] == c["tracked_slots"] * 16 and
            c["tracked_metadata_bytes"] == c["tracked_lists"] * 24 and
            packed == c["tracked_slots"] * 12 + 56 * c["tracked_lists"], "LP64 model mismatch")
    print("Mac cumulative requests", original, "packed model", packed, "ratio", round(original/packed, 3))
    args = read(MAC/"arguments.json")
    require(args["qt"] == reference["inputs"]["qt"] and args["signature"] == qt["signature"]
            and args["script"] == digest(HERE/"arguments.py") and args["build"]["macro"] == {"base": BASE}
            and args["build"]["probe"] == reference["probe"] and args["build"]["config"] == reference["config"],
            "argument probe input mismatch")
    hist = {}
    for raw, n, ok, equal, cap, times in args["histogram"]:
        require(raw > 0 and n >= 0 and times > 0 and ok in (0, 1) and equal in (0, 1)
                and (not ok or raw <= 16) and (not equal or raw == n)
                and arguments.capacity(256, n)[1] == cap, "invalid argument histogram row")
        hist[raw, n, ok, equal, cap] = times
    require(len(hist) == len(args["histogram"]) and sum(hist.values()) == c["arg_preexpansions"]
            and arguments.summarize(hist) == args["summary"]
            and args["summary"]["tokens"] == c["arg_preexpanded_tokens"]
            and args["summary"]["model"]["256"]["initial_bytes"] == c["arg_initial_bytes"],
            "argument summary changed")
    print("Mac arguments", args["summary"]["args"], "candidate", args["summary"]["candidate"],
          "different", args["summary"]["candidate_changed"], "lengths", args["summary"]["nearest_rank"])
    normal = read(MAC/"all.json")
    old = read(MAC/"verify.json")
    require(read(MAC/"sanitized.json")["cases"] == old["cases"]
            and all(normal["cases"].get(k) == v for k, v in old["cases"].items()),
            "archived packed comparison changed")
    jobs = {k: (sha256(src.encode()).hexdigest(), lang, rc) for k, src, lang, rc in cases()}
    for key in ("qt", "plain"):
        jobs[key] = (reference["inputs"][key], "cxx17", 0)
    for name in ("all", "all-sanitized", "no-maps"):
        r = read(MAC/(name+".json"))
        require(r["action"] == "verify" and r["inputs"] == reference["inputs"]
                and r["fixtures"] == digest(HERE/"cases.py") and r["probe"] == reference["probe"]
                and r["sanitized"] == (name == "all-sanitized") and r["checking"] == (name != "all")
                and r["no_maps"] == (name == "no-maps") == (r["line_map"] != MAP)
                and r["cases"].keys() == jobs.keys(), "unexpected verification "+name)
        require(r["macro"]["base"] == BASE, "wrong base")
        for variant, (src_hash, patch_hash) in VARIANTS.items():
            if patch_hash:
                require(r["macro"][variant] == src_hash and r["patches"][variant] == patch_hash,
                        "wrong patch "+variant)
        for key, (expected, lang, rc) in jobs.items():
            row = r["cases"][key]
            require(row["input"] == expected and row["lang"] == lang and set(row["tracks"]) == set(TRACK),
                    "wrong test "+key)
            for track, outcome in row["tracks"].items():
                require(outcome["status"] == rc and len(outcome["trace"]) == 64 and outcome["bytes"] > 0
                        and (not rc or outcome["diagnostic_bytes"] > 0), "bad outcome "+key)
                if not r["no_maps"] or track == "0":
                    require(outcome == normal["cases"][key]["tracks"][track], "unstable trace "+key)
        print("Mac", name, len(jobs), "inputs", len(TRACK), "tracking modes", len(r["macro"]), "clients")


def check_ryzen():
    control = read(RYZEN/"control-verified.json")
    expected = control["outputs"]["cc1plus"]
    require(control["inputs"]["build/gcc/cc1plus"] == expected, "control not byte identical")
    aa = read(RYZEN/"aa.json")
    versions = {"aa": "control", "speed": "packed", "aa-next": "control",
                "sized": "sized", "fused": "fused"}
    for name, variant in versions.items():
        build = read(RYZEN/(variant+"-verified.json"))
        r = read(RYZEN/(name+".json"))
        require(build["variant"] == variant and build["manifest"] == MANIFEST and build["jobs"] == 4
                and build["inputs"] == control["inputs"] and build["inputs"]["src/libcpp/macro.cc"] == BASE
                and all(build[key] == control[key] for key in ("walk", "recipe", "includes"))
                and build["patch"] == VARIANTS[variant][1], "build mismatch "+name)
        require(r["stage"] == "E" and r["target"] == "x86_64-linux-gnu" and r["aa"] == (variant == "control")
                and r["frontends"] == {"default": expected, "variant": build["outputs"]["cc1plus"]}
                and (expected == build["outputs"]["cc1plus"]) == r["aa"]
                and r["plot_header"] == aa["plot_header"] and set(r["cases"]) == {"plot", "channel"},
                "frontend mismatch "+name)
        for key, entry in r["cases"].items():
            t = entry["timing"]
            pairs = t["pairs"]
            require(entry["source"] == aa["cases"][key]["source"] and len(pairs) == 16
                    and all(p["order"] == (["variant", "default"] if i % 2 else ["default", "variant"])
                            for i, p in enumerate(pairs)), "pair order or source "+name)
            for clock in ("cpu_ns", "wall_ns"):
                a = [p["default"][clock] for p in pairs]
                b = [p["variant"][clock] for p in pairs]
                require(min(a+b) > 0 and t[clock] == dict(default_median=median(a), variant_median=median(b),
                        median_paired_ratio=median(y/x for x, y in zip(a, b)),
                        faster_pairs=sum(y < x for x, y in zip(a, b))), "wrong summary "+name)
            wall = t["wall_ns"]
            a = [p["default"]["wall_ns"] for p in pairs]
            b = [p["variant"]["wall_ns"] for p in pairs]
            by_order = [100 * (median(y/x for x, y in zip(a[i::2], b[i::2])) - 1)
                        for i in (0, 1)]
            delta = median((x-y)/1e6 for x, y in zip(a, b))
            print("Ryzen", name, key, f"{100*(wall['median_paired_ratio']-1):+.3f}%",
                  wall["faster_pairs"], "/", len(pairs),
                  f"AB {by_order[0]:+.3f}% BA {by_order[1]:+.3f}% saved {delta:+.3f} ms")


if __name__ == "__main__":
    check_ryzen()
    check_native()
