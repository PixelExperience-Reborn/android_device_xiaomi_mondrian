#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Wraps sepolicy/hyperos/hyperos.te in a policy.conf that checkpolicy can compile.

usage: conf.py <dir with the CIL files of a build> <dir with the trees: mondrian and sm8450-common> <policy.conf>
then:  checkpolicy -M -c 30 -o out.bin policy.conf

checkpolicy needs the object classes, SIDs, MLS and every type and attribute the TE names that
the TE does not declare. The classes come from plat_sepolicy.cil and the names from the CIL of
the build and the `type` and `attribute` lines of the trees' own .te files. This checks what
secilc does not: the TE syntax, that a name is declared before it is used, and that every
permission belongs to its class. It does not run the Android build, so m4, checkfc and
sepolicy_tests are still left to a real build.
"""
import glob
import re
import sys
from pathlib import Path

CIL = ("plat_pub_versioned.cil", "system_ext_sepolicy.cil", "product_sepolicy.cil", "vendor_sepolicy.cil",
       "odm_sepolicy.cil", "202604.cil")


def parse(txt):
    stack = [[]]
    for tok in re.findall(r'\(|\)|"[^"]*"|[^\s()]+', re.sub(r";[^\n]*", "", txt)):
        if tok == "(":
            stack.append([])
        elif tok == ")":
            done = stack.pop()
            stack[-1].append(done)
        else:
            stack[-1].append(tok)
    return stack[0]


def build(cil, trees, hyperos_te):
    unv = lambda n: re.sub(r"_202604$", "", n)
    commons, classes, ccom, order, sids = {}, {}, {}, [], []
    types, attrs = set(), set()
    for n in parse((cil / "plat_sepolicy.cil").read_text(errors="replace")):
        if not n:
            continue
        k = n[0]
        if k == "common":
            commons[n[1]] = n[2]
        elif k == "class":
            classes[n[1]] = n[2]
        elif k == "classorder":
            order = n[1]
        elif k == "classcommon":
            ccom[n[1]] = n[2]
        elif k == "type":
            types.add(n[1])
        elif k == "typeattribute":
            attrs.add(n[1])
        elif k == "sid":
            sids.append(n[1])
    for f in CIL:
        for n in parse((cil / f).read_text(errors="replace")):
            if n and n[0] == "type":
                types.add(unv(n[1]))
            elif n and n[0] == "typeattribute":
                attrs.add(unv(n[1]))
    for d in ("mondrian/sepolicy/vendor", "mondrian/sepolicy/source", "sm8450-common/sepolicy/vendor",
              "sm8450-common/sepolicy/source"):
        for f in glob.glob(str(trees / d / "*.te")):
            t = Path(f).read_text()
            types |= set(re.findall(r"(?m)^\s*type\s+([\w-]+)\s*[,;]", t))
            attrs |= set(re.findall(r"(?m)^\s*attribute\s+([\w-]+)\s*;", t))
    out = [f"class {c}" for c in order] + [f"sid {s}" for s in sids]
    out += [f"common {c} {{ {' '.join(p)} }}" for c, p in commons.items()]
    for c in order:
        inh = f" inherits {ccom[c]}" if c in ccom else ""
        out.append(f"class {c}{inh} {{ {' '.join(classes[c])} }}" if classes[c] else f"class {c}{inh}")
    out += ["sensitivity s0;", "dominance { s0 }", "category c0;", "level s0:c0;", "mlsconstrain file { read } (l1 eq l2);"]
    te = hyperos_te.read_text().splitlines()
    declared = set(re.findall(r"(?m)^type ([\w-]+)\s*[,;]", "\n".join(te))) | \
        set(re.findall(r"(?m)^attribute ([\w-]+);", "\n".join(te)))
    used = {w for l in te for w in re.findall(r"[\w-]+", l.split("#")[0])}
    for n in sorted(used - declared):
        if n in types:
            out.append(f"type {n};")
        elif n in attrs:
            out.append(f"attribute {n};")
    out.append("type stub_t;")
    out += te
    out += ["role object_r;", "role object_r types { stub_t };", "role r;", "role r types { domain };",
            "user u roles { r } level s0 range s0 - s0:c0;"]
    out += [f"sid {s} u:object_r:stub_t:s0" for s in sids]
    return "\n".join(out) + "\n"


if __name__ == "__main__":
    if len(sys.argv) != 4:
        sys.exit(__doc__)
    root = Path(__file__).resolve().parents[2]
    Path(sys.argv[3]).write_text(build(Path(sys.argv[1]), Path(sys.argv[2]), root / "sepolicy/hyperos/hyperos.te"))
