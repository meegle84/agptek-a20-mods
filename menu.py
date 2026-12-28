#!/usr/bin/env python3
"""Reduce the main menu to music, radio, folders and settings.

Usage: python3 menu.py [--games] [-o DIR]
Writes config.bin, mainmenu.AP and MainMenu.sty, each with the size of the stock file.

The player draws the menu as one full screen picture per application, each with the whole grid
of 9 icons and one of them lit. So the list in config.bin is not enough: the pictures are composed
again with the four icons in a 2x2 grid, and the row keys, made for 3 columns, move by 2.
--games keeps the tools too and adds an icon that opens ebook.ap: use it with the file of
games/build_games.py. The grid is then 2x3.
"""
import argparse
import hashlib
import math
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
GAMES_IDS = (0, 8, 5, 10, 9, 4, 7, 3, 2)       # 9 is tools.ap and 4 is ebook.ap, the games
# Row keys: MIPS16e halfword -> (stock, new). "if index < limit: index += a, else index -= b".
ROW_KEYS = {
    0x2B50: (0x5A06, 0x5A02), 0x2B66: (0x4243, 0x4242), 0x2B5A: (0x424A, 0x424E),     # next row
    0x2B78: (0x5A03, 0x5A02), 0x2B82: (0x4246, 0x4242), 0x2B8E: (0x424D, 0x424E),     # previous row
}
GAMES_CODE = {
    0x2B50: (0x5A06, 0x5A04), 0x2B66: (0x4243, 0x4242), 0x2B5A: (0x424A, 0x424C),     # +2, or -4
    0x2B78: (0x5A03, 0x5A02), 0x2B82: (0x4246, 0x4244), 0x2B8E: (0x424D, 0x424E),     # +4, or -2
    # The player keeps the list with its settings, under this mark. Another mark makes it read
    # the new list instead of the one it has: 0x55aa -> 0x55ac.
    0x39CE: (0x720A, 0x720C), 0x39DA: (0x6A0A, 0x6A0C),
}
WIDTH, HEIGHT = 128, 160
# In menu order: picture number with that icon lit, box of the icon with its glow (left, top, right, bottom).
ICONS = {
    "music": (5, (6, 33, 44, 66)), "radio": (8, (44, 33, 82, 66)),
    "folders": (3, (82, 33, 122, 66)), "settings": (10, (7, 67, 44, 100)),
}
TOOLS = {"tools": (11, (82, 67, 122, 100))}
UNLIT = 2                               # a picture where none of them is lit: it is the one of ebook.ap
CENTERS = ((37, 60), (91, 60), (37, 112), (91, 112))
SCALE = 1.5
GAMES_CENTERS, GAMES_SCALE = ((35, 48), (93, 48), (35, 90), (93, 90), (35, 132), (93, 132)), 1.2
EBOOK_TEXT = 3                          # number of the text of ebook.ap in each language
# "Games" in the languages of the player. The text cannot be longer than the stock one.
GAMES_TEXTS = {
    "Czech": "Hry", "Greek": "Παίγνια", "Danish": "Spil", "German": "Spiele", "Spanish": "Juegos",
    "French": "Jeux", "Italian": "Giochi", "Hungarian": "Játékok", "Norwegian": "Spill",
    "Polish": "Gry",
    "Portuguese_European": "Jogos", "Portuguese_Brazilian": "Jogos", "Russian": "Игры",
    "Slovak": "Hry",
    "Finnish": "Pelit", "Swedish": "Spel", "Turkish": "Oyunlar", "Chinese_Simplified": "游戏",
    "Chinese_Traditional": "遊戲", "Japanese": "ゲーム", "Korean": "게임", "Hebrew": "משחקים", "Arabic": "ألعاب",
    "Thai": "เกม", "Romanian": "Jocuri", "Indonesian": "Permainan",
}
NOISE = 20                              # smaller differences are background texture, not icon
# Boxes to clear for an empty background: the three rows of icons.
ROWS = ((7, 35, 121, 64), (7, 70, 121, 97), (7, 104, 121, 136))
REPEAT = 4                              # rows of background to repeat; the texture has no exact period


def menu_config(data, games=False):
    out = bytearray(data)
    if struct.unpack_from("<10H", out, MENU) != (len(IDS), *IDS):
        raise ValueError("unexpected menu list")
    struct.pack_into("<10H", out, MENU, SHOWN + 2 * games, *(GAMES_IDS if games else IDS))
    return bytes(out)


def menu_code(data, games=False):
    out = bytearray(data)
    for offset, (stock, new) in (GAMES_CODE if games else ROW_KEYS).items():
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


def paste_icon(picture, icon, center, scale):
    """Add the icon, enlarged by scale with bilinear interpolation."""
    height, width = len(icon), len(icon[0])
    new_width, new_height = round(width * scale), round(height * scale)
    left, top = center[0] - new_width // 2, center[1] - new_height // 2
    for y in range(new_height):
        v = min(max((y + 0.5) / scale - 0.5, 0), height - 1)
        y0 = min(int(v), height - 2)
        for x in range(new_width):
            u = min(max((x + 0.5) / scale - 0.5, 0), width - 1)
            x0 = min(int(u), width - 2)
            add = mix(mix(icon[y0][x0], icon[y0][x0 + 1], u - x0),
                      mix(icon[y0 + 1][x0], icon[y0 + 1][x0 + 1], u - x0), v - y0)
            if 0 <= left + x < WIDTH and 0 <= top + y < HEIGHT:
                old = picture[top + y][left + x]
                picture[top + y][left + x] = tuple(p + q for p, q in zip(old, add))


def draw_games_icon(picture, center, lit):
    """Draw a gamepad in the grey of the other icons, or lit: white to yellow, with a glow."""
    def box(x, y, width, height, radius=0.0):       # distance to a box around 0, 0; negative inside
        dx, dy = abs(x) - width + radius, abs(y) - height + radius
        return math.hypot(max(dx, 0), max(dy, 0)) + min(max(dx, dy), 0) - radius

    for y in range(center[1] - 17, min(center[1] + 18, HEIGHT)):
        for x in range(center[0] - 24, center[0] + 25):
            u, v = x - center[0], y - center[1]
            body = min(box(u, v + 2, 18, 9, 8), math.hypot(abs(u) - 12, v - 5) - 6.5)
            holes = min(box(u + 9, v + 2, 4.5, 1.5), box(u + 9, v + 2, 1.5, 4.5),
                        math.hypot(u - 6, v) - 2.2, math.hypot(u - 12, v + 4) - 2.2)
            old = picture[y][x]
            if lit and -1 < body < 5:
                old = mix((230, 230, 215), old, max(body, 0) / 5)
            color = mix((255, 255, 255), (255, 255, 80), (v + 11) / 23) if lit else (148, 146, 148)
            picture[y][x] = mix(old, color, min(max(0.5 - max(body, -holes), 0), 1))


def menu_texts(data):
    """Call the entry of ebook.ap "Games" in every language, over the text it had."""
    out = bytearray(data)
    for language, (table, _, _, _, _) in zip(sty.parse(data)[1], sty.entries(data, 0x20), strict=True):
        offset, length = struct.unpack_from("<II", data, table + 8 * EBOOK_TEXT)
        text = GAMES_TEXTS.get(language, "Games").encode("utf-16-le") + b"\0\0"
        if len(text) > length:
            raise ValueError(f"no room for the text in {language}")
        out[offset:offset + length] = text.ljust(length, b"\0")
    return bytes(out)


def rgb565(color):
    r, g, b = (min(max(c, 0), 255) for c in color)
    return round(r * 31 / 255) << 11 | round(g * 63 / 255) << 5 | round(b * 31 / 255)


def menu_pictures(data, games=False):
    table = sty.entries(data, 0x10)

    def load(number):
        offset, _, kind, width, height = table[number]
        if (kind, width, height) != (sty.BITMAP, WIDTH, HEIGHT):
            raise ValueError(f"unexpected picture {number}")
        values = struct.unpack_from(f"<{WIDTH * HEIGHT}H", data, offset)
        return [[tuple(sty.RGB[v]) for v in values[WIDTH * y:WIDTH * (y + 1)]] for y in range(HEIGHT)]

    icons = {**ICONS, **TOOLS} if games else ICONS
    unlit = load(UNLIT)
    background = empty_background(unlit)
    dark = {name: cut_icon(unlit, background, box) for name, (_, box) in icons.items()}
    centers, scale = (GAMES_CENTERS, GAMES_SCALE) if games else (CENTERS, SCALE)
    out = bytearray(menu_texts(data) if games else data)
    for lit in [*icons, "games"][:len(centers)]:
        picture = [list(row) for row in background]
        for name, center in zip(icons, centers):
            number, box = icons[name]
            icon = cut_icon(load(number), background, box) if name == lit else dark[name]
            paste_icon(picture, icon, center, scale)
        if games:
            draw_games_icon(picture, centers[-1], lit == "games")
        number = UNLIT if lit == "games" else icons[lit][0]
        struct.pack_into(f"<{WIDTH * HEIGHT}H", out, table[number][0], *(rgb565(c) for row in picture for c in row))
    return bytes(out)


BUILDERS = {"config.bin": menu_config, "mainmenu.AP": menu_code, "MainMenu.sty": menu_pictures}


def build(name, data, games=False):
    if hashlib.sha256(data).hexdigest() != STOCK_SHA256[name]:
        raise ValueError(f"not the stock {name}")
    return BUILDERS[name](data, games)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("-o", "--out", type=Path, default=ROOT / "build")
    parser.add_argument("--games", action="store_true", help="add the icon that opens the games")
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    for name in BUILDERS:
        (args.out / name).write_bytes(build(name, (ROOT / "build/files" / name).read_bytes(), args.games))
        print(args.out / name)


if __name__ == "__main__":
    main()
