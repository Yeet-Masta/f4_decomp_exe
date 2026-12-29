#!/usr/bin/env python3
"""Build a Fallout 4 executable that runs the f4_decomp source compiled with Clang. Works on Windows and Linux; needs neither Microsoft's compilers nor Wine.

usage: python3 tools/clang_exe.py --image <your Fallout4.exe> [--source decomp] [--out .local/Fallout4_clang.exe] [--jobs N]
       python3 tools/clang_exe.py --check                      link everything without a copy of the game and say what does not resolve

The source is compiled by its own clang/build.py for 64-bit Windows, whatever system this runs on: the result is a Windows program, for Proton or Wine
on Linux. Each file's functions are then linked here by address: build/units says which address in the game stands behind each name. They are added
after the last section of a copy of your executable, and at the old address of each function the game's code is replaced by a jump to the new one.

Clang's code is not the original's, so nothing is compared with the game: a wrong type in the source shows only when the game runs. --only, --skip and
--half choose which functions are switched over, to find the one that breaks something. A function keeps the game's own code when it does not compile, when
a name it needs has no known address, when it is too short for a jump, or when a call
lacks something that clang/calls.py could not add. compare_run.py finds more that go wrong; --keep leaves the game's code there as well. .local/clang/clang.json lists them with the reason.

Needs Clang 18 or newer, Python 3.10 or newer and the Visual C++ 2012 headers (F4_MSVC_ROOT, see decomp/tools/get_vs2012.py). The image must be Fallout 4 for PC,
version 1.10.163, with plain code. The result and everything in .local/ holds the game's code: never share it."""
import argparse, collections, hashlib, json, os, pickle, re, shutil, struct, subprocess, sys, time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent)); import custom_exe as CE, link_exe as L
from custom_exe import Fail, ROOT, RELATIVE
CODE, WRITE = 0x20, 0x80000000
BASE, END = 0x140000000, 0x148000000   # --check only: where the game is, and a place after it
ARRAY = re.compile(r'(\$\$BY\w+@)(\$\$CB)?')   # the two compilers disagree whether a string's array is const when a template is given its type
RENAMED = re.compile(r'(?:__\d+)+(?=@|$)')   # clang/build.py gives a declaration that clashes a name of its own
OWN = re.compile(r'\$|\?(?:catch|dtor|filt|fin)\$')   # a function's exception tables and handlers belong to its new code, also where the game has the same name
S = None


def start(path):
    global S, B; S = pickle.loads(Path(path).read_bytes()); sys.path.insert(0, S['tools']); import build_and_match as B


def general(name):
    """A name without what differs from file to file: the namespace the source puts around each function and, for a global variable, the type it is declared with."""
    m = re.match(r'\?(\w{12,})@(?:ns_\w+@)*@3', name)
    return m.group(1) if m else re.sub(r'(?<=@)ns_\w+@', '', name) if name.startswith('?') else name


class Missing(Exception): pass


INSIDE = re.compile(r'\?(?:\d|[A-P]+@)(?=\?\?[\w?$])')   # which block of its function a static is in


def within(name):
    """The name of a function's static without what Visual C++ and Clang number each their own way: its block, the types that came before, and the bits that tell which statics are ready."""
    name = INSIDE.sub('?1', name); name = re.sub(r'^\?\?_B(\?1\?\?.*)@5\d$', r'?$S1@\1@4IA', re.sub(r'^\?\$S\d+@', '?$S1@', name)); return re.sub(r'(?<=[A-Z@])\d+@', '#@', name)


STEP = re.compile(r'(\?\?_E.*@@)W(\d|[A-P]+@)(EAAPEAXI@Z)')


def spelt(t):
    """A number as names spell it"""
    if t.isdigit(): return int(t) + 1
    n = 0
    for c in t[:-1]: n = 16 * n + ord(c) - 65
    return n


def spelling(name):
    """A name without what the compilers spell differently: the namespace of a class that a declaration mentions for the first time, and const arrays"""
    head, _, tail = name.partition('@@'); return ARRAY.sub(r'\1', head) + ' ' + ' '.join(x for x in ARRAY.sub(r'\1', tail).split('@') if x and not x.isdigit() and not x.startswith('ns_'))


def link(j):
    """One object file: ({function: section and offset}, the sections they need, why the others are left out). A reference leads to an address of the game
    ('g'), a function of the source wherever it ends up ('f'), an import of the game ('i') or a section of this file ('s')."""
    path, unit = j; b = Path(path).read_bytes(); o = B.Obj(b); layout = CE.Layout(b); plain = lambda n: RENAMED.sub('', n).replace('f4_unnamed@', '?A0x@'); mine = {}; why = {}; out = {}; taken = {}
    own = {f['symbol']: int(f['address'], 16) for f in unit['functions']}; known = {**{k: int(v, 16) for k, v in unit.get('names', {}).items()}, **{k: int(v, 16) for k, v in unit['symbols'].items() if isinstance(v, str)}, **own}
    n = struct.unpack_from('<I', b, 8)[0]; weak = {}   # a weak name stands for another one when nobody defines it
    for i, (_, _, sec, cl) in o.symbols.items():
        if cl == 105: weak[i] = struct.unpack_from('<I', b, n + 18 * (i + 1))[0]
    exact = lambda n: n in known or n in S['known']
    inner = collections.defaultdict(set)   # a function's statics
    for k, v in known.items():
        if INSIDE.search(k): inner[within(k)].add(v)
    inner = {k: min(v) for k, v in inner.items() if len(v) == 1}
    alike = collections.defaultdict(set)
    for k, v in known.items():
        if k[0] == '?': alike[spelling(k)].add(v)
    alike = {k: min(v) for k, v in alike.items() if len(v) == 1}
    def address(name):
        a = next((t[k] for t in (known, S['known']) for k in (name, plain(name)) if k in t), S['general'].get(general(plain(name))))
        if a is None and name[:1] == '?': a = alike.get(spelling(plain(name)))
        if a is None and (m := re.match(r'\?(\w+)@(?:\w+@)*@3', name)): a = known.get(m.group(1))   # Visual C++ leaves the name of a file's own variable as it is
        return inner.get(within(plain(name))) if a is None and INSIDE.search(name) else a
    for i, (name, value, sec, cl) in o.symbols.items():
        a = own.get(name, own.get(plain(name)))
        if a is not None and sec > 0 and cl in (2, 3) and layout.flags[sec] & CODE: mine.setdefault(a, (sec, value))
    entries = collections.defaultdict(list)   # code section -> its exception entries
    for s in range(1, len(o.sections)):
        if not o.names[s].startswith('.pdata'): continue
        data, rels = o.sections[s]; at = {off: sym for off, sym, _ in rels}
        for k in range(0, len(data) - 11, 12):
            f, u = o.symbols[at[k]], o.symbols[at[k + 8]]; lo, hi, x = struct.unpack_from('<iii', data, k); entries[f[2]].append((f[1] + lo, o.symbols[at[k + 4]][1] + hi, u[2], u[1] + x))
    even = lambda sec, value: sec > 0 and not layout.flags[sec] & CODE and layout.align(sec) >= 16 and not value & 15
    ends = collections.defaultdict(set)
    for _, v, s, _ in o.symbols.values(): ends[s].add(v)
    room = lambda sec, value: min([v for v in ends[sec] if v > value], default=layout.size[sec]) - value   # nothing that needs 16 bytes in line is read from less than that
    def target(i):
        name, value, sec, cl = o.symbols[i]; name = name.removeprefix('f4fit$')   # clang/calls.py gave this call what its declaration leaves out
        if name.startswith('f4bad$'): raise Missing('a call that does not fit: ' + name[6:])   # and could not here
        if name.startswith('f4at$'):
            a = int(name[5:], 16)
            if not S['any'] and not any(lo <= a < hi for lo, hi in S['inside']): raise Missing('not in this program: ' + name)
            return ('f' if a in S['code'] else 'g', a, 0)
        a = None if sec > 0 and (cl == 3 and o.names[sec] == name or o.names[sec].startswith('.xdata') or OWN.match(name)) else address(name)
        if a is not None and sec > 0 and cl == 2 and layout.flags[sec] & CODE and not exact(name) and not exact(plain(name)) and whole(sec):
            return ('s', sec, value)   # Visual C++ inlined this: the game's own copy may come from another file's class, which takes its arguments another way
        if a is not None and a & 15 and even(sec, value) and not name.startswith('??_R0') and room(sec, value) >= 16:   # Clang counts on the alignment it gave this itself; the game's lies elsewhere. A type's descriptor is only pointed at
            if layout.flags[sec] & WRITE: raise Missing('less aligned in the game: ' + name)
            return ('s', sec, value)
        if a is not None: return ('f' if a in S['code'] else 'g', a, 0)
        q = general(plain(name)); q = q if name.startswith('?') and not re.match(r'\w', q) else re.sub(r'(?<=@)ns_\w+@', '', plain(name)); a = S['pdb'].get(q)
        if a is not None: taken[q] = a
        if a is not None and (sec <= 0 and i not in weak or name[:4] in ('??_7', '??_R') or sec > 0 and layout.flags[sec] & WRITE): return ('f' if a in S['code'] else 'g', a, 0)
        if i in weak: return target(weak[i])
        if sec > 0:
            if layout.flags[sec] & WRITE and not name.startswith('??_R0') and not o.names[sec].startswith('.xdata'): raise Missing('data of its own: ' + name)
            return ('s', sec, value)
        q = CE.PLACEHOLDER.search(name)
        if q: a = int(q.group(1), 16); return ('f' if a in S['code'] else 'g', a, 0)
        if name in S['own']: return ('r', name, 0)
        if name[:6] == '__imp_' and name[6:] in S['own'] and name[6:] not in S['imports']: return ('q', name[6:], 0)   # declared as an import, but the runtime file has it
        if name[:6] == '__imp_' and (name[6:] in S['imports'] or S['any']): return ('i', name[6:], 0)
        if name in S['imports']: return ('j', name, 0)
        if name[:6] == '__imp_' and address(name[6:]) is not None: return ('p', address(name[6:]), 0)   # declared as an import, but the game has it itself
        at = known.get('__imp_' + plain(name)); n = next((n for n, x in S['imports'].items() if x == at), None) if at else None
        if n: return ('j', n, 0)   # a call to an import that clang/calls.py mended; some of them go by number in the game
        raise Missing(name)
    ready = {}; complete = {}
    def whole(s):
        """Whether everything this section needs can be linked."""
        if s not in complete:
            complete[s] = True   # also the answer for a function that calls itself
            try: complete[s] = all([whole(x) for x in [t[1] for _, _, t in section(s)[3] if t[0] == 's'] + [e[2] for e in section(s)[4]]])
            except Missing: complete[s] = False
        return complete[s]
    def section(s):
        """What a section holds and refers to, and the sections it needs."""
        if s in ready:
            if isinstance(ready[s], Missing): raise ready[s]
            return ready[s]
        data, rels = o.sections[s]; r = []
        try:
            for off, sym, kind in rels:
                if kind == 0: continue
                if kind == 11:
                    r.append((off, 11, ('t', variable(o.symbols[sym][0]), even(o.symbols[sym][2], o.symbols[sym][1])))); continue
                if kind != 1 and kind != 3 and kind not in RELATIVE: raise Missing('a reference of kind %d' % kind)
                r.append((off, kind, target(sym)))
        except Missing as e: ready[s] = e; raise
        ready[s] = (data or bytes(layout.size[s]), layout.align(s), layout.flags[s], r, entries.get(s, [])); return ready[s]
    steps = {int(f['address'], 16): (t, to) for f in unit['functions'] if (t := STEP.fullmatch(f['symbol'])) and (to := address(t.group(1) + 'U' + t.group(3)))}
    for a, (sec, value) in mine.items():
        if a in steps: continue
        need = {}; todo = [sec]
        try:
            while todo:
                s = todo.pop()
                if s in need: continue
                need[s] = section(s); todo += [t[1] for _, _, t in need[s][3] if t[0] == 's'] + [e[2] for e in need[s][4]]
        except Missing as e: why[a] = str(e); continue
        out.update(need)
    for f in unit['functions']:
        a = int(f['address'], 16)
        if a in steps:   # what a table holds for a base class further in: a step back to the whole object. Clang makes it only where it makes the table, and then puts the whole destructor in it, with what the source has in the place of its parts
            t, to = steps[a]; n = spelt(t.group(2)); code = (b'\x48\x83\xe9' + bytes([n]) if n < 128 else b'\x48\x81\xe9' + struct.pack('<I', n)) + b'\xe9\0\0\0\0'
            out[-a] = (code, 16, 0x60000020, [(len(code) - 4, 4, ('f' if to in S['code'] else 'g', to, 0))], []); mine[a] = (-a, 0)
        elif a not in mine: why[a] = 'not in the object file'
    return {a: p for a, p in mine.items() if a not in why}, out, why, taken


def variable(name):
    """A thread-local variable's own name: ?etMemContextS@@3IA, etMemContextS__4 and etMemContextS_global are one variable."""
    return re.sub(r'_global$', '', RENAMED.sub('', re.split('@', name.lstrip('?'))[0]))


THREAD = re.compile(rb'\x65[\x48\x4c]\x8b[\x04\x0c\x14\x1c\x24\x2c\x34\x3c]\x25\x58\x00\x00\x00'); NUMBER = re.compile(rb'(?=(?:[\xb8-\xbf]|[\x01\x03\x39\x3b\x81\x83\x89\x8b\x8d\xc7][\x80-\xbf]\x24?)([\x00-\xff]{2}\x00\x00))', re.S)


def offsets(uses, image, size):
    """{thread-local variable: its offset}. The game's code loads the offset as a number next to where it reads the thread's block; of the functions that use
    only one such variable, more than half have to agree."""
    votes = collections.defaultdict(collections.Counter); voters = collections.Counter(); whole = collections.defaultdict(collections.Counter); pe = struct.unpack_from('<I', image.data, 60)[0]; t = struct.unpack_from('<I', image.data, pe + 24 + 112 + 72)[0]
    lo, hi, _, _, zero = struct.unpack('<4QI', image.read(image.base + t, 36)); block = hi - lo + zero   # how much each thread has
    for a, names in uses.items():
        if len(names) != 1: continue
        code = image.read(a, size[a]); near = {struct.unpack('<I', m.group(1))[0] for t in THREAD.finditer(code) for m in NUMBER.finditer(code, max(0, t.start() - 48), t.end() + 48)}
        near = {x for x in near if 0 < x < block}; whole[min(names)].update(x for x in near if re.search(rb'[\xb8-\xbf]' + re.escape(struct.pack('<I', x)), code)); votes[min(names)].update(near); voters[min(names)] += bool(near)
    out = {}
    for name, c in votes.items():
        best = sorted(((x, (n, whole[name][x])) for x, n in c.items()), key=lambda x: x[1], reverse=True)[:2]   # of two seen equally often, the one loaded as a number and not part of an address
        if best and 2 * best[0][1][0] > voters[name] and (len(best) == 1 or best[0][1] > best[1][1]): out[name] = best[0][0]
    return out


def imports(image):
    """{name: address of the pointer Windows fills in} of the game's imports"""
    d = image.data; pe = struct.unpack_from('<I', d, 60)[0]; rva = struct.unpack_from('<I', d, pe + 24 + 112 + 8)[0]; r = {}
    text = lambda a: image.read(a, 512).split(b'\0')[0].decode('latin-1')
    while rva:
        names, _, _, dll, first = struct.unpack('<IIIII', image.read(image.base + rva, 20))
        if not dll: break
        k = 0
        while names:
            x = struct.unpack('<Q', image.read(image.base + names + 8 * k, 8))[0]
            if not x: break
            r.setdefault('%s#%d' % (text(image.base + dll), x & 0xffff) if x >> 63 else text(image.base + x + 2), image.base + first + 8 * k)   # some DLLs are asked for a number instead of a name
            k += 1
        rva += 20
    return r


def relocated(exe):
    """The places in the game that the loader adjusts when it puts the program somewhere else."""
    rva, size = struct.unpack_from('<II', exe.raw, exe.opt + 112 + 40); out = set()
    if not rva: return out
    p = exe.offset(rva); end = p + size
    while p < end:
        page, n = struct.unpack_from('<II', exe.raw, p); out |= {page + (x & 0xfff) for x in struct.unpack_from('<%dH' % ((n - 8) // 2), exe.raw, p + 8) if x >> 12}; p += n
    return out


def pick(a, unit, args):
    """Whether a function is to be switched over."""
    name = '%s %#x' % (unit['source'], a); bits = bin(int(hashlib.md5(b'%x' % a).hexdigest(), 16) | 1 << 128)[3:]
    return (not args.only or any(x in name for x in args.only)) and not any(x in name for x in args.skip or []) and bits.startswith(args.half)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); ap.add_argument('--image'); ap.add_argument('--check', action='store_true'); ap.add_argument('--link', action='store_true', help='link object files with lld-link instead of patching a copy of the game: link_exe.py'); ap.add_argument('--data-only', action='store_true', help="with --link: none of the game's code, only its data"); ap.add_argument('--lld', help='lld-link, when it is not on the PATH'); ap.add_argument('--pdb', help='a PDB with the names of this version of the game; without it, those in clang/pdb_names.json are used'); ap.add_argument('--write-names', metavar='FILE', help='with --pdb: write the names this link took from it to FILE'); ap.add_argument('--source', default=str(ROOT / 'decomp')); ap.add_argument('--objects', help='a folder clang/build.py --out already wrote')
    ap.add_argument('--out', default=str(ROOT / '.local/Fallout4_clang.exe')); ap.add_argument('--jobs', type=int, default=os.cpu_count() or 4); ap.add_argument('--clang', help='clang-cl or clang, when it is not on the PATH'); ap.add_argument('--work', default=str(ROOT / '.local/clang'), help='where the object files are kept')
    ap.add_argument('--only', action='append', metavar='TEXT', help='switch over only functions whose source path or address contains this'); ap.add_argument('--skip', action='append', metavar='TEXT'); ap.add_argument('--keep', metavar='FILE', help="compare.json of compare_run.py: the functions it found different keep the game's code"); ap.add_argument('--half', default='', metavar='BITS', help='0 or 1: one half of the functions; 01: a quarter; and so on')
    a = ap.parse_args(); src = Path(a.source).resolve(); t0 = time.time(); say = lambda *x: print('%4d s ' % (time.time() - t0), *x, flush=True)
    if not a.image and not a.check: ap.error('--image or --check is needed')
    if not (src / 'clang/build.py').is_file(): raise Fail('%s has no clang/build.py: it needs the branch "clang" of f4_decomp' % src)
    if a.image and Path(a.out).resolve() == Path(a.image).resolve(): raise Fail('--out is your own executable')
    sys.path[:0] = [str(src / 'tools'), str(src / 'clang')]; import build_and_match, build as clang; CE.B = build_and_match; image = None
    if a.image:
        image = build_and_match.Image(a.image); spec = json.loads((src / 'build/image_check.json').read_text())
        if sum(hashlib.sha256(image.read(int(p['address'], 16), p['size'])).hexdigest() == p['sha256'] for p in spec['probes']) < spec['need']: print('clang_exe: this is not Fallout 4 1.10.163 with plain code; see README.md'); return 3
    U = [u for p in sorted((src / 'build/units').glob('*.json')) for u in json.loads(p.read_text())['units'] if u['functions']]; names = src / 'clang/names.json'; names = json.loads(names.read_text()) if names.is_file() else {}   # what only clean-up code refers to
    more = src / 'clang/by_hand.json'; more = json.loads(more.read_text()) if more.is_file() else {}
    for u in U: u['symbols'].update({k: v for k, v in more.get(u['source'], {}).items() if k not in u['symbols']})
    for u in U: u['names'] = names.get(u['source'], {})
    W = Path(a.work).resolve(); W.mkdir(parents=True, exist_ok=True); size = {int(f['address'], 16): f['size'] for u in U for f in u['functions']}

    # 1. compile
    objects = Path(a.objects or W / 'obj'); compiler = a.clang or clang.CLANG
    if not a.objects:
        # only the files that changed since the last time; a changed header, build.py or compiler means all of them
        h = hashlib.sha256(subprocess.run([compiler, '--version'], capture_output=True).stdout + os.environ.get('F4_MSVC_ROOT', '').encode())
        for p in sorted(x for d in ('include', 'clang') for x in (src / d).rglob('*') if x.is_file() and x.suffix not in ('.pyc', '.md')): h.update(str(p.relative_to(src)).encode() + p.read_bytes())
        done = W / 'compiled.json'; old = json.loads(done.read_text()) if done.is_file() and objects.is_dir() else {}
        now = {u['source']: hashlib.sha256(h.digest() + json.dumps([u['flags'], u.get('include')]).encode() + (src / u['source']).read_bytes()).hexdigest() for u in U}; todo = [k for k, v in now.items() if old.get(k) != v]; say(len(todo), 'of', len(now), 'files to compile')
        if todo:
            done.write_text(json.dumps({k: v for k, v in old.items() if now.get(k) == v})); (W / 'todo.txt').write_text('\n'.join(todo))
            r = subprocess.run([sys.executable, str(src / 'clang/build.py'), '--clang', compiler, '--jobs', str(a.jobs), '--list', str(W / 'todo.txt'), '--out', str(objects), '--report', str(W / 'compile.json')])
            if r.returncode: raise Fail('clang/build.py stopped')
            done.write_text(json.dumps(now))
    runtime = W / 'runtime.obj'; r = subprocess.run([compiler, '--driver-mode=cl', '--target=x86_64-pc-windows-msvc', '/c', '/nologo', '/O2', '/GS-', '/Gy', '/X', '-fno-builtin', '/Fo' + str(runtime), '--', str(Path(__file__).with_name('clang_runtime.cpp'))], capture_output=True, text=True)
    if r.returncode: raise Fail('clang_runtime.cpp does not compile:\n' + r.stderr[-800:])

    # 2. an address for every name
    known = collections.defaultdict(set)
    for u in U:
        for f in u['functions']: known[f['symbol']].add(int(f['address'], 16))
        for k, v in u['symbols'].items(): known[k] |= {int(x, 16) for x in ([v] if isinstance(v, str) else v)}
    wide = collections.defaultdict(set)
    for k, v in known.items(): wide[general(k)] |= v
    wide = {k: min(v) for k, v in wide.items() if len(v) == 1}   # only where every file means the same address
    known = {k: min(v) for k, v in known.items() if len(v) == 1}; o = build_and_match.Obj(runtime.read_bytes()); own = {nm for nm, v, sec, cl in o.symbols.values() if sec > 0 and cl == 2}
    if image: types = collections.Counter(struct.unpack('<Q', image.read(x, 8))[0] for k, x in known.items() if k.startswith('??_R0') and image.read(x, 8)); known['??_7type_info@@6B@'] = types.most_common(1)[0][0]
    else: known['??_7type_info@@6B@'] = BASE
    differ = {int(x['address'], 16) for x in json.loads(Path(a.keep).read_text())['different']} if a.keep else set()
    pdb, threads = {}, {}
    if a.pdb:
        import pdb_names
        if not image: raise Fail('--pdb needs --image')
        pdb, threads = pdb_names.read(a.pdb, [x[0] for x in image.sections], image.base); say(len(pdb), 'names in the PDB')
        both = [k for k, v in known.items() if k in pdb and v in size]; wrong = sum(known[k] != pdb[k] for k in both)
        if not both or wrong > len(both) // 50: raise Fail('%s does not belong to this version of the game: %d of %d functions are elsewhere' % (a.pdb, wrong, len(both)))
    elif (src / 'clang/pdb_names.json').is_file(): d = json.loads((src / 'clang/pdb_names.json').read_text()); pdb = {k: int(v, 16) for k, v in d['names'].items()}; threads = d['threads']
    state = W / 'state'
    while True:   # a runtime function that needs something this game does not have is left out, and with it whatever uses it
        state.write_bytes(pickle.dumps(dict(tools=str(src / 'tools'), pdb=pdb, known=known, general=wide, code=set(size), own=own, imports=imports(image) if image else {}, any=not image, inside=[(image.base + va, image.base + va + vs) for _, vs, va, *_ in L.layout(image)[1]] if image else [])))
        run, gone = link_runtime(state, runtime, own)
        if not gone: break
        own -= gone
    files = collections.defaultdict(list)   # source file -> its objects: name.obj, and name.N.obj for functions that only compile apart from the others
    for p in objects.glob('*.obj'): files[re.sub(r'(\.\d+)?\.obj$', '', p.name)].append(p)
    order = lambda p: int((re.search(r'\.(\d+)\.obj$', p.name) or [0, 0])[1]); J = [(str(p), u) for u in U for p in sorted(files[u['source'].replace('/', '__')], key=order)]
    why = {int(f['address'], 16): 'its file does not compile' for u in U if not files[u['source'].replace('/', '__')] for f in u['functions']}
    with ProcessPoolExecutor(min(a.jobs, 14), initializer=start, initargs=(str(state),)) as e: R = list(e.map(link, J, chunksize=20))
    R.append(run); J.append((str(runtime), dict(source='tools/clang_runtime.cpp', functions=[], symbols={}))); state.unlink()

    # 3. thread-local variables
    uses = {}; found = set()
    if a.pdb and a.write_names:   # what this link took from the PDB: with it, the next one does without
        where = {k: hex(v) for taken in [TAKEN, *(x[3] for x in R if len(x) > 3)] for k, v in taken.items()}; Path(a.write_names).write_bytes(('{"names": {\n' + ',\n'.join('%s: %s' % (json.dumps(k), json.dumps(v)) for k, v in sorted(where.items())) + '},\n"threads": ' + json.dumps(dict(sorted(threads.items()))) + '}\n').encode()); say(len(where), 'names of the PDB written to', a.write_names)
    R = [x[:3] for x in R]
    for m, secs, w in R:
        for x, y in w.items():
            if y != 'not in the object file' or x not in why: why[x] = y
        for f in [f for f in m if f in found]: del m[f]   # the first object that has it
        found |= m.keys()
        for f, (sec, _) in m.items():
            t = {x[2][1] for x in secs[sec][3] if x[1] == 11}
            if t: uses[f] = t
    tls = offsets(uses, image, size) if image else collections.defaultdict(int)
    for x in {x for t in uses.values() for x in t} if threads else ():
        k = max((k for k in threads if x == k or x.endswith('_' + k)), key=len, default=None)
        if k is None: continue
        if tls.get(x, threads[k]) != threads[k]: say('thread-local', x, 'is at', tls[x], 'in the code; the PDB has another one of that name at', threads[k])
        else: tls[x] = threads[k]

    for x in found: why.pop(x, None)

    # 4. lay everything out: only what the chosen functions reach
    exe = CE.Exe(image) if image else None; room = {}
    for x, s in size.items():
        n = s
        if image and n < 5:
            f = exe.offset(x - exe.base)
            while n < 5 and exe.raw[f + n] == 0xcc and x + n not in size: n += 1
        room[x] = n
    fixed = relocated(exe) if image else set()   # what the loader changes must not lie under a jump
    new = {}; places = []; at = 0; blob = []; runtime_at = {}; parts = []
    for (path, u), (m, secs, _) in zip(J, R):
        here = {}; todo = []; defined = {}
        for x, (sec, value) in m.items():
            if x not in size: todo.append(sec); continue
            if image and not a.data_only and room[x] < 5: why[x] = 'no room for a jump'
            elif image and not a.data_only and any(x - image.base + k in fixed for k in range(-7, 5)): why[x] = 'the loader changes its first bytes'
            elif not pick(x, u, a): why[x] = 'not chosen'
            elif x in differ: why[x] = 'it behaved differently'
            elif image and any(t[0] == 't' and t[1] not in tls for _, _, t in secs[sec][3]): why[x] = 'a thread-local variable with an unknown offset'
            elif image and any(t[0] == 't' and t[2] and tls[t[1]] & 15 for _, _, t in secs[sec][3]): why[x] = 'less aligned in the game'
            else: todo.append(sec); new[x] = (sec, value)
        while todo:
            s = todo.pop()
            if s in here: continue
            data, align, flags, rels, entries = secs[s]; at += -at % align; here[s] = at; at += len(data); blob.append((here[s], data)); todo += [t[1] for _, _, t in rels if t[0] == 's'] + [e[2] for e in entries]
        for x, (sec, value) in m.items():
            if x in new and new[x] == (sec, value) and sec in here: new[x] = here[sec] + value; defined['f_%x' % x] = (sec, value)
            elif x not in size: runtime_at[x] = here[sec] + value; defined['r_' + x] = (sec, value)
        places.append((secs, here)); parts.append((u['source'], defined))
    if image:   # the game's code without a source that the new code still calls
        text = next(x for x in image.sections); text = (image.base + text[0], image.base + text[0] + text[1]); old = collections.defaultdict(list)
        for (path, u), (secs, here) in zip(J, places):
            for x in {t[1] for s in here for _, _, t in secs[s][3] if t[0] == 'g' and text[0] <= t[1] < text[1]}: old[x].append(u['source'])
        say(len(old), 'pieces of the game\'s code without a source are still in use'); (W / 'old_code.json').write_text(json.dumps({hex(x): v[:5] for x, v in sorted(old.items())}, indent=0))
    if a.check:
        report(W, say, size, new, why, tls); print('%.1f MB of code and constants.' % (at / 1e6)); return 0
    if a.link: return link_all(a, W, say, image, src, fixed, new, size, places, parts, tls, why, runtime_at)
    base = exe.start; exe.new = bytearray(at)
    for p, d in blob: exe.new[p:p + len(d)] = d
    stubs = {}; slots = imports(image)
    def stub(n):   # a call to an imported function that the file does not know as one
        if n not in stubs: stubs[n] = exe.put(bytes(6), 16); o = stubs[n]; exe.new[o - base:o - base + 6] = b'\xff\x25' + struct.pack('<i', slots[n] - exe.base - o - 6)
        return stubs[n]
    pointers = {}
    def pointer(x):   # "imported" by the source, but part of the game: a pointer to it
        if x not in pointers: pointers[x] = exe.put(struct.pack('<Q', x), 8); exe.pointers.append(pointers[x])
        return pointers[x]
    def ours(x):   # the same for a function of the runtime file
        if x not in pointers: pointers[x] = exe.put(struct.pack('<Q', exe.base + base + runtime_at[x]), 8); exe.pointers.append(pointers[x])
        return pointers[x]
    for secs, here in places:
        for s, start_ in here.items():
            data, _, flags, rels, entries = secs[s]
            for off, kind, (what, x, value) in rels:
                p = base + start_ + off
                if kind == 11: exe.poke(p, 'i', exe.peek(p, 'i') + tls[x]); continue
                call = kind in RELATIVE and flags & CODE and data[off - 1] in (0xe8, 0xe9)
                if what == 'f': to = base + new[x] if call and x in new else x - exe.base   # an address taken as a value stays the old one, so that comparisons still work
                elif what == 'g': to = x - exe.base
                elif what == 'r': to = base + runtime_at[x]
                elif what == 's': to = base + here[x] + value
                elif what == 'i': to = slots[x] - exe.base
                elif what == 'j': to = stub(x)
                elif what == 'q': to = ours(x)
                else: to = pointer(x)
                if kind == 1: exe.poke(p, 'Q', exe.base + to + exe.peek(p, 'q')); exe.pointers.append(p)
                elif kind == 3: exe.poke(p, 'I', to + exe.peek(p, 'i'))
                else: exe.poke(p, 'i', to + exe.peek(p, 'i') - p - kind)
            for lo, hi, x, v in entries: exe.entries.append((base + start_ + lo, base + start_ + hi, base + here[x] + v))
    for x, to in new.items(): f = exe.offset(x - exe.base); exe.raw[f:f + 5] = b'\xe9' + struct.pack('<i', base + to - (x - exe.base) - 5)
    out = Path(a.out); out.parent.mkdir(parents=True, exist_ok=True); part = out.with_name(out.name + '.part'); part.write_bytes(exe.finish()); os.replace(part, out)
    report(W, say, size, new, why, tls); print('written: %s. It holds the game\'s code: do not share it.' % out); return 0


def link_all(a, W, say, image, src, fixed, new, size, places, parts, tls, why, runtime_at):
    """The rest of the way with an ordinary linker: see link_exe.py."""
    tool = L.lld(a.lld); folder = W / 'link'; shutil.rmtree(folder, ignore_errors=True); folder.mkdir(); names = dict(new=set(new), imports=imports(image), base=image.base); calls, pointers, todo = set(), set(), []
    if a.data_only: alone = Alone(image, new, names['imports'], runtime_at); names['alone'] = True; names['other'] = alone.replace({t[1] for secs, here in places for s in here for _, _, t in secs[s][3] if t[0] in 'fg'}, fixed); calls |= alone.calls
    for k, ((secs, here), (name, defined)) in enumerate(zip(places, parts)):
        if not here: continue
        for s in here:
            for _, _, t in secs[s][3]:
                if t[0] == 'j': calls.add(t[1])
                elif t[0] in 'pq': pointers.add(t[1])
        todo.append((str(folder / ('%05d_%s.obj' % (k, re.sub(r'\W', '_', Path(name).name)[:60]))), defined, {s: secs[s][:4] for s in here}, [(s, lo, hi, x, v) for s in here for lo, hi, x, v in secs[s][4]], tls))
    global NAMES; NAMES = names
    with ProcessPoolExecutor(min(a.jobs, 14), initializer=share, initargs=(names,)) as e: used = set().union(*e.map(write_source, todo, chunksize=50))
    used |= L.stubs(folder / 'stubs.obj', calls, pointers, names['imports']); say(len(todo), 'object files written')
    L.game(image, fixed, new, size, used, folder / 'game.obj', alone if a.data_only else None); say('game.obj written: the data' + ('' if a.data_only else ' and the code that is not built from source'))
    if a.data_only: L.steps(folder / 'steps.obj', alone.thunks, names['new']); say(len(alone.thunks), 'steps to the whole object and', len(calls), 'calls to imported functions written')
    out = Path(a.out); out.parent.mkdir(parents=True, exist_ok=True)
    try: L.run(tool, image, [folder / 'game.obj', folder / 'stubs.obj', *([folder / 'steps.obj'] if a.data_only else []), *(x[0] for x in todo)], out, min(a.jobs, 14), alone(alone.start) if a.data_only else None)
    except RuntimeError as e: raise Fail(str(e))
    left = 0 if a.data_only else sum(size[x] for x in size if x not in new)
    report(W, say, size, new, why, tls); print('linked: %s. It holds the game\'s data and %.1f MB of its code: do not share it.' % (out, left / 1e6)); return 0


class Alone:
    """What takes the place of the game's code at an address, for --data-only."""
    def __init__(self, image, new, slots, runtime):
        self.image, self.new, self.runtime = image, new, runtime; self.slot = {v: k for k, v in slots.items()}; self.thunks = {}; self.calls = set(); d = image.data; pe = struct.unpack_from('<I', d, 60)[0]
        self.start = struct.unpack_from('<I', d, pe + 40)[0] + image.base; self.code = [(image.base + va, image.base + va + max(vs, rs)) for _, vs, va, rs, _, fl in L.layout(image)[1] if fl & 0x20000000]

    def __call__(self, x):
        n = self.find(x)
        if n is None: raise Fail('nothing takes the place of the code at %#x' % x)
        return n

    def find(self, x, depth=0):
        if x in self.new: return 'f_%x' % x
        if 'f4new$%x' % x in self.runtime: return 'r_f4new$%x' % x
        b = self.image.read(x, 12)
        if b[:2] == b'\xff\x25':   # a call to an imported function
            n = self.slot.get(x + 6 + struct.unpack_from('<i', b, 2)[0])
            if n is None: return None
            self.calls.add(n); return 'j_' + n
        if b[:1] == b'\xe9' and depth < 4: return self.find(x + 5 + struct.unpack_from('<i', b, 1)[0], depth + 1)
        n = 4 if b[:3] == b'\x48\x83\xe9' else 7 if b[:3] == b'\x48\x81\xe9' else 0
        if n and b[n] == 0xe9:   # a step from a base class back to the whole object
            to = x + n + 5 + struct.unpack_from('<i', b, n + 1)[0]
            if to in self.new: self.thunks[x] = (struct.unpack_from('<b' if n == 4 else '<i', b, 3)[0], to); return 't_%x' % x

    def replace(self, targets, fixed):
        """{address: name} for the code that the new files refer to; stops with a list where there is nothing."""
        inside = lambda x: any(lo <= x < hi for lo, hi in self.code); out, lost = {}, set()
        for x in {x for x in targets if inside(x) and x not in self.new}:
            n = self.find(x); out[x] = n
            if n is None: lost.add(x)
        for r in fixed:
            v = struct.unpack('<Q', self.image.read(self.image.base + r, 8))[0]
            if inside(v) and not inside(self.image.base + r) and self.find(v) is None: lost.add(v)
        if lost: raise Fail('nothing takes the place of the code at: ' + ' '.join('%#x' % x for x in sorted(lost)))
        return out


def share(names): global NAMES; NAMES = names
def write_source(x): return L.source(*x, NAMES)


TAKEN = {}


def link_runtime(state, path, own):
    """The runtime file in the same form, and the functions that do not link; they go by name instead of address."""
    start(state); o = B.Obj(Path(path).read_bytes()); names = [nm for nm, v, sec, cl in o.symbols.values() if sec > 0 and cl == 2 and o.names[sec].startswith('.text') and nm in own]; S['own'] = set()
    unit = dict(source='', symbols={}, functions=[dict(symbol=nm, address=hex(k + 1)) for k, nm in enumerate(names)])
    m, secs, why, taken = link((str(path), unit)); TAKEN.update(taken); byname = lambda t: ('r', names[t[1] - 1], 0) if t[0] in 'gf' and t[1] <= len(names) else t   # one of them that uses another
    secs = {k: (d, al, fl, [(off, kind, byname(t)) for off, kind, t in rels], en) for k, (d, al, fl, rels, en) in secs.items()}
    if why: return None, {names[k - 1] for k in why}
    data = {nm: (sec, v) for nm, v, sec, cl in o.symbols.values() if sec > 0 and cl == 2 and nm == '_fltused'}
    for nm, (sec, v) in data.items(): secs[sec] = (o.sections[sec][0], 4, 0, [], [])
    return ({**{names[k - 1]: p for k, p in m.items()}, **data}, secs, {}), set()


WHOLE = ('its file does not compile', 'not in the object file', 'no room for a jump', 'the loader changes its first bytes', 'not chosen', 'a thread-local variable with an unknown offset', 'it behaved differently', 'less aligned in the game')


def report(W, say, size, new, why, tls):
    def group(w):
        head = w.split(': ')[0]
        return 'a call that does not fit' if head.endswith(' in the call') else 'a result that does not fit' if head.endswith(' is used') else head if ': ' in w and not w.startswith('?') or w in WHOLE else 'a name with no known address'
    count = collections.Counter(map(group, why.values()))
    say(len(new), 'of', len(size), 'functions linked;', len(why), 'keep the game\'s code:', dict(count.most_common()))
    (W / 'clang.json').write_text(json.dumps(dict(linked=len(new), kept={hex(x): w for x, w in sorted(why.items())}, thread_local=dict(tls)), indent=1))


if __name__ == '__main__':
    try: sys.exit(main())
    except Fail as e: sys.exit('clang_exe: %s' % e)
