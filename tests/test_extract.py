import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import extract


class DumpFiles(unittest.TestCase):
    def dump(self, rows):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "fw.sqlite"
            db = sqlite3.connect(db_path)
            db.execute("CREATE TABLE FileTable(Keyword text,FileName text,FileLength int,File blob)")
            db.executemany("INSERT INTO FileTable VALUES('FWIM',?,?,?)", rows)
            db.commit()
            db.close()
            out = Path(tmp) / "files"
            extract.dump_files(db_path, out)
            return {p.name: p.read_bytes() for p in out.iterdir()}

    def test_writes_blobs(self):
        self.assertEqual(self.dump([("a.ap", 2, b"hi")]), {"a.ap": b"hi"})

    def test_rejects_bad_rows(self):
        for rows in ([("../a.ap", 2, b"hi")], [("..", 2, b"hi")], [("a.ap", 3, b"hi")],
                     [("a.ap", 1, b"x"), ("A.AP", 1, b"y")]):
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                self.dump(rows)


@unittest.skipUnless(extract.ZIP.exists(), "stock firmware not in firmware/")
class StockFirmware(unittest.TestCase):
    def test_hashes(self):
        self.assertEqual(len(extract.read_fw(extract.ZIP)), 29067264)


if __name__ == "__main__":
    unittest.main()
