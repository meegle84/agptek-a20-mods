import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import match_object

SHUFFLE = ROOT / "vendor/us212a-sdk/psp_rel/lib/lib_enhanced/eh_fsel_shuffle.o"
ENGINE = ROOT / "build/files/mengine.ap"


class Find(unittest.TestCase):
    def test_masked_bytes_are_ignored(self):
        data = b"..a\nXc.a.Yc"
        self.assertEqual(match_object.find(b"a??c", b"\1\0\0\1", data), [2, 7])
        self.assertEqual(match_object.find(b"a.Yc", b"\1\1\1\1", data), [7])

    @unittest.skipUnless(SHUFFLE.exists() and ENGINE.exists(), "SDK or extracted firmware missing")
    def test_shuffle_is_in_the_player(self):
        engine = ENGINE.read_bytes()
        hits = {n: match_object.find(c, m, engine)
                for n, c, m in match_object.functions(SHUFFLE.read_bytes())}
        self.assertEqual(hits["shuffle_next_file"], [0xD168])
        self.assertTrue(all(len(h) == 1 for h in hits.values()), hits)


if __name__ == "__main__":
    unittest.main()
