import re
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

TESTS = Path(__file__).resolve().parent
ROOT = TESTS.parent
sys.path.insert(0, str(ROOT / "games"))
import build_games as games
from test_folder_shuffle import docker_works


@unittest.skipUnless(shutil.which("cc"), "no C compiler")
class Games(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.host = {}
        for name in ("blocks", "snake", "2048", "pusher"):     # each harness includes the source of its game
            others = [ROOT / "games" / source for source in games.BANKS if source != f"{name}.c"]
            cls.host[name] = str(Path(tmp.name) / name)
            subprocess.run(["cc", "-O1", "-DTEST", "-Wall", "-Werror", "-fsanitize=undefined", "-fno-sanitize-recover",
                            "-I", TESTS, "-o", cls.host[name], TESTS / f"{name}_harness.c", *others], check=True)

    def test_games(self):
        for name, host in self.host.items():
            for seed in "123":
                with self.subTest(game=name, seed=seed):
                    out = subprocess.run([host, seed], capture_output=True, text=True, timeout=60)
                    self.assertEqual(out.returncode, 0, out.stdout + out.stderr)


class PusherLevels(unittest.TestCase):
    """Every level has a solution and does not start solved."""

    def solve(self, walls, boxes, goals, player):
        wall = {y * 8 + x for y in range(8) for x in range(8) if walls[y] >> x & 1}

        def beside(cell, way):
            x, y = cell % 8 + (0, 1, 0, -1)[way], cell // 8 + (-1, 0, 1, 0)[way]
            return y * 8 + x if 0 <= x < 8 and 0 <= y < 8 and y * 8 + x not in wall else None

        def reach(cell, boxes):
            seen, queue = {cell}, [cell]
            for cell in queue:
                for way in range(4):
                    to = beside(cell, way)
                    if to is not None and to not in seen and to not in boxes:
                        seen.add(to)
                        queue.append(to)
            return seen

        self.assertFalse({*boxes, *goals, player} & wall or player in boxes)
        queue = [(frozenset(boxes), player, 0)]
        seen = set()
        for boxes, player, pushes in queue:
            if boxes == goals:
                return pushes
            around = reach(player, boxes)
            if (boxes, min(around)) in seen:
                continue
            seen.add((boxes, min(around)))
            for box in boxes:
                for way in range(4):
                    to = beside(box, way)
                    if to is not None and to not in boxes and beside(box, way ^ 2) in around:
                        queue.append((boxes - {box} | {to}, box, pushes + 1))
        return None

    def test_levels(self):
        source = (ROOT / "games/pusher.c").read_text()
        table = source[source.index("levels[LEVELS] = {"):].split("};")[0]
        levels = re.findall(r"\{\{(.*?)\}, \{(.*?)\}, \{(.*?)\}, (\d+)\}", table)
        self.assertEqual(len(levels), int(re.search(r"LEVELS +(\d+)", source)[1]))
        for number, level in enumerate(levels, 1):
            walls, boxes, goals = ([int(n, 0) for n in part.split(",")] for part in level[:3])
            boxes, goals = ({n for n in part if n != 255} for part in (boxes, goals))
            with self.subTest(level=number):
                self.assertEqual(len(boxes), len(goals))
                self.assertGreater(self.solve(walls, boxes, goals, int(level[3])) or 0, 0)


@unittest.skipUnless(games.STOCK.exists() and docker_works(), "needs build/files/tools.ap and Docker")
class ChipGames(Games):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        games.mips.build_image()
        cls.stock = games.STOCK.read_bytes()
        cls.code, cls.entry = games.compile_code()
        cls.app = games.patch(cls.stock, cls.code, cls.entry)

    def test_only_the_bank_and_the_call_change(self):
        changed = {i for i, (a, b) in enumerate(zip(self.stock, self.app)) if a != b}
        self.assertEqual(len(self.app), (ROOT / "build/files/ebook.ap").stat().st_size)
        self.assertFalse(any(self.app[len(self.stock):]))
        allowed = {*range(games.CALL, games.CALL + 4), games.APP_ID}
        for offset in (*(offset for offset, _ in games.BANKS.values()), *games.FREE):
            allowed |= {*range(offset, offset + games.BANK_SIZE)}
        self.assertLessEqual(changed, allowed)

    def test_banks_are_where_the_player_loads_them(self):
        for offset, address in games.BANKS.values():
            entry = 0x800 + 12 * ((offset - 0x3800) // games.BANK_SIZE)
            self.assertEqual(struct.unpack_from("<III", self.stock, entry), (offset, address, games.BANK_SIZE))

    def test_nothing_else_uses_the_banks(self):
        """No pointer or call into them from the code that stays, except the call that opens the games."""
        replaced = [range(offset, offset + games.BANK_SIZE) for offset, _ in games.BANKS.values()]
        replaced += [range(offset, offset + games.BANK_SIZE) for offset in games.FREE]
        banks = [range(address, address + games.BANK_SIZE) for _, address in games.BANKS.values()]
        found = set()
        for i in range(0x2800, len(self.stock) - 3, 2):
            if any(i in r for r in replaced):
                continue
            word, = struct.unpack_from("<I", self.stock, i)
            high, low = word & 0xFFFF, word >> 16
            target = 0x40000000 | ((high & 0x1F) << 21 | (high >> 5 & 0x1F) << 16 | low) << 2
            if any(word in b or (high >> 11 == 3 and target in b) for b in banks):
                found.add(i)
        # 0x2b74: a callback of the menu, for a flag that only the menu sets.
        self.assertEqual(found, {games.CALL, 0x2B74})

    def test_compiled_code_draws_the_same(self):
        banks = b""
        for name, (offset, address) in games.BANKS.items():
            bank = bytearray(self.app[offset:offset + games.BANK_SIZE])
            for i in range(0, len(self.code[name]) - 3, 4):     # see games_chip_firmware.h
                word, = struct.unpack_from("<I", bank, i)
                if word >> 12 in (0xBFC1E, 0xBFC1F):
                    struct.pack_into("<I", bank, i, word & 0x1FFFFFFF)
            banks += struct.pack("<I", address) + bank
        high, low = struct.unpack_from("<HH", self.app, games.CALL)
        target = 0x40000000 | ((high & 0x1F) << 21 | (high >> 5 & 0x1F) << 16 | low) << 2
        files = {f"tests/{n}": (TESTS / n).read_bytes() for n in
                 ("blocks_harness.c", "games_system.h", "games_test_firmware.h", "games_chip_firmware.h")}
        files.update({f"games/{n}": (ROOT / "games" / n).read_bytes() for n in games.SOURCES})
        files["bank.bin"] = struct.pack("<I", target) + banks
        runs = [("trace", str(game), str(seed), "20000") for game in range(len(games.BANKS) - 1) for seed in range(1, 4)]
        script = ("cd /tmp && tar xf - && mipsel-linux-gnu-gcc -O1 -static -DTEST -DCHIP -Itests -o harness "
                  "tests/blocks_harness.c " + " ".join(f"games/{n}" for n in games.BANKS if n != "blocks.c") + " && " + " && ".join(f"qemu-mipsel -cpu 24Kf ./harness {' '.join(r)}" for r in runs))
        chip = subprocess.run(["docker", "run", "--rm", "-i", "--network", "none", games.mips.IMAGE, "sh", "-c", script],
                              input=games.mips.tar(files), capture_output=True, timeout=120)
        self.assertEqual(chip.returncode, 0, chip.stdout + chip.stderr)
        host = [subprocess.run([self.host["blocks"], *r], capture_output=True, text=True, check=True).stdout for r in runs]
        self.assertEqual(chip.stdout.decode(), "".join(host))
        self.assertGreater(len(set(host)), 1)


if __name__ == "__main__":
    unittest.main()
