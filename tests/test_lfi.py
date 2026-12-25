import sqlite3
import struct
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import lfi

STOCK_DB = lfi.ROOT / "build" / "A20.sqlite"
PLAYER_COPY = lfi.ROOT / "build" / "backup" / "firmware" / "lfi.bin"
SERIAL_AND_SUM = {*range(0x4F, 0x80), 0x1FE, 0x1FF}


class Build(unittest.TestCase):
    def build(self, files, extra=""):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "fw.sqlite"
            db = sqlite3.connect(path)
            db.executescript("".join(f"CREATE TABLE {t}(v);" for t in lfi.UNSUPPORTED) + """
                CREATE TABLE FWIM(FileName text);
                CREATE TABLE FileTable(Keyword text,FileName text,FileLength int,File blob);
                CREATE TABLE LFIFLAG(v); INSERT INTO LFIFLAG VALUES(267430485);
                CREATE TABLE SDK_VER(v); INSERT INTO SDK_VER VALUES('1.10');
                CREATE TABLE VER(v); INSERT INTO VER VALUES('1.10');
                CREATE TABLE INF_UDISK_SN_SP(v); INSERT INTO INF_UDISK_SN_SP VALUES(1);
                CREATE TABLE INF_USERDEFINED_ID_48(v); INSERT INTO INF_USERDEFINED_ID_48 VALUES('ID');
                CREATE TABLE SDK_DESCRIPTION(v); INSERT INTO SDK_DESCRIPTION VALUES('SDK');
            """ + extra)
            for name, data in files:
                db.execute("INSERT INTO FWIM VALUES(?)", (name,))
                db.execute("INSERT INTO FileTable VALUES('FWIM',?,?,?)", (name, len(data), data))
            db.commit()
            db.close()
            return lfi.build(path)

    def test_layout(self):
        image = self.build([("a.ap", b"\1\0\0\0\2"), ("kernel.DRV", b"x" * 512)])
        self.assertEqual(len(image), 0x2000 + 1024)
        self.assertEqual(image[0x2000:], b"\1\0\0\0\2".ljust(512, b"\0") + b"x" * 512)
        self.assertEqual(struct.unpack_from("<11s5xII4xI", image, 0x200), (b"A       AP ", 16, 512, 3))
        self.assertEqual(struct.unpack_from("<11s5xI", image, 0x220), (b"KERNEL  DRV", 17))
        self.assertEqual(struct.unpack_from("<I", image, 0x10)[0], lfi.sum32(image[0x200:0x2000]))
        self.assertEqual(struct.unpack_from("<H", image, 0x1FE)[0], lfi.sum16(image[:0x1FE]))

    def test_rejects_what_it_cannot_build(self):
        with self.assertRaises(ValueError):
            self.build([("too_long_name.ap", b"x")])
        with self.assertRaises(ValueError):
            self.build([("a.ap", b"x"), ("a.ap", b"y")])
        with self.assertRaises(ValueError):
            self.build([("a.ap", b"x")], "INSERT INTO VID VALUES(1);")


@unittest.skipUnless(STOCK_DB.exists() and PLAYER_COPY.exists(), "no copy read from a player")
class StockFirmware(unittest.TestCase):
    def test_matches_the_player(self):
        image, player = lfi.build(STOCK_DB), PLAYER_COPY.read_bytes()
        self.assertEqual(len(image), len(player))
        self.assertEqual(image[0x200:], player[0x200:])
        self.assertLessEqual({i for i in range(0x200) if image[i] != player[i]}, SERIAL_AND_SUM)


if __name__ == "__main__":
    unittest.main()
