#!/usr/bin/env python3
"""What a decorated name says about a function's arguments and result."""
import re, shutil, subprocess, sys
SIZE = {'void': 0, 'bool': True, 'char': 1, 'signed char': 1, 'unsigned char': 1, 'short': 2, 'unsigned short': 2, 'wchar_t': 2, 'int': 4, 'unsigned int': 4, 'long': 4, 'unsigned long': 4, '__int64': 8, 'unsigned __int64': 8, 'float': 'f', 'double': 'd'}


def undecorate(names, tool=None):
    """{decorated name: declaration}"""
    names = sorted({n for n in names if n.startswith('?')}); tool = tool or next((x for x in map(shutil.which, ('llvm-undname', *('llvm-undname-%d' % i for i in range(30, 13, -1)))) if x), None)
    if not tool and sys.platform == 'win32':   # Windows has this itself
        import ctypes
        f = ctypes.WinDLL('dbghelp').UnDecorateSymbolName; f.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_uint32, ctypes.c_uint32]; b = ctypes.create_string_buffer(16384)
        return {n: b.value.decode('latin-1') for n in names if f(n.encode(), b, len(b), 0)}
    if not tool: return None
    r = subprocess.run([tool], input='\n'.join(names) + '\n', capture_output=True, text=True, errors='replace').stdout; return dict(re.findall(r'(?m)^(\?\S*)\n(.+)$', r))


def size(t):
    """The size of a value of this type in a register, 'f' or 'd' for a floating-point one, None for a structure."""
    t = re.sub(r'\b(?:const|volatile|__restrict|__ptr64)\b', '', t); t = re.sub(r'\s+', ' ', t).strip()
    return 8 if t.endswith(('*', '&', '&&', ')', ']')) else 4 if t.startswith('enum ') else SIZE.get(t)


def split(t):
    out, depth, last = [], 0, 0
    for i, c in enumerate(t):
        depth += (c in '<([') - (c in '>)]')
        if c == ',' and depth == 0: out.append(t[last:i]); last = i + 1
    return [x.strip() for x in out + [t[last:]] if x.strip()]


def signature(text):
    """(size of the result, sizes of the arguments with the object first, whether it may have a hidden first argument), or None"""
    m = re.match(r'((?:(?:public|private|protected): |\[thunk\]: |static |virtual |extern "C" )*)(.*)$', text); how, t = m.groups()
    depth = at = 0
    for i, c in enumerate(t):   # the function's own calling convention, not that of a type within
        if t.startswith('__cdecl ', i) and depth == 0: at = i; break
        depth += (c in '<(') - (c in '>)')
    else: return None
    result = t[:at].strip(); rest = t[at + 8:]; end = rest.rfind(')')
    if end < 0: return None
    depth = 0
    for i in range(end, -1, -1):
        depth += (rest[i] == ')') - (rest[i] == '(')
        if depth == 0: break
    a = split(rest[i + 1:end]); member = ': ' in how and 'static ' not in how; special = not result
    a = [] if a == ['void'] else ['...' if x == '...' else size(x) for x in a]
    return (8 if special and '~' not in rest[:i] else 0 if special else size(result)), ([8] if member else []) + a, bool(result) and size(result) is None
