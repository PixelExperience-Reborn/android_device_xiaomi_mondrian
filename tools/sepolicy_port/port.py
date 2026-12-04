#!/usr/bin/env python3
"""Port the HyperOS vendor policy (CIL, vendor version 31.0) to our vendor policy (202604).

Usage: port.py <stock vendor_sepolicy.cil> <phone dir with plat/mapping/vendor CIL> <out.cil> <report.json>
- X_31_0 platform names are translated through the phone's mapping/31.0.cil into the
  current public types (X_202604 in vendor CIL); a name that maps to several becomes an
  attribute pe_hyperos_X; one that maps to none is dropped (and the rule if it empties).
- Types already declared by our policy are not redeclared; base_typeattr_N are renamed.
- Stock neverallows are left out (ours, from system/sepolicy, are what the build checks).
"""
import json, re, sys
from collections import defaultdict

def tokens(s): return re.findall(r'\(|\)|[^\s()]+', s)
def parse(t, i=0):
    out = []
    while i < len(t):
        if t[i] == '(':
            sub, i = parse(t, i + 1); out.append(sub)
        elif t[i] == ')':
            return out, i + 1
        else:
            out.append(t[i]); i += 1
    return out, i
def stmts(path):
    res = []
    for line in open(path, errors='replace'):
        line = line.strip()
        if line.startswith('('):
            n, _ = parse(tokens(line))
            if n: res.append(n[0])
    return res
def dump(n): return '(' + ' '.join(dump(x) if isinstance(x, list) else x for x in n) + ')' if isinstance(n, list) else n

APP_DOMAINS = {'untrusted_app', 'priv_app', 'platform_app'}
stock_path, phone, out_path, rep_path = sys.argv[1:5]
# Stock rules that break neverallows of the Android 17 platform (binder on hwservice types,
# which are not processes, and a lookup of the HIDL Bluetooth HAL): they cannot build.
from pathlib import Path as _P
DROP = {l.strip() for l in (_P(__file__).parent / 'neverallow_drops.txt').read_text().splitlines() if l.strip()}
ours = []
for f in ('plat_sepolicy.cil', 'system_ext_sepolicy.cil', 'product_sepolicy.cil', 'plat_pub_versioned.cil',
          'vendor_sepolicy.cil', 'odm_sepolicy.cil', '202604.cil'):
    ours += stmts(f'{phone}/{f}')
declared = set()
for s in ours:
    if s[0] in ('type', 'typeattribute', 'typealias', 'class', 'common') and len(s) > 1:
        declared.add(s[1])
pub = {s[1] for s in stmts(f'{phone}/plat_pub_versioned.cil') if s[0] in ('typeattribute', 'type')}
m31 = defaultdict(set)
for f in ('map31.cil', 'map31compat.cil'):
    for s in stmts(f'{phone}/{f}'):
        if s[0] == 'typeattributeset' and s[1].endswith('_31_0') and isinstance(s[2], list):
            m31[s[1]] |= {x for x in s[2] if isinstance(x, str)}
our_vendor = stmts(f'{phone}/vendor_sepolicy.cil')
our_genfs = {(s[1], s[2]) for s in ours if s[0] == 'genfscon'}

stock = stmts(stock_path)
# Unversioned attributes of the stock public policy (the QTI system_ext part of HyperOS,
# e.g. vendor_hal_*): our platform does not have them, so the vendor declares them.
stock_pub = stmts(stock_path.replace('vendor_sepolicy.cil', 'plat_pub_versioned.cil'))
pub_attrs = [s[1] for s in stock_pub if s[0] == 'typeattribute' and not s[1].endswith('_31_0')
             and s[1] not in declared]
# Set expressions of the stock public policy (base_typeattr_N_31_0) that the vendor
# rules use: their definitions come along, translated like any other rule.
used_base = set(re.findall(r'base_typeattr_\d+_31_0', open(stock_path).read()))
pub_base = [s for s in stock_pub if s[0] in ('typeattribute', 'typeattributeset')
            and s[1] in used_base]
stock = [['typeattribute', a] for a in pub_attrs] + pub_base + stock
stock_declared = {s[1] for s in stock if s[0] in ('type', 'typeattribute')}
report = {'dropped_names': defaultdict(int), 'groups': {}, 'skipped_types': [], 'dropped_rules': 0, 'genfs_dupes': [], 'pub_attrs': pub_attrs}
extra = []
cache = {}

def tr(name):
    """Translate one name; returns a name or None to drop."""
    if name in cache: return cache[name]
    r = name
    if re.fullmatch(r'base_typeattr_\d+(_31_0)?', name):
        # Attributes the compiler made for set expressions ({a -b}) of the stock policy:
        # their own name, defined by their stock typeattributeset, never ours.
        r = 'pe_hyperos_' + name.removesuffix('_31_0')
    elif name.endswith('_31_0'):
        cur = sorted(c + '_202604' for c in m31.get(name, set()) if c + '_202604' in pub)
        base = name[:-5]
        # A 31.0 type split since then: app domains keep every successor (today's apps
        # run in the newer ones); any other type keeps only its own name, so the newer
        # subtypes (userdir files, proc and sysfs nodes, props) stay as AOSP protects them.
        if len(cur) > 1 and base + '_202604' in pub and base not in APP_DOMAINS:
            cur = [base + '_202604']
        if not cur:
            cur = [base + '_202604'] if base + '_202604' in pub else []
        if not cur:
            r = None
        elif len(cur) == 1:
            r = cur[0]
        else:
            g = 'pe_hyperos_' + name[:-5]
            extra.append(f'(typeattribute {g})')
            extra.append(f'(typeattributeset {g} ({" ".join(cur)}))')
            report['groups'][name] = cur
            r = g
    elif name in declared or name in stock_declared:
        r = name
    if r is None: report['dropped_names'][name] += 1
    cache[name] = r
    return r

KEYWORDS = {'all', 'and', 'or', 'not', 'xor', 'self', 'eq', 'neq', 'dom', 'domby', 'incomp', 'range',
            'ioctl', 'nlmsg', 'file', 'dir', 'lnk_file', 'chr_file', 'blk_file', 'sock_file', 'fifo_file', 'any'}

def walk(n):
    if isinstance(n, list):
        out = []
        for x in n:
            y = walk(x)
            if y is None: continue
            out.append(y)
        return out
    return n

out = []
for s in stock:
    k = s[0]
    if k in ('neverallow', 'neverallowx'): continue
    if k in ('type', 'roletype', 'typeattribute') and s[-1] in declared and not s[-1].startswith('base_typeattr_'):
        report['skipped_types'].append(s[-1]); continue
    if k == 'genfscon':
        if (s[1], s[2]) in our_genfs: report['genfs_dupes'].append(f'{s[1]} {s[2]}'); continue
        ctx = s[3]
        t = tr(ctx[2]) if isinstance(ctx, list) else None
        if not t: report['dropped_rules'] += 1; continue
        ctx = [ctx[0], ctx[1], t, ctx[3]]
        out.append(dump(['genfscon', s[1], s[2], ctx])); continue
    if k in ('allow', 'dontaudit', 'auditallow', 'allowx') and dump(s).replace('_31_0', '') in DROP:
        report.setdefault('neverallow_dropped', []).append(dump(s)); continue
    if k in ('allow', 'dontaudit', 'auditallow', 'allowx'):
        a, b = tr(s[1]), (s[2] if s[2] == 'self' else tr(s[2]))
        if not a or not b: report['dropped_rules'] += 1; continue
        out.append(dump([k, a, b] + s[3:])); continue
    if k == 'typetransition':
        names = [tr(x) for x in (s[1], s[2])] + [s[3]] + ([s[4]] if len(s) == 6 else []) + [tr(s[-1])]
        if None in names: report['dropped_rules'] += 1; continue
        out.append(dump(['typetransition'] + names)); continue
    if k == 'typeattributeset':
        attr = tr(s[1])
        if not attr: report['dropped_rules'] += 1; continue
        def expr(e):
            if isinstance(e, str):
                return e if e in KEYWORDS else tr(e)
            r = [expr(x) for x in e]
            if e and e[0] in ('and', 'or', 'not', 'xor', 'all'):
                if None in r[1:]:
                    if e[0] == 'or': r = [x for x in r if x is not None]
                    else: return None
                return r
            return [x for x in r if x is not None]
        body = expr(s[2])
        if body is None: report['dropped_rules'] += 1; continue
        if body == [] : continue
        out.append(dump(['typeattributeset', attr, body])); continue
    if k in ('type', 'roletype', 'typeattribute', 'expandtypeattribute'):
        out.append(dump(s[:-1] + [tr(s[-1]) or s[-1]]) if k != 'expandtypeattribute' else dump(s)); continue
    report['dropped_rules'] += 1
    report.setdefault('unhandled', defaultdict(int))[k] += 1

open(out_path, 'w').write('\n'.join(dict.fromkeys(extra)) + '\n' + '\n'.join(out) + '\n')
report['dropped_names'] = dict(sorted(report['dropped_names'].items(), key=lambda kv: -kv[1]))
json.dump(report, open(rep_path, 'w'), indent=1, default=dict)
print('reglas', len(out), 'grupos', len(report['groups']), 'nombres descartados', len(report['dropped_names']),
      'reglas descartadas', report['dropped_rules'], 'tipos ya declarados', len(report['skipped_types']),
      'genfs duplicados', len(report['genfs_dupes']))
