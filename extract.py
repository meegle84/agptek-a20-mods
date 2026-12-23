#!/usr/bin/env python3
"""Extract the stock AGPTEK A20 firmware: zip -> .fw -> SQLite -> files.

Usage: python3 extract.py [ZIP] [-o DIR]
Needs git, make, a C compiler and zlib (to build Rockbox's atjboottool once).
"""
import argparse
import hashlib
import sqlite3
import subprocess
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
ZIP = ROOT / "firmware" / "A20update(20170310).zip"
ZIP_SHA256 = "8663070749d5010ffea63ca09f9aa02752bc38abe8723fe076aa4d2f7713492d"
FW_SHA256 = "b76658f5a12f8bcdb8916ceea54fc3bafc5b5cbf74126a86d8ee72c2664733d7"
ROCKBOX_URL = "https://github.com/Rockbox/rockbox.git"
ROCKBOX_COMMIT = "3911cef8daaaa892918a0b77cdd4fff21671dba4"
TOOL_DIR = "utils/atj2137/atjboottool"


def check_sha256(data, expected, label):
    actual = hashlib.sha256(data).hexdigest()
    if actual != expected:
        raise ValueError(f"{label}: SHA-256 is {actual}, expected {expected}")


def read_fw(zip_path):
    """Return the .fw bytes. Its name in the zip is not valid UTF-8, so match the suffix."""
    check_sha256(Path(zip_path).read_bytes(), ZIP_SHA256, "zip")
    with zipfile.ZipFile(zip_path) as z:
        names = [n for n in z.namelist() if n.lower().endswith(".fw")]
        if len(names) != 1:
            raise ValueError(f"expected one .fw in the zip, found {len(names)}")
        data = z.read(names[0])
    check_sha256(data, FW_SHA256, ".fw")
    return data


def atjboottool():
    """Return the path of atjboottool, building the pinned Rockbox version if missing."""
    repo = ROOT / "vendor" / "rockbox"
    tool = repo / TOOL_DIR / "atjboottool"
    if not tool.exists():
        def git(*args):
            subprocess.run(["git", "-C", str(repo), *args], check=True)
        repo.mkdir(parents=True, exist_ok=True)
        git("init", "-q")
        git("sparse-checkout", "set", TOOL_DIR)
        git("fetch", "-q", "--depth", "1", "--filter=blob:none", ROCKBOX_URL, ROCKBOX_COMMIT)
        git("checkout", "-q", "FETCH_HEAD")
        subprocess.run(["make", "-s", "-C", str(tool.parent)], check=True)
    return tool


def decrypt(fw_path, db_path):
    """Decrypt a .fw into its SQLite database."""
    log = subprocess.run([atjboottool(), "-c", "--fwu-decrypt", "-o", db_path, fw_path],
                         capture_output=True, text=True, errors="replace")
    if log.returncode or db_path.read_bytes()[:16] != b"SQLite format 3\0":
        raise ValueError(f"decryption failed:\n{log.stdout}{log.stderr}")


def dump_files(db_path, out_dir):
    """Write every FileTable blob to out_dir and return {name: size}."""
    out_dir.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(f"{Path(db_path).resolve().as_uri()}?mode=ro&immutable=1", uri=True)
    try:
        written = {}
        for name, length, blob in db.execute("SELECT FileName, FileLength, File FROM FileTable"):
            if not name or name in (".", "..") or "/" in name or "\\" in name:
                raise ValueError(f"unsafe file name in firmware: {name!r}")
            # Case-insensitive: the default macOS file system would overwrite silently.
            if name.lower() in {n.lower() for n in written}:
                raise ValueError(f"duplicate file name in firmware: {name}")
            if blob is None or len(blob) != length:
                raise ValueError(f"{name}: size does not match FileLength {length}")
            (out_dir / name).write_bytes(blob)
            written[name] = length
        return written
    finally:
        db.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("zip", nargs="?", type=Path, default=ZIP)
    parser.add_argument("-o", "--out", type=Path, default=ROOT / "build")
    args = parser.parse_args()

    fw = read_fw(args.zip)
    args.out.mkdir(parents=True, exist_ok=True)
    fw_path, db_path = args.out / "A20.fw", args.out / "A20.sqlite"
    fw_path.write_bytes(fw)
    decrypt(fw_path, db_path)
    files = dump_files(db_path, args.out / "files")
    print(f"{len(files)} files in {args.out / 'files'}")


if __name__ == "__main__":
    main()
