#!/usr/bin/env python3
"""Find functions of an SDK object file (.o) inside the player's binaries.

Usage: python3 match_object.py OBJECT.o BINARY [BINARY ...]

The SDK ships compiled MIPS16e objects. The bytes the linker fills in are masked, and every
other byte must match, so a hit means the same source and compiler.
"""
import argparse
import re
import struct
from pathlib import Path

SHT_SYMTAB, SHT_RELA, SHT_REL = 2, 4, 9
STT_FUNC = 2


def cstr(table, offset):
    return table[offset:table.index(b"\0", offset)].decode("latin1")


def functions(obj):
    """Yield (name, code, mask) per function; mask[i] is False where the linker patches a byte."""
    if obj[:6] != b"\x7fELF\x01\x01":
        raise ValueError("not a 32-bit little-endian ELF object")
    shoff = struct.unpack_from("<I", obj, 32)[0]
    shentsize, shnum = struct.unpack_from("<HH", obj, 46)
    # name, type, flags, addr, offset, size, link, info, align, entsize
    sections = [struct.unpack_from("<10I", obj, shoff + i * shentsize) for i in range(shnum)]

    def body(section):
        return obj[section[4]:section[4] + section[5]]

    masks = {i: bytearray(b"\1" * s[5]) for i, s in enumerate(sections)}
    for s in sections:
        if s[1] in (SHT_REL, SHT_RELA):
            for pos in range(0, s[5], s[9]):
                offset = struct.unpack_from("<I", obj, s[4] + pos)[0]
                masks[s[7]][offset:offset + 4] = b"\0" * len(masks[s[7]][offset:offset + 4])
    for s in sections:
        if s[1] != SHT_SYMTAB:
            continue
        names = body(sections[s[6]])
        for pos in range(0, s[5], s[9]):
            name, value, size, info, _, index = struct.unpack_from("<IIIBBH", obj, s[4] + pos)
            if info & 15 == STT_FUNC and size and index < shnum:
                start = value & ~1  # bit 0 marks MIPS16 code
                yield (cstr(names, name), body(sections[index])[start:start + size],
                       masks[index][start:start + size])


def find(code, mask, data):
    """Return every offset of data where code matches on the unmasked bytes."""
    pattern = b"".join(re.escape(code[i:i + 1]) if mask[i] else b"." for i in range(len(code)))
    return [m.start() for m in re.finditer(b"(?=" + pattern + b")", data, re.DOTALL)]


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("object", type=Path)
    parser.add_argument("binaries", nargs="+", type=Path)
    args = parser.parse_args()
    data = {p.name: p.read_bytes() for p in args.binaries}
    for name, code, mask in functions(args.object.read_bytes()):
        hits = [f"{n}:{o:#x}" for n, d in data.items() for o in find(code, mask, d)]
        print(f"{name:32} {len(code):5} bytes, {sum(mask):5} compared  {' '.join(hits[:6]) or '-'}")


if __name__ == "__main__":
    main()
