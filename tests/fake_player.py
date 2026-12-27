#!/usr/bin/env python3
"""A fake actions_dump with a simulated A20 in ADFU mode, for test_restore_firmware.py.

FAKE_DIR holds its state: space.bin (both firmware copies), state.json and calls.txt (one line per command).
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
            Path(mbrec).write_bytes((BACKUP / "mbrec.bin").read_bytes())
            Path(brec).write_bytes((BACKUP / f"brec{index}.bin").read_bytes())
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
            write_ram(int(address, 0), name)
        elif cmd == "read_mem":
            address, size, name = take(3)
            Path(name).write_bytes((ram / hex(int(address, 0))).read_bytes()[:int(size, 0)])
        elif cmd == "exec_ret":
            address, size = (int(a, 0) for a in take(2))
            if address == 0xBFC1E200:
                blocks = scan_firmware((ram / "0xbfc1e000").read_bytes(), space)
                state["driver"] = True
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
