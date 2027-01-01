#!/usr/bin/env python3
"""Write a firmware to the A20 over USB recovery (ADFU), always leaving one good copy in it.

Usage. Read docs/usb-flashing.md first; it needs a backup made with backup_firmware.py.
    python3 flash/restore_firmware.py                       build and check the files, print the plan; USB is not used
    python3 flash/restore_firmware.py copy2 --confirm CODE --boot-key-tested
                                                            write firmware copy 2; the player still boots from copy 1
    python3 flash/restore_firmware.py copy1 --confirm CODE --boot-key-tested
                                                            break copy 1, so the next boot rebuilds it from copy 2
The firmware is the ORIGINAL one unless --image FILE gives another (see build_image.py); --image goes in every
command, the plan included. --player FILE says what copy 1 holds now when it is not the original either: to go
back from a modified firmware, run copy2 with --player MODIFIED.bin and then copy1, both without --image.
The CODE is in the plan and depends on the image. Boot records (MBREC, BREC) are never written here (restore_boot.py is for a
player that lost them), and neither is the vendor's final step 0xff000000: it erases them when its own check fails, and it always clears the settings area.
"""
import argparse
import hashlib
import os
import re
import struct
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DUMP = os.environ.get("ACTIONS_DUMP", str(ROOT / "vendor/actions_flash/actions_dump"))
OUT = Path(os.environ.get("RESTORE_DIR", ROOT / "build/restore"))
BACKUP = ROOT / "build/backup/firmware"
FILES = ROOT / "build/files"
PAYLOAD = ROOT / "build/payload"

SECTOR, PAGE, BLOCK = 512, 0x2000, 0x200000
MIRROR = 0xE000                 # first sector of copy 2: 14 blocks of 2 MB per copy
NAND_ID = bytes.fromhex("2c64444ba9")
NAND_ID_OFFSET = 0x6A80         # its record in flash_id.bin
ADFUS, DRIVER, NAND_INFO = 0xBFC18000, 0xBFC1E000, 0x9FC24C00
DRIVER_INIT, DRIVER_FLUSH = DRIVER + 0x200, 0xBFC20549
DRIVER_SHA256 = "c6f4664eb3a97f743a51773f1b15adfab889c5117f526ca8bc70f41800b60017"
WRITE_LFI = 0xC0000000


class Stop(Exception):
    pass


def read_backup(name):
    path = BACKUP / name
    if not path.exists():
        raise Stop(f"{path} is missing: make a backup of your player first, with flash/backup_firmware.py")
    return path.read_bytes()


def sum16(data):
    return sum(struct.unpack(f"<{len(data) // 2}H", data)) & 0xFFFF


def sum32(data):
    return sum(struct.unpack(f"<{len(data) // 4}I", data)) & 0xFFFFFFFF


def check_lfi(lfi):
    """The same checks the BREC makes at boot: header, directory order and the sum of every file."""
    if len(lfi) % SECTOR or lfi[:4] != b"\x55\xaa\xf0\x0f" or sum16(lfi[:510]) != struct.unpack_from("<H", lfi, 510)[0]:
        raise Stop("the firmware image has a bad header")
    if sum32(lfi[0x200:0x2000]) != struct.unpack_from("<I", lfi, 0x10)[0]:
        raise Stop("the firmware image has a bad directory")
    end = 0x2000
    for o in range(0x200, 0x2000, 32):
        if not lfi[o]:
            break
        start, size, total = struct.unpack_from("<II4xI", lfi, o + 16)
        if start * SECTOR != end or end + size > len(lfi) or sum32(lfi[end:end + size]) != total:
            raise Stop(f"the firmware image has a bad file: {lfi[o:o + 11]!r}")
        end += size
    if end != len(lfi):
        raise Stop("the firmware image has a wrong size")


def check_same_layout(image, original):
    """Refuse an image whose files are not the original's, at the same place. Return the names that change."""
    check_lfi(image)
    if len(image) != len(original):
        raise Stop("the firmware image has a different size from the original")
    changed = []
    for o in range(0x200, 0x2000, 32):
        if image[o:o + 28] != original[o:o + 28]:
            raise Stop(f"the firmware image has a different directory from the original at 0x{o:x}")
        start, size = struct.unpack_from("<II", image, o + 16)
        if image[start * SECTOR:start * SECTOR + size] != original[start * SECTOR:start * SECTOR + size]:
            changed.append(image[o:o + 11].decode("ascii"))
    if image[4:0x10] + image[0x14:0x1FE] != original[4:0x10] + original[0x14:0x1FE]:
        raise Stop("the firmware image has a different header from the original")
    return changed


def pages(data):
    return data + bytes(-len(data) % PAGE)


def mirror_image(lfi):
    """Copy 2 as the BREC itself writes it: the firmware, then its first page again as the end mark."""
    return pages(lfi) + lfi[:PAGE]


def break_segment(lfi):
    """(sector, data) that spoils the last block of copy 1: its own bytes inverted."""
    start = len(lfi) // BLOCK * BLOCK
    return start // SECTOR, pages(bytes(b ^ 0xFF for b in lfi[start:]))


def driver_image(fwsc, brec, lfi):
    """fwscf649.bin with the sizes AdfuUpgrade puts in its header.

    The file has zeros there. Loaded like that, the driver believes that the firmware takes 2 blocks
    and erases the other 26 while it starts.
    """
    if hashlib.sha256(fwsc).hexdigest() != DRIVER_SHA256 or any(fwsc[:0x100]):
        raise Stop("fwscf649.bin is not the audited one")
    brec_sectors, lfi_sectors = struct.unpack_from("<HI", brec, 6)
    if lfi_sectors * SECTOR != len(lfi) or brec_sectors * SECTOR != len(brec):
        raise Stop("the boot record of the player does not belong to this firmware")
    image = bytearray(fwsc)
    struct.pack_into("<HI", image, 6, brec_sectors, lfi_sectors)    # byte 2, the "erase everything" flag, stays 0
    return bytes(image)


def driver_files(brec, lfi):
    """The driver with its header, and the NAND record that it needs."""
    info = (FILES / "flash_id.bin").read_bytes()[NAND_ID_OFFSET:NAND_ID_OFFSET + 128]
    if info[:5] != NAND_ID or info[4:0x3C] != brec[0x84:0xBC]:
        raise Stop("the NAND record is not the one in the player's boot record")
    return {"driver": driver_image((FILES / "fwscf649.bin").read_bytes(), brec, lfi), "nandinfo": info}


def save(files):
    OUT.mkdir(parents=True, exist_ok=True)
    for name, data in files.items():
        (OUT / f"{name}.bin").write_bytes(data)
    return files


def prepare(image=None, player=None):
    """Build every file and return them by name. Nothing here touches the player."""
    original = read_backup("lfi.bin")
    lfi = image.read_bytes() if image else original
    now = player.read_bytes() if player else original
    brec = read_backup("brec0.bin")
    read_backup("mbrec.bin")        # open_player compares it with the player's
    check_same_layout(now, original)
    changed = check_same_layout(lfi, original)
    print("firmware to write:", f"MODIFIED, files that change: {', '.join(changed)}" if changed else "the ORIGINAL")
    if len(mirror_image(lfi)) > MIRROR * SECTOR:
        raise Stop("the firmware does not fit in one copy")
    return save({"lfi": lfi, "player": now, **driver_files(brec, lfi),
                 "copy2": mirror_image(lfi), "copy1": break_segment(lfi)[1]})


def code(stage, files):
    return f"{stage.upper()}-{hashlib.sha256(files['lfi'] + files['player'] + files[stage]).hexdigest()[:8]}"


def dump(*args, timeout=60):
    """Run actions_dump and return its text. It often exits 0 on errors, so the text is checked too."""
    args = [DUMP, "--wait", "3", *(hex(a) if isinstance(a, int) else str(a) for a in args)]
    try:
        r = subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=timeout)
        text, status = r.stdout.decode("latin1"), r.returncode
    except subprocess.TimeoutExpired as e:
        text, status = (e.stdout or b"").decode("latin1"), "timeout"
    with open(OUT / "log.txt", "a") as log:
        log.write(f"$ {' '.join(args)}\n{text}\nexit {status}\n")
    if status or re.search(r"unexpected|failed|bad |!!!|invalid", text):
        raise Stop(f"{' '.join(args[3:])}: exit {status}\n{text[-600:]}")
    return text


def result_bytes(text):
    """The bytes that actions_dump prints after "result (N):"."""
    part = text.split("result (", 1)
    if len(part) != 2:
        raise Stop("no result from the player\n" + text[-600:])
    return b"".join(bytes.fromhex(m) for m in re.findall(r"^((?:[0-9a-f]{2} )+) *\|", part[1], re.M))


def expect(what, got, want):
    if got != want:
        n = next((i for i, (a, b) in enumerate(zip(got, want)) if a != b), min(len(got), len(want)))
        raise Stop(f"{what} is not the expected one, first difference at 0x{n:x} ({len(got)} bytes)")
    print(f"ok: {what}")


def read_flash(sector, size, name):
    """Read firmware sectors through the driver, which corrects errors as the boot does."""
    path = OUT / f"{name}.read"
    path.unlink(missing_ok=True)
    dump("blk_size", "16K", "timeout", "30000", "read_lfi", sector * SECTOR, size, path, timeout=900)
    return path.read_bytes() if path.exists() else b""


def write_flash(sector, name):
    dump("blk_size", "16K", "timeout", "30000", "write_flash", WRITE_LFI | sector, "0", "0", OUT / f"{name}.bin",
         timeout=900)
    dump("timeout", "30000", "exec_ret", DRIVER_FLUSH, "0")


def connect():
    """Identify the chip and load the program that serves the other commands."""
    if "ATJ2127" not in dump("adfu_info"):
        raise Stop("the chip did not answer as an ATJ2127; enter ADFU mode again and retry")
    dump("simple_switch", ADFUS, PAYLOAD / "adfus.bin")


def check_boot_records():
    for i in (0, 1):
        dump("read_brec", PAYLOAD / "nandread.bin", OUT / "mbrec.read", str(i), OUT / "brec.read")
        expect(f"boot record {i}", (OUT / "brec.read").read_bytes(), (BACKUP / "brec0.bin").read_bytes())
        expect("MBREC", (OUT / "mbrec.read").read_bytes(), (BACKUP / "mbrec.bin").read_bytes())


def load_driver(files):
    """Load the vendor's driver and check that it understands this NAND. Does not write firmware."""
    answer = result_bytes(dump("simple_exec", DRIVER, PAYLOAD / "nandhwsc.bin", "0x9c"))
    expect("NAND identifier", answer[16:21], NAND_ID)
    expect("address of the NAND record", answer[24:28], struct.pack("<I", NAND_INFO))

    dump("write_mem", NAND_INFO, "0", "0", OUT / "nandinfo.bin")
    dump("blk_size", "16K", "write_mem", DRIVER, "0", "0", OUT / "driver.bin")
    # Never run a driver whose sizes or erase flag did not arrive intact.
    for name, address in (("nandinfo", NAND_INFO), ("driver", DRIVER)):
        dump("read_mem", address, len(files[name]), OUT / "ram.read")
        expect(f"{name} in RAM", (OUT / "ram.read").read_bytes(), files[name])

    info = result_bytes(dump("timeout", "120000", "exec_ret", DRIVER_INIT, "88", timeout=180))
    logical, status, block, copy, vm = struct.unpack_from("<IHHII", info, 20)
    print(f"driver: status {status}, logical 0x{logical:x}, block 0x{block:x}, copy 0x{copy:x}, vm 0x{vm:x}")
    vm = -(-vm // 0x1000) * 0x1000
    boot_vm, boot_disk = struct.unpack_from("<II", (BACKUP / "brec0.bin").read_bytes(), 0xC0)
    if (status, block, copy) != (0, BLOCK // SECTOR, MIRROR) or (vm, logical - 2 * copy - vm) != (boot_vm, boot_disk):
        raise Stop("the driver sees a different memory layout from the boot record's")


def open_player(files):
    connect()
    check_boot_records()
    load_driver(files)


def write_copy2(files):
    open_player(files)
    expect("copy 1 before writing", read_flash(0, len(files["player"]), "copy1_before"), files["player"])
    print("writing copy 2; copy 1 is not touched", flush=True)
    write_flash(MIRROR, "copy2")
    expect("copy 2 after writing", read_flash(MIRROR, len(files["copy2"]), "copy2_after"), files["copy2"])
    expect("copy 1 after writing", read_flash(0, len(files["player"]), "copy1_after"), files["player"])


def break_copy1(files):
    open_player(files)
    for i in (1, 2):                # copy 2 is about to be the only good one
        expect(f"copy 2, reading {i}", read_flash(MIRROR, len(files["copy2"]), "copy2_before"), files["copy2"])
    sector, data = break_segment(files["lfi"])
    print("breaking the last block of copy 1", flush=True)
    write_flash(sector, "copy1")
    expect("broken block of copy 1", read_flash(sector, len(data), "copy1_after"), data)
    expect("copy 2 after writing", read_flash(MIRROR, len(files["copy2"]), "copy2_after"), files["copy2"])


def restart():
    try:
        dump("reset")
    except Stop:
        # Seen on the real A20: it restarted, but the tool never got its answer.
        print("no answer to the restart; check that the player starts by itself")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("stage", nargs="?", choices=("copy2", "copy1"))
    parser.add_argument("--confirm", metavar="CODE")
    parser.add_argument("--boot-key-tested", action="store_true",
                        help="you have entered ADFU mode with the key, without the help of the firmware")
    parser.add_argument("--image", type=Path, metavar="FILE", help="firmware to write instead of the original")
    parser.add_argument("--player", type=Path, metavar="FILE", help="firmware in copy 1 now, if not the original")
    args = parser.parse_args()
    writing = False
    try:
        files = prepare(args.image, args.player)
        if not args.stage:
            print(f"firmware: {len(files['lfi'])} bytes, sha256 {hashlib.sha256(files['lfi']).hexdigest()}")
            print(f"files in {OUT}; the player was not touched")
            print(f"stage copy2: write {len(files['copy2'])} bytes from sector 0x{MIRROR:x}; code {code('copy2', files)}")
            print(f"stage copy1: write {len(files['copy1'])} bytes from sector 0x{break_segment(files['lfi'])[0]:x}; "
                  f"code {code('copy1', files)}")
            return
        if args.confirm != code(args.stage, files):
            raise Stop("nothing done: this stage writes to the player and needs --confirm with the code of the plan")
        if not args.boot_key_tested:
            raise Stop("nothing done: this stage needs the ADFU key tested first, see --boot-key-tested")
        writing = True
        (write_copy2 if args.stage == "copy2" else break_copy1)(files)
    except (Stop, OSError) as e:
        note = "\nThe player stays in recovery mode. Do not repeat the stage: see \"If something fails\" in docs/usb-flashing.md"
        sys.exit(f"STOP: {e}{note if writing else ''}")
    restart()
    print("stage done; wait for the player to start and check it as docs/usb-flashing.md says")


if __name__ == "__main__":
    main()
