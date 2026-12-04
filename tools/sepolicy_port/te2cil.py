#!/usr/bin/env python3
"""Independent reader of the emitted TE subset, back to vendor CIL, to check emit.py.
Usage: te2cil.py <hyperos.te> <genfs_contexts> <plat_pub_versioned.cil> <out.cil>"""
import re, sys
te, genfs, pubf, out = sys.argv[1:5]
pub = set(re.findall(r'^\((?:typeattribute|type) (\S+)_202604\)', open(pubf).read(), re.M))
def v(n):
    return n + '_202604' if n in pub else n
attrs = {}
lines = []
def setexpr(txt):
    txt = txt.strip()
    if txt == '*': return 'all_cil'
    if txt.startswith('~'):
        key = 'not ' + txt
        inner = setexpr(txt[1:])
        expr = f'(not ({inner}))'
    elif txt.startswith('{'):
        items = txt.strip('{} ').split()
        pos = [v(i) for i in items if not i.startswith('-')]
        neg = [v(i[1:]) for i in items if i.startswith('-')]
        if not neg and len(pos) == 1: return pos[0]
        if len(pos) > 1 and neg:
            u = setexpr('{ ' + ' '.join(i for i in items if not i.startswith('-')) + ' }')
            pos = [u]
        expr = f'((and ({pos[0]}) ((not ({" ".join(neg)})))))' if neg else f'({" ".join(pos)})'
    else:
        return v(txt)
    if expr not in attrs:
        name = f'te2cil_set_{len(attrs)}'
        attrs[expr] = name
        lines.append(f'(typeattribute {name})')
        lines.append(f'(typeattributeset {name} {expr})')
    return attrs[expr]
SET = r'(\{[^}]*\}|~\{[^}]*\}|~\S+|\S+)'
for raw in open(te):
    l = raw.strip()
    if not l or l.startswith('#'): continue
    m = re.fullmatch(r'(allow|dontaudit|auditallow) ' + SET + ' ' + SET + r':(\S+) \{ ([^}]*) \};', l)
    if m:
        k, s, t, c, p = m.groups()
        lines.append(f'({k} {setexpr(s)} {"self" if t == "self" else setexpr(t)} ({c} ({p})))'); continue
    m = re.fullmatch(r'allowxperm ' + SET + ' ' + SET + r':(\S+) (\S+) \{ ([^}]*) \};', l)
    if m:
        s, t, c, kind, vals = m.groups()
        vs = ' '.join(f'(range {a} {b})' if '-' in x else x for x in vals.split() for a, b in [x.split('-') if '-' in x else (x, x)])
        lines.append(f'(allowx {setexpr(s)} {"self" if t == "self" else setexpr(t)} ({kind} {c} ({vs})))'); continue
    m = re.fullmatch(r'type_transition ' + SET + ' ' + SET + r':(\S+) (\S+)(?: ("[^"]*"))?;', l)
    if m:
        s, t, c, n, name = m.groups()
        lines.append(f'(typetransition {setexpr(s)} {setexpr(t)} {c} {name + " " if name else ""}{n})'); continue
    m = re.fullmatch(r'attribute (\S+);', l)
    if m: lines.append(f'(typeattribute {m.group(1)})'); continue
    m = re.fullmatch(r'type (\S+);', l)
    if m: lines.append(f'(type {m.group(1)})'); lines.append(f'(roletype object_r {m.group(1)})'); continue
    m = re.fullmatch(r'typeattribute (\S+) (\S+);', l)
    if m: lines.append(f'(typeattributeset {v(m.group(2))} ({v(m.group(1))}))'); continue
    m = re.fullmatch(r'expandattribute (\S+) (\S+);', l)
    if m: lines.append(f'(expandtypeattribute ({m.group(1)}) {m.group(2)})'); continue
    sys.exit(f'no entiendo: {l}')
for raw in open(genfs):
    l = raw.strip()
    if not l or l.startswith('#'): continue
    _, fs, path, ctx = l.split()
    t = ctx.split(':')[2]
    lines.append(f'(genfscon {fs} {path} (u object_r {t} ((s0) (s0))))')
open(out, 'w').write('\n'.join(lines) + '\n')
print('lineas', len(lines), 'conjuntos', len(attrs))
