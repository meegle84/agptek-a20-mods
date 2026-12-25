#!/usr/bin/env python3
"""Build the LFI, the image the player keeps in its flash memory, from a decrypted firmware.

Usage: python3 lfi.py [SQLITE] [-o OUT]
Follows the LFI function stored in the firmware's own FuncSpec table. The vendor's
flasher may still replace the USB serial number (header 0x4f-0x7f) and the header sum.
"""
import argparse
import sqlite3
import struct
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SECTOR = 512
MAX_FILES = 240
DIR_OFFSET, DIR_SIZE = 0x200, MAX_FILES * 32
# Tables that would add fields this builder does not write; the A20 leaves them empty.
UNSUPPORTED = ("VID", "PID", "INF_SAVE_BTDATA", "INF_SD_CAP", "INF_VM_CAP", "INF_MI_CAP",
               "INF_UI_CAP", "CFGR3", "DEVR3")


def sum16(data):
    return sum(struct.unpack(f"<{len(data) // 2}H", data)) & 0xFFFF


def sum32(data):
    return sum(struct.unpack(f"<{len(data) // 4}I", data)) & 0xFFFFFFFF


def name_8_3(name):
    stem, _, ext = name.upper().partition(".")
    if not stem or len(stem) > 8 or len(ext) > 3 or "." in ext:
        raise ValueError(f"not an 8.3 file name: {name!r}")
    return (stem.ljust(8) + ext.ljust(3)).encode("ascii")


def text(value, size):
    data = str(value).encode("ascii")
    if len(data) > size:
        raise ValueError(f"value too long for {size} bytes: {value!r}")
    return data.ljust(size, b"\0")


def build(db_path):
    """Return the LFI image for the firmware database."""
    db = sqlite3.connect(f"{Path(db_path).resolve().as_uri()}?mode=ro&immutable=1", uri=True)
    try:
        def value(table):
            (row,) = db.execute(f"SELECT * FROM {table}").fetchall()
            return row[0]

        for table in UNSUPPORTED:
            if db.execute(f"SELECT count(*) FROM {table}").fetchone()[0]:
                raise ValueError(f"unsupported firmware: table {table} is not empty")

        names = [row[0] for row in db.execute("SELECT FileName FROM FWIM ORDER BY rowid")]
        if len(names) > MAX_FILES:
            raise ValueError(f"{len(names)} files do not fit in the directory")
        entries, body = b"", bytearray()
        for name in names:
            rows = db.execute("SELECT File FROM FileTable WHERE Keyword = 'FWIM' AND FileName = ?",
                              (name,)).fetchall()
            if len(rows) != 1:
                raise ValueError(f"{name}: expected one file, found {len(rows)}")
            data = rows[0][0]
            data += bytes(-len(data) % SECTOR)
            sector = (DIR_OFFSET + DIR_SIZE + len(body)) // SECTOR
            entries += struct.pack("<11s5xII4xI", name_8_3(name), sector, len(data), sum32(data))
            body += data
        directory = entries.ljust(DIR_SIZE, b"\0")

        head = bytearray(DIR_OFFSET)
        struct.pack_into("<I4s4s", head, 0, value("LFIFLAG"), text(value("SDK_VER"), 4), text(value("VER"), 4))
        struct.pack_into("<I", head, 0x10, sum32(directory))
        head[0x4F] = value("INF_UDISK_SN_SP") & 3
        head[0x50:0x80] = text(value("INF_USERDEFINED_ID_48"), 48)
        head[0x80:0x1D0] = text(value("SDK_DESCRIPTION"), 336)
        struct.pack_into("<H", head, 0x1FE, sum16(head[:0x1FE]))
        return bytes(head) + directory + bytes(body)
    finally:
        db.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("db", nargs="?", type=Path, default=ROOT / "build" / "A20.sqlite")
    parser.add_argument("-o", "--out", type=Path, default=ROOT / "build" / "lfi.bin")
    args = parser.parse_args()

    image = build(args.db)
    args.out.write_bytes(image)
    print(f"{len(image)} bytes in {args.out}")


if __name__ == "__main__":
    main()
