#!/usr/bin/env python3
"""Look for functions that behave differently in an executable clang_exe.py wrote, without starting the game (x86-64; Linux, or Windows with WSL and a C compiler in it).

usage: python3 tools/compare_run.py --image <your Fallout4.exe> --new .local/Fallout4_clang.exe [--source decomp] [--jobs N] [--only TEXT]

Each function that was replaced runs in both versions, with the same made-up memory and arguments, and what it returns and writes is compared. Windows and the
game's own start-up are missing, so a function that needs them stops early and counts as not tested. A difference is a hint, not proof: made-up input can
be something the game never passes. No difference is no proof either. The report goes to .local/clang/compare.json."""
import argparse, collections, json, os, re, shutil, struct, subprocess, sys, tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
HERE = Path(__file__).resolve().parent


def flat(image, size):
    b = bytearray(size); b[:0x400] = image.data[:0x400]
    for va, rs, ro in image.sections: d = image.data[ro:ro + rs][:max(0, size - va)]; b[va:va + len(d)] = d
    return bytes(b)


def kind(text):
    """How much of the result register a function's declaration gives a meaning."""
    if '__cdecl' not in text: return '0'
    t = re.sub(r'^(?:(?:public|private|protected): |static |virtual |\[thunk\]: )*', '', text.split('__cdecl')[0]).strip()
    if t.endswith(('*', '&')): return '8'
    if not t: return '0' if '~' in text or 'dtor' in text else '8'   # a constructor returns the object
    return {'bool': '1', 'char': '1', 'signed char': '1', 'unsigned char': '1', 'short': '2', 'unsigned short': '2', 'int': '4', 'unsigned int': '4', 'long': '4', 'unsigned long': '4', '__int64': '8', 'unsigned __int64': '8', 'float': 'f'}.get(t, '4' if t.startswith('enum') else '0')


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); ap.add_argument('--image', required=True); ap.add_argument('--new', required=True); ap.add_argument('--source', default=str(HERE.parent / 'decomp')); ap.add_argument('--work', default=str(HERE.parent / '.local/clang'), help='the folder clang_exe.py worked in')
    ap.add_argument('--jobs', type=int, default=max(1, (os.cpu_count() or 4) - 4)); ap.add_argument('--only', default=''); a = ap.parse_args(); src = Path(a.source); sys.path[:0] = [str(src / 'tools'), str(HERE)]; import build_and_match as B, clang_exe, declarations
    old, new = B.Image(a.image), B.Image(a.new); W = Path(a.work); kept = json.loads((W / 'clang.json').read_text())['kept']
    F = [(int(f['address'], 16), f['symbol'], u['source']) for p in sorted((src / 'build/units').glob('*.json')) for u in json.loads(p.read_text())['units'] for f in u['functions']]; F = [f for f in F if hex(f[0]) not in kept and (a.only in f[2] or a.only == hex(f[0]))]
    end = lambda i: max(va + rs for va, rs, _ in i.sections) + 0xfff & ~0xfff
    d = old.data; pe = struct.unpack_from('<I', d, 60)[0]; virtual = struct.unpack_from('<I', d, pe + 24 + 56)[0]; imports = clang_exe.imports(old); tls = struct.unpack('<4Q', new.read(old.base + struct.unpack_from('<I', d, pe + 24 + 112 + 72)[0], 32))
    names = declarations.undecorate(f[1] for f in F) or {}; types = [kind(names.get(f[1], '')) for f in F]
    known = {k: v for x in json.loads((src / 'clang/registers.json').read_text()).values() for k, v in x['results'].items()} if (src / 'clang/registers.json').exists() else {}   # what callers read of functions that the source has return nothing
    types = [t if t != '0' or hex(f[0]) not in known else 'f' if known[hex(f[0])][0] == 'fret' else str(known[hex(f[0])][1]) for f, t in zip(F, types)]
    def arguments(f):   # which of them can only be 0 or 1
        x = declarations.signature(names[f[1]]) if f[1] in names else None; flags = [] if not x else [False] * x[2] + [t is True for t in x[1]]
        return '-1' if f[1].startswith(('??_G', '??_E')) or re.search(r'deleting_?d', f[1], re.I) else ''.join('-1'[v] for v in flags[:12]) or '-'
    with tempfile.TemporaryDirectory(dir=W) as t:
        t = Path(t); run = t / 'compare_run'; wsl = sys.platform == 'win32'; inside = lambda p: re.sub(r'^(\w):', lambda m: '/mnt/' + m[1].lower(), Path(p).resolve().as_posix())
        if not wsl: subprocess.run([shutil.which('clang') or 'cc', '-O2', '-w', '-o', str(run), str(HERE / 'compare_run.c'), '-lm'], check=True)
        (t / 'new.img').write_bytes(flat(new, end(new))); (t / 'old.img').write_bytes(flat(old, end(old))); 
        moved = {f[0]: f[0] + 5 + struct.unpack('<i', new.read(f[0] + 1, 4))[0] for f in F}; everything = dict(moved)   # and the game with the new code leading back to it
        for p in (src / 'build/units').glob('*.json'):
            for u in json.loads(p.read_text())['units']:
                for f in u['functions']:
                    x = int(f['address'], 16)
                    if hex(x) not in kept: everything[x] = x + 5 + struct.unpack('<i', new.read(x + 1, 4))[0]
        b = bytearray(flat(new, end(new)))
        for va, rs, ro in old.sections:   # code and data lie in the same place in both
            rs = min([rs, *(x[1] for x in new.sections if x[0] == va)]) if any(x[0] == va for x in new.sections) else 0; b[va:va + rs] = old.data[ro:ro + rs]
        for x, y in everything.items(): struct.pack_into('<Bi', b, y - new.base, 0xe9, x - y - 5)
        (t / 'alone.img').write_bytes(b); (t / 'imports.txt').write_text('tls %x %x\n' % (tls[0], tls[1] - tls[0]) + ''.join('%x %s\n' % (v, k) for k, v in imports.items())); (t / 'functions.txt').write_text(''.join('%x %s %x %s\n' % (f[0], k, moved[f[0]], arguments(f)) for f, k in zip(F, types)))
        def part(i): return subprocess.run([str(run), 'new.img', 'old.img', 'imports.txt', 'functions.txt', str(i), str(a.jobs), 'alone.img'], cwd=t, capture_output=True, text=True, errors='replace').stdout
        if wsl:   # in a folder of Linux's own: mapping the images from Windows' disk is far too slow
            script = 'set -e; d=$(mktemp -d); trap "rm -rf $d" EXIT; cp "$1"/*.img "$1"/*.txt "$d"; cd "$d"; $(command -v clang || echo cc) -O2 -w -o compare_run "$2" -lm; for i in $(seq 0 $(($3-1))); do ./compare_run new.img old.img imports.txt functions.txt $i $3 alone.img > out.$i & done; wait; cat out.*'
            r = subprocess.run(['wsl', '-e', 'bash', '-c', script, 'compare', inside(t), inside(HERE / 'compare_run.c'), str(a.jobs)], capture_output=True, text=True, errors='replace')
            if r.returncode: sys.exit('compare_run in WSL: ' + r.stderr.replace('\0', '')[-2000:])
            lines = [x.split() for x in r.stdout.splitlines()]
        else:
            with ThreadPoolExecutor(a.jobs) as pool: lines = [x.split() for o in pool.map(part, range(a.jobs)) for x in o.splitlines()]
    name = {f[0]: f for f in F}; first = {x[1]: x for x in lines if x[0] == '0'}; own = {x[1]: x for x in lines if x[0] == '1' and x[3] != '-'}; bad = {k for k, x in first.items() if x[3] != '-'}
    show = lambda x: dict(address=hex(int(x[1], 16)), what=x[3], input=int(x[4]), at=x[5], game=x[6], clang=x[7], symbol=name[int(x[1], 16)][1], source=name[int(x[1], 16)][2])
    # a destructor's last writes to an object that is gone afterwards: Clang leaves them out
    dead = lambda x: x['what'] == 'writes' and re.search(r'\?\?1|\?\?_[GE]|dtor|[Dd]estr', x['symbol']) and old.sections[0][0] <= int(x['game'], 16) - (old.base & 0xffffffff) < virtual
    found = [show(own[k]) for k in sorted(own)]; gone = [x for x in found if dead(x)]; found = [x for x in found if not dead(x)]; tested = sum(x[2] != '0' or x[3] != '-' for x in first.values())
    (W / 'compare.json').write_text(json.dumps(dict(functions=len(F), tested=tested, different=found, only_dead_writes=[x['address'] for x in gone], through_others=[hex(int(k, 16)) for k in sorted(bad - set(own))]), indent=1))
    print("%d functions, %d ran in the game's version: %d the same, %d differ only through what they call, %d leave out a destructor's last writes, %d differ: %s" % (len(first), tested, tested - len(bad), len(bad - set(own)), len(gone), len(found), dict(collections.Counter(x['what'] for x in found)))); return 0


if __name__ == '__main__':
    sys.exit(main())
