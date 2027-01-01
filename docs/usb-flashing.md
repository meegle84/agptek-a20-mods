# Back up, flash and restore the A20 over USB

> **This can leave your player dead for good.** It is unofficial, it comes with no warranty, and it was tested on **one** AGPTEK A20 from **one** Mac. Read the whole page before you start. If you are not ready to lose the player, stop here.

Everything runs through ADFU, the USB recovery mode of the Actions chips. In that mode the player shows up on USB as `10d6:10d6` and its screen is black. Started normally it is `10d6:1101`, a USB disk.

## Is your player the same one?

All of this must be true. The scripts check most of it and stop if something differs, but check it yourself first:

- The model is AGPTEK **A20**, not A20S or any other.
- Settings > Information > Player information says **`170301-AG-A20-V1.2`**.
- The chip answers as **ATJ2127**.
- The flash memory is the Micron one with identifier **`2c 64 44 4b a9`**. Other A20 units may have another memory: a backup may work on them, but `restore_firmware.py` refuses to write.

## What protects the player

The player keeps two copies of its firmware. At every start the boot code checks both: if one is bad it rebuilds it from the other, and if both are bad the player does not start.

| Copy 1 | Copy 2 | At the next start |
|---|---|---|
| good | good | starts |
| good | bad | rebuilds copy 2 from copy 1 and starts |
| bad | good | rebuilds copy 1 from copy 2 and starts |
| bad | bad | does not start |

`restore_firmware.py` works in two stages, so that one good copy always remains:

1. **`copy2`** writes the new firmware to copy 2. The player still starts from copy 1, the old firmware.
2. **`copy1`** checks copy 2 and then breaks the end of copy 1 on purpose. At the next start the boot code rebuilds copy 1 from copy 2.

It compares every byte it writes with what it reads back, and it never writes the boot records (MBREC and BREC), because the recovery key depends on them. Only `restore_boot.py` writes them, and only on a player that has lost them.

Things that destroy the firmware, so do not try them by hand:

- **Loading the vendor's flash driver (`fwscf649.bin`) as it comes in the `.fw`.** Its header is empty, and it then erases 26 of the 28 firmware blocks *while it starts*, even if you only want to read. The script fills in the header and checks it in the player's memory before running it.
- **Writing `mbrec.bin` and `brec0.bin` of the backup with `write_flash`.** The driver adds the header to the sum of the BREC, and the one read from a player already has it: both copies would be written with a bad sum, and the player would not start.
- **The vendor's final step, `write_flash 0xff000000`.** It clears the settings and, if its own check fails, erases the boot blocks.
- **The vendor's order, copy 1 first.** From the first block to the last there is no good copy.

## 1. Prepare the Mac

Install the [prerequisites](../README.md#prerequisites) and extract the stock firmware with `python3 extract.py`. Then get actions_flash at the version that was audited, and build it:

```bash
git clone https://github.com/ilyakurdyukov/actions_flash vendor/actions_flash
```
```bash
git -C vendor/actions_flash checkout -q aad4d7cccf71affffb7d9b33e5b33bb6901f2167
```
```bash
CPATH="$(brew --prefix)/include" LIBRARY_PATH="$(brew --prefix)/lib" make -C vendor/actions_flash
```
```bash
make -C vendor/actions_flash/fwhelper
```

With Docker running, compile the small programs that run in the player's memory:

```bash
sh flash/build_payload.sh
```

Charge the battery, connect the player straight to the Mac without a hub, and check that it plays music normally.

## 2. Enter recovery mode

### From a player that works

With the player on and connected, find its disks with `diskutil list external`, taking care not to pick another disk of yours. They may be two: the internal memory and the card. Unmount **each of them**, with its own number instead of `N`:

```bash
diskutil unmountDisk diskN
```

Then ask the player to restart in recovery mode. macOS only lets an administrator do this:

```bash
sudo vendor/actions_flash/actions_dump --wait 5 --id 10d6:1101 adfu_reboot
```

Check it. From here on `sudo` is not needed. The answer must name `ATJ2127`:

```bash
vendor/actions_flash/actions_dump --wait 5 adfu_info
```

Always use a short `--wait`. Without it the tool waits for minutes and acts as soon as it sees a player.

### With the power button

This is the only way in when the firmware does not start, so **try it before you write anything**. It writes nothing. `restore_firmware.py` does not write without `--boot-key-tested`, which is your word that it worked on your player.

1. Connect the cable and eject the disks.
2. Hold the power button until the player turns off, and release it.
3. Wait 5 seconds with the screen black.
4. Hold the power button for about 3 seconds and release it. Held longer, the player leaves recovery mode again after 7 seconds.
5. The screen stays black. Check with `adfu_info`, as above.

The boot code looks at the button only for a few milliseconds, so this often takes several attempts: on the tested player it worked on some days and not on others. **If it never works on yours, do not flash it.**

### Leave recovery mode

Unplug the cable and hold the power button for 15 seconds, release it, and turn the player on.

## 3. Back up, before anything else

The other scripts need this backup and stop without it. In recovery mode:

```bash
python3 flash/backup_firmware.py
```

It takes about a minute, only reads, and restarts the player. Go on only if it ends like this:

```text
117 files in the player: 117 equal to the .fw, 0 not: []
checksum errors: none
both boot records equal: True
```

A line about a `damaged page` before that is not a problem: it was repaired from the other copy.

**Copy `build/backup/firmware/` to another disk.** It holds the boot records and the USB serial number of your own player. Do not publish it, and do not use the backup of somebody else.

Then look at the plan for writing the stock firmware. It does not use USB:

```bash
python3 flash/restore_firmware.py
```

If it says `STOP`, your player is different from the tested one: do not go on.

## 4. Flash

First build an image, as the [README](../README.md#3-build) explains. These steps call it `build/a20.bin`.

1. Run the boot code of your own player against the image, in an emulator. Every line must start with `ok`:
   ```bash
   python3 flash/boot_emulation/run.py build/a20.bin
   ```
2. See the plan. It prints one code for each stage, which depends on the image:
   ```bash
   python3 flash/restore_firmware.py --image build/a20.bin
   ```
3. Enter recovery mode and write copy 2, with the `COPY2-…` code. It takes about 2 minutes:
   ```bash
   caffeinate -i python3 flash/restore_firmware.py copy2 --image build/a20.bin --confirm CODE --boot-key-tested
   ```
4. The screen may stay black. Unplug the cable, hold the power button for 15 seconds, release it and turn the player on. It must start with the **old** firmware, play music and keep its settings. If it does not, do not go on.
5. Enter recovery mode again and do the second stage, with the `COPY1-…` code. After this the player no longer holds the old firmware:
   ```bash
   caffeinate -i python3 flash/restore_firmware.py copy1 --image build/a20.bin --confirm CODE --boot-key-tested
   ```
6. The first start rebuilds copy 1. Wait 5 minutes. If the screen is still black, unplug the cable, hold the power button for 15 seconds, release it, wait 5 seconds and connect the cable without pressing anything.
7. The player must start with the new firmware: Settings > Information > Player information says `170301-A20-MOD` and the version of these mods. To check it to the last byte, enter recovery mode once more and read it into another folder. The second command must print nothing:
   ```bash
   BACKUP_DIR=build/backup/after python3 flash/backup_firmware.py
   ```
   ```bash
   cmp build/backup/after/lfi.bin build/a20.bin
   ```

**Keep `build/a20.bin`.** The next time you write, the script needs to know what the player holds.

`flash/usb_watch.py` can wait for you: `python3 flash/usb_watch.py disk adfu -- COMMAND` runs the command once it has seen the player started and then in recovery mode.

### Replace one modified firmware with another

Add `--player` with the image that the player holds now, in the plan and in both stages:

```bash
python3 flash/restore_firmware.py --image build/new.bin --player build/a20.bin
```

## 5. Go back to the stock firmware

Leave out `--image`: the script then writes the firmware of your backup.

1. See the plan for `copy2`, and use its `COPY2-…` code:
   ```bash
   python3 flash/restore_firmware.py --player build/a20.bin
   ```
   ```bash
   caffeinate -i python3 flash/restore_firmware.py copy2 --player build/a20.bin --confirm CODE --boot-key-tested
   ```
2. Restart the player and enter recovery mode again, as in step 4 above.
3. See the plan again, now **without** `--player`, and use its `COPY1-…` code:
   ```bash
   python3 flash/restore_firmware.py
   ```
   ```bash
   caffeinate -i python3 flash/restore_firmware.py copy1 --confirm CODE --boot-key-tested
   ```

What was tested: writing the stock firmware over itself with both stages, and replacing one modified firmware with another several times, both on a real A20. Going from a modified firmware back to the stock one uses the same steps, but was only tested on a simulated player.

## If something fails

Do not repeat a stage and do not change a check to make it pass. Read `build/restore/log.txt` first.

- **`STOP` before "writing copy 2" or "breaking the last block":** no firmware was written. Restart the player.
- **`STOP` during `copy2`:** copy 1 was not touched. Restart: the player starts from it and rebuilds copy 2.
- **`STOP` during `copy1`:** do not restart yet. Copy 2 was checked just before writing, so a restart should rebuild copy 1. If the failed check is "copy 2 after writing", keep the player connected and in recovery mode, and find out why first.
- **The player does not answer:** unplug it and hold the power button for 15 seconds. If that does nothing, wait until the battery runs out. Both stages were designed to survive a power cut, and were tested with one in the emulator.
- **The player does not start:** enter recovery mode with the power button and read what it holds, with `BACKUP_DIR=build/backup/failed python3 flash/backup_firmware.py`. If both copies are bad, `restore_firmware.py` stops, because it wants a good one: it would have to be adapted.
- **The boot records are lost:** `restore_boot.py` writes them again, but **it was never tried on a real player**, only on a simulated one and by running the code of the driver and of the MBREC in an emulator. Use it only if the player is already dead; it refuses to write while one good boot remains. It needs the backup of this same player.
  1. Connect the cable. According to its code, the chip's ROM enters recovery mode by itself when it finds no boot. Check with `adfu_info`, as in step 2.
  2. Run the emulator and see the plan. Neither uses USB:
     ```bash
     python3 flash/boot_emulation/run.py
     ```
     ```bash
     python3 flash/restore_boot.py
     ```
  3. Write both records, with the `BOOT-…` code of the plan:
     ```bash
     caffeinate -i python3 flash/restore_boot.py --confirm CODE
     ```
  4. If it stops after "writing the BREC", leave the player connected and do not restart it. If the cable was cut, the chip should enter recovery mode by itself again: repeat step 3.
  5. If it says that the records were read back, restart the player. The firmware was not written: if it is lost too, the player still does not start, and you have to enter recovery mode with the power button.
