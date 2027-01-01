#!/usr/bin/env python3
"""A fake actions_dump with a simulated A20 in ADFU mode, for test_restore_firmware.py and test_restore_boot.py.

FAKE_DIR holds its state: space.bin (both firmware copies), state.json and calls.txt (one line per command), and
mbrec.bin, brec0.bin and brec1.bin when the boot records are not the backup's.
FAKE_FAULT makes it misbehave. It models the rules found in the vendor's driver, not the NAND itself.
"""
import json
import os
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BACKUP = ROOT / "build/backup/firmware"
DIR = Path(os.environ["FAKE_DIR"])
FAULT = os.environ.get("FAKE_FAULT", "")
BLOCK = 0x200000
NAND_INFO = "0x9fc24c00"


def fail(text):
    print(text, file=sys.stderr)
    sys.exit(1)


def show(data):
    print(f"result ({len(data)}):")
    for i in range(0, len(data), 16):
        print("".join(f"{b:02x} " for b in data[i:i + 16]).ljust(48) + " |...|")


def scan_firmware(header, space):
    """Loading the driver erases the firmware blocks above the size in its header (0x1f710 and 0x1f9f8)."""
    if header[2]:
        space[:] = b"\xff" * len(space)
    sectors, = struct.unpack_from("<I", header, 8)
    blocks = 2 * -(-(-(-sectors // 16) + 1) // 256)
    space[blocks * BLOCK:] = b"\xff" * (len(space) - blocks * BLOCK)
    return blocks


def sum16(data):
    return sum(struct.unpack(f"<{len(data) // 2}H", data)) & 0xFFFF


def bad_sum(data):
    return sum16(data[2:]) + 0x1234 & 0xFFFF != struct.unpack_from("<H", data)[0]


def boot_record(name):
    path = DIR / name
    return (path if path.exists() else BACKUP / name).read_bytes()


def write_boot(kind, data, ram):
    """What D:0x217bc and D:0x219dc do with the data, as flash/boot_emulation/run.py shows."""
    blocks = ram[0x234], ram[0x236]
    if kind == 0x40:
        record = bytearray(data[:0x400])
        record[3:5] = bytes(blocks)
        struct.pack_into("<H", record, 0, sum16(record[2:]) + 0x1234 & 0xFFFF)
        (DIR / "mbrec.bin").write_bytes(record)
        return
    record = bytearray(data[:0xA9 * 512])
    record[0x80:0xC0] = ram[:0x40]
    record[0x1F0:0x1F2] = bytes(blocks)
    header = sum16(record[4:0x200])
    struct.pack_into("<HH", record, 0, struct.unpack_from("<H", record)[0] + 2 * header & 0xFFFF, header)
    for i in (0, 1):
        (DIR / f"brec{i}.bin").write_bytes(record)


def main():
    args = sys.argv[1:]
    with open(DIR / "calls.txt", "a") as f:
        f.write(" ".join(args) + "\n")
    if FAULT == "unplugged":
        fail("libusb_open_device failed")
    if args[:1] == ["--wait"]:
        del args[:2]
    state = json.loads((DIR / "state.json").read_text())
    space = bytearray((DIR / "space.bin").read_bytes())
    ram = DIR / "ram"
    ram.mkdir(exist_ok=True)

    def write_ram(address, name):
        data = bytearray(Path(name).read_bytes())
        if FAULT == "bad ram" and address == 0xBFC1E000 and len(data) > 20000:
            data[8:12] = bytes(4)
        (ram / hex(address)).write_bytes(data)
        if address == 0xBFC1E000:
            state["driver"] = False

    def need(what):
        if not state.get(what):
            fail(f"fake player: {what} is not loaded")

    while args:
        cmd = args.pop(0)
        take = lambda n: [args.pop(0) for _ in range(n)]
        if cmd in ("blk_size", "timeout"):
            take(1)
        elif cmd == "adfu_info":
            print("guess: chip = " + ("ATJ2157" if FAULT == "chip" else "ATJ2127"))
        elif cmd == "simple_switch":
            take(2)
            state["adfus"] = True
        elif cmd == "read_brec":
            need("adfus")
            _, mbrec, index, brec = take(4)
            write_ram(0xBFC1E000, BACKUP / "brec0.bin")
            if FAULT == "usb":
                fail("usb_recv failed : LIBUSB_ERROR_TIMEOUT")
            data = boot_record("mbrec.bin")
            if data[2] != 0x5A or bad_sum(data):
                fail("read mbrec failed")
            Path(mbrec).write_bytes(data)
            data = boot_record(f"brec{index}.bin")
            Path(brec).write_bytes(data)
            if len(data) < 0xB000 or bad_sum(data[:0xB000]):
                print("brec page size = 0x2000\nbad brec checksum")
                continue
            print("brec page size = 0x2000\nfirmware size = 0x1a32400")
        elif cmd == "find_lfi":
            need("adfus")
            _, _, name = take(3)
            Path(name).write_bytes((BACKUP / "lfi_raw.bin").read_bytes())
            print("lfi_repair " + (BACKUP / "lfi_repair.txt").read_text())
        elif cmd == "simple_exec":
            need("adfus")
            address, _, size = take(3)
            answer = bytearray(int(size, 0))
            answer[16:28] = bytes.fromhex("2c64444ba900000000" + "4cc29f")
            answer[24:28] = bytes.fromhex("004cc29f")
            if FAULT == "nand":
                answer[16] = 0x98
            show(answer)
        elif cmd == "write_mem":
            need("adfus")
            address, _, _, name = take(4)
            if address == NAND_INFO and state.get("driver"):        # its tables stay behind the record
                old = (ram / NAND_INFO).read_bytes()
                new = Path(name).read_bytes()
                (ram / NAND_INFO).write_bytes(new + old[len(new):])
            else:
                write_ram(int(address, 0), name)
        elif cmd == "read_mem":
            address, size, name = take(3)
            at = int(address, 0) - int(NAND_INFO, 0)
            data = (ram / NAND_INFO).read_bytes()[at:] if 0 < at < 0x240 else (ram / hex(int(address, 0))).read_bytes()
            Path(name).write_bytes(data[:int(size, 0)])
        elif cmd == "exec_ret":
            address, size = (int(a, 0) for a in take(2))
            if address == 0xBFC1E200:
                blocks = scan_firmware((ram / "0xbfc1e000").read_bytes(), space)
                state["driver"] = True
                info = bytearray((ram / NAND_INFO).read_bytes().ljust(0x240, b"\0"))
                info[0x183] = 5                     # the tables that D:0x21680 fills
                info[0x228:0x22B] = 1, 3, 2
                info[0x22C:0x238] = struct.pack("<6H", 0, 1, 2, 0, *((3, 5) if FAULT == "bad block" else (3, 4)))
                (ram / NAND_INFO).write_bytes(info)
                status = 4 if FAULT == "status" else 0
                logical = 0xFBC000 + (0x1000 if FAULT == "layout" else 0)
                show((bytes(20) + struct.pack("<IHHII", logical, status, 0x1000, blocks * 0x800, 0x2800)).ljust(size, b"\0"))
            elif address == 0xBFC20549 and size == 0:
                need("driver")
                state["pending"] = False
            else:
                fail("fake player: unknown address")
        elif cmd == "read_lfi":
            need("driver")
            address, size, name = take(3)
            data = space[int(address, 0):int(address, 0) + int(size, 0)]
            if state.get("pending"):
                data = bytes(len(data))
            Path(name).write_bytes(data)
        elif cmd == "write_flash":
            need("driver")
            address, _, _, name = take(4)
            address, data = int(address, 0), Path(name).read_bytes()
            if address in (0x40000000, 0x46000000):
                cut = FAULT == {0x40000000: "cut mbrec", 0x46000000: "cut brec"}[address]
                if FAULT == "bad write":
                    data = data[:0x300] + bytes([data[0x300] ^ 1]) + data[0x301:]
                write_boot(address >> 24, data[:0x4000].ljust(0x15200, b"\xff") if cut and address >> 24 == 0x46
                           else bytes(len(data)) if cut else data, (ram / NAND_INFO).read_bytes())
                if cut:
                    fail("usb_send failed : LIBUSB_ERROR_NO_DEVICE")
                continue
            if address >> 24 != 0xC0 or address & 0xFFFFFF == 0:
                fail("fake player: FORBIDDEN write")
            at = (address & 0xFFFFFF) * 512
            if FAULT == "cut":
                data = data[:len(data) // 2]
            if FAULT == "bad write":
                data = data[:-100] + bytes([data[-100] ^ 1]) + data[-99:]
            space[at:at + len(data)] = data
            state["pending"] = True
        elif cmd == "reset":
            need("adfus")
            state["reset"] = True
        else:
            fail(f"fake player: unknown command {cmd}")
        (DIR / "state.json").write_text(json.dumps(state))
        (DIR / "space.bin").write_bytes(space)
        if cmd == "write_flash" and FAULT == "cut":
            fail("usb_send failed : LIBUSB_ERROR_NO_DEVICE")


if __name__ == "__main__":
    main()
