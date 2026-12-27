#!/usr/bin/env python3
"""Build a flash image (LFI) with files of the stock firmware replaced, for restore_firmware.py --image.

Usage: python3 flash/build_image.py -o OUT.bin [NAME=FILE ...]
Every file keeps its size. The USB serial number is the one in the backup of the
player, so backup_firmware.py goes first. The player shows VERSION in Settings > Information.
"""
import argparse
import shutil
import struct
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import lfi
import patch
import restore_firmware as rf

VERSION = "1.0"                         # major.minor of these mods
STOCK_LABEL = b"170301-AG-A20-V1.2"
SERIAL = slice(0x4F, 0x80)


def build(files, player):
    """files is {name: bytes}; player is the image read from the A20."""
    with tempfile.TemporaryDirectory() as tmp:
        db = Path(tmp) / "a.sqlite"
        shutil.copyfile(ROOT / "build/A20.sqlite", db)
        patch.replace_files(db, files)
        image = bytearray(lfi.build(db))
    image[SERIAL] = player[SERIAL]
    struct.pack_into("<H", image, 0x1FE, lfi.sum16(image[:0x1FE]))
    return bytes(image)


def label(setting):
    """Write the version in setting.ap: 170301-A20-MOD and VERSION in place of the stock one."""
    new = f"170301-A20-MOD{VERSION}".encode("ascii").ljust(len(STOCK_LABEL), b"\0")
    if setting.count(STOCK_LABEL) != 1 or len(new) != len(STOCK_LABEL):
        raise rf.Stop("no room for the version in setting.ap")
    return setting.replace(STOCK_LABEL, new)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("files", nargs="*", metavar="NAME=FILE")
    parser.add_argument("-o", "--out", type=Path, required=True)
    args = parser.parse_args()
    player = rf.read_backup("lfi.bin")
    if build({}, player) != player:
        sys.exit("STOP: the stock image built here is not the one read from the player")
    files = {n: Path(f).read_bytes() for n, f in (a.split("=", 1) for a in args.files)}
    files["setting.ap"] = label(files.get("setting.ap") or (rf.FILES / "setting.ap").read_bytes())
    image = build(files, player)
    print("files that change:", ", ".join(rf.check_same_layout(image, player)))
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_bytes(image)
    print(f"{len(image)} bytes in {args.out}")


if __name__ == "__main__":
    try:
        main()
    except rf.Stop as e:
        sys.exit(f"STOP: {e}")
