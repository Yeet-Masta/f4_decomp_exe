#!/usr/bin/env python3
"""Link Fallout 4 with an ordinary linker (lld-link), from object files. clang_exe.py --link uses this; it compiles, chooses and checks the functions.

The source has the game's code and not its data: strings, class tables, the starting values of global variables. So your own executable is turned into one object
file first (game.obj): its data, and the code of the functions that are not built from source. Each piece keeps its place, because the game's code reaches its
data by distance. A function that is built from source is wiped from it, except for a jump to the new one for what still calls the old address. Every source
file becomes an object file whose names are addresses (g_<address>: in the game, f_<address>: a function built from source), so that all files mean the same by
the same name. lld-link does the rest: it places the new code, fills in every reference and writes the tables for exceptions and for moving the program.

With alone (clang_exe.py --data-only), none of the game's code goes in: every pointer to a function leads to the new one, and what the game's compiler and linker made
themselves (steps from a base class back to the whole object, calls to imported functions) is written anew. The place of the old code stays empty, so that anything that still went there would stop at once.

Afterwards the header gets the places of the game's import and export tables, which lie in its data. game.obj holds the game's code and data: never share it."""
import collections, os, shutil, struct, subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
CODE, READ, WRITE, RUN, DATA, ZERO = 0x20, 0x40000000, 0x80000000, 0x20000000, 0x40, 0x80
ADDR64, ADDR32NB, REL32 = 1, 3, 4


class Coff:
    """An object file being written."""
    def __init__(self): self.sections = []; self.symbols = []; self.index = {}

    def section(self, name, data, flags, align, relocations, size=None):
        """relocations: [(offset, kind, symbol's index)]. Gives the section's own symbol."""
        self.sections.append((name, data, flags | {1: 0x100000, 2: 0x200000, 4: 0x300000, 8: 0x400000, 16: 0x500000, 32: 0x600000, 64: 0x700000, 4096: 0xd00000}[align], relocations, len(data) if size is None else size))
        self.symbols.append((name, 0, len(self.sections), 3)); return len(self.symbols) - 1

    def define(self, name, section, value): self.symbols.append((name, value, section, 2)); self.index[name] = len(self.symbols) - 1

    def extern(self, name):
        if name not in self.index: self.symbols.append((name, 0, 0, 2)); self.index[name] = len(self.symbols) - 1
        return self.index[name]

    def write(self, path):
        text = bytearray(4)
        def named(n, header):
            b = n.encode()
            if len(b) <= 8: return b.ljust(8, b'\0')
            at = len(text); text.extend(b + b'\0'); return (b'/%d' % at).ljust(8, b'\0') if header else struct.pack('<II', 0, at)
        big = len(self.sections) > 0xfff0
        if big: raise ValueError('too many sections')
        at = 20 + 40 * len(self.sections); head = b''; body = []
        for name, data, flags, rel, size in self.sections:
            zero = flags & ZERO; raw = 0 if zero or not data else at; at += 0 if zero else len(data); r = b''.join(struct.pack('<IIH', at_, symbol, kind) for at_, kind, symbol in rel); n = len(rel)
            if n >= 0xffff: r = struct.pack('<IIH', n + 1, 0, 0) + r; flags |= 0x01000000; n = 0xffff
            head += named(name, True) + struct.pack('<IIIIIIHHI', 0, 0, size, raw, at if rel else 0, 0, n, 0, flags); at += len(r); body += [b'' if zero else data, r]
        symbols = b''.join(named(n, False) + struct.pack('<IhHBB', v, s, 0, c, 0) for n, v, s, c in self.symbols); struct.pack_into('<I', text, 0, len(text))
        Path(path).write_bytes(struct.pack('<HHIIIHH', 0x8664, len(self.sections), 0, at, len(self.symbols), 0, 0) + head + b''.join(body) + symbols + text)


def layout(image):
    d = image.data; pe = struct.unpack_from('<I', d, 60)[0]; opt = pe + 24; first = opt + struct.unpack_from('<H', d, pe + 20)[0]
    return opt, [(d[q:q + 8].rstrip(b'\0').decode(), *struct.unpack_from('<IIII', d, q + 8), struct.unpack_from('<I', d, q + 36)[0]) for q in range(first, first + 40 * struct.unpack_from('<H', d, pe + 6)[0], 40)]


def game(image, pointers, new, size, used, path, alone=None):
    """game.obj. pointers: the places the loader adjusts; new: the functions built from source; used: the addresses the other files refer to;
    alone: gives the name of what replaces the code at an address, where none of the game's own code is to go in."""
    opt, order = layout(image); d = image.data; o = Coff(); S = {n: (va, vs, rs, ro) for n, vs, va, rs, ro, _ in order}; T = S['.text']
    raw = lambda s, n: bytearray(d[s[3]:s[3] + min(s[2], n)].ljust(n, b'\0')); text = raw(T, T[1])
    for n, vs, va, rs, ro, fl in order:   # code in a section of its own right behind it
        if fl & RUN and n != '.text': text += bytes(va - T[0] - len(text)) + raw(S[n], vs)
    start = min(S['.data'][2], S['.data'][1]); parts = [('.text', T[0], text, CODE | READ | RUN), ('.rdata', S['.rdata'][0], raw(S['.rdata'], S['.rdata'][1]), DATA | READ), ('.data', S['.data'][0], raw(S['.data'], start), DATA | READ | WRITE)]
    parts += [(n, S[n][0], raw(S[n], S[n][1]), DATA | READ | f) for n, f in (('.tls', WRITE), ('.rsrc', 0)) if n in S]; other = {n for n, *_ in order} - {n for n, *_ in parts} - {'.pdata', '.reloc'} - {n for n, *_, fl in order if fl & RUN}
    if other: raise RuntimeError('the executable has sections this does not know: %s' % ', '.join(sorted(other)))
    rel = collections.defaultdict(list); gone = bytearray(len(text) + 16)
    if alone: text = parts[0][2]; text[:] = bytes(len(text)); gone[:] = b'\1' * len(gone)
    for x in () if alone else new:   # wiped, but for the jump
        at = x - image.base - T[0]; n = max(size[x], 5); text[at:at + n] = b'\xe9' + bytes(4) + b'\xcc' * (n - 5); rel['.text'].append((at + 1, REL32, o.extern('f_%x' % x))); gone[at:at + n] = b'\1' * n
    if alone:   # the names first: the sections' own come right behind them
        for rva in sorted(pointers):
            v = struct.unpack('<Q', image.read(image.base + rva, 8))[0]
            if T[0] <= v - image.base < T[0] + len(text) and not T[0] <= rva < T[0] + len(text): o.extern(alone(v))
    symbol = {}
    for k, (name, va, b, fl) in enumerate(parts): symbol[name] = k + len(o.symbols)
    base = len(o.symbols)
    def inside(rva):   # which part a place in the game is in
        for k, (name, va, b, _) in enumerate(parts):
            if va <= rva < va + (S['.data'][1] if name == '.data' else len(b)): return k, name, va
        raise ValueError('%#x is in no section' % rva)
    for rva in sorted(pointers):
        k, name, va = inside(rva); at = rva - va
        if name == '.text' and gone[at]: continue
        b = parts[k][2]; to = struct.unpack_from('<Q', b, at)[0] - image.base; j, _, first = inside(to)
        if alone and j == 0: struct.pack_into('<Q', b, at, 0); rel[name].append((at, ADDR64, o.extern(alone(to + image.base)))); continue
        struct.pack_into('<Q', b, at, to - first); rel[name].append((at, ADDR64, base + j))
    where = next((k for k, x in enumerate(parts) if x[0] == '.rsrc'), None); rsrc = parts[where][2] if where is not None else None
    def tree(at):   # the resources' own table holds places in the program
        named_, ids = struct.unpack_from('<HH', rsrc, at + 12)
        for i in range(named_ + ids):
            q = struct.unpack_from('<I', rsrc, at + 16 + 8 * i + 4)[0]
            if q >> 31: tree(q & 0x7fffffff)
            else: struct.pack_into('<I', rsrc, q, struct.unpack_from('<I', rsrc, q)[0] - S['.rsrc'][0]); rel['.rsrc'].append((q, ADDR32NB, base + where))
    if rsrc: tree(0)
    for name, va, b, fl in parts: assert o.section(name, bytes(b), fl, 16 if name in ('.rsrc', '.tls') else 4096, rel[name]) == symbol[name]
    tail = S['.data'][1] - start; o.section('.bss', b'', ZERO | READ | WRITE, 1, [], tail)
    # the exception table, without the functions that are gone
    p = raw(S['.pdata'], S['.pdata'][1]); out = bytearray(); r = []
    for lo, hi, info in struct.iter_unpack('<III', p[:len(p) // 12 * 12]):
        if not lo or gone[lo - T[0]]: continue
        k, name, va = inside(info & ~1); n = len(out); out += struct.pack('<III', lo - T[0], hi - T[0], info - va); r += [(n, ADDR32NB, base), (n + 4, ADDR32NB, base), (n + 8, ADDR32NB, base + k)]
    o.section('.pdata', bytes(out), DATA | READ, 4, r)
    limit = S['.data'][0] + start; bss = len(parts) + 1; u64 = lambda i: struct.unpack_from('<II', d, opt + 112 + 8 * i)[0] + image.base
    for name, x in [('g_%x' % x, x) for x in used] + [(n, u64(i)) for n, i in (('_tls_used', 9), ('_load_config_used', 10)) if u64(i) > image.base] + ([] if alone else [('game_start', struct.unpack_from('<I', d, opt + 16)[0] + image.base)]):
        rva = x - image.base
        if name in o.index: continue
        k, _, va = inside(rva)
        if k == 2 and rva >= limit: o.define(name, bss, rva - limit)
        else: o.define(name, k + 1, rva - va)
    o.write(path)


def source(path, new, pieces, entries, tls, names):
    """The object file of one source file. pieces: {section: (data, align, flags, references)} as clang_exe.py's link() gives them, entries: exception
    entries, new: {function's address: (section, offset)}, names: what the runtime file's functions are called. Gives the game's addresses it needs."""
    o = Coff(); used = set(); own = {}
    order = sorted(pieces)
    for k, s in enumerate(order): own[s] = k
    o.symbols = [None] * len(order); body = []
    for s in order:
        data, align, flags, rels = pieces[s]; b = bytearray(data); r = []
        for off, kind, (what, x, value) in rels:
            if kind == 11: struct.pack_into('<i', b, off, struct.unpack_from('<i', b, off)[0] + tls[x]); continue
            call = 4 <= kind <= 9 and flags & CODE and b[off - 1] in (0xe8, 0xe9); fmt = '<q' if kind == 1 else '<i'
            if what == 's': to = own[x]; struct.pack_into(fmt, b, off, struct.unpack_from(fmt, b, off)[0] + value)
            elif what == 'f' and call and x in names['new']: to = o.extern('f_%x' % x)
            elif what in 'fg' and x < names['base'] + 0x1000:   # before the first section (a table's start, less its first index): counted from the linker's own name for the beginning
                to = o.extern('__ImageBase'); struct.pack_into(fmt, b, off, struct.unpack_from(fmt, b, off)[0] + x - names['base'])
            elif what in 'fg' and x in names.get('other', ()): to = o.extern(names['other'][x])   # --data-only: what replaces the game's code
            elif what == 'f' and names.get('alone') and x in names['new']: to = o.extern('f_%x' % x)
            elif what in 'fg': to = o.extern('g_%x' % x); used.add(x)
            elif what == 'r': to = o.extern('r_' + x)
            elif what == 'i': to = o.extern('g_%x' % names['imports'][x]); used.add(names['imports'][x])
            elif what == 'j': to = o.extern('j_' + x)
            elif what == 'q': to = o.extern('p_' + x)
            else: to = o.extern('p_%x' % x)
            r.append((off, kind, to))
        body.append((s, bytes(b), min(align, 64), flags, r))
    fixed = o.symbols; o.symbols = fixed[len(order):]; shift = len(order); extra = o.symbols; o.symbols = []
    for s, b, align, flags, r in body: o.section('.f4code' if flags & CODE else '.f4data', b, (CODE | READ | RUN) if flags & CODE else (DATA | READ), align, r)
    o.symbols += extra; pd = bytearray(); r = []
    for s, lo, hi, x, v in entries: n = len(pd); pd += struct.pack('<iii', lo, hi, v); r += [(n, ADDR32NB, own[s]), (n + 4, ADDR32NB, own[s]), (n + 8, ADDR32NB, own[x])]
    if pd: o.section('.pdata', bytes(pd), DATA | READ, 4, r)
    for name, (s, v) in new.items(): o.define(name, own[s] + 1, v)
    o.write(path); return used


def stubs(path, calls, pointers, imports):
    """Calls to imported functions that the source does not know as imported, and pointers to functions that it takes for imported."""
    o = Coff(); used = set()
    for x in sorted(calls): i = o.extern('g_%x' % imports[x]); used.add(imports[x]); o.section('.f4code', b'\xff\x25' + bytes(4), CODE | READ | RUN, 16, [(2, REL32, i)]); o.define('j_' + x, len(o.sections), 0)
    for x in sorted(pointers, key=str):   # a place in the game, or the name of a function in the runtime file
        own = isinstance(x, str); i = o.extern('r_' + x if own else 'g_%x' % x); o.section('.f4data', bytes(8), DATA | READ, 8, [(0, ADDR64, i)]); o.define('p_' + x if own else 'p_%x' % x, len(o.sections), 0)
        if not own: used.add(x)
    o.write(path); return used


def steps(path, thunks, new):
    """Steps from a base class back to the whole object, which stand in the class tables: {address: (distance, function)}."""
    o = Coff()
    for x, (n, to) in sorted(thunks.items()):
        code = (b'\x48\x83\xe9' + struct.pack('<b', n) if -128 <= n < 128 else b'\x48\x81\xe9' + struct.pack('<i', n)) + b'\xe9'
        i = o.extern('f_%x' % to); o.section('.f4code', code + bytes(4), CODE | READ | RUN, 16, [(len(code), REL32, i)]); o.define('t_%x' % x, len(o.sections), 0)
    o.write(path)


def lld(name=None):
    x = name or next((x for x in map(shutil.which, ('lld-link', *('lld-link-%d' % i for i in range(30, 17, -1)))) if x), None)
    if not x: raise RuntimeError('lld-link is not here: on Ubuntu it is in the package lld, on Windows it comes with LLVM (--lld names it)')
    return x


def run(tool, image, objects, out, jobs, start=None):
    """Call the linker and check that the game's parts are where they have to be; then point the header at the game's import and export tables."""
    out = Path(out); opt, S = layout(image); d = image.data; major, minor = struct.unpack_from('<HH', d, opt + 48); stack = struct.unpack_from('<QQQQ', d, opt + 72); part = Path(str(out) + '.part'); listing = part.with_name(part.name + '.rsp')
    listing.write_text('\n'.join('"%s"' % x for x in ['/out:%s' % part, '/entry:%s' % (start or 'game_start'), '/subsystem:%s,%d.%02d' % ({2: 'windows', 3: 'console'}[struct.unpack_from('<H', d, opt + 68)[0]], major, minor), '/base:%#x' % image.base, '/nodefaultlib', '/dynamicbase', '/opt:noref,noicf', '/merge:.bss=.data', '/stack:%d,%d' % stack[:2], '/heap:%d,%d' % stack[2:], '/threads:%d' % jobs, '/ignore:4078', '/map:%s' % out.with_suffix('.map'), *map(str, objects)]), encoding='utf-8')
    r = subprocess.run([tool, '/nologo', '@' + str(listing)], capture_output=True, text=True, errors='replace'); listing.unlink()
    if r.returncode: raise RuntimeError('lld-link stopped:\n' + (r.stdout + r.stderr)[-3000:])
    b = bytearray(part.read_bytes()); part.unlink()
    class Written: data = bytes(b)
    o2, N = layout(Written); at = {n: va for n, vs, va, *_ in N}
    for n, vs, va, *_ in S:
        if n in ('.text', '.rdata', '.data') and at.get(n) != va: raise RuntimeError('%s lies at %#x instead of %#x' % (n, at.get(n, 0), va))
    for i in (0, 1, 12): b[o2 + 112 + 8 * i:o2 + 120 + 8 * i] = d[opt + 112 + 8 * i:opt + 120 + 8 * i]
    if start:   # the empty place of the game's code: no bytes in the file, and nothing to run there
        pe = struct.unpack_from('<I', b, 60)[0]; first = o2 + struct.unpack_from('<H', b, pe + 20)[0]; rows = range(first, first + 40 * len(N), 40); q = next(q for q in rows if b[q:q + 8].rstrip(b'\0') == b'.text'); n, at = struct.unpack_from('<II', b, q + 16)
        full = [k for k in range(at, at + n) if b[k] not in (0, 0xcc)]   # lld-link fills up the last page with 0xcc
        if full: raise RuntimeError('.text is not empty: %d bytes from %#x to %#x, %s' % (len(full), full[0] - at + image.base + struct.unpack_from('<I', b, q + 12)[0], full[-1] - at + image.base + struct.unpack_from('<I', b, q + 12)[0], bytes(b[full[0]:full[0] + 32]).hex()))
        for k in rows:
            if struct.unpack_from('<I', b, k + 20)[0] > at: struct.pack_into('<I', b, k + 20, struct.unpack_from('<I', b, k + 20)[0] - n)
        struct.pack_into('<II', b, q + 16, 0, 0); struct.pack_into('<I', b, q + 36, ZERO | READ); del b[at:at + n]
    part.write_bytes(b); os.replace(part, out); return N
