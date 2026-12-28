import collections
import random
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

TESTS = Path(__file__).resolve().parent
sys.path.insert(0, str(TESTS.parent / "shuffle"))
import build


def card(folders, per_artist=5, root_songs=0, seed=1):
    """A card with one song folder per item of folders, grouped in artist folders."""
    rng = random.Random(seed)
    albums = ["(" + "s" * n + ")" for n in folders]
    artists = ["(" + "".join(albums[i:i + per_artist]) + ")" for i in range(0, len(albums), per_artist)]
    rng.shuffle(artists)
    return "s" * root_songs + "".join(artists)


@unittest.skipUnless(shutil.which("cc"), "no C compiler")
class FolderShuffle(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        exe = Path(tmp.name) / "harness"
        cls.command = [exe]
        subprocess.run(["cc", "-O2", "-DTEST", "-Wall", "-Werror", "-fsanitize=undefined",
                        "-fno-sanitize-recover", "-fno-strict-aliasing", "-I", TESTS, "-o", exe,
                        TESTS / "folder_shuffle_harness.c"], check=True)

    def play(self, tree, *commands, seed=1):
        out = subprocess.run([*self.command, str(seed), *commands], input=tree, text=True,
                             capture_output=True, timeout=300)
        self.assertEqual(out.returncode, 0, out.stdout[-200:] + out.stderr[-500:])
        *lines, reads, index = out.stdout.splitlines()
        self.reads = int(reads.split()[1])
        self.written, self.opens = map(int, index.split()[1:])
        return [tuple(map(int, line.split())) if line[0].isdigit() else line for line in lines]

    def check_all_play(self, sizes, root_songs=0):
        """max(sizes) rounds: each round visits every folder once, each folder repeats nothing early."""
        sizes = list(sizes) + ([root_songs] if root_songs else [])
        tree = card(sizes[:-1] if root_songs else sizes, root_songs=root_songs)
        plays = self.play(tree, f"n{len(sizes) * max(sizes)}")
        rounds = [plays[i:i + len(sizes)] for i in range(0, len(plays), len(sizes))]
        for r in rounds:
            self.assertEqual(len({folder for _, folder in r}), len(sizes))
        by_folder = collections.defaultdict(list)
        for song, folder in plays:
            by_folder[folder].append(song)
        for songs in by_folder.values():
            size = len(set(songs))
            for i in range(0, len(songs), size):
                part = songs[i:i + size]
                self.assertEqual(len(set(part)), len(part))
        self.assertEqual(len({song for song, _ in plays}), sum(sizes))
        self.assertNotEqual([f for _, f in rounds[0]], [f for _, f in rounds[-1]])

    def test_9000_songs(self):
        self.check_all_play([12] * 750)

    def test_20000_songs(self):
        self.check_all_play([40] * 500)

    def test_uneven_folders_and_root_songs(self):
        rng = random.Random(3)
        self.check_all_play([rng.randint(1, 30) for _ in range(200)], root_songs=7)

    def test_small_cards(self):
        for sizes in ([1], [2], [9]):
            songs = {s for s, _ in self.play(card(sizes), f"n{sizes[0]}")}
            self.assertEqual(len(songs), sizes[0])
        self.assertEqual(self.play("", "n1", "p1"), ["stock-next", "stock-prev"])

    def test_previous_replays_the_order(self):
        tree = card([3, 5, 4, 3])
        forward = self.play(tree, "n30")
        self.assertEqual(self.play(tree, "n30", "p29", "n29")[30:], forward[-2::-1] + forward[1:])
        self.assertEqual(self.play(tree, "n2", "p3")[2:], [forward[0]] * 3)

    def test_shuffle_off_is_stock(self):
        self.assertEqual(self.play(card([3]), "o", "n1", "p1"), ["stock-next", "stock-prev"])

    def test_restart_keeps_the_order_on_the_same_card(self):
        tree = card([4] * 20)
        self.assertEqual(self.play(tree, "n30", "i", "n30"), self.play(tree, "n60"))

    def test_folder_that_disappears(self):
        # Noticed when its turn comes: the index is made again, with a new order.
        plays = self.play("(s)" + "(ss)" * 9, "n5", "d1", "i", "n50")
        self.assertNotIn("stock-next", plays)
        self.assertEqual({s for s, _ in plays[-36:]}, set(range(2, 20)))
        self.assertNotIn("stock-next", self.play("(s)" + "(ss)" * 9, "n5", "d1", "n40"))

    def test_deep_tree_stops_at_stock_depth(self):
        plays = self.play("(s" * 12 + ")" * 12, "n16")
        self.assertEqual({s for s, _ in plays}, set(range(1, 9)))

    def test_unreadable_folder_falls_back_to_stock(self):
        self.assertEqual(self.play("(s)X)(s)", "n1"), ["stock-next"])

    def test_song_change_does_not_walk_the_card(self):
        tree = card([11] * 5255, per_artist=4)      # like the 512 GB card
        self.play(tree, "n1")
        first = self.reads
        self.assertEqual(self.written, 1 + 876 + 1)
        self.play(tree, "n1", "n100", "p50")
        self.assertLess((self.reads - first) / 150, 40)
        self.assertEqual(self.written, 878)

    def test_index_survives_power_off(self):
        tree = card([4] * 100)
        self.play(tree, "n1")
        reads, written = self.reads, self.written
        plays = self.play(tree, "n1", "z", "n100")
        self.assertEqual(len({folder for _, folder in plays[1:]}), 100)
        self.assertEqual(self.written, written)
        self.assertLess(self.reads - reads, 100 * 20)

    def test_index_order_is_the_order_without_index(self):
        tree = card([random.Random(4).randint(1, 9) for _ in range(150)], root_songs=2)
        self.assertEqual({f for _, f in self.play(tree, "r", "n151")}, {f for _, f in self.play(tree, "n151")})

    def test_card_that_cannot_be_written(self):
        tree = card([4] * 50)
        self.assertEqual(len({f for _, f in self.play(tree, "r", "n50")}), 50)
        self.assertEqual(self.written, 0)
        for good in range(12):                      # every write of the index, lost in turn
            plays = self.play(tree, f"w{good}", "n50", "p10", "z", "n50")
            self.assertEqual(len({f for _, f in plays[:50]}), 50)
            self.assertEqual(len({f for _, f in plays[60:]}), 50)

    def test_damaged_index_is_made_again(self):
        tree = card([4] * 50)
        for damage in ("c0", "c1", "c5", "c9"):
            plays = self.play(tree, "n10", damage, "n100")
            self.assertNotIn("stock-next", plays)
            self.assertGreater(len({f for _, f in plays[10:]}), 48)
        plays = self.play(tree, "n10", "t3", "z", "n101")
        self.assertNotIn("stock-next", plays)
        self.assertEqual(len({f for _, f in plays[10:]}), 50)
        self.assertNotIn("stock-next", self.play(tree, "n10", "x", "n60"))

    def test_deleted_folder_makes_the_index_again(self):
        tree = card([4] * 50)
        plays = self.play(tree, "n1", "D9", "n160")
        self.assertNotIn("stock-next", plays)
        self.assertFalse({9, 10, 11, 12} & {song for song, _ in plays[1:]})
        self.assertEqual(self.written, 2 * (1 + 9 + 1))
        self.assertEqual(len({f for _, f in plays[-98:]}), 49)

    def test_too_many_folders_for_the_index(self):
        plays = self.play("(s)" * 16381, "n3")
        self.assertEqual(len({s for s, _ in plays}), 3)
        self.play("(s)" * 16380, "n3")
        self.assertEqual(self.written, 1 + 2730 + 1)

    def test_random_seed_changes_the_order(self):
        tree = card([4] * 20)
        self.assertNotEqual(self.play(tree, "n20", seed=1), self.play(tree, "n20", seed=2))


def docker_works():
    return shutil.which("docker") and not subprocess.run(["docker", "info"], capture_output=True).returncode


def jal_target(data, offset):
    """Decode a MIPS16 jal with the bit layout of the MIPS16e manual."""
    high, low = struct.unpack_from("<HH", data, offset)
    if high >> 10 != 0b000110:
        raise ValueError("not a jal")
    return 0x70000000 | ((high & 0x1F) << 21 | (high >> 5 & 0x1F) << 16 | low) << 2


@unittest.skipUnless(build.STOCK.exists() and docker_works(), "needs build/files/mengine.ap and Docker")
class ChipFolderShuffle(FolderShuffle):
    """The same tests on the MIPS16e code taken out of the patched mengine.ap."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.host_command = cls.command
        build.mips.build_image()
        cls.stock = build.STOCK.read_bytes()
        cls.code, cls.entries = build.compile_code()
        cls.engine = build.patch(cls.stock, cls.code, cls.entries)

        offset, address, size = struct.unpack_from("<III", cls.engine, 0x206C)
        bank = bytearray(cls.engine[offset:offset + size])
        for i in range(12, size - 3, 4):        # see chip_firmware.h
            word, = struct.unpack_from("<I", bank, i)
            if word >> 12 in (0x9FC1D, 0xBFC1E):
                struct.pack_into("<I", bank, i, word & 0x1FFFFFFF)
        header = struct.pack("<III", address, jal_target(cls.engine, 0xAC7A), jal_target(cls.engine, 0xB4C2))

        container = subprocess.run(["docker", "run", "-d", "--rm", "--network", "none", build.mips.IMAGE,
                                    "sleep", "3600"], check=True, capture_output=True, text=True).stdout.strip()
        cls.addClassCleanup(subprocess.run, ["docker", "kill", container], capture_output=True)
        files = {"tests/" + p.name: p.read_bytes() for p in TESTS.glob("*.[ch]")}
        files["shuffle/firmware.h"] = (TESTS.parent / "shuffle/firmware.h").read_bytes()
        files["bank.bin"] = header + bank
        subprocess.run(["docker", "exec", "-i", container, "sh", "-c",
                        "cd /tmp && tar xf - && mipsel-linux-gnu-gcc -O1 -static -DCHIP -o harness "
                        "tests/folder_shuffle_harness.c"], input=build.mips.tar(files), check=True)
        cls.command = ["docker", "exec", "-i", container, "qemu-mipsel", "-cpu", "24Kf", "/tmp/harness"]

    def test_same_output_as_the_host_build(self):
        tree = card([random.Random(5).randint(1, 30) for _ in range(300)], root_songs=3)
        chip = self.play(tree, "n700", "p300", "i", "n50"), self.reads, self.written, self.opens
        self.command = self.host_command
        self.assertEqual((self.play(tree, "n700", "p300", "i", "n50"), self.reads, self.written, self.opens), chip)

    def test_only_the_planned_bytes_change(self):
        changed = {i for i, (a, b) in enumerate(zip(self.stock, self.engine)) if a != b}
        allowed = {*range(0x2074, 0x2078), *range(0x2078, 0x207C), *range(0xE40C, 0xE40C + len(self.code))}
        for call in (0xAC7A, 0xAC88, 0xB4C2, 0xB4DE):
            allowed.update(range(call, call + 4))
        self.assertEqual(len(self.engine), len(self.stock))
        self.assertLessEqual(changed, allowed)
        self.assertFalse(any(self.stock[0xE40C:0xE40C + min(len(self.code), 0x3F4)]))

    def test_calls_and_table(self):
        for call, name in ((0xAC7A, "next_song"), (0xAC88, "next_song"),
                           (0xB4C2, "prev_song"), (0xB4DE, "prev_song")):
            self.assertEqual(jal_target(self.engine, call), self.entries[name])
        self.assertEqual(jal_target(self.stock, 0xAC7A), 0x7B06A200)
        self.assertEqual(jal_target(self.stock, 0xB4C2), 0x7B0AA298)
        self.assertEqual(struct.unpack_from("<6I", self.engine, 0x206C),
                         (0xE400, 0x7B26A000, 12 + len(self.code), 0xE400, 0x7B2AA000, 12))

    def test_refuses_other_input(self):
        with self.assertRaises(ValueError):
            build.patch(self.engine, self.code, self.entries)
        with self.assertRaises(ValueError):
            build.patch(self.stock, bytes(0x7C4 - 11), self.entries)


if __name__ == "__main__":
    unittest.main()
