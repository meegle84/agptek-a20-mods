#!/usr/bin/env python3
"""Run flash/restore_firmware.py against fake_player.py."""
import os
import struct
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
FLASH = HERE.parent / "flash"
sys.path.insert(0, str(FLASH))
import restore_firmware as rf

if not (rf.BACKUP / "lfi.bin").exists() or not (rf.FILES / "fwscf649.bin").exists():
    raise unittest.SkipTest("no copy read from a player")
LFI = (rf.BACKUP / "lfi.bin").read_bytes()
COPY = rf.MIRROR * 512
OLD = LFI[:0x900000] + b"\x77" + LFI[0x900001:]      # something else in copy 2, to see it change


def modified(lfi, name=b"SETTING AP "):
    """Another valid firmware: one byte of a program changed and the sums fixed."""
    out, o = bytearray(lfi), lfi.index(name, 0x200, 0x2000)
    start, size = struct.unpack_from("<II", out, o + 16)
    out[start * 512 + 0x6474] ^= 1
    struct.pack_into("<I", out, o + 28, rf.sum32(out[start * 512:start * 512 + size]))
    struct.pack_into("<I", out, 0x10, rf.sum32(out[0x200:0x2000]))
    struct.pack_into("<H", out, 0x1FE, rf.sum16(out[:0x1FE]))
    return bytes(out)


def stage(name, image=LFI, player=LFI):
    """Arguments that confirm a stage. "MOD" becomes the path of the modified image in run()."""
    files = {"lfi": image, "player": player, "copy2": rf.mirror_image(image), "copy1": rf.break_segment(image)[1]}
    return [name, "--confirm", rf.code(name, files), "--boot-key-tested",
            *(["--image", "MOD"] if image != LFI else []), *(["--player", "MOD"] if player != LFI else [])]


MOD = modified(LFI)
YES = {name: stage(name) for name in ("copy2", "copy1")}
CODES = {name: args[2] for name, args in YES.items()}
GOOD2, MOD2 = rf.mirror_image(LFI), rf.mirror_image(MOD)


class Result:
    pass


def run(args, second=GOOD2, first=LFI, fault=""):
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        (tmp / "space.bin").write_bytes(first.ljust(COPY, b"\xff") + second.ljust(COPY, b"\xff"))
        (tmp / "state.json").write_text("{}")
        (tmp / "calls.txt").write_text("")
        (tmp / "mod.bin").write_bytes(MOD)
        args = [str(tmp / "mod.bin") if a == "MOD" else a for a in args]
        env = {**os.environ, "ACTIONS_DUMP": str(HERE / "fake_player.py"), "RESTORE_DIR": str(tmp / "out"),
               "FAKE_DIR": str(tmp), "FAKE_FAULT": fault}
        p = subprocess.run([sys.executable, str(FLASH / "restore_firmware.py"), *args], env=env, capture_output=True, text=True)
        r = Result()
        r.status, r.out, r.err, r.calls = p.returncode, p.stdout, p.stderr, (tmp / "calls.txt").read_text()
        space = (tmp / "space.bin").read_bytes()
        r.copy1, r.copy2 = space[:len(LFI)], space[COPY:COPY + len(GOOD2)]
        return r


# Every run is independent, so they go in parallel; the tests below only look at the results.
RUNS = {
    "plan": dict(args=[]),
    "copy2 unconfirmed": dict(args=["copy2"]),
    "copy2 with the other code": dict(args=["copy2", "--confirm", CODES["copy1"], "--boot-key-tested"]),
    "copy2 without the key": dict(args=YES["copy2"][:3]),
    "copy1 without the key": dict(args=YES["copy1"][:3]),
    "copy2": dict(args=YES["copy2"], second=OLD),
    "copy1": dict(args=YES["copy1"]),
    "copy1 with a bad copy 2": dict(args=YES["copy1"], second=OLD),
    "copy2 with a different copy 1": dict(args=YES["copy2"], first=OLD),
    "modified copy2": dict(args=stage("copy2", MOD)),
    "modified copy1": dict(args=stage("copy1", MOD), second=MOD2),
    "modified copy1 without copy2": dict(args=stage("copy1", MOD)),
    "modified with the original's code": dict(args=YES["copy2"] + ["--image", "MOD"]),
    "back to the original": dict(args=stage("copy2", LFI, MOD), first=MOD, second=MOD2),
    "back without --player": dict(args=YES["copy2"], first=MOD, second=MOD2),
    **{f"fault {f}": dict(args=YES["copy2"], second=OLD, fault=f)
       for f in ("unplugged", "chip", "nand", "bad ram", "status", "layout", "cut", "bad write")},
}


class Restore(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with ThreadPoolExecutor(4) as pool:
            cls.r = dict(zip(RUNS, pool.map(lambda k: run(**RUNS[k]), RUNS)))

    def test_nothing_is_sent_without_confirmation(self):
        self.assertEqual(self.r["plan"].status, 0, self.r["plan"].err)
        for name in ("plan", "copy2 unconfirmed", "copy2 with the other code", "copy1 without the key", "copy2 without the key"):
            self.assertEqual(self.r[name].calls, "", name)
        for name in ("copy2 unconfirmed", "copy2 with the other code", "copy1 without the key", "copy2 without the key"):
            self.assertNotEqual(self.r[name].status, 0, name)

    def test_copy2(self):
        r = self.r["copy2"]
        self.assertEqual(r.status, 0, r.err)
        self.assertEqual((r.copy1 == LFI, r.copy2 == GOOD2), (True, True))
        self.assertEqual(r.calls.count("write_flash"), 1)
        self.assertIn("write_flash 0xc000e000 ", r.calls)
        self.assertTrue(r.calls.rstrip().endswith("reset"))

    def test_copy1(self):
        r = self.r["copy1"]
        self.assertEqual(r.status, 0, r.err)
        self.assertEqual((r.copy1 == LFI, r.copy2 == GOOD2), (False, True))
        self.assertEqual(r.copy1[:26 * 1024 * 1024], LFI[:26 * 1024 * 1024])
        self.assertIn("write_flash 0xc000d000 ", r.calls)

    def test_stops_before_writing(self):
        for name in ("copy1 with a bad copy 2", "copy2 with a different copy 1", "fault unplugged", "fault chip",
                     "fault nand", "fault bad ram", "fault status", "fault layout"):
            r = self.r[name]
            self.assertIn("STOP", r.err, name)
            self.assertNotIn("write_flash", r.calls, name)
            self.assertNotIn("reset", r.calls, name)
            self.assertNotEqual(r.status, 0, name)
        self.assertNotIn("0xbfc1e200", self.r["fault bad ram"].calls)

    def test_failed_write_leaves_copy1(self):
        for name in ("fault cut", "fault bad write"):
            r = self.r[name]
            self.assertIn("STOP", r.err, name)
            self.assertEqual(r.copy1, LFI, name)
            self.assertNotIn("reset", r.calls, name)

    def test_modified_firmware_and_back(self):
        for name, first, second in (("modified copy2", LFI, MOD2), ("back to the original", MOD, GOOD2)):
            r = self.r[name]
            self.assertEqual(r.status, 0, r.err)
            self.assertEqual((r.copy1 == first, r.copy2 == second), (True, True), name)
        r = self.r["modified copy1"]
        self.assertEqual(r.status, 0, r.err)
        self.assertEqual((r.copy1 == LFI, r.copy2 == MOD2), (False, True))
        for name in ("modified copy1 without copy2", "modified with the original's code", "back without --player"):
            self.assertIn("STOP", self.r[name].err, name)
            self.assertNotIn("write_flash", self.r[name].calls, name)

    def test_only_firmware_sectors_are_written(self):
        for name, r in self.r.items():
            self.assertNotIn("FORBIDDEN", r.err, name)
            self.assertNotRegex(r.calls, r"write_flash 0x(4|ff|c0000000)", name)


class Backup(unittest.TestCase):
    def test_reads_the_player_once(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            (tmp / "space.bin").write_bytes(b"")
            (tmp / "state.json").write_text("{}")
            env = {**os.environ, "ACTIONS_DUMP": str(HERE / "fake_player.py"), "BACKUP_DIR": str(tmp / "out"), "FAKE_DIR": str(tmp)}
            command = [sys.executable, str(FLASH / "backup_firmware.py")]
            p = subprocess.run(command, env=env, capture_output=True, text=True, cwd=tmp)
            self.assertEqual(p.returncode, 0, p.stderr)
            self.assertIn("117 equal to the .fw, 0 not: []\nchecksum errors: none\nboth boot records equal: True", p.stdout)
            for name in ("lfi.bin", "brec0.bin", "mbrec.bin"):
                self.assertEqual((tmp / "out" / name).read_bytes(), (rf.BACKUP / name).read_bytes(), name)
            self.assertNotIn("write", (tmp / "calls.txt").read_text())
            again = subprocess.run(command, env=env, capture_output=True, text=True)
            self.assertIn("already holds a copy", again.stderr)


class Files(unittest.TestCase):
    def test_driver_header(self):
        brec = (rf.BACKUP / "brec0.bin").read_bytes()
        fwsc = (rf.FILES / "fwscf649.bin").read_bytes()
        image = rf.driver_image(fwsc, brec, LFI)
        self.assertEqual(image[:16].hex(" "), "00 00 00 00 00 00 a9 00 92 d1 00 00 00 00 00 00")
        self.assertEqual(image[16:], fwsc[16:])
        for bad in (b"\1" + fwsc[1:], fwsc[:-1]):
            self.assertRaises(rf.Stop, rf.driver_image, bad, brec, LFI)
        self.assertRaises(rf.Stop, rf.driver_image, fwsc, brec, LFI[:-512])

    def test_bad_image_is_refused(self):
        for at in (0x20, 0x210, 0x900000, len(LFI) - 512):
            bad = bytearray(LFI)
            bad[at] ^= 1
            self.assertRaises(rf.Stop, rf.check_lfi, bytes(bad))
        self.assertEqual(rf.check_same_layout(LFI, LFI), [])
        self.assertEqual(rf.check_same_layout(MOD, LFI), ["SETTING AP "])
        renamed = bytearray(MOD)        # valid sums, but not the original's list of files
        renamed[0x200] ^= 1
        struct.pack_into("<I", renamed, 0x10, rf.sum32(renamed[0x200:0x2000]))
        struct.pack_into("<H", renamed, 0x1FE, rf.sum16(renamed[:0x1FE]))
        self.assertRaises(rf.Stop, rf.check_same_layout, bytes(renamed), LFI)


if __name__ == "__main__":
    unittest.main()
