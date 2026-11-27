#!/usr/bin/env python3
# Blank the backlight after idle; wake on touch and SWALLOW the wake-tap so it
# doesn't reach the dashboard. System keeps running (touch stays live) -> avoids
# this device's DPMS/touch-wake bug.
import os, time, select, fcntl, re

BL      = "/sys/class/backlight/backlight/bl_power"   # 0=on 1=off
TIMEOUT = int(os.environ.get("TOUCHWAKE_TIMEOUT", "300"))  # seconds idle -> off
SWALLOW = float(os.environ.get("TOUCHWAKE_SWALLOW", "0.6"))  # grab window after wake
EVIOCGRAB = 0x40044590

def find_touch():
    try:
        blocks = open("/proc/bus/input/devices").read().split("\n\n")
    except OSError:
        return "/dev/input/event1"
    for b in blocks:
        n = re.search(r'N: Name="([^"]*)"', b)
        h = re.search(r'Handlers=.*?(event\d+)', b)
        if n and h and any(k in n.group(1).lower()
                           for k in ("ft5x06","touch","himax","goodix","atmel","edt")):
            return "/dev/input/" + h.group(1)
    return "/dev/input/event1"

def bl(on):
    try: open(BL,"w").write("0" if on else "1")
    except OSError: pass

def drain(fd):
    try:
        while os.read(fd, 1536): pass
    except (BlockingIOError, OSError): pass

def main():
    fd = os.open(find_touch(), os.O_RDONLY | os.O_NONBLOCK)
    on, grabbed, last = True, False, time.time()
    bl(True)
    while True:
        r,_,_ = select.select([fd], [], [], 1.0)
        now = time.time()
        if r:
            drain(fd)
            if not on:                       # wake
                bl(True); on = True
                t = time.time()
                while time.time() - t < SWALLOW:   # swallow the tap
                    rr,_,_ = select.select([fd], [], [], 0.1)
                    if rr: drain(fd)
                if grabbed:
                    try: fcntl.ioctl(fd, EVIOCGRAB, 0)
                    except OSError: pass
                    grabbed = False
            last = now
        elif on and now - last > TIMEOUT:    # idle -> blank + grab
            try: fcntl.ioctl(fd, EVIOCGRAB, 1); grabbed = True
            except OSError: grabbed = False
            bl(False); on = False

if __name__ == "__main__":
    main()
