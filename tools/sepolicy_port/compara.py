#!/usr/bin/env python3
"""Expand the rules of two vendor CIL fragments into (source, target, class, perm) tuples,
evaluating every attribute against the whole policy, and compare them.
Usage: compara.py <phone dir> <a.cil> <b.cil>"""
import re, sys
from collections import defaultdict
def tokens(s): return re.findall(r'"[^"]*"|\(|\)|[^\s()]+', s)
def parse(t, i=0):
    out = []
    while i < len(t):
        if t[i] == '(':
            sub, i = parse(t, i + 1); out.append(sub)
        elif t[i] == ')': return out, i + 1
        else: out.append(t[i]); i += 1
    return out, i
def stmts(p):
    r = []
    for l in open(p, errors='replace'):
        l = l.strip()
        if l.startswith('('):
            n, _ = parse(tokens(l))
            if n: r.append(n[0])
    return r
ph = sys.argv[1]
BASE = []
for f in ('plat_sepolicy.cil', '202604.cil', 'system_ext_sepolicy.cil', 'system_ext_mapping.cil', 'product_sepolicy.cil',
          'product_mapping.cil', 'plat_pub_versioned.cil', 'vendor_sepolicy.cil', 'odm_sepolicy.cil'):
    BASE += stmts(f'{ph}/{f}')

def expand(frag):
    S = BASE + frag
    types, attrs = set(), defaultdict(list)
    for s in S:
        if s[0] == 'type': types.add(s[1])
        elif s[0] == 'typeattribute': attrs.setdefault(s[1], [])
        elif s[0] == 'typeattributeset': attrs[s[1]].append(s[2])
    U = frozenset(types); cache = {}
    def ev(e):
        if isinstance(e, str):
            if e in attrs:
                if e not in cache:
                    cache[e] = frozenset()
                    acc = set()
                    for x in attrs[e]: acc |= ev(x)
                    cache[e] = frozenset(acc)
                return cache[e]
            return frozenset([e])
        if not e: return frozenset()
        op = e[0] if isinstance(e[0], str) else None
        if op == 'and':
            r = ev(e[1])
            for x in e[2:]: r &= ev(x)
            return r
        if op == 'or':
            r = frozenset()
            for x in e[1:]: r |= ev(x)
            return r
        if op == 'not': return U - ev(e[1])
        if op == 'all': return U
        r = frozenset()
        for x in e: r |= ev(x)
        return r
    out = set()
    for s in frag:
        k = s[0]
        if k in ('allow', 'dontaudit', 'auditallow'):
            perms = [x for x in s[3][1]] if isinstance(s[3][1], list) else [s[3][1]]
            for a in ev(s[1]):
                for b in ([a] if s[2] == 'self' else ev(s[2])):
                    for p in perms: out.add((k, a, b, s[3][0], p))
        elif k == 'allowx':
            def flat(v):
                r = []
                for x in v:
                    if isinstance(x, list):
                        if x and x[0] == 'range': r += list(range(int(x[1], 16), int(x[2], 16) + 1))
                        else: r += flat(x)
                    else: r.append(int(x, 16))
                return r
            vals = flat(s[3][2] if isinstance(s[3][2], list) else [s[3][2]])
            for a in ev(s[1]):
                for b in ([a] if s[2] == 'self' else ev(s[2])):
                    for v in vals: out.add(('allowx', a, b, s[3][1], v))
        elif k == 'typetransition':
            for a in ev(s[1]):
                for b in ev(s[2]):
                    out.add(('tt', a, b, s[3], s[4] if len(s) == 6 else '', s[-1]))
        elif k == 'genfscon':
            out.add(('genfs', s[1], s[2], s[3][2]))
        elif k == 'typeattributeset' and not (s[1].startswith('pe_hyperos_') or s[1].startswith('te2cil_')):
            for m in ev(s[2]): out.add(('attr', s[1], m))
        elif k == 'type':
            out.add(('type', s[1]))
    return out
a = expand(stmts(sys.argv[2])); b = expand(stmts(sys.argv[3]))
print('tuplas', len(a), len(b), 'solo en A', len(a - b), 'solo en B', len(b - a))
for x in sorted(a - b, key=str)[:8]: print(' A-B', x)
for x in sorted(b - a, key=str)[:8]: print(' B-A', x)
sys.exit(0 if a == b else 1)
