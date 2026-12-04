#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Which `avc: denied` lines of a log the vendor policy of this tree would allow.

usage: avc.py <avc log> <dir with the CIL files of a build> <vendor cil with the port> <sepolicy/hyperos dir>

<dir> holds plat_sepolicy.cil, 202604.cil, plat_pub_versioned.cil, system_ext_sepolicy.cil,
system_ext_mapping.cil, product_sepolicy.cil, product_mapping.cil and odm_sepolicy.cil.
<vendor cil with the port> is the phone's vendor_sepolicy.cil followed by the CIL that te2cil.py
writes from sepolicy/hyperos.

Each denial is checked against every allow rule with its attributes expanded. A denial whose
object carries a generic label (sysfs, mnt_vendor_file) is checked again with the label that
genfs_contexts or file_contexts of sepolicy/hyperos would give its path. Denials without a
path take it from another denial of the same domain, device and file name. xperms are not
checked, and the label is picked by longest prefix, so the result is an estimate: only a build
that passes checkpolicy and checkfc, run on the device, confirms it.
"""
import collections
import re
import sys
from pathlib import Path

BASE = ("plat_sepolicy.cil", "202604.cil", "plat_pub_versioned.cil", "system_ext_sepolicy.cil",
        "system_ext_mapping.cil", "product_sepolicy.cil", "product_mapping.cil")
FILE_CLASSES = {"file", "dir", "chr_file", "lnk_file", "fifo_file", "sock_file", "blk_file"}
PATH_FS = {"sysfs", "proc", "debugfs", "tracefs", "cgroup", "selinuxfs", "configfs"}


def parse(text):
    """The s-expressions of a CIL file as nested lists."""
    stack = [[]]
    for tok in re.findall(r'\(|\)|"[^"]*"|[^\s()]+', re.sub(r";[^\n]*", "", text)):
        if tok == "(":
            stack.append([])
        elif tok == ")":
            done = stack.pop()
            stack[-1].append(done)
        else:
            stack[-1].append(tok)
    return stack[0]


class Policy:
    def __init__(self, files):
        self.types = set()
        self.sets = collections.defaultdict(list)
        self.index = collections.defaultdict(list)
        allows = []
        for f in files:
            for n in parse(Path(f).read_text(errors="replace")):
                if not isinstance(n, list) or not n:
                    continue
                if n[0] == "type":
                    self.types.add(n[1])
                elif n[0] in ("typeattributeset", "typealiasactual"):
                    self.sets[n[1]].append(n[2])
                elif n[0] == "allow" and len(n) == 4:
                    allows.append(n[1:])
        self.all = set(self.types)
        self.cache = {}
        for s, t, cp in allows:
            if not isinstance(cp, list) or len(cp) < 2:
                continue
            perms = cp[1] if isinstance(cp[1], list) else [cp[1]]
            if any(isinstance(p, list) for p in perms):
                continue
            for p in perms:
                self.index[(cp[0], p)].append((s, t))

    def expr(self, e):
        if isinstance(e, str):
            return self.all if e == "all" else self.name(e)
        if e[0] == "and":
            r = self.expr(e[1])
            for x in e[2:]:
                r = r & self.expr(x)
            return r
        if e[0] in ("or", "xor"):
            r = set()
            for x in e[1:]:
                r |= self.expr(x)
            return r
        if e[0] == "not":
            return self.all - self.expr(e[1])
        r = set()
        for x in e:
            r |= self.expr(x)
        return r

    def name(self, n):
        if n in self.cache:
            return self.cache[n]
        self.cache[n] = set()
        r = {n} if n in self.types else set()
        for e in self.sets.get(n, []):
            r |= self.expr(e)
        self.cache[n] = r
        return r

    def allowed(self, s, t, c, p):
        for sn, tn in self.index.get((c, p), ()):
            if s in self.name(sn) and ((tn == "self" and s == t) or t in self.name(tn)):
                return True
        return False


class Labels:
    def __init__(self, hyperos):
        self.gen = collections.defaultdict(list)
        for l in (hyperos / "genfs_contexts").read_text().splitlines():
            m = re.match(r"genfscon (\S+) (\S+) u:object_r:(\S+):s0", l)
            if m:
                self.gen[m.group(1)].append((m.group(2), m.group(3)))
        self.fc = []
        for l in (hyperos / "file_contexts").read_text().splitlines():
            if l.startswith("#") or not l.strip():
                continue
            f = l.split()
            try:
                self.fc.append((re.compile("^" + f[0] + "$"), f[0], f[-1].split(":")[2]))
            except re.error:
                pass

    def of(self, path, fs):
        if fs in PATH_FS:
            rel = path
            if fs == "sysfs" and path.startswith("/sys/"):
                rel = path[4:]
            if fs == "proc" and path.startswith("/proc/"):
                rel = path[5:]
            best = None
            for pre, ty in self.gen.get(fs, ()):
                if rel == pre or rel.startswith(pre.rstrip("/") + "/"):
                    if best is None or len(pre) > len(best[0]):
                        best = (pre, ty)
            if best:
                return best[1]
        best = None
        for rx, raw, ty in self.fc:
            if rx.match(path) and (best is None or len(raw) > len(best[0])):
                best = (raw, ty)
        return best[1] if best else None


def denials(lines):
    """(domain, object type, class, permission, path, dev, name) per denied permission."""
    out = []
    for l in lines:
        m = re.search(r"denied\s+\{ ([^}]*) \}", l)
        s = re.search(r"scontext=u:r:(\S+?):s0", l)
        t = re.search(r"tcontext=u:(?:object_r|r):(\S+?):s0", l)
        c = re.search(r"tclass=(\S+)", l)
        if not (m and s and t and c):
            continue
        get = lambda k: (re.search(k + r'="([^"]*)"', l) or [None, None])[1]
        for p in m.group(1).split():
            out.append((s.group(1), t.group(1), c.group(1), p, get("path"), get("dev"), get("name")))
    return out


def classify(pol, labels, events):
    known = {}
    for s, t, c, p, path, dev, name in events:
        if path and dev:
            known[(s, dev, path.rsplit("/", 1)[-1])] = path
    res = collections.Counter()
    detail = collections.defaultdict(collections.Counter)
    for s, t, c, p, path, dev, name in events:
        new = None
        if pol.allowed(s, t, c, p):
            kind = "allowed by a rule with the current name"
        else:
            path = path or known.get((s, dev, name))
            if path and c in FILE_CLASSES:
                new = labels.of(path, dev or "")
            if new and new != t and pol.allowed(s, new, c, p):
                kind = "allowed after relabeling with the port"
            elif new and new != t:
                kind = "relabeled but not allowed"
            elif c in FILE_CLASSES and not path:
                kind = "object without a path"
            elif c in FILE_CLASSES:
                kind = "no new label in the port"
            else:
                kind = "not allowed (domain, socket or binder)"
        res[kind] += 1
        detail[kind][(s, t, new or "-", c, p)] += 1
    return res, detail


def main(argv):
    log, cil, vendor, hyperos = (Path(a) for a in argv[1:5])
    pol = Policy([cil / f for f in BASE] + [vendor, cil / "odm_sepolicy.cil"])
    res, detail = classify(pol, Labels(hyperos), denials(log.read_text(errors="replace").splitlines()))
    for kind, n in res.most_common():
        print(n, kind)
    for kind in res:
        if kind.startswith("allowed"):
            continue
        print("\n###", kind)
        for (s, t, new, c, p), n in detail[kind].most_common(15):
            print(n, s, t, "->", new, c, p)


if __name__ == "__main__":
    if len(sys.argv) != 5:
        sys.exit(__doc__)
    main(sys.argv)
