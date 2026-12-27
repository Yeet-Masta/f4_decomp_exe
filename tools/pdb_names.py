"""Read the names in a program database (PDB): {decorated name: address} of its public symbols, and {thread-local variable: offset}."""
import struct
from pathlib import Path


def read(path, sections, base):
    """`sections`: the start of each of the program's sections, as offsets from `base`."""
    d = memoryview(Path(path).read_bytes())
    if bytes(d[:24]) != b'Microsoft C/C++ MSF 7.00': raise ValueError('%s is not a PDB file' % path)
    page, _, _, size, _, where = struct.unpack_from('<6I', d, 32); pages = lambda n: (n + page - 1) // page
    join = lambda l, n: b''.join(bytes(d[p * page:(p + 1) * page]) for p in l)[:n]
    index = struct.unpack_from('<%dI' % pages(size), d, where * page); t = join(index, size); n = struct.unpack_from('<I', t)[0]
    sizes = [0 if x == 0xffffffff else x for x in struct.unpack_from('<%dI' % n, t, 4)]; at = 4 + 4 * n; streams = []
    for x in sizes: streams.append((struct.unpack_from('<%dI' % pages(x), t, at), x)); at += 4 * pages(x)
    info = join(*streams[3]); records = join(*streams[struct.unpack_from('<H', info, 20)[0]]); names = {}; tls = {}; p = 0
    def symbol(b, p, size, kind):
        if kind == 0x110e: off, seg = struct.unpack_from('<IH', b, p + 8); name = b[p + 14:b.index(b'\0', p + 14)].decode('latin-1')
        elif kind in (0x1112, 0x1113): off, seg = struct.unpack_from('<IH', b, p + 8); tls.setdefault(b[p + 14:b.index(b'\0', p + 14)].decode('latin-1').split('::')[-1], set()).add(off); return
        else: return
        if 0 < seg <= len(sections): names.setdefault(name, set()).add(base + sections[seg - 1] + off)
    while p + 4 <= len(records): size, kind = struct.unpack_from('<HH', records, p); symbol(records, p, size, kind); p += size + 2
    # thread-local variables of single files stand in the files' own streams
    p = 64; end = 64 + struct.unpack_from('<I', info, 24)[0]
    while p < end:
        stream, bytes_ = struct.unpack_from('<H', info, p + 34)[0], struct.unpack_from('<I', info, p + 36)[0]
        if stream != 0xffff:
            b = join(*streams[stream])[:bytes_]
            for kind in (b'\x12\x11', b'\x13\x11'):
                q = b.find(kind, 4)
                while q > 0:   # records start at a multiple of 4, after their 2-byte length
                    if q % 4 == 2 and 14 < struct.unpack_from('<H', b, q - 2)[0] < 600 and struct.unpack_from('<H', b, q + 10)[0] <= len(sections): symbol(b, q - 2, 0, kind[0] | kind[1] << 8)
                    q = b.find(kind, q + 2)
        p = info.index(b'\0', p + 64) + 1; p = info.index(b'\0', p) + 1; p += -p % 4
    return {k: min(v) for k, v in names.items() if len(v) == 1}, {k: min(v) for k, v in tls.items() if len(v) == 1}
