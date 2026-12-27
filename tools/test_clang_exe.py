#!/usr/bin/env python3
"""Test clang_exe.py without the game: builds a small program to stand in for it, writes "source" whose functions answer 1000 more than the program's own,
puts them in, runs both and compares. Needs clang-cl, lld-link, the Visual C++ 2012 files (F4_MSVC_ROOT) and, on Linux, Wine.

usage: python3 tools/test_clang_exe.py [--source decomp] [--lld lld-link]"""
import argparse, hashlib, json, os, re, shutil, struct, subprocess, sys, tempfile
from pathlib import Path
HERE = Path(__file__).resolve().parent
HEAD = r'''
struct Shape { virtual int area(int); virtual ~Shape(); int side; };
struct Guard { int *p; Guard(int *q) : p(q) {} ~Guard() { *p += 5; } };
extern int g_count; extern __declspec(thread) int t_value; extern const char g_text[];
extern "C" __declspec(dllimport) unsigned long __stdcall GetTickCount();
extern "C" __declspec(dllimport) unsigned long __stdcall GetCurrentProcessId();
extern "C" unsigned __int64 strlen(const char *);
int helper(int); int calls(int); int global(int); int thread(int); int imported(int); int throws(int); int catches(int); int choose(int); int table(int); int text(int); int half(int); int unnamed(int); int virt(Shape *, int); int fails(int); int tiny(int); int sum(int, int, int); int passes(int, int, int); int gives(int, int, int);
'''
BODY = {   # N is 0 in the program and 1000 in the source
    'helper': 'int helper(int x) { return x * 3 + N; }',
    'calls': 'int calls(int x) { return helper(x) + helper(x + 1) + N; }',
    'global': 'int global(int x) { g_count += x; return g_count + N; }',
    'thread': 'int thread(int x) { t_value += x; return t_value + N; }',
    'imported': 'int imported(int x) { return (GetCurrentProcessId() == GetCurrentProcessId() ? x : -1) + N; }',
    'throws': 'int throws(int x) { if (x > 2) throw x; return x + N; }',
    'catches': 'int catches(int x) { int n = 0; try { Guard g(&n); n += throws(x); n += throws(x + 5); } catch (int e) { n += e * 100; } return n + N; }',
    'choose': 'int choose(int x) { switch (x) { case 0: return helper(7) + N; case 1: return g_count + N; case 2: return x * 77 + N; case 3: return imported(x) - 9 + N; case 4: return 31 + N; case 5: return tiny(x) + N; default: return -1; } }',
    'table': 'static int (*const T[])(int) = {helper, imported, tiny};\nint table(int x) { int n = 0; for (int i = 0; i < 3; ++i) n += T[(i + x) % 3](i); return n + N; }',
    'text': 'int text(int x) { return (int)strlen(x ? g_text : "four") + "abcdef"[x] + N; }',
    'half': 'int half(int x) { return (int)(x * 2.5 + 0.25) + N; }',
    'unnamed': 'namespace { __declspec(noinline) int inner(int x) { return x ^ 0x55; } }\nint unnamed(int x) { return inner(x) + N; }',
    'virt': 'int virt(Shape *s, int x) { return s->area(x) + N; }',
    'Shape::area': 'int Shape::area(int x) { return side * x + N; }',
    'tiny': 'int tiny(int x) { return x + N; }',
    'sum': 'int sum(int x, int y, int z) { return x + y * 10 + z * 100 + N; }',
    'passes': 'int passes(int x, int y, int z) { return sum(x, y, z) + N; }',
    'gives': 'int gives(int x, int y, int z) { return sum(x, 7, z); }',
    'fails': 'int fails(int x) { return x + N; }',   # its source does not compile: keeps the program's code
}
# The source can leave out arguments and results that the original compiler's code hands on all the same: what the source says instead, and what clang/registers.json then has to say
SHORT = {'passes': ('?passes@@YAHH@Z', 'int sum_short(); int passes(int x) { return sum_short() + N; }'), 'gives': ('?gives@@YAXHHH@Z', 'void sum_shorter(int); void gives(int x, int y, int z) { sum_shorter(x); }')}
MAIN = r'''
int g_count = 4; __declspec(thread) int t_value = 6; __declspec(thread) int t_other = 1; extern const char g_text[] = "some text"; Shape::~Shape() {}
extern "C" int printf(const char *, ...);
int main() {
    Shape s; s.side = 9; int (*const f[])(int) = {helper, calls, global, thread, imported, catches, choose, table, text, half, unnamed, fails, tiny};
    for (int i = 0; i < 13; ++i) { printf("%d:", i); for (int x = 0; x < 6; ++x) printf(" %d", f[i](x)); printf("\n"); }
    printf("virt: %d %d\n", virt(&s, 3), t_other); printf("short: %d %d\n", passes(1, 2, 3), gives(4, 5, 6)); try { throws(8); } catch (int e) { printf("caught %d\n", e); } return 0;
}
'''


def run(*c, **k):
    r = subprocess.run([str(x) for x in c], capture_output=True, text=True, errors='replace', **k)
    if r.returncode: sys.exit('failed: %s\n%s' % (' '.join(map(str, c))[:300], (r.stdout + r.stderr)[-3000:]))
    return r.stdout


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); ap.add_argument('--source', default=str(HERE.parent / 'decomp')); ap.add_argument('--lld', default=shutil.which('lld-link') or 'lld-link'); ap.add_argument('--keep', help='work in this folder and leave it'); a = ap.parse_args()
    src = Path(a.source).resolve(); sys.path[:0] = [str(src / 'clang'), str(src / 'tools')]; import build as clang, build_and_match as B
    vc = next(p for p in Path(os.environ['F4_MSVC_ROOT']).expanduser().rglob('libcmt.lib') if p.parent.name == 'amd64').parent; um = next(p for p in Path(os.environ['F4_MSVC_ROOT']).expanduser().rglob('*') if p.name.lower() == 'kernel32.lib' and p.parent.name == 'x64')
    with tempfile.TemporaryDirectory() as t:
        t = Path(a.keep or t).resolve(); t.mkdir(exist_ok=True); order = list(BODY)
        cl = [clang.CLANG, '--driver-mode=cl', '--target=x86_64-pc-windows-msvc', '/c', '/nologo', '/EHsc', '/GS-', '/GR-', '/Gy', '/X', '-fmsc-version=1700', '-Wno-everything', '-mllvm', '-enable-tail-merge=false']
        (t / 'game.cpp').write_text(HEAD + '#define N 0\n' + ''.join(re.sub(r'^(static |namespace )?', r'\1', BODY[k]).replace('int %s(' % k, '__declspec(noinline) int %s(' % k) + '\n' for k in order)); (t / 'main.cpp').write_text(HEAD + MAIN)
        for f in ('game', 'main'): run(*cl, '/O2', '-fno-inline', '/Fo%s' % (t / (f + '.obj')), '--', t / (f + '.cpp'))
        run(a.lld, '/nologo', '/out:%s' % (t / 'game.exe'), '/map:%s' % (t / 'game.map'), '/base:0x140000000', '/dynamicbase', '/opt:noref', '/subsystem:console,5.02', '/libpath:%s' % vc, '/nodefaultlib:uuid.lib', '/nodefaultlib:kernel32.lib', t / 'game.obj', t / 'main.obj', 'libcmt.lib', 'oldnames.lib', um)
        at = {}
        for m in re.finditer(r'(?m)^ [0-9a-f]{4}:[0-9a-f]{8}\s+(\S+)\s+([0-9a-f]{16})\s', (t / 'game.map').read_text()): at.setdefault(m.group(1), int(m.group(2), 16))
        o = B.Obj((t / 'game.obj').read_bytes()); names = {v[0]: len(o.sections[v[2]][0]) for v in o.symbols.values() if v[2] > 0 and o.names[v[2]].startswith('.text') and v[3] == 2 and v[1] == 0}
        of = lambda k: next(n for n in names if n.startswith('?area@Shape@@' if '::' in k else '?%s@@' % k))
        root = t / 'src'; shutil.rmtree(root, ignore_errors=True); shutil.copytree(src / 'clang', root / 'clang'); shutil.copytree(src / 'tools', root / 'tools'); (root / 'build/units').mkdir(parents=True); (root / 'include').mkdir(); (root / 'src').mkdir()
        text = HEAD + '#define N 1000\n' + ''.join('// @f4 %#x\n%s\n' % (at[of(k)], SHORT[k][1] if k in SHORT else BODY[k] if k != 'fails' else 'int fails(int x) { return nothing; }') for k in order)
        text = text.replace(' int passes(int, int, int); int gives(int, int, int);', ''); (root / 'src/a.cpp').write_text(text)
        known = {n: hex(x) for n, x in at.items() if n not in names and not n.startswith('__imp_')}; known.pop('strlen', None); total = hex(at[of('sum')]); known.update({'?sum_short@@YAHXZ': total, '?sum_shorter@@YAXH@Z': total}); needs = {'0': 4, '1': 4, '2': 4}
        (root / 'clang/registers.json').write_text(json.dumps({'src/a.cpp': dict(needs={total: needs}, calls={hex(at[of('passes')]): {total: {k: ['in', k] for k in needs}}, hex(at[of('gives')]): {total: {'0': ['in', '0'], '1': ['const', 7], '2': ['in', '2']}}}, results={hex(at[of('gives')]): ['ret', 4, [total]]})}))
        (root / 'build/units/a.json').write_text(json.dumps(dict(units=[dict(source='src/a.cpp', flags=['/O2', '/EHsc', '/GS-', '/GR-'], include=[], functions=[dict(address=hex(at[of(k)]), symbol=SHORT[k][0] if k in SHORT else of(k), size=names[of(k)]) for k in order], symbols=known)])))
        x = B.Image(t / 'game.exe'); p = at[of('calls')]; (root / 'build/image_check.json').write_text(json.dumps(dict(need=1, probes=[dict(address=hex(p), size=16, sha256=hashlib.sha256(x.read(p, 16)).hexdigest())])))
        print(run(sys.executable, HERE / 'clang_exe.py', '--image', t / 'game.exe', '--source', root, '--out', t / 'new.exe', '--work', t / 'work').strip())
        print(run(sys.executable, HERE / 'clang_exe.py', '--link', '--lld', a.lld, '--image', t / 'game.exe', '--source', root, '--objects', t / 'work/obj', '--out', t / 'linked.exe', '--work', t / 'work2').strip())
        wine = [] if os.name == 'nt' else ['wine']; env = {**os.environ, 'WINEDEBUG': '-all'}; old, new, linked = (run(*wine, t / x, env=env) for x in ('game.exe', 'new.exe', 'linked.exe'))
        # what the new program has to print: the same main() with the source's functions, except the one that does not compile, built the ordinary way
        (t / 'want.cpp').write_text(HEAD + ''.join('#undef N\n#define N %d\n%s\n' % (0 if k == 'fails' else 1000, BODY[k]) for k in order)); run(*cl, '/O2', '/Fo%s' % (t / 'want.obj'), '--', t / 'want.cpp')
        run(a.lld, '/nologo', '/out:%s' % (t / 'want.exe'), '/subsystem:console,5.02', '/libpath:%s' % vc, '/nodefaultlib:uuid.lib', '/nodefaultlib:kernel32.lib', t / 'want.obj', t / 'main.obj', 'libcmt.lib', 'oldnames.lib', um); want = run(*wine, t / 'want.exe', env=env)
    ok = new == want and new != old; print('ok: with the source put in, the program prints the %d lines the source should give' % len(new.splitlines()) if ok else 'WRONG\nbefore:\n%s\nafter:\n%s\nexpected:\n%s' % (old, new, want)); print('ok: linked with lld-link it prints the same' if linked == want else 'WRONG: linked with lld-link it prints:\n' + linked); return 0 if ok and linked == want else 1


if __name__ == '__main__':
    sys.exit(main())
