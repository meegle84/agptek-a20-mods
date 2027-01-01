# AGPTEK A20 firmware

Patches for the stock firmware of the AGPTEK A20 MP3 player, built on a Mac and written over USB:

- **Whole-card shuffle.** Shuffle in folder view goes through every folder of the card. Tested with 55,958 songs on a 512 GB card.
- **A simpler main menu**: music, radio, folders, settings, tools and games.
- **Five games**, with saved games and records: Blocks, Snake, 2048, Pusher and Breaker.

![The main menu](docs/menu.png)

![The menu of games and the games](docs/games.png)

*Above, the main menu as `menu.py` draws it. Below, the games on the 128x160 screen, from the simulator that the tests use.*

## Why

This project was born from one need: **shuffling music across folders, beyond the limits of the stock firmware.** The stock player shuffles inside one folder before it moves on to the next, and the lists that do mix everything index only 4,000 songs. A big card holds many more, and most of them never came up.

It turned out that the firmware can be modified: it has checksums, but no signature. And once that was possible, why not add a few games to pass the time while listening to music?

> [!WARNING]
> **This can brick your player.** It is an unofficial hobby project, not related to AGPTEK or Actions Semiconductor, and it comes with no warranty. It has been tested on **one** A20, from **one** Mac. If you are not ready to lose the player, do not flash it.

## Is it for your player?

| | |
|---|---|
| Model | AGPTEK **A20** (not A20S) |
| Firmware version | **`170301-AG-A20-V1.2`**, in Settings > Information > Player information |
| Chip | Actions ATJ2127 |
| Flash memory | Micron, identifier `2c 64 44 4b a9`. The flashing script refuses any other |

Any other model or version needs its own patches: every address in this project belongs to that firmware.
The scripts check SHA-256 sums and stop if a file is not the expected one.

## Prerequisites

- A Mac. Only macOS 15 on Apple Silicon has been tested. Building may work on Linux.
- git, make and a C compiler: `xcode-select --install`
- Python 3.11 or later, with no extra packages. The one that comes with macOS is older.
- Docker, or Colima with the Docker client. It runs the MIPS compiler and the emulator.
- libusb, only to flash. The flashing steps are written for macOS.

With [Homebrew](https://brew.sh):

```bash
brew install python colima docker libusb
```
```bash
colima start
```

The container image, about 900 MB, is built on first use and needs Internet, as do the downloads below. The repository with everything built takes about 300 MB more.

## From the download to the player

Neither the vendor's firmware nor third-party tools without a licence are in this repository. You download them yourself, into folders that git ignores.

### 1. Download and extract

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

### 2. Back up your player

Follow sections 1 to 3 of the [USB guide](docs/usb-flashing.md). **This is not optional:** the image is built for the player that the backup comes from, and the scripts stop without one.

### 3. Build

Compile the shuffle and the games, and draw the new menu:

```bash
python3 shuffle/build.py
```
```bash
python3 games/build_games.py
```
```bash
python3 menu.py --games
```

Put them in an image:

```bash
python3 flash/build_image.py -o build/a20.bin mengine.ap=build/mengine.ap ebook.ap=build/ebook.ap config.bin=build/config.bin mainmenu.AP=build/mainmenu.AP MainMenu.sty=build/MainMenu.sty
```

It must answer that these files change: `CONFIG BIN`, `MAINMENUSTY`, `MAINMENUAP`, `MENGINE AP`, `SETTING AP` and `EBOOK AP`. Before that, it checks that the stock image it builds is the one read from your player.

To change less, leave files out:

- **Only the shuffle:** `mengine.ap`.
- **The menu without tools or games:** run `python3 menu.py` without `--games` and leave out `ebook.ap`. The player keeps the old list of icons with its settings, so after flashing it should need Settings > Factory settings. That step comes from reading the code and has not been tried.

`SETTING AP` carries the version, `VERSION` in `flash/build_image.py`. After flashing, Settings > Information > Player information says `170301-A20-MOD` and that version, instead of `170301-AG-A20-V1.2`.

### 4. Flash

Follow section 4 of the [USB guide](docs/usb-flashing.md). It writes one of the two copies of the firmware at a time, so that a good one always remains.

### 5. Go back to the stock firmware

Section 5 of the [USB guide](docs/usb-flashing.md) writes your backup again. The new firmware does not get in the way: recovery mode does not depend on it.

## Use

### Shuffle

Turn shuffle on and play from the folder view. Every song comes from a different folder until all folders have played, and no song repeats until its folder runs out. The library lists (all songs, artists, albums) keep the stock shuffle.

The first shuffled song writes `SHUFFLE.IDX` (1.4 MB) to the root of the card, with the place of up to 16,380 folders. With 5,255 folders that takes about 35 seconds; later song changes are almost immediate, instead of 14 seconds without the index. The player makes the index again if a folder is gone, but it cannot notice new ones: **delete `SHUFFLE.IDX` after copying music.** If the file cannot be written, every song change walks the card.

### Games

- **Blocks:** left and right move the piece, up turns it, down lowers it and the centre key drops it where the grey shadow is.
- **Snake:** the four arrows turn it. It goes faster as it eats, and dies at the edges of the screen.
- **2048:** the arrows slide the tiles.
- **Pusher:** push every box to a goal, in 20 levels made for this game. The centre key takes a move back; held down, it starts the level again.
- **Breaker:** left and right move the paddle while they are down, and the centre key serves.

The back key pauses a game: press it again to leave, or any other game key to go on. A game is saved when you leave, and it also pauses when the screen saver starts. Opening a text file from the folders should open the games too, because they took the place of the e-book reader.
The menu shows the record of each game: its best score or, in Pusher, the highest level solved.

## How it works

- **The chip.** The ATJ2127 runs MIPS16e code, a compact form of MIPS with 16-bit instructions. Programs cannot be installed on it: the firmware is a set of files such as `mengine.ap` (the music engine) or `tools.ap`, and all of this works by changing bytes inside them.
- **The room.** The player has very little memory, so an application is cut into banks of up to 2 KB and only the bank in use is loaded. New code must fit in a bank, cannot keep variables of its own and must not read data from another bank. The shuffle goes in two almost empty banks of `mengine.ap`.
  The games are a copy of `tools.ap` with its menu replaced, in six banks. That copy takes the place of `ebook.ap`, so the tools stay.
  Then a few calls in the stock code are pointed at the new functions. No file changes its size.
- **Finding the functions.** An SDK for a sister chip is on the Internet with compiled object files. `match_object.py` looks for the code of those files in the player's binaries, which gives the address of each function. Only addresses are used here, not SDK code.
- **Compiling.** GCC for MIPS runs in a container (`toolchain/Dockerfile`), without network access, and gets the sources through its standard input.
- **Testing.** The C code runs first on the Mac against a fake player. Then the same MIPS16e code that goes into the player runs in QEMU and must give the same results.
  `flash/boot_emulation/` runs the player's own boot code on an image before it is flashed.
- **The checks of the player.** The firmware has checksums but no signature. `lfi.py` builds the flash image (LFI) from the files and computes the sums again.

## Room for more applications

The games took the place of the e-book reader, the least useful application on such a small screen. The menu only hides the pictures, video and recorder applications: **their code is still in the firmware, untouched.**

Deleting them would gain nothing: the firmware image always has the same size, and an application that is not open takes no memory. Left where they are, they can come back to the menu, or give their place to something new:

- **Replace a hidden application, at the same size**, as the games do with `ebook.ap`. This works on a real player. `video.ap`, `picture.ap` and `record.ap` take about 180 KB each. The player opens an application by its file name, and it must also say its own number when it starts: see `APP_ID` in `games/build_games.py`.
- **Make an application bigger and a hidden one smaller by the same amount.** The boot code accepts such an image in the emulator, but it has never run on a player, and `restore_firmware.py` refuses it on purpose for now.

What limits a new application is not the storage but the memory: 2 KB of code at a time, and no variables of its own. To add a game, give it a bank in `games/build_games.py` and an entry in `games/common.c`.
Those six banks are taken now, so another game needs one of the two ways above.

## Other tools

- `python3 sty.py build/files/*.sty` writes one page per file, `build/sty/<name>/index.html`, with every picture and the texts in all languages.
- `python3 match_object.py vendor/us212a-sdk/psp_rel/lib/lib_enhanced/eh_fsel_shuffle.o build/files/*.ap` prints where each function of an SDK object file sits in the player's binaries. The US212A SDK has no declared licence, so it is not included or linked here. You do not need it to build; the example expects it in `vendor/us212a-sdk/`.
- `python3 lfi.py` writes `build/lfi.bin`, the stock flash image. It equals the one read from a real A20, except for the USB serial number and the header checksum that covers it.
- `python3 patch.py -o build/patched.fw music.ap=build/music.ap` replaces files inside the stock `.fw`, for the vendor's Windows tool. Whether that tool and the player accept the result is untested; this project flashes over USB instead.

## Test

```bash
python3 -m unittest discover -s tests
```

Tests that need something you do not have, such as the stock firmware, Docker, the SDK or a backup of a player, are skipped.
None of them uses USB.

## Versions

The first number grows with a new kind of thing in the player, and the second one with each addition to it. The versions before 1.0 are the tools that made it possible.

| Version | What it adds |
|---|---|
| 2.5 | Main menu with its own icons, background and title, without the ones of the manufacturer |
| 2.4 | Breaker |
| 2.3 | Pusher |
| 2.2 | 2048 |
| 2.1 | Snake |
| 2.0 | Menu of games with records, with Blocks, in the place of the e-book reader |
| 1.2 | Simplified main menu |
| 1.1 | Index of folders, for almost immediate song changes |
| **1.0** | **Whole-card shuffle across folders** |
| 0.4 | USB backup, flash and restore |
| 0.3 | Flash image builder |
| 0.2 | Viewer of pictures and texts, and search of SDK functions |
| 0.1 | Extraction and patching of the stock firmware |

## Licences and credits

- The code of this project is under the [MIT licence](LICENSE).
- The key permutation and the folder walk of `shuffle/folder_shuffle.c` are adapted from the [MECHEN M30 firmware project](https://github.com/averagenative/mechen-m30-firmware), under the MIT licence in `shuffle/LICENSE.mechen-m30`.
- [actions_flash](https://github.com/ilyakurdyukov/actions_flash) talks to the recovery mode, and [Rockbox](https://www.rockbox.org)'s `atjboottool` decrypts the firmware. Both are downloaded, not included.
- The stock firmware belongs to its owners. Do not publish patched images or files from `build/`: they contain it.
- Product names and trademarks belong to their owners and are used only to say what this is for.
