#!/usr/bin/env python3
"""Replace files inside the stock AGPTEK A20 firmware, keeping their sizes.

Usage: python3 patch.py -o OUT.fw NAME=FILE [NAME=FILE ...]
Example: python3 patch.py -o build/patched.fw music.ap=build/music.ap

The .fw body is one RC4 stream, so new ciphertext = old ciphertext ^ old plaintext ^ new
plaintext, and no key is needed. This only works while nothing changes size. The result is
decrypted again and compared before it is written.
"""
import argparse
import sqlite3
import struct
import tempfile
from pathlib import Path

import extract

SECTOR = 512
BLOCK_A, BLOCK_B = 2 * SECTOR, SECTOR


def body_slices(fw):
    """Return the parts of the .fw that hold the RC4 stream, in order.

    Sector 0 and the key blocks A and B, whose positions sector 0 gives, are not part of it.
    """
    size = struct.unpack_from("<I", fw, 16)[0]
    if size != len(fw):
        raise ValueError(f"header says {size} bytes, the file has {len(fw)}")
    a = SECTOR + SECTOR * (1 + (fw[0x1EE] & 15))
    b = a + BLOCK_A + SECTOR * (1 + (fw[0x1FE] & 15))
    return [slice(SECTOR, a), slice(a + BLOCK_A, b), slice(b + BLOCK_B, size)]


def xor(*parts):
    value = 0
    for part in parts:
        value ^= int.from_bytes(part, "little")
    return value.to_bytes(len(parts[0]), "little")


def reencrypt(fw, old, new):
    """Return fw with its plaintext changed from old to new."""
    slices = body_slices(fw)
    if not len(old) == len(new) == sum(s.stop - s.start for s in slices):
        raise ValueError("plaintext size does not match the .fw body")
    out, pos = bytearray(fw), 0
    for s in slices:
        end = pos + s.stop - s.start
        out[s] = xor(fw[s], old[pos:end], new[pos:end])
        pos = end
    return bytes(out)


def replace_files(db_path, files):
    """Overwrite FileTable blobs in place. files is {name: bytes}."""
    header = db_path.read_bytes()[:100]
    db = sqlite3.connect(db_path)
    try:
        for name, data in files.items():
            rows = db.execute("SELECT rowid, length(File) FROM FileTable WHERE FileName = ?",
                              (name,)).fetchall()
            if len(rows) != 1:
                raise ValueError(f"{name}: {len(rows)} files with that name in the firmware")
            rowid, size = rows[0]
            if len(data) != size:
                raise ValueError(f"{name}: {len(data)} bytes, must be exactly {size}")
            with db.blobopen("FileTable", "File", rowid) as blob:
                blob.write(data)
        db.commit()
    finally:
        db.close()
    # SQLite bumps its change counter. No page was added or moved, so the stock header still holds.
    with db_path.open("r+b") as f:
        f.write(header)


def patch(fw, files):
    """Return fw with files ({name: bytes}) replaced, checked by decrypting it again."""
    with tempfile.TemporaryDirectory() as tmp:
        fw_path, db_path = Path(tmp) / "a.fw", Path(tmp) / "a.sqlite"
        fw_path.write_bytes(fw)
        extract.decrypt(fw_path, db_path)
        old = db_path.read_bytes()
        replace_files(db_path, files)
        new = db_path.read_bytes()
        out = reencrypt(fw, old, new)
        fw_path.write_bytes(out)
        extract.decrypt(fw_path, db_path)
        if db_path.read_bytes() != new:
            raise ValueError("the patched firmware does not decrypt to the expected content")
        return out


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("files", nargs="+", metavar="NAME=FILE")
    parser.add_argument("-o", "--out", type=Path, required=True)
    args = parser.parse_args()

    files = {}
    for arg in args.files:
        name, sep, path = arg.partition("=")
        if not sep or name in files:
            parser.error(f"expected NAME=FILE, each name once: {arg}")
        files[name] = Path(path).read_bytes()
    stock = extract.read_fw(extract.ZIP)
    out = patch(stock, files)
    args.out.write_bytes(out)
    print(f"{args.out}: {sum(x != y for x, y in zip(stock, out))} bytes differ from stock")


if __name__ == "__main__":
    main()
