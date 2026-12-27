"""The MIPS compiler of the player's chip, in a container that also has the emulator of the tests."""
import io
import struct
import subprocess
import tarfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
IMAGE = "agptek-a20-mips16"


def tar(files):
    """Containers may not see the repository, so files go in through stdin."""
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w") as archive:
        for name, data in files.items():
            info = tarfile.TarInfo(name)
            info.size = len(data)
            archive.addfile(info, io.BytesIO(data))
    return out.getvalue()


def build_image():
    subprocess.run(["docker", "build", "-q", "-t", IMAGE, "-"], check=True, stdout=subprocess.DEVNULL,
                   input=(HERE / "Dockerfile").read_bytes())


def jal(target):
    """MIPS16 jal to MIPS16 code at target."""
    if target & 3:
        raise ValueError(f"jal target {target:#x} is not aligned")
    t = (target & 0x0FFFFFFF) >> 2
    return struct.pack("<HH", 0x1800 | (t >> 16 & 0x1F) << 5 | t >> 21, t & 0xFFFF)
