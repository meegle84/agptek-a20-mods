#!/usr/bin/env python3
"""Build the games, as an application that takes the place of ebook.ap.

Usage: python3 games/build_games.py [-o OUT]
Compiles the games for the player's chip with the container of toolchain/Dockerfile and writes them over
the banks of a copy of tools.ap that only its menu used; one call of the main function now opens them
instead. The copy goes in the player as ebook.ap, with its ID and its size, so tools.ap stays as it was.
"""
import argparse
import hashlib
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / "toolchain"))
import mips

STOCK = ROOT / "build/files/tools.ap"
STOCK_SHA256 = "5023145736e36abdc55a2d843a75b6d0cd15af1954cebc91b70c195bdc86a1b8"
BANK_SIZE = 0x800
BANKS = {                                   # file offset, address
    "blocks.c": (0x4800, 0x4009FE00),       # bank 2
    "common.c": (0x5000, 0x400DFE00),       # bank 3
    "snake.c": (0x7000, 0x401DFE00),        # bank 7
    "2048.c": (0x9000, 0x402DFE00),         # bank 11
    "pusher.c": (0x9800, 0x4031FE00),       # bank 12
}
FREE = (0xA000,)                            # more banks of that menu, empty for now
SOURCES = (*BANKS, "common.h", "loop.h", "firmware.h")
CALL, STOCK_TARGET = 0x448A, 0x4009FE40     # main: result = tools_menulist()
APP_ID = 0x4240                             # main: applib_init(9, 1); 9 is tools.ap and 4 is ebook.ap
EBOOK_SIZE = 187392

SECTIONS = " ".join(f".{name[:-2]} {address:#x} : {{ {name[:-2]}.o(.text .rodata .rodata.*) }}"
                    for name, (_, address) in BANKS.items())
COMPILE = f"""
cd /tmp && tar xf - && mipsel-linux-gnu-gcc -mips16 -march=m4k -mabi=32 -msoft-float -Os -G0 \\
    -fno-pic -mno-abicalls -ffreestanding -fno-builtin -Wall -Werror -c {" ".join(BANKS)} || exit
echo 'SECTIONS {{ {SECTIONS} /DISCARD/ : {{ *(.reginfo .MIPS.abiflags .pdr .comment .gnu.attributes .note.*) }} }}' > banks.ld
mipsel-linux-gnu-ld -T banks.ld -e games -o a.elf {" ".join(name[:-2] + ".o" for name in BANKS)} || exit
if [ -n "$(mipsel-linux-gnu-nm a.elf | grep -i ' [bcd] ')" ]; then echo "code has variables" >&2; exit 1; fi
for bank in {" ".join(name[:-2] for name in BANKS)}; do
    mipsel-linux-gnu-objcopy -O binary -j .$bank a.elf $bank.bin || exit
done
mipsel-linux-gnu-nm a.elf | grep ' T games$' && wc -c {" ".join(name[:-2] + ".bin" for name in BANKS)} | grep -v total && echo &&
cat {" ".join(name[:-2] + ".bin" for name in BANKS)}
"""


def compile_code():
    """Return the code of each bank with its tables, by source name, and the address of games()."""
    sources = {name: (HERE / name).read_bytes() for name in SOURCES}
    out = subprocess.run(["docker", "run", "--rm", "-i", "--network", "none", mips.IMAGE, "sh", "-c", COMPILE],
                         check=True, stdout=subprocess.PIPE, input=mips.tar(sources)).stdout
    header, _, data = out.partition(b"\n\n")
    symbol, *sizes = header.splitlines()
    code = {}
    for name, line in zip(BANKS, sizes, strict=True):
        size = int(line.split()[0])
        code[name], data = data[:size], data[size:]
    return code, int(symbol.split()[0], 16)


def patch(stock, code, entry):
    if hashlib.sha256(stock).hexdigest() != STOCK_SHA256:
        raise ValueError("not the stock tools.ap")
    out = bytearray(stock)
    for name, (offset, _) in BANKS.items():
        if len(code[name]) > BANK_SIZE:
            raise ValueError(f"{name} too big: {len(code[name])} bytes, the bank holds {BANK_SIZE}")
        out[offset:offset + BANK_SIZE] = code[name].ljust(BANK_SIZE, b"\0")
    for offset in FREE:
        out[offset:offset + BANK_SIZE] = bytes(BANK_SIZE)
    if out[CALL:CALL + 4] != mips.jal(STOCK_TARGET):
        raise ValueError("unexpected code at the call to patch")
    out[CALL:CALL + 4] = mips.jal(entry & ~1)
    if out[APP_ID:APP_ID + 4] != b"\x09\x6c\x01\x6d":
        raise ValueError("unexpected code at the application ID")
    out[APP_ID] = 4
    return bytes(out).ljust(EBOOK_SIZE, b"\0")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("-o", "--output", type=Path, default=ROOT / "build/ebook.ap")
    args = parser.parse_args()
    mips.build_image()
    code, entry = compile_code()
    args.output.write_bytes(patch(STOCK.read_bytes(), code, entry))
    sizes = ", ".join(f"{name} {len(data)}" for name, data in code.items())
    print(f"{args.output}: {sizes} of {BANK_SIZE} bytes, games() at {entry:#x}")


if __name__ == "__main__":
    main()
