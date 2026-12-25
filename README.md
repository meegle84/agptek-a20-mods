# AGPTEK A20 firmware

Patches for the stock firmware of the AGPTEK A20 MP3 player. **Work in progress: nothing to flash yet.**

## Why

This project was born from one need: **shuffling music across folders, beyond the limits of the stock firmware.** The stock player shuffles inside one folder before it moves on to the next, and the lists that do mix everything index only 4,000 songs. A big card holds many more, and most of them never came up.

> [!WARNING]
> **This can brick your player.** It is an unofficial hobby project, not related to AGPTEK or Actions Semiconductor, and it comes with no warranty. It has been tested on **one** A20, from **one** Mac. If you are not ready to lose the player, do not flash it.

## Is it for your player?

| | |
|---|---|
| Model | AGPTEK **A20** (not A20S) |
| Firmware version | **`170301-AG-A20-V1.2`**, in Settings > Information > Player information |
| Chip | Actions ATJ2127 |

Any other model or version needs its own patches: every address in this project belongs to that firmware.
The scripts check SHA-256 sums and stop if a file is not the expected one.

## Prerequisites

- A Mac. Only macOS 15 on Apple Silicon has been tested. Building may work on Linux.
- git, make and a C compiler: `xcode-select --install`
- Python 3.11 or later, with no extra packages. The one that comes with macOS is older.

With [Homebrew](https://brew.sh): `brew install python`.

## Download and extract

Neither the vendor's firmware nor third-party tools without a licence are in this repository. You download them yourself, into folders that git ignores.

```bash
git clone https://github.com/meegle84/agptek-a20-mods.git
```
```bash
cd agptek-a20-mods
```

Run every command from this folder. Download the vendor's [`A20update(20170310).zip`](https://images.agptek.us/image/A20update(20170310).zip) (58 MB) and leave it, without unpacking it, in a new folder called `firmware`:

```bash
curl --create-dirs -o "firmware/A20update(20170310).zip" "https://images.agptek.us/image/A20update(20170310).zip"
```
```bash
python3 extract.py
```

The script checks the SHA-256 of the zip and the `.fw`, builds Rockbox's `atjboottool` at a pinned commit in `vendor/`, decrypts the firmware to `build/A20.sqlite` and writes its 147 files to `build/files/`.

## Tools

- `python3 sty.py build/files/*.sty` writes one page per file, `build/sty/<name>/index.html`, with every picture and the texts in all languages.
- `python3 match_object.py vendor/us212a-sdk/psp_rel/lib/lib_enhanced/eh_fsel_shuffle.o build/files/*.ap` prints where each function of an SDK object file sits in the player's binaries. The US212A SDK has no declared licence, so it is not included or linked here. You do not need it to build; the example expects it in `vendor/us212a-sdk/`.
- `python3 lfi.py` writes `build/lfi.bin`, the stock flash image. It equals the one read from a real A20, except for the USB serial number and the header checksum that covers it.
- `python3 patch.py -o build/patched.fw music.ap=build/music.ap` replaces files inside the stock `.fw`, for the vendor's Windows tool. Each file must keep its size. Whether that tool and the player accept the result is untested.

## Test

```bash
python3 -m unittest discover -s tests
```

Tests that need something you do not have, such as the stock firmware, Docker, the SDK or a backup of a player, are skipped.

## Versions

The first number grows with a new kind of thing in the player, and the second one with each addition to it. The versions before 1.0 are the tools that made it possible.

| Version | What it adds |
|---|---|
| 0.3 | Flash image builder |
| 0.2 | Viewer of pictures and texts, and search of SDK functions |
| 0.1 | Extraction and patching of the stock firmware |

## Licences and credits

- The code of this project is under the [MIT licence](LICENSE).
- [Rockbox](https://www.rockbox.org)'s `atjboottool` decrypts the firmware. It is downloaded, not included.
- The stock firmware belongs to its owners. Do not publish patched images or files from `build/`: they contain it.
- Product names and trademarks belong to their owners and are used only to say what this is for.
