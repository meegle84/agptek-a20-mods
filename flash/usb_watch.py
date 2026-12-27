#!/usr/bin/env python3
"""Wait until the player goes through the given USB states, in order, then run a command.

Usage: python3 flash/usb_watch.py STATE [STATE ...] [-- COMMAND ...]
States: off (not on USB), disk (started, 10d6:1101), adfu (recovery, 10d6:10d6).
"disk adfu" proves that the player started after the last step: a hung player stays in adfu and never matches.
"""
import re
import subprocess
import sys
import time

LIMIT = 45 * 60
STATES = {"off", "disk", "adfu"}


def read_state():
    text = subprocess.run(["ioreg", "-p", "IOUSB", "-w0", "-l"], capture_output=True, text=True, check=True).stdout
    return parse(text)


def parse(text):
    for device in re.split(r"\+-o ", text):
        ids = dict(re.findall(r'"(idVendor|idProduct)" = (\d+)', device))
        if ids.get("idVendor") == str(0x10D6):
            return {0x1101: "disk", 0x10D6: "adfu"}.get(int(ids.get("idProduct", 0)), "other")
    return "off"


def wait_for(states, read=read_state, sleep=time.sleep, limit=LIMIT):
    """A state counts when two readings in a row, 2 s apart, agree."""
    pending, last, waited = list(states), None, 0
    while pending:
        now = read()
        if now == last == pending[0]:
            print(f"seen: {pending.pop(0)}", flush=True)
        last = now
        if pending:
            if waited >= limit:
                return False
            sleep(2)
            waited += 2
    return True


def main():
    args = sys.argv[1:]
    cut = args.index("--") if "--" in args else len(args)
    states, command = args[:cut], args[cut + 1:]
    if not states or not set(states) <= STATES:
        sys.exit(__doc__)
    if not wait_for(states):
        sys.exit(f"STOP: {LIMIT // 60} min without seeing {' -> '.join(states)}; nothing was run")
    if command:
        sys.exit(subprocess.run(command).returncode)


if __name__ == "__main__":
    main()
