import struct
import sys
import unittest
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import sty


def sample(length=4):
    """One 2x1 picture (red, blue) and one language with one string."""
    text = "Música\0".encode("utf-16-le")
    xml = (b'\xef\xbb\xbf<ResDescriptor><ResEntry Name="P" Type="Picture"/><ResEntry Type="Language"'
           b' Name="Spanish"><String Name="s_music"/></ResEntry></ResDescriptor>\0\0')
    data = bytearray(0x100) + struct.pack("<HH", 0xF800, 0x001F) + struct.pack("<II", 0x10C, len(text))
    data += text
    data[:4] = b"RU3\x19"
    struct.pack_into("<IH", data, 0x10, 0x40, 1)
    struct.pack_into("<IH", data, 0x20, 0x50, 1)
    struct.pack_into("<I", data, 0x30, len(data))
    struct.pack_into("<IIHHI", data, 0x40, 0x100, length, 2, 2, 1)
    struct.pack_into("<IIHHI", data, 0x50, 0x104, 8 + len(text), 1, 1, 0)
    return bytes(data) + xml


class Sty(unittest.TestCase):
    def test_parse_and_png(self):
        pictures, languages = sty.parse(sample())
        self.assertEqual(languages, {"Spanish": {"s_music": "Música"}})
        name, width, height, pixels = pictures[0]
        self.assertEqual((name, width, height), ("P", 2, 1))
        image = sty.png(width, height, pixels)
        start = image.index(b"IDAT") + 4
        self.assertEqual(zlib.decompress(image[start:-16]), b"\0\xff\0\0\0\0\xff")

    def test_rejects_wrong_size(self):
        with self.assertRaises(ValueError):
            sty.parse(sample(length=6))


if __name__ == "__main__":
    unittest.main()
