#!/usr/bin/env python3
"""Write the boot records (MBREC and BREC) of the A20 over USB recovery (ADFU), only when the player has lost them.

NEVER TRIED ON A REAL PLAYER: only simulated, with tests/fake_player.py and flash/boot_emulation/run.py.
Usage. Read docs/usb-flashing.md first; it needs the backup of this same player made with backup_firmware.py.
    python3 flash/restore_boot.py                   build and check the files, print the plan; USB is not used
    python3 flash/restore_boot.py --confirm CODE    write both records; refused while the player has a boot that works
The firmware is not written: if it is lost too, that is a later step. The BREC goes first and the MBREC last, so
that after a cut there is no boot that half works: the chip enters recovery mode by itself and this can be repeated.
"""
import argparse
import hashlib
import struct
import sys

import restore_firmware as rf
from restore_firmware import Stop

WRITE_MBREC, WRITE_BREC = 0x40000000, 0x46000000
RECORD = slice(0x80, 0xC0)      # where the driver copies the NAND record into the BREC
TABLES, TABLES_SIZE = rf.NAND_INFO + 0x180, 0xC0
DAMAGE = ("read mbrec failed", "bad mbrec", "unexpected brec page size", "invalid nand config",
          "bad brec checksum", "unexpected brec size")


def boot_sum(data):
    return (rf.sum16(data) + 0x1234) & 0xFFFF


def check_records(mbrec, brec):
    """The checks of the ROM and the MBREC, and the sum that the driver leaves in the BREC."""
    if len(mbrec) != 0x400 or mbrec[2] != 0x5A or boot_sum(mbrec[2:]) != struct.unpack_from("<H", mbrec)[0]:
        raise Stop("the MBREC of the backup is not valid")
    total, header, checked, sectors = struct.unpack_from("<4H", brec)
    if sectors * rf.SECTOR != len(brec) or not 1 <= checked <= sectors or boot_sum(brec[2:checked * rf.SECTOR]) != total:
        raise Stop("the BREC of the backup is not valid")
    if header != rf.sum16(brec[4:0x200]) or brec[0x1F0:0x1F2] != mbrec[3:5]:
        raise Stop("the boot records of the backup do not belong together")


def brec_to_send(brec):
    """The BREC as the driver wants it: without its header in the sum, because the driver adds it (D:0x21ba4).

    The BREC read from a player has the final sum. Sent like that, it would be written with a wrong one.
    """
    checked, = struct.unpack_from("<H", brec, 4)
    return rf.pages(struct.pack("<H", boot_sum(brec[0x200:checked * rf.SECTOR])) + brec[2:])


def prepare():
    mbrec, brec = rf.read_backup("mbrec.bin"), rf.read_backup("brec0.bin")
    check_records(mbrec, brec)
    return rf.save({**rf.driver_files(brec, rf.read_backup("lfi.bin")),
                    "mbrec": rf.pages(mbrec), "brec": brec_to_send(brec), "record": brec[RECORD]})


def code(files):
    return f"BOOT-{hashlib.sha256(files['mbrec'] + files['brec']).hexdigest()[:8]}"


def boot_damage():
    """What the tool says of each BREC (None: good). Any other failure is not a damaged boot, so it stops."""
    found = []
    for i in (0, 1):
        try:
            rf.dump("read_brec", rf.PAYLOAD / "nandread.bin", rf.OUT / "mbrec.read", str(i), rf.OUT / "brec.read")
            found.append(None)
        except Stop as e:
            damage = next((text for text in DAMAGE if text in str(e)), None)
            if not damage:
                raise
            found.append(damage)
    return found


def check_tables(mbrec):
    """The driver chooses where the records go when it starts. Accept only the places that the backup names."""
    rf.dump("read_mem", TABLES, TABLES_SIZE, rf.OUT / "ram.read")
    ram = (rf.OUT / "ram.read").read_bytes()
    rf.expect("page table of the driver", ram[0x03:0x04], mbrec[0x3C0:0x3C1])
    rf.expect("number of boot blocks", ram[0xA8:0xAB], bytes((1, 3, 2)))    # per BREC, MBREC copies, BREC copies
    rf.expect("blocks of the MBREC", ram[0xAC:0xB2], struct.pack("<3H", 0, 1, 2))
    rf.expect("blocks of the BREC", ram[0xB4:0xB8], struct.pack("<2H", *mbrec[3:5]))


def write_record(address, name):
    rf.dump("blk_size", "16K", "timeout", "30000", "write_flash", address, "0", "0", rf.OUT / f"{name}.bin", timeout=180)


def write_boot(files):
    rf.connect()
    for _ in range(2):          # a single bad reading is not enough to erase the boot
        damage = boot_damage()
        print("boot records 0 and 1:", ", ".join(d or "good" for d in damage))
        if None in damage:
            raise Stop("the player has a boot that works: nothing was written")
    rf.load_driver(files)
    check_tables(files["mbrec"])
    rf.dump("write_mem", rf.NAND_INFO, "0", "0", rf.OUT / "record.bin")
    rf.dump("read_mem", rf.NAND_INFO, len(files["record"]), rf.OUT / "ram.read")
    rf.expect("NAND record for the BREC", (rf.OUT / "ram.read").read_bytes(), files["record"])
    print("writing the BREC, twice, and then the MBREC", flush=True)
    write_record(WRITE_BREC, "brec")
    write_record(WRITE_MBREC, "mbrec")
    rf.check_boot_records()


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--confirm", metavar="CODE")
    args = parser.parse_args()
    started = False
    try:
        files = prepare()
        if not args.confirm:
            print(f"files in {rf.OUT}; the player was not touched")
            print(f"write {len(files['brec'])} bytes of BREC and {len(files['mbrec'])} of MBREC; code {code(files)}")
            return
        if args.confirm != code(files):
            raise Stop("nothing done: this writes the boot of the player and needs --confirm with the code of the plan")
        started = True
        write_boot(files)
    except (Stop, OSError) as e:
        note = "\nThe player stays in recovery mode: see \"The boot records are lost\" in docs/usb-flashing.md"
        sys.exit(f"STOP: {e}{note if started else ''}")
    rf.restart()
    print("boot records written and read back; see docs/usb-flashing.md for what to check now")


if __name__ == "__main__":
    main()
