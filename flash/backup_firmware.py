#!/usr/bin/env python3
"""Copy the player's boot records and firmware image over USB recovery (ADFU). Reads only.

Usage, with the player already in ADFU mode (see docs/usb-flashing.md):
    python3 flash/backup_firmware.py            read, repair, compare with build/files, restart
    python3 flash/backup_firmware.py --check    only repeat the comparison of an existing copy
Only RAM is written: the loader and nandread.bin, whose sources hold no erase or program command.
"""
import datetime
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DUMP = os.environ.get("ACTIONS_DUMP", str(ROOT / "vendor/actions_flash/actions_dump"))
HELPER = str(ROOT / "vendor/actions_flash/fwhelper/fwhelper")
PAYLOAD = ROOT / "build/payload"
OUT = Path(os.environ.get("BACKUP_DIR", ROOT / "build/backup/firmware"))
STOCK = ROOT / "build/files"


def run(args, timeout, check=True):
    """Run a tool and keep its output in log.txt. The tools often exit 0 on errors: callers check the text."""
    r = subprocess.run([str(a) for a in args], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=timeout)
    text = r.stdout.decode("latin1")
    with open(OUT / "log.txt", "a") as log:
        log.write(f"$ {' '.join(map(str, args))}\n{text}\nexit {r.returncode}\n")
    if check and r.returncode:
        sys.exit(f"STOP: {args[1:5]} failed; the player stays in recovery mode\n{text[-600:]}")
    return text


def dump(*args, timeout=60, check=True):
    return run([DUMP, "--wait", "3", *args], timeout, check)


def nonempty(path):
    if not path.exists() or not path.stat().st_size:
        sys.exit(f"STOP: {path} is missing or empty, see {OUT}/log.txt")


def read_player():
    info = dump("adfu_info")
    if "ATJ2127" not in info:
        sys.exit("STOP: the chip did not answer as an ATJ2127\n" + info)
    dump("simple_switch", "0xbfc18000", PAYLOAD / "adfus.bin")
    text = dump("read_brec", PAYLOAD / "nandread.bin", OUT / "mbrec.bin", 0, OUT / "brec0.bin")
    print(text.strip())
    size = re.search(r"firmware size = 0x([0-9a-f]+)", text)
    if not size or "bad brec" in text or "unexpected" in text:
        sys.exit("STOP: first boot record not understood; the player stays in recovery mode")
    text = dump("read_brec", PAYLOAD / "nandread.bin", OUT / "mbrec1.bin", 1, OUT / "brec1.bin", check=False)
    print("second boot record:", text.strip())
    nonempty(OUT / "mbrec.bin")
    nonempty(OUT / "brec0.bin")

    print("reading the firmware, this takes a while", flush=True)
    text = dump("find_lfi", PAYLOAD / "nandread.bin", 0, OUT / "lfi_raw.bin", timeout=1800)
    if "!!!" in text:
        sys.exit("STOP: firmware not found\n" + text[-600:])
    nonempty(OUT / "lfi_raw.bin")
    args = re.search(r"lfi_repair (0x\w+) (0x\w+) (0x\w+)", text).groups()
    (OUT / "lfi_repair.txt").write_text(" ".join(args))
    print("copy done")
    try:
        dump("reset")
    except subprocess.TimeoutExpired:
        # Seen on the real A20: it restarted, but the tool never got its answer.
        print("no answer to the restart; check that the player is back in disk mode")


def check():
    args = (OUT / "lfi_repair.txt").read_text().split()
    print(run([HELPER, OUT / "lfi_raw.bin", "lfi_repair", *args, OUT / "lfi.bin"], 300).strip())
    nonempty(OUT / "lfi.bin")
    text = run([HELPER, OUT / "lfi.bin", "scan_lfi"], 300)
    lfi = (OUT / "lfi.bin").read_bytes()
    stock = {p.name.upper(): p.read_bytes() for p in STOCK.iterdir()}
    entries = re.findall(r'^0x\w+: "(.+)", offset = 0x(\w+), size = 0x(\w+)', text, re.M)
    same, differ = 0, []
    for name, offset, size in entries:
        data = lfi[int(offset, 16):int(offset, 16) + int(size, 16)]
        want = stock.get(name.upper())
        if want is not None and data == want.ljust(len(data), b"\0"):
            same += 1
        else:
            differ.append(name if want is not None else name + " (not in the .fw)")
    print(f"{len(entries)} files in the player: {same} equal to the .fw, {len(differ)} not: {differ}")
    print("checksum errors:", re.findall(r"!!!.*", text) or "none")
    if (OUT / "brec0.bin").exists() and (OUT / "brec1.bin").exists():
        print("both boot records equal:", (OUT / "brec0.bin").read_bytes() == (OUT / "brec1.bin").read_bytes())


if __name__ == "__main__":
    if "--check" not in sys.argv:
        if (OUT / "lfi_raw.bin").exists():
            sys.exit(f"STOP: {OUT} already holds a copy; move it first")
        OUT.mkdir(parents=True, exist_ok=True)
        with open(OUT / "log.txt", "a") as log:
            log.write(f"=== {datetime.datetime.now():%Y-%m-%d %H:%M}\n")
        read_player()
    check()
