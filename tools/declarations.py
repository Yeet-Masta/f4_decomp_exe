#!/usr/bin/env python3
"""Calls whose declaration does not fit the function that is called.

The source declares what it calls in each file anew, and some of these declarations are wrong in ways the original compiler's code did not show: a function is
declared without the arguments that are still in their registers, or returns a value where its own source says it returns nothing. Another compiler uses
the registers differently, so such a call goes wrong. The names say which types were meant, so they can be compared."""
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


FIXED = {'int8_t': 1, 'uint8_t': 1, 'int16_t': 2, 'uint16_t': 2, 'int32_t': 4, 'uint32_t': 4, 'int64_t': 8, 'uint64_t': 8, 'size_t': 8, 'uintptr_t': 8, 'intptr_t': 8, 'ptrdiff_t': 8, 'long long': 8, 'unsigned long long': 8, 'unsigned': 4, 'BOOL': 4, 'DWORD': 4, 'HANDLE': 8}

OPEN = re.compile(r'\s*\('); CLOSE = re.compile(r'\)\s*(?:throw\s*\(\s*\)\s*)?[;{]')


def plain(name, text):
    """The signature of a function whose name carries no types (extern "C"), from its declaration in the file's text."""
    at = text.find(name)
    while at >= 0:   # the first place with a type before it
        m = OPEN.match(text, at + len(name)); start = at; at = text.find(name, at + 1)
        if not m or start and (text[start - 1].isalnum() or text[start - 1] == '_'): continue
        end = CLOSE.search(text, m.end() - 1); before = re.split(r'[;{}]', text[max(0, start - 400):start])[-1]
        if end and not re.search(r'[;{}]', text[m.end():end.start()]) and re.search(r'[\w*&>]\s*$', before) and not re.search(r'[=(,]|\b(?:return|else|if|while)\b', before): break
    else: return None
    def one(t):
        t = re.sub(r'^\s*(?:(?:extern\s*(?:"C")?|static|inline|__declspec\(\w+\))\s+)*', '', t.split('=')[0]).strip(); k = size(t)
        if k is None: b = re.sub(r'\b(?:const|volatile|struct|class|std::)\b|std::', '', t).strip(); k = FIXED.get(b, size(b))
        return k
    def argument(t):
        t = t.split('=')[0].strip()
        if t == '...' or '(' in t: return t if t == '...' else 8
        if '[' in t: return 8
        k = one(t); return k if k is not None else one(re.sub(r'\w+$', '', t))
    a = split(text[m.end():end.start()]); result = one(re.sub(r'\b__cdecl\s*$', '', before)); return result, [] if a == ['void'] else [argument(x) for x in a], result is None


def misfits(units, source):
    """Two answers for the functions of build/units: {(file or None, name): why a call by this name can't be trusted}, {address: why the function's result can't}"""
    definition, declared, text = {}, {}, {}
    for u in units:
        for f in u['functions']: definition[int(f['address'], 16)] = (u['source'], f['symbol'])
    for u in units:
        for k, v in u['symbols'].items():
            if isinstance(v, str) and int(v, 16) in definition: declared[None if k[0] == '?' else u['source'], k] = int(v, 16)
    names = undecorate([n for _, n in [*definition.values(), *declared]])
    if names is None: return None
    S = {n: signature(t) for n, t in names.items()}; callers, functions = {}, {}
    def typed(file, name):
        if name[0] == '?': return S.get(name)
        if (file, name) not in S:
            if file not in text: text[file] = re.sub(r'//[^\n]*|/\*.*?\*/', ' ', (source / file).read_text(errors='replace'), flags=re.S)
            S[file, name] = plain(name, text[file])
        return S[file, name]
    floating = lambda x: x in ('f', 'd')
    for (file, name), at in declared.items():
        if definition[at][1] == name: continue
        d, f = typed(file, name), typed(*definition[at])
        if not d or not f or '...' in d[1] or '...' in f[1]: continue
        hidden = d[2] or f[2]
        if len(d[1]) + d[2] < len(f[1]): callers[file, name] = 'fewer arguments'
        elif not hidden:
            for x, y in list(zip(d[1], f[1])):
                if x is None or y is None: continue
                if floating(x) != floating(y) or floating(x) and x != y: callers[file, name] = 'a number of another kind'; break
                if not floating(x) and x < y and x < 4: callers[file, name] = 'a smaller argument'; break
        if not hidden and d[0] and d[0] != f[0]:
            if f[0] == 0: functions.setdefault(at, 'a result it does not return')
            elif floating(d[0]) or floating(f[0]): functions.setdefault(at, 'a result of another kind')
            elif d[0] > f[0] and f[0] < 4: functions.setdefault(at, 'a larger result')
    return callers, functions
