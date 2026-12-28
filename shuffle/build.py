#!/usr/bin/env python3
"""Compile folder_shuffle.c and write it into a copy of the stock mengine.ap, keeping its size.

Usage: python3 shuffle/build.py [-o build/mengine.ap]

The code goes in bank 7b/9 (address 0x7b26a000), which holds 12 bytes of stock code in a 1 KB
block. Bank 7b/10 holds the same 12 bytes in the next block, so both table entries share one
copy and bank 9 can grow over the second block. Four calls are redirected to the new code.
"""
import argparse
import hashlib
import struct
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "toolchain"))
import mips

STOCK = HERE.parent / "build/files/mengine.ap"
STOCK_SHA256 = "af48e14d2c985f247f936523914581af96a7574747522d2c99b904012165a409"

ENTRY_9, ENTRY_10 = 0x206C, 0x2078      # bank table entries: file offset, address, size
BANK = 0xE400
BANK_ADDRESS = 0x7B26A000
BANK_CODE = 12                          # stock code at the start of the bank
MAX_BANK = 0x7C4                        # largest stock bank of the group
# File offset of the call -> new target. Both stock retry calls (0xaca2, 0xb52e) stay.
CALLS = {0xAC7A: "next_song", 0xAC88: "next_song", 0xB4C2: "prev_song", 0xB4DE: "prev_song"}

COMPILE = f"""
cd /tmp && tar xf - && mipsel-linux-gnu-gcc -mips16 -march=m4k -mabi=32 -msoft-float -Os -G0 \
    -fno-pic -mno-abicalls -ffreestanding -fno-builtin -fno-strict-aliasing -Wall -Werror -nostdlib -static \
    -Wl,-Ttext={BANK_ADDRESS + BANK_CODE:#x},-e,next_song,--build-id=none \
    -o a.elf folder_shuffle.c || exit
if [ -n "$(mipsel-linux-gnu-nm a.elf | grep -i ' [bdc] ')$(mipsel-linux-gnu-objdump -h a.elf | grep rodata)" ]; then echo "code has data" >&2; exit 1; fi
mipsel-linux-gnu-nm a.elf | grep ' T .*_song$' && echo &&
mipsel-linux-gnu-objcopy -O binary -j .text a.elf a.bin && cat a.bin
"""


def compile_code():
    """Return the code, linked right after the stock code of the bank, and its entry addresses."""
    sources = {p.name: p.read_bytes() for p in HERE.glob("*.[ch]")}
    out = subprocess.run(["docker", "run", "--rm", "-i", "--network", "none", mips.IMAGE, "sh", "-c", COMPILE],
                         check=True, stdout=subprocess.PIPE, input=mips.tar(sources)).stdout
    symbols, _, code = out.partition(b"\n\n")
    entries = {line.split()[2].decode(): int(line.split()[0], 16) for line in symbols.splitlines()}
    return code, entries


def patch(stock, code, entries):
    if hashlib.sha256(stock).hexdigest() != STOCK_SHA256:
        raise ValueError("not the stock mengine.ap")
    size = BANK_CODE + len(code)
    if size > MAX_BANK:
        raise ValueError(f"code too big: the bank would take {size} bytes, the limit is {MAX_BANK}")
    out = bytearray(stock)
    out[BANK + BANK_CODE:BANK + size] = code
    struct.pack_into("<I", out, ENTRY_9 + 8, size)
    struct.pack_into("<I", out, ENTRY_10, BANK)
    for offset, name in CALLS.items():
        out[offset:offset + 4] = mips.jal(entries[name])
    return bytes(out)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("-o", "--output", type=Path, default=HERE.parent / "build/mengine.ap")
    args = parser.parse_args()
    mips.build_image()
    code, entries = compile_code()
    args.output.write_bytes(patch(STOCK.read_bytes(), code, entries))
    print(f"{args.output}: {len(code)} bytes of new code")


if __name__ == "__main__":
    main()
