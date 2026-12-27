import contextlib
import io
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

FLASH = Path(__file__).resolve().parent.parent / "flash"
sys.path.insert(0, str(FLASH))
import build_image
import restore_firmware as rf
import usb_watch


class BackupFirst(unittest.TestCase):
    def test_nothing_works_without_a_backup(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(rf, "BACKUP", Path(tmp)), \
                mock.patch.object(rf, "OUT", Path(tmp) / "out"), mock.patch.object(subprocess, "run") as run:
            out = Path(tmp) / "image.bin"
            with mock.patch.object(sys, "argv", ["build_image.py", "-o", str(out), "a=b"]):
                self.assertRaisesRegex(rf.Stop, "make a backup", build_image.main)
            for stage in ([], ["copy2", "--confirm", "X", "--boot-key-tested"], ["copy1", "--confirm", "X", "--boot-key-tested"]):
                with mock.patch.object(sys, "argv", ["restore_firmware.py", *stage]):
                    self.assertRaisesRegex(SystemExit, "make a backup", rf.main)
            run.assert_not_called()
            self.assertFalse(out.exists())


class Version(unittest.TestCase):
    def test_label(self):
        old = b"\0\1" + build_image.STOCK_LABEL + b"\0\2"
        new = build_image.label(old)
        self.assertEqual((len(new), new[:2], new[-2:]), (len(old), old[:2], old[-2:]))
        self.assertIn(b"170301-A20-MOD" + build_image.VERSION.encode() + b"\0", new)
        for bad in (new, old + old, b""):
            self.assertRaises(rf.Stop, build_image.label, bad)
        with mock.patch.object(build_image, "VERSION", "10.10"):
            self.assertRaises(rf.Stop, build_image.label, old)


class Watch(unittest.TestCase):
    def test_parse(self):
        def device(vendor, product):
            return f'+-o Device@1 <class IOUSBHostDevice>\n  "idProduct" = {product}\n  "idVendor" = {vendor}\n'
        other = device(1452, 0x10D6)
        self.assertEqual(usb_watch.parse(other), "off")
        self.assertEqual(usb_watch.parse(other + device(0x10D6, 0x1101)), "disk")
        self.assertEqual(usb_watch.parse(device(0x10D6, 0x10D6) + other), "adfu")

    def watch(self, seen, *states, limit=100):
        seen = iter(seen)
        with contextlib.redirect_stdout(io.StringIO()):
            return usb_watch.wait_for(states, read=lambda: next(seen, "off"), sleep=lambda _: None, limit=limit)

    def test_states_in_order(self):
        self.assertTrue(self.watch(["adfu", "adfu", "disk", "disk", "off", "adfu", "adfu"], "disk", "adfu"))
        self.assertFalse(self.watch(["adfu"] * 60, "disk", "adfu"))         # a player that hangs after a stage
        self.assertFalse(self.watch(["disk", "off"] * 60, "disk"))          # never two readings in a row


if __name__ == "__main__":
    unittest.main()
