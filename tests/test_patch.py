import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import extract
import patch


@unittest.skipUnless(extract.ZIP.exists(), "stock firmware not in firmware/")
class Patch(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.stock = extract.read_fw(extract.ZIP)
        cls.files = cls.unpack(cls.stock)

    @staticmethod
    def unpack(fw):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            (tmp / "a.fw").write_bytes(fw)
            extract.decrypt(tmp / "a.fw", tmp / "a.sqlite")
            extract.dump_files(tmp / "a.sqlite", tmp / "files")
            return {p.name: p.read_bytes() for p in (tmp / "files").iterdir()}

    def test_no_change_is_identical(self):
        self.assertEqual(patch.patch(self.stock, {"music.ap": self.files["music.ap"]}), self.stock)

    def test_changes_only_the_edited_bytes(self):
        # ADFUS.BIN is the first blob and common.sty spans most of the file.
        expected = dict(self.files)
        for name in ("ADFUS.BIN", "music.ap", "common.sty"):
            data = bytearray(expected[name])
            for i in (0, len(data) // 2, -1):
                data[i] ^= 0xFF
            expected[name] = bytes(data)
        out = patch.patch(self.stock, {n: d for n, d in expected.items() if d != self.files[n]})
        self.assertEqual(sum(a != b for a, b in zip(self.stock, out)), 9)
        self.assertEqual(self.unpack(out), expected)

    def test_rejects_bad_input(self):
        for files in ({"music.ap": b"short"}, {"missing.ap": b""}):
            with self.subTest(files=files), self.assertRaises(ValueError):
                patch.patch(self.stock, files)

    def test_key_blocks_are_not_body(self):
        # An edit at the very start of the plaintext lies before the key blocks, one at the end after.
        old = bytes(len(self.stock) - 2048)
        new = b"\x01" + old[1:-1] + b"\x01"
        out = patch.reencrypt(self.stock, old, new)
        diff = [i for i in range(len(out)) if out[i] != self.stock[i]]
        self.assertEqual(diff, [512, len(self.stock) - 1])


if __name__ == "__main__":
    unittest.main()
