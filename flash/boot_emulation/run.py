#!/usr/bin/env python3
"""Check the LFI recovery logic by running the player's own BREC and NAND driver code in an emulator.

Usage, with Docker running: python3 flash/boot_emulation/run.py [IMAGE]
IMAGE is a modified firmware to check before flashing it. Needs build/backup/firmware (read from the A20) and
build/files.
It answers what the boot does with each state of the two firmware copies. See harness.c for what is not emulated.
"""
import io
import struct
import subprocess
import sys
import tarfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
sys.path[:0] = [str(HERE.parent), str(ROOT / "toolchain")]
import mips
import restore_firmware as rf


def relocate(data, base, count):
    """Move the absolute addresses that the code loads (lw rx, offset(pc)) to user memory."""
    out = bytearray(data)
    seen = set()
    for o in range(0x200, count - 4, 2):
        h, = struct.unpack_from("<H", data, o)
        targets = []
        if h >> 11 == 0b10110:
            targets.append((o & ~3) + (h & 0xFF) * 4)
        if h >> 11 == 0b11110:
            n, = struct.unpack_from("<H", data, o + 2)
            if n >> 11 == 0b10110:
                targets.append((o & ~3) + ((h & 0x1F) << 11 | (h >> 5 & 0x3F) << 5 | n & 0x1F))
        for t in targets:
            if t % 4 == 0 and t + 4 <= count and t not in seen:
                word, = struct.unpack_from("<I", data, t)
                if word >> 20 in (0x9FC, 0xBFC) and word & 0xFFFFF < 0x50000:
                    struct.pack_into("<I", out, t, word & 0x1FFFFFFF)
                    seen.add(t)
    return bytes(out)


def main():
    lfi, raw, brec = (rf.read_backup(name) for name in ("lfi.bin", "lfi_raw.bin", "brec0.bin"))
    fwsc = (rf.FILES / "fwscf649.bin").read_bytes()
    original = lfi
    if len(sys.argv) > 1:       # a modified image over the original one, as restore_firmware.py --image does
        lfi = Path(sys.argv[1]).read_bytes()
        rf.check_same_layout(lfi, original)
    old = bytearray(lfi)        # another valid firmware: one byte of every file changed, all sums fixed
    for entry in range(0x200, 0x2000, 32):
        if old[entry]:
            start, size = struct.unpack_from("<II", old, entry + 16)
            old[start * 512] ^= 0x55
            struct.pack_into("<I", old, entry + 28, rf.sum32(old[start * 512:start * 512 + size]))
    struct.pack_into("<I", old, 0x10, rf.sum32(old[0x200:0x2000]))
    struct.pack_into("<H", old, 0x1FE, rf.sum16(old[:0x1FE]))
    rf.check_lfi(bytes(old))
    if lfi != original:
        old = original
    seg_at, seg = rf.break_segment(lfi)
    files = {"harness.c": (HERE / "harness.c").read_bytes(),
             "brec.img": relocate(brec[:0xB000], 0xBFC1D000, 0xB000),
             "fwsc.img": relocate(fwsc, 0xBFC1E000, 0x5B30),
             "raw1": lfi, "new1": rf.pages(lfi), "new2": rf.mirror_image(lfi), "old1": rf.pages(bytes(old)), "old2": rf.mirror_image(bytes(old)),
             "half": rf.mirror_image(lfi)[:len(lfi) // 2 // rf.PAGE * rf.PAGE], "break": seg,
             "piece": lfi[:32 * 512]}
    m = rf.MIRROR
    ap = lfi.index(b"MENGINE AP ", 0x200, 0x2000)
    program = struct.unpack_from("<I", lfi, ap + 16)[0] * 512
    font = struct.unpack_from("<I", lfi, lfi.index(b"FON", 0x200, 0x2000) - 8 + 16)[0] * 512
    good = f"load 0 new1 load {m} new2"
    before = f"load 0 old1 load {m} old2"
    both = f"same 0 new1 same {m} new2"
    # name, steps, texts that must appear in this order
    cases = [
        ("both copies good", f"{good} boot {both}", ["RESULT boots", "new1 same", "new2 same"]),
        ("copy 2 bad", f"{good} flip {m * 512} boot {both}", ["restore mir_lfi", "RESULT boots", "new1 same", "new2 same"]),
        ("copy 2 without its end mark", f"load 0 new1 load {m} new1 boot {both}",
         ["restore mir_lfi", "RESULT boots", "new1 same", "new2 same"]),
        ("a program of copy 1 bad", f"{good} flip {program} boot {both}",
         ["restore src_lfi", "RESULT boots", "new1 same", "new2 same"]),
        ("header of copy 1 bad", f"{good} flip 0 boot {both}", ["restore src_lfi", "RESULT boots", "new1 same"]),
        ("a program bad in each copy", f"{good} flip {program} flip {m * 512 + program} boot", ["RESULT power off"]),
        ("a font of copy 1 bad: the boot does not see it", f"{good} flip {font} boot {both}",
         ["check lfi", "RESULT boots", "new1 DIFFERS"]),
        ("our stage copy2, power cut halfway", f"{before} write {m} half boot same 0 old1", ["RESULT boots", "old1 same"]),
        ("our stage copy2, then the boot", f"{before} write {m} new2 same 0 old1 same {m} new2 boot same 0 old1",
         ["old1 same", "new2 same", "RESULT boots", "old1 same"]),
        ("our stages copy2 and copy1, then the boot", f"{before} write {m} new2 write {seg_at} break same {m} new2 boot {both}",
         ["new2 same", "restore src_lfi", "RESULT boots", "new1 same", "new2 same"]),
        ("vendor order, power cut after one piece", f"{before} write 0 piece same {m} old2 boot",
         ["old2 DIFFERS", "RESULT power off"]),
        ("vendor order, whole", f"{before} write 0 raw1 end boot same 0 raw1 same {m} raw1",
         ["clear vram", "w lfi ok", "restore mir_lfi", "RESULT boots", "raw1 same", "raw1 same"]),
        ("vendor final step with a bad copy 1", f"{good} flip {program} end",
         ["w lfi fail", "ERASE block 0", "ERASE block 3", "CRASH signal 11 at 0xc012001c"]),     # the watchdog register
    ]
    script = ["mkdir /tmp/e", "cd /tmp/e", "tar xf -",
              "mipsel-linux-gnu-gcc -O1 -static -Wall -Werror -o harness harness.c || exit 1"]
    script += [f"(timeout 100 qemu-mipsel -cpu 24Kf ./harness {steps} > log{i} 2>&1; echo exit $? >> log{i}) &"
               for i, (_, steps, _) in enumerate(cases)]
    script += ["wait"] + [f"echo '#'; cat log{i}" for i in range(len(cases))]
    tar = io.BytesIO()
    with tarfile.open(fileobj=tar, mode="w") as t:
        for name, data in files.items():
            info = tarfile.TarInfo(name)
            info.size = len(data)
            t.addfile(info, io.BytesIO(data))
    mips.build_image()
    run = subprocess.run(["docker", "run", "--rm", "-i", "--network", "none", mips.IMAGE, "sh", "-c", "\n".join(script)],
                         input=tar.getvalue(), stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    logs = run.stdout.decode("latin1").split("#\n")
    if run.returncode or len(logs) != len(cases) + 1:
        sys.exit(run.stdout.decode("latin1")[-3000:])
    failed = 0
    for (name, _, want), log in zip(cases, logs[1:]):
        at = 0
        for text in [*want, "exit 1" if "CRASH" in want[-1] else "exit 0"]:
            at = log.find(text, at)
            if at < 0:
                break
            at += len(text)
        failed += at < 0
        print(f"{'ok  ' if at >= 0 else 'FAIL'} {name}: " + " | ".join(log.split("\n")[:-1]))
    # The copy 2 read from the player must be laid out as mirror_image() builds it.
    end = rf.MIRROR * 512 + len(files["new2"])
    bits = sum(bin(a ^ b).count("1") for a, b in zip(raw[end - rf.PAGE:end], original))
    print(f"end mark of copy 2 in the player: {bits} of {rf.PAGE * 8} bits differ from the first page")
    sys.exit(bool(failed))


if __name__ == "__main__":
    try:
        main()
    except rf.Stop as e:
        sys.exit(f"STOP: {e}")
