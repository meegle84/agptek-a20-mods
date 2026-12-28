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

    def test_rejects_other_files(self):
        with self.assertRaises(ValueError):
            menu.build("config.bin", self.new["config.bin"])


if __name__ == "__main__":
    unittest.main()
