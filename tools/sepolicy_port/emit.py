#!/usr/bin/env python3
"""Write the ported HyperOS policy (hyperos.cil from port.py) as vendor sepolicy sources.

Usage: emit.py <hyperos.cil> <phone dir> <stock selinux dir> <tree sepolicy dirs,comma> <out dir> <report.json>
The phone dir holds the CIL files that port py reads and the context files of /vendor/etc/selinux
(vendor_file_contexts, vendor_property_contexts, vendor_hwservice_contexts,
vendor_service_contexts, vndservice_contexts) of a running build of this tree: they carry the
entries of system/sepolicy/vendor, which the build rejects when they appear twice
Platform names lose their _202604 suffix; the set attributes (pe_hyperos_base_typeattr_N and
the pe_hyperos_ groups of split app domains) are written inline as TE sets.
"""
import json, os, re, sys
from collections import defaultdict
sys.path.insert(0, __file__.rsplit('/', 1)[0])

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

cil, phone, stockdir, treedirs, outdir, rep = sys.argv[1:7]
S = stmts(cil)
inline = {}          # set attribute -> TE set text
for s in S:
    if s[0] == 'typeattributeset' and s[1].startswith('pe_hyperos_'):
        inline[s[1]] = s[2]
problems = defaultdict(list)

# Names a .te file of the tree dirs already declares, for instance a branch that labels one of
# the stock services before this port is regenerated on top of it: checkpolicy rejects a second
# declaration, so those are left to the tree
tree_declared = set()
for d in treedirs.split(','):
    for f in sorted(os.listdir(d)) if os.path.isdir(d) else []:
        if f.endswith('.te'):
            t = open(os.path.join(d, f), errors='replace').read()
            tree_declared |= set(re.findall(r'(?m)^\s*(?:type|attribute)\s+([\w-]+)\s*[,;]', t))
            for h in re.findall(r'(?m)^\s*hal_attribute\((\w+)\)', t):
                tree_declared |= {f'hal_{h}', f'hal_{h}_client', f'hal_{h}_server'}
left_to_tree = []

def nm(x):
    return x[:-7] if x.endswith('_202604') else x

def te_sets(e):
    """CIL set expression -> list of TE sets whose union is the expression.

    A TE set { a b -c } is (a or b) minus c, so a union whose branches carry their own
    exclusions, (or (and a (not c)) d), cannot be one set: it becomes one set per branch
    and the rule is written once for each.
    """
    if isinstance(e, str):
        if e in inline: return te_sets(inline[e])
        return [nm(e)]
    if len(e) == 1 and isinstance(e[0], list): return te_sets(e[0])
    op = e[0] if e and isinstance(e[0], str) else None
    if op == 'and':
        pos, neg = [], []
        for x in e[1:]:
            while isinstance(x, list) and len(x) == 1 and isinstance(x[0], list): x = x[0]
            if isinstance(x, list) and x and x[0] == 'not':
                n = te_sets(x[1])
                if any(i.startswith('{') and '-' in i for i in n):
                    problems['not_compuesto'].append(str(e)); return None
                neg += [w for i in n for w in i.strip('{} ').split()]
            else:
                pos.append(te_sets(x))
        if len(pos) != 1 or len(pos[0]) != 1 or '-' in pos[0][0]:
            problems['and_complejo'].append(str(e)); return None
        return ['{ ' + ' '.join(pos[0][0].strip('{} ').split() + ['-' + n for n in neg]) + ' }']
    if op == 'not':
        n = te_sets(e[1])
        if n is None or len(n) != 1: problems['not_complejo'].append(str(e)); return None
        return ['~' + n[0]]
    if op == 'all':
        return ['*']
    items = e[1:] if op == 'or' else e
    plain, branches = [], []
    for x in items:
        r = te_sets(x)
        if r is None: return None
        for i in r:
            (branches if (i.startswith('{') and ' -' in i) or i.startswith('~') else plain).append(i.strip('{} ') if not i.startswith('~') else i)
    out = (['{ ' + ' '.join(plain) + ' }'] if plain else []) + branches
    return out

def te_set_list(e):
    return te_sets(e)

def flat_perms(p):
    return [x for x in p if isinstance(x, str)] if isinstance(p, list) else [p]

def xperms(v):
    out = []
    for x in v:
        if isinstance(x, list):
            if x and x[0] == 'range': out.append(f'{x[1]}-{x[2]}')
            else: out += xperms(x)
        else: out.append(x)
    return out

te, genfs = [], []
for s in S:
    k = s[0]
    if k == 'typeattribute':
        if s[1] in inline: continue
        if nm(s[1]) in tree_declared: left_to_tree.append(nm(s[1])); continue
        te.append(f'attribute {nm(s[1])};')
    elif k == 'type':
        if nm(s[1]) in tree_declared: left_to_tree.append(nm(s[1])); continue
        te.append(f'type {nm(s[1])};')
    elif k == 'roletype':
        continue
    elif k == 'expandtypeattribute':
        names = s[1] if isinstance(s[1], list) else [s[1]]
        for n in names: te.append(f'expandattribute {nm(n)} {s[2]};')
    elif k == 'typeattributeset':
        if s[1] in inline: continue
        members = s[2]
        if any(isinstance(m, list) or m in ('and', 'or', 'not', 'all') for m in members):
            problems['typeattributeset_expr'].append(str(s)); continue
        for m in members:
            for x in (te_sets(m) or []):
                if x.startswith('~') or ' -' in x:
                    problems['miembro_con_exclusion'].append(str(s)); continue
                for t in x.strip('{} ').split():
                    te.append(f'typeattribute {t} {nm(s[1])};')
    elif k in ('allow', 'dontaudit', 'auditallow'):
        srcs = te_sets(s[1]); tgts = ['self'] if s[2] == 'self' else te_sets(s[2])
        if srcs is None or tgts is None: continue
        cls, perms = s[3][0], flat_perms(s[3][1])
        for src in srcs:
            for tgt in tgts:
                te.append(f'{k} {src} {tgt}:{cls} {{ {" ".join(perms)} }};')
    elif k == 'allowx':
        srcs = te_sets(s[1]); tgts = ['self'] if s[2] == 'self' else te_sets(s[2])
        if srcs is None or tgts is None: continue
        kind, cls, vals = s[3][0], s[3][1], s[3][2]
        vals = xperms(vals if isinstance(vals, list) else [vals])
        for src in srcs:
            for tgt in tgts:
                te.append(f'allowxperm {src} {tgt}:{cls} {kind} {{ {" ".join(vals)} }};')
    elif k == 'typetransition':
        srcs, tgts = te_sets(s[1]), te_sets(s[2])
        if srcs is None or tgts is None: continue
        for src in srcs:
            for tgt in tgts:
                if len(s) == 6:
                    te.append(f'type_transition {src} {tgt}:{s[3]} {nm(s[5])} {s[4]};')
                else:
                    te.append(f'type_transition {src} {tgt}:{s[3]} {nm(s[4])};')
    elif k == 'genfscon':
        ctx = s[3]
        genfs.append(f'genfscon {s[1]} {s[2]} u:object_r:{nm(ctx[2])}:s0')
    else:
        problems['sin_convertir'].append(str(s))

# Types that exist once this policy is in: ours (unversioned public and vendor) and the ported ones.
known = set()
for f in ('plat_pub_versioned.cil', 'vendor_sepolicy.cil'):
    for s in stmts(f'{phone}/{f}'):
        if s[0] in ('type', 'typeattribute'): known.add(nm(s[1]))
for s in S:
    if s[0] in ('type', 'typeattribute'): known.add(nm(s[1]))

def ctx_type(c):
    m = re.search(r'u:object_r:([^:\s]+):s0', c); return m.group(1) if m else None

def merge(name, ours_files, key=lambda l: l.split()[0]):
    have = set()
    for f in ours_files:
        try:
            for l in open(f, errors='replace'):
                l = l.strip()
                if l and not l.startswith('#'): have.add(key(l))
        except FileNotFoundError:
            pass
    out, skipped, unknown = [], 0, []
    for l in open(f'{stockdir}/{name}', errors='replace'):
        l = l.strip()
        if not l or l.startswith('#'): continue
        # A vendor entry may not label /data outside /data/vendor: stock writes the Qualcomm
        # /data/(misc|vendor)/hbtp, and only its /data/vendor half is the vendor's
        if name == 'vendor_file_contexts' and l.startswith('/data/(misc|vendor)/'):
            l = '/data/vendor/' + l[len('/data/(misc|vendor)/'):]
        if key(l) in have: skipped += 1; continue
        t = ctx_type(l)
        if t and t not in known: unknown.append(l); continue
        out.append(l)
    return out, skipped, unknown

trees = treedirs.split(',')
report = {'problems': {k: len(v) for k, v in problems.items()}, 'problem_examples': {k: v[:3] for k, v in problems.items()},
          'declared_by_the_tree': sorted(left_to_tree)}
files = {}
for name, ours_name, key in (
        ('vendor_file_contexts', 'file_contexts', lambda l: l.split()[0]),
        ('vendor_property_contexts', 'property_contexts', lambda l: l.split()[0]),
        ('vendor_hwservice_contexts', 'hwservice_contexts', lambda l: l.split()[0]),
        ('vendor_service_contexts', 'service_contexts', lambda l: l.split()[0]),
        ('vndservice_contexts', 'vndservice_contexts', lambda l: l.split()[0])):
    if not os.path.isfile(f'{phone}/{name}'):
        sys.exit(f'missing {phone}/{name}: without it the entries of system/sepolicy/vendor are written twice')
    ours = [f'{phone}/{name}'] + [f'{d}/{ours_name}' for d in trees]
    out, skipped, unknown = merge(name, ours, key)
    files[ours_name] = out
    report[ours_name] = {'added': len(out), 'already_ours': skipped, 'unknown_type': len(unknown), 'unknown_examples': unknown[:5]}

HEADER = ('# Ported from the HyperOS OS3.0.8.0 vendor policy of mondrian by\n'
          '# tools/sepolicy_port (port.py and emit.py); do not edit by hand.\n')
os.makedirs(outdir, exist_ok=True)
# checkpolicy wants a type or attribute declared before any statement that names it, which CIL
# does not: declarations first, then typeattribute and expandattribute, then the rules. Stable
# inside each group, so the output stays comparable.
def te_order(line):
    kw = line.split(' ', 1)[0]
    if kw == 'attribute': return 0
    if kw == 'type': return 1
    if kw in ('typeattribute', 'expandattribute'): return 2
    return 3
te.sort(key=te_order)
open(f'{outdir}/hyperos.te', 'w').write(HEADER + '\n'.join(te) + '\n')
open(f'{outdir}/genfs_contexts', 'w').write(HEADER + '\n'.join(genfs) + '\n')
for n, lines in files.items():
    open(f'{outdir}/{n}', 'w').write(HEADER + '\n'.join(lines) + '\n')
json.dump(report, open(rep, 'w'), indent=1)
print('te', len(te), 'genfs', len(genfs), {n: len(v) for n, v in files.items()}, 'problemas', report['problems'],
      'declarados por el arbol', len(left_to_tree))
