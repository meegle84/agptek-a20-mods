#!/usr/bin/env python3
"""Reduce the main menu to music, radio, folders and settings.

Usage: python3 menu.py [--games] [-o DIR]
Writes config.bin, mainmenu.AP and MainMenu.sty, each with the size of the stock file.

The player draws the menu as one full screen picture per application, each with the whole grid
of 9 icons and one of them lit. So the list in config.bin is not enough: the pictures are drawn
again, with four icons of our own in a 2x2 grid, and the row keys, made for 3 columns, move by 2.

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
CENTERS, SCALE = ((35, 62), (93, 62), (35, 118), (93, 118)), 1.1
GAMES_CENTERS, GAMES_SCALE = ((35, 48), (93, 48), (35, 90), (93, 90), (35, 132), (93, 132)), 1
GREY, WHITE, BLACK = (120, 120, 124), (255, 255, 255), (0, 0, 0)
TITLE, TITLE_TOP, TITLE_COLOR = "A20 MODS", 7, (188, 188, 190)
FONT = {                                # 7 rows of 5 pixels
    "A": (0x0E, 0x11, 0x11, 0x1F, 0x11, 0x11, 0x11), "2": (0x0E, 0x11, 0x01, 0x06, 0x08, 0x10, 0x1F),
    "0": (0x0E, 0x11, 0x13, 0x15, 0x19, 0x11, 0x0E), "M": (0x11, 0x1B, 0x15, 0x15, 0x11, 0x11, 0x11),
    "O": (0x0E, 0x11, 0x11, 0x11, 0x11, 0x11, 0x0E), "D": (0x1E, 0x11, 0x11, 0x11, 0x11, 0x11, 0x1E),
    "S": (0x0F, 0x10, 0x10, 0x0E, 0x01, 0x01, 0x1E), " ": (0,) * 7,
}
DITHER = (0, 8, 2, 10, 12, 4, 14, 6, 3, 11, 1, 9, 15, 7, 13, 5)     # 4x4, for a gradient without steps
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


# The icons are signed distances around 0, 0, in pixels: negative inside, positive outside.
def disc(x, y, radius):
    return math.hypot(x, y) - radius


def box(x, y, width, height, radius=0.0):
    dx, dy = abs(x) - width + radius, abs(y) - height + radius
    return math.hypot(max(dx, 0), max(dy, 0)) + min(max(dx, dy), 0) - radius


def line(x, y, x0, y0, x1, y1, radius):
    dx, dy = x1 - x0, y1 - y0
    along = min(max(((x - x0) * dx + (y - y0) * dy) / (dx * dx + dy * dy), 0), 1)
    return math.hypot(x - x0 - along * dx, y - y0 - along * dy) - radius


def music(x, y):
    beam = max(abs(y + 0.15 * x + 11) - 3, -8 - x, x - 12)
    return min(beam, disc(x + 11, y - 11, 4.8), disc(x - 8, y - 8, 4.8),
               box(x + 7, y - 0.5, 1.3, 11), box(x - 11.2, y + 2.5, 1.3, 11))


def radio(x, y):
    holes = min(abs(disc(x + 7, y - 4, 5)) - 1, box(x - 7.5, y, 6, 1.6, 1),
                disc(x - 4, y - 8.5, 2), disc(x - 11, y - 8.5, 2))
    return min(max(box(x, y - 4, 17, 11, 3), -holes), line(x, y, -12, -7, 9, -15.5, 1.1))


def folder(x, y):
    return max(min(box(x, y - 1, 16, 11, 2.5), box(x + 8, y + 9, 8, 5, 2.5)), -box(x, y + 4.5, 13, 1.1, 1))


def gear(x, y):
    step, radius = math.pi / 4, math.hypot(x, y)
    angle = (math.atan2(y, x) + step / 2) % step - step / 2
    tooth = box(radius * math.cos(angle) - 12, radius * math.sin(angle), 4, 3, 1)
    return max(min(radius - 11.5, tooth), 5 - radius)


def clock(x, y):
    x2, y = abs(x), y - 2
    return min(abs(disc(x, y, 11.5)) - 1.7, line(x, y, 0, 0, 0, -6.5, 1.1), line(x, y, 0, 0, 4.5, 0, 1.1),
               line(x2, y, 8.5, -15, 14, -10, 2.6), line(x2, y, 9, 10.5, 11, 13.5, 1.5))


def gamepad(x, y):
    holes = min(box(x + 9, y + 2, 4.5, 1.5), box(x + 9, y + 2, 1.5, 4.5), disc(x - 6, y, 2.2), disc(x - 12, y + 4, 2.2))
    return max(min(box(x, y + 2, 18, 9, 8), disc(abs(x) - 12, y - 5, 6.5)), -holes)


# In menu order: number of the picture with that icon lit, icon and color of its card when lit.
# The picture of the games is the one of ebook.ap.
ICONS = ((5, music, (232, 62, 98)), (8, radio, (240, 130, 30)), (3, folder, (236, 178, 20)),
         (10, gear, (90, 110, 235)), (11, clock, (20, 165, 150)), (2, gamepad, (150, 80, 225)))


def draw_menu(icons, centers, scale, lit):
    """Draw the whole screen: the title and every icon in grey, or white on a card if it is lit."""
    picture = [[BLACK] * WIDTH for _ in range(HEIGHT)]
    left = (WIDTH - 6 * len(TITLE) + 1) // 2
    for i, letter in enumerate(TITLE):
        for y, bits in enumerate(FONT[letter]):
            for x in range(5):
                if bits >> (4 - x) & 1:
                    picture[TITLE_TOP + y][left + 6 * i + x] = TITLE_COLOR
    for (number, icon, card), (center_x, center_y) in zip(icons, centers):
        for y in range(TITLE_TOP + 7, HEIGHT):
            for x in range(WIDTH):
                u, v, color = (x - center_x) / scale, (y - center_y) / scale, picture[y][x]
                if abs(u) > 27 or abs(v) > 22:
                    continue
                if number == lit:
                    shade = mix(card, BLACK, (v + 20) / 160)
                    color = mix(color, shade, coverage(box(u, v, 25, 19.5, 7) * scale))
                picture[y][x] = mix(color, WHITE if number == lit else GREY, coverage(icon(u, v) * scale))
    return picture


def coverage(distance):
    """Return how much of a pixel is inside, for smooth edges."""
    return min(max(0.5 - distance, 0), 1)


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


def rgb565(color, x, y):
    dither = (DITHER[y % 4 * 4 + x % 4] + 0.5) / 16
    r, g, b = (min(int(c * top / 255 + dither), top) for c, top in zip(color, (31, 63, 31)))
    return r << 11 | g << 5 | b


def menu_pictures(data, games=False):
    table = sty.entries(data, 0x10)
    centers, scale = (GAMES_CENTERS, GAMES_SCALE) if games else (CENTERS, SCALE)
    icons = ICONS[:len(centers)]
    out = bytearray(menu_texts(data) if games else data)
    for number, _, _ in icons:
        offset, _, kind, width, height = table[number]
        if (kind, width, height) != (sty.BITMAP, WIDTH, HEIGHT):
            raise ValueError(f"unexpected picture {number}")
        picture = draw_menu(icons, centers, scale, number)
        struct.pack_into(f"<{WIDTH * HEIGHT}H", out, offset,
                         *(rgb565(color, x, y) for y, row in enumerate(picture) for x, color in enumerate(row)))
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
