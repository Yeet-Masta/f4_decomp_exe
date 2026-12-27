#!/usr/bin/env python3
"""Which function of the source an address in an executable of clang_exe.py is in, for reading a crash. Works for both ways of linking.

usage: python3 tools/where.py --exe .local/Fallout4_linked.exe ADDRESS... [--source decomp]

ADDRESS is hexadecimal: the offset from the start of the program (the "fault offset" in Windows' event log, or what a debugger shows after Fallout4+), or an
address counted from 0x140000000. It says whether Clang's code or the game's own is there. Nothing of the executable is printed."""
import argparse, bisect, json, struct, sys
from pathlib import Path


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); ap.add_argument('--exe', required=True); ap.add_argument('address', nargs='+')
    ap.add_argument('--source', default=str(Path(__file__).resolve().parent.parent / 'decomp')); a = ap.parse_args(); src = Path(a.source); sys.path.insert(0, str(src / 'tools')); import build_and_match
    exe = build_and_match.Image(a.exe); old, new, end = [], [], exe.base + max(v + n for v, n, _ in exe.sections); text = exe.base + exe.sections[0][0] + exe.sections[0][1]   # the game's code is the first section
    for p in sorted((src / 'build/units').glob('*.json')):
        for u in json.loads(p.read_text(encoding='utf-8'))['units']:
            for f in u['functions']:
                x = int(f['address'], 16); b = exe.read(x, 5); to = x + 5 + struct.unpack('<i', b[1:])[0] if b[:1] == b'\xe9' else 0; what = (f['address'], f['symbol'], u['source']); moved = text <= to < end
                old.append((x, f['size'], moved, what))
                if moved: new.append((to, what))
    old.sort(); new.sort()
    if not new: sys.exit('no function of this executable leads to code of Clang\'s: is it one of clang_exe.py\'s?')
    for t in a.address:
        x = int(t.replace('`', ''), 16); x += exe.base if x < exe.base else 0; print('%#x (offset %#x):' % (x, x - exe.base))
        if x < text:
            i = bisect.bisect_right(old, x, key=lambda f: f[0]) - 1; inside = i >= 0 and x < old[i][0] + max(old[i][1], 5)
            print('  %s' % ('not in a function of the source' if not inside else "%s, +%#x: %s\n  %s\n  %s" % ('the jump to Clang\'s code' if old[i][2] else "the game's own code", x - old[i][0], old[i][3][0], *old[i][3][1:])))
        elif x < end and x >= new[0][0]:
            i = bisect.bisect_right(new, x, key=lambda f: f[0]) - 1; print("  Clang's code, +%#x: %s\n  %s\n  %s" % (x - new[i][0], new[i][1][0], *new[i][1][1:]) + ('\n  far from its start: maybe a helper or cleanup code that follows it' if x - new[i][0] > 0x2000 else ''))
        else: print("  not in the program's code")


if __name__ == '__main__': main()
