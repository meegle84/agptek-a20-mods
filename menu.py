#!/usr/bin/env python3
"""Reduce the main menu to music, radio, folders and settings.

Usage: python3 menu.py [-o DIR]
Writes config.bin, mainmenu.AP and MainMenu.sty, each with the size of the stock file.

The player draws the menu as one full screen picture per application, each with the whole grid
of 9 icons and one of them lit. So the list in config.bin is not enough: the pictures are composed
again with the four icons in a 2x2 grid, and the row keys, made for 3 columns, move by 2.
"""
import argparse
import hashlib
import struct
from pathlib import Path

import sty

ROOT = Path(__file__).resolve().parent
STOCK_SHA256 = {
    "config.bin": "3854c20706af62e15c9306c8c66edfa68722277314e20944f76723e05e55c5ca",
    "mainmenu.AP": "cafa4cc331fc308a6740fcf43c2408bb3df3a3aad0e2ae8235fa9b3420ba000d",
    "MainMenu.sty": "0beafac809cc069fbf059edd4e95e6b81aefc9b234abc667f660dcf630e5d518",
}
MENU = 0x21C                            # u16 entries, then the application IDs
# Stock order, the one on the screen: music, radio, folders, settings, then the five to drop.
IDS, SHOWN = (0, 8, 5, 10, 7, 9, 3, 4, 2), 4
# Row keys: MIPS16e halfword -> (stock, new). "if index < limit: index += a, else index -= b".
ROW_KEYS = {
    0x2B50: (0x5A06, 0x5A02), 0x2B66: (0x4243, 0x4242), 0x2B5A: (0x424A, 0x424E),     # next row
    0x2B78: (0x5A03, 0x5A02), 0x2B82: (0x4246, 0x4242), 0x2B8E: (0x424D, 0x424E),     # previous row
}
WIDTH, HEIGHT = 128, 160
# In menu order: picture number with that icon lit, box of the icon with its glow (left, top, right, bottom).
ICONS = {
    "music": (5, (6, 33, 44, 66)), "radio": (8, (44, 33, 82, 66)),
    "folders": (3, (82, 33, 122, 66)), "settings": (10, (7, 67, 44, 100)),
}
UNLIT = 2                               # a picture where none of the four is lit
CENTERS = ((37, 60), (91, 60), (37, 112), (91, 112))
SCALE = 1.5
NOISE = 20                              # smaller differences are background texture, not icon
# Boxes to clear for an empty background: the three rows of icons.
ROWS = ((7, 35, 121, 64), (7, 70, 121, 97), (7, 104, 121, 136))
REPEAT = 4                              # rows of background to repeat; the texture has no exact period


def menu_config(data):
    out = bytearray(data)
    if struct.unpack_from("<10H", out, MENU) != (len(IDS), *IDS):
        raise ValueError("unexpected menu list")
    struct.pack_into("<H", out, MENU, SHOWN)
    return bytes(out)


def menu_code(data):
    out = bytearray(data)
    for offset, (stock, new) in ROW_KEYS.items():
        if struct.unpack_from("<H", out, offset)[0] != stock:
            raise ValueError(f"unexpected code at {offset:#x}")
        struct.pack_into("<H", out, offset, new)
    return bytes(out)


def mix(a, b, weight):
    return tuple(p + (q - p) * weight for p, q in zip(a, b))


def empty_background(picture):
    """Blend the clean rows above and below each row of icons, at the same point of the texture."""
    out = [list(row) for row in picture]
    for left, top, right, bottom in ROWS:
        for y in range(top, bottom):
            above = top - REPEAT + (y - top) % REPEAT
            below = bottom + (y - bottom) % REPEAT
            for x in range(left, right):
                out[y][x] = mix(picture[above][x], picture[below][x], (y - above) / (below - above))
    return out


def cut_icon(picture, background, box):
    """Return what the icon adds to the background, so that its glow can be moved too."""
    left, top, right, bottom = box
    icon = []
    for y in range(top, bottom):
        row = [tuple(p - q for p, q in zip(picture[y][x], background[y][x])) for x in range(left, right)]
        icon.append([d if max(map(abs, d)) >= NOISE else (0, 0, 0) for d in row])
    return icon


def paste_icon(picture, icon, center):
    """Add the icon, enlarged by SCALE with bilinear interpolation."""
    height, width = len(icon), len(icon[0])
    new_width, new_height = round(width * SCALE), round(height * SCALE)
    left, top = center[0] - new_width // 2, center[1] - new_height // 2
    for y in range(new_height):
        v = min(max((y + 0.5) / SCALE - 0.5, 0), height - 1)
        y0 = min(int(v), height - 2)
        for x in range(new_width):
            u = min(max((x + 0.5) / SCALE - 0.5, 0), width - 1)
            x0 = min(int(u), width - 2)
            add = mix(mix(icon[y0][x0], icon[y0][x0 + 1], u - x0),
                      mix(icon[y0 + 1][x0], icon[y0 + 1][x0 + 1], u - x0), v - y0)
            if 0 <= left + x < WIDTH and 0 <= top + y < HEIGHT:
                old = picture[top + y][left + x]
                picture[top + y][left + x] = tuple(p + q for p, q in zip(old, add))


def rgb565(color):
    r, g, b = (min(max(c, 0), 255) for c in color)
    return round(r * 31 / 255) << 11 | round(g * 63 / 255) << 5 | round(b * 31 / 255)


def menu_pictures(data):
    table = sty.entries(data, 0x10)

    def load(number):
        offset, _, kind, width, height = table[number]
        if (kind, width, height) != (sty.BITMAP, WIDTH, HEIGHT):
            raise ValueError(f"unexpected picture {number}")
        values = struct.unpack_from(f"<{WIDTH * HEIGHT}H", data, offset)
        return [[tuple(sty.RGB[v]) for v in values[WIDTH * y:WIDTH * (y + 1)]] for y in range(HEIGHT)]

    unlit = load(UNLIT)
    background = empty_background(unlit)
    dark = {name: cut_icon(unlit, background, box) for name, (_, box) in ICONS.items()}
    out = bytearray(data)
    for lit, (number, box) in ICONS.items():
        picture = [list(row) for row in background]
        for name, center in zip(ICONS, CENTERS):
            paste_icon(picture, cut_icon(load(number), background, box) if name == lit else dark[name], center)
        struct.pack_into(f"<{WIDTH * HEIGHT}H", out, table[number][0], *(rgb565(c) for row in picture for c in row))
    return bytes(out)


BUILDERS = {"config.bin": menu_config, "mainmenu.AP": menu_code, "MainMenu.sty": menu_pictures}


def build(name, data):
    if hashlib.sha256(data).hexdigest() != STOCK_SHA256[name]:
        raise ValueError(f"not the stock {name}")
    return BUILDERS[name](data)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("-o", "--out", type=Path, default=ROOT / "build")
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    for name in BUILDERS:
        (args.out / name).write_bytes(build(name, (ROOT / "build/files" / name).read_bytes()))
        print(args.out / name)


if __name__ == "__main__":
    main()
