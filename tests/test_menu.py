import struct
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import menu
import sty

FILES = ROOT / "build/files"


@unittest.skipUnless((FILES / "MainMenu.sty").exists(), "stock files not extracted")
class Menu(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.stock = {name: (FILES / name).read_bytes() for name in menu.BUILDERS}
        cls.new = {name: menu.build(name, data) for name, data in cls.stock.items()}

    def changed(self, name):
        old, new = self.stock[name], self.new[name]
        self.assertEqual(len(old), len(new))
        return [i for i in range(len(old)) if old[i] != new[i]]

    def test_only_the_count_and_the_row_keys_change(self):
        self.assertEqual(self.changed("config.bin"), [menu.MENU])
        self.assertEqual(self.changed("mainmenu.AP"), sorted(menu.ROW_KEYS))

    def test_row_keys_stay_in_the_2x2_grid(self):
        code = self.new["mainmenu.AP"]

        def signed4(offset):
            return (code[offset] & 0xF ^ 8) - 8

        # (limit, step when index < limit, step otherwise)
        for limit, down, up in ((0x2B50, 0x2B66, 0x2B5A), (0x2B78, 0x2B82, 0x2B8E)):
            moves = [i + signed4(down if i < code[limit] else up) for i in range(menu.SHOWN)]
            self.assertEqual(moves, [2, 3, 0, 1])

    def test_only_the_four_pictures_change_and_keep_the_header(self):
        old, new = (sty.parse(d["MainMenu.sty"]) for d in (self.stock, self.new))
        self.assertEqual(old[1], new[1])
        table = sty.entries(self.stock["MainMenu.sty"], 0x10)
        pictures = {number for number, _ in menu.ICONS.values()}
        touched = set()
        for i in self.changed("MainMenu.sty"):
            number = next(n for n, e in enumerate(table) if e[0] <= i < e[0] + e[1])
            touched.add(number)
            self.assertIn((i - table[number][0]) // 2 // menu.WIDTH, range(30, 140))
        self.assertEqual(touched, pictures)

    def test_menu_with_games(self):
        new = {name: menu.build(name, data, games=True) for name, data in self.stock.items()}
        self.assertEqual(struct.unpack_from("<10H", new["config.bin"], menu.MENU), (6, 0, 8, 5, 10, 9, 4, 7, 3, 2))
        code = new["mainmenu.AP"]
        diff = {i for i in range(len(code)) if code[i] != self.stock["mainmenu.AP"][i]}
        self.assertEqual(diff, set(menu.GAMES_CODE))
        # The row keys reach every entry of the column and never leave the list of 6.
        for (limit, less, more), step in (((0x2B50, 0x2B66, 0x2B5A), 2), ((0x2B78, 0x2B82, 0x2B8E), 4)):
            moves = [i + ((code[less if i < code[limit] else more] & 0xF ^ 8) - 8) for i in range(6)]
            self.assertEqual(moves, [(i + step) % 6 for i in range(6)])
        old, pictures = (sty.parse(d["MainMenu.sty"]) for d in (self.stock, new))
        for language, texts in old[1].items():
            self.assertEqual(pictures[1][language], {**texts, "ebook_s": menu.GAMES_TEXTS.get(language, "Games")})
        self.assertLessEqual(menu.GAMES_TEXTS.keys(), old[1].keys())
        changed = {n for n, (a, b) in enumerate(zip(old[0], pictures[0])) if a != b}
        self.assertEqual(changed, {5, 8, 3, 10, 11, 2})

    def test_rejects_other_files(self):
        with self.assertRaises(ValueError):
            menu.build("config.bin", self.new["config.bin"])


if __name__ == "__main__":
    unittest.main()
