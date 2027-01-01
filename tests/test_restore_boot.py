#!/usr/bin/env python3
"""Run flash/restore_boot.py against fake_player.py. flash/boot_emulation/run.py checks the same records on real code."""
import os
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
FLASH = HERE.parent / "flash"
sys.path.insert(0, str(FLASH))
import restore_boot as rb
import restore_firmware as rf

if not all((rf.BACKUP / n).exists() for n in ("lfi.bin", "mbrec.bin", "brec0.bin")) or not (rf.FILES / "fwscf649.bin").exists():
    raise unittest.SkipTest("no copy read from a player")
MBREC, BREC = ((rf.BACKUP / n).read_bytes() for n in ("mbrec.bin", "brec0.bin"))
LOST = {"mbrec.bin": bytes(0x400), "brec0.bin": bytes(len(BREC)), "brec1.bin": bytes(len(BREC))}
YES = ["--confirm", rb.code({"mbrec": rf.pages(MBREC), "brec": rb.brec_to_send(BREC)})]


class Result:
    pass


def run(args=YES, lost=(), fault="", again=False):
    """One run on a player without the records in lost; with again, a second one after the fault."""
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        (tmp / "space.bin").write_bytes(b"\xff" * (2 * rf.MIRROR * 512))
        (tmp / "state.json").write_text("{}")
        (tmp / "calls.txt").write_text("")
        for name in lost:
            (tmp / name).write_bytes(LOST[name])
        env = {**os.environ, "ACTIONS_DUMP": str(HERE / "fake_player.py"), "RESTORE_DIR": str(tmp / "out"),
               "FAKE_DIR": str(tmp), "FAKE_FAULT": fault}
        command = [sys.executable, str(FLASH / "restore_boot.py"), *args]
        p = subprocess.run(command, env=env, capture_output=True, text=True)
        if again:
            p = subprocess.run(command, env={**env, "FAKE_FAULT": ""}, capture_output=True, text=True)
        r = Result()
        r.status, r.out, r.err, r.calls = p.returncode, p.stdout, p.stderr, (tmp / "calls.txt").read_text()
        r.records = [(tmp / n).read_bytes() if (tmp / n).exists() else None for n in LOST]
        return r


BRECS = ("brec0.bin", "brec1.bin")
RUNS = {
    "plan": dict(args=[]),
    "wrong code": dict(args=["--confirm", "BOOT-00000000"], lost=LOST),
    "healthy": dict(),
    "one BREC lost": dict(lost=["brec0.bin"]),
    "all lost": dict(lost=LOST),
    "MBREC lost": dict(lost=["mbrec.bin"]),
    "both BREC lost": dict(lost=BRECS),
    **{f"fault {f}": dict(lost=LOST, fault=f) for f in
       ("unplugged", "chip", "usb", "nand", "bad ram", "status", "layout", "bad block", "cut brec", "cut mbrec", "bad write")},
    "after cut brec": dict(lost=LOST, fault="cut brec", again=True),
    "after cut mbrec": dict(lost=LOST, fault="cut mbrec", again=True),
    "after cut brec, old MBREC": dict(lost=BRECS, fault="cut brec", again=True),
}


class Boot(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with ThreadPoolExecutor(4) as pool:
            cls.r = dict(zip(RUNS, pool.map(lambda k: run(**RUNS[k]), RUNS)))

    def test_usb_is_not_used_without_the_code(self):
        self.assertEqual(self.r["plan"].status, 0, self.r["plan"].err)
        self.assertIn(YES[1], self.r["plan"].out)
        self.assertNotEqual(self.r["wrong code"].status, 0)
        for name in ("plan", "wrong code"):
            self.assertEqual(self.r[name].calls, "", name)

    def test_lost_boot_is_written_as_it_was(self):
        for name in ("all lost", "MBREC lost", "both BREC lost", "after cut brec", "after cut mbrec", "after cut brec, old MBREC"):
            r = self.r[name]
            self.assertEqual(r.status, 0, name + r.err)
            self.assertTrue(r.records == [MBREC, BREC, BREC], name)
            self.assertTrue(r.calls.rstrip().endswith("reset"), name)
        calls = self.r["all lost"].calls
        self.assertEqual(calls.count("write_flash"), 2)
        self.assertLess(calls.index("write_flash 0x46000000 "), calls.index("write_flash 0x40000000 "))

    def test_a_boot_that_works_is_never_written(self):
        for name in ("healthy", "one BREC lost"):
            self.assertIn("a boot that works", self.r[name].err, name)
            self.assertNotIn("write_flash", self.r[name].calls, name)
            self.assertNotIn("0xbfc1e200", self.r[name].calls, name)        # not even the driver is started

    def test_stops_before_writing(self):
        for name in ("unplugged", "chip", "usb", "nand", "bad ram", "status", "layout", "bad block"):
            r = self.r[f"fault {name}"]
            self.assertIn("STOP", r.err, name)
            self.assertNotEqual(r.status, 0, name)
            self.assertNotIn("write_flash", r.calls, name)
            self.assertNotIn("reset", r.calls, name)

    def test_failed_write_does_not_restart(self):
        for name in ("cut brec", "cut mbrec", "bad write"):
            r = self.r[f"fault {name}"]
            self.assertIn("STOP", r.err, name)
            self.assertNotIn("reset", r.calls, name)

    def test_bad_backup_is_refused(self):
        rb.check_records(MBREC, BREC)
        flip = lambda data, at: data[:at] + bytes([data[at] ^ 1]) + data[at + 1:]
        for mbrec, brec in ((flip(MBREC, 0x100), BREC), (MBREC[:-2], BREC), (MBREC, flip(BREC, 0x300)), (MBREC, BREC[:-512]),
                            (MBREC, flip(BREC, 2)), (MBREC, rb.brec_to_send(BREC)[:len(BREC)])):
            self.assertRaises(rf.Stop, rb.check_records, mbrec, brec)


if __name__ == "__main__":
    unittest.main()
