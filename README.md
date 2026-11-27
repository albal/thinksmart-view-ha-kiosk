# ThinkSmart View → Home Assistant kiosk (postmarketOS)

Turn a **Lenovo ThinkSmart View (CD‑18781Y)** — the Microsoft Teams / Zoom desk
appliance — into a clean **Home Assistant wall panel** running **postmarketOS**
with a Chromium kiosk, auto‑login, NTP‑corrected clock, and touch‑to‑wake.

It boots cold and unattended straight into your HA dashboard. No Android, no
ancient WebView.

![status](https://img.shields.io/badge/status-working-brightgreen)

---

## Why postmarketOS (and not Android)?

The CD‑18781Y ships Android 8.1 with **WebView Chrome 61 (2017)**, which the
modern Home Assistant frontend refuses to run. You can root it (Magisk via EDL),
but getting a *modern* system WebView requires a **Runtime Resource Overlay** of
`config_webview_packages` in `framework-res`, and on this device that overlay
**crashes `system_server` into a boot loop** (`OverlayManagerService … State 6
is not a valid state`). Every path to a modern WebView dead‑ends there.

**postmarketOS sidesteps all of it**: it runs real desktop **Chromium** in a
Wayland kiosk (`cage`), GPU‑accelerated, no system‑WebView games. The device is
[supported as a generic `qcom-msm8953` port](https://wiki.postmarketos.org/wiki/Lenovo_ThinkSmart_View_(lenovo-cd-18781y)).

### Hardware status on pmOS
Screen ✅ · Touch ✅ · Wi‑Fi ✅ · 3D accel ✅ (freedreno) · Audio ⚠️ partial ·
Camera ❌ · ambient‑light/proximity ❌ · **no RTC battery** (boots at 1970).

---

## The result

- Cold power‑on → pmOS → **Chromium kiosk** at your HA dashboard, auto‑logged‑in
  via **trusted_networks**, kiosk‑mode (no header/sidebar).
- **Clock** auto‑corrected via NTP (the launcher also waits for a sane clock and
  can fall back to HA's own `Date` header — see `scripts/kiosk-launch.sh`).
- **Touch‑to‑wake**: backlight blanks after idle; a tap wakes it and the wake‑tap
  is *swallowed* so it doesn't hit the dashboard (`scripts/touchwake.py`).

---

## The build, end to end

You need a Linux box with: `docker` (for pmbootstrap), `android-tools`
(`fastboot`), Python 3, and [bkerler's **edl**](https://github.com/bkerler/edl).

### 1. Bootloader facts you must know
- Bootloader is **locked** and **cannot be usefully unlocked** (`fastboot oem
  unlock-go` leaves it only booting EDL/fastboot; the Teams firmware also
  disables the "tap build number" developer toggle, so OEM‑unlock can't be
  enabled from Android either).
- The locked bootloader **boots AVB1‑signed images**, and it does **not** verify
  the boot image beyond that — so **lk2nd** (a signed secondary bootloader) runs
  fine, and from lk2nd you get fastboot.
- **EDL mode:** hold **Volume Up + Volume Down** while powering on.
  **lk2nd fastboot:** hold **Volume Down only** while powering on.

### 2. Build the pmOS image (pmbootstrap, in Docker)
pmbootstrap needs root; a privileged container avoids touching the host's sudo.
Key gotchas: bind‑mount `/dev` (so loop‑partition nodes appear — else you get
`File did not appear: /dev/loopNpM`), and pmaports lives at
`~/.local/var/pmbootstrap/cache_git/pmaports` regardless of `-w` (symlink it).

```
pmbootstrap init           # device: qcom-msm8953 ; UI: cage
pmbootstrap install --add chromium --password <pw>
```

Then **inject the kiosk + Wi‑Fi config into the rootfs image** before flashing
(mount the ext4 root partition of `qcom-msm8953.img` and drop files in). See
`config/` for what to place where, and **enable NetworkManager** in the default
runlevel (the cage image ships it *disabled*; only `wpa_supplicant` is on):
```
ln -sfn /etc/init.d/networkmanager /etc/runlevels/default/networkmanager
rm -f /etc/runlevels/default/wpa_supplicant
```

### 3. Patch & build lk2nd to allow flashing
lk2nd's fastboot is **locked** (`unlocked: no`) and won't unlock on this device
("oem unlock is not allowed"; no `frp` partition; the `devinfo` `is_unlocked`
byte is ignored). So patch lk2nd to skip the flash/erase lock and rebuild:

```
# add patches/0002-lk2nd-allow-fastboot-flashing.patch to the lk2nd aport,
# bump pkgrel, then:
pmbootstrap checksum lk2nd
pmbootstrap build lk2nd --force      # produces lk2nd-msm8953-signed
```
The patch flips the two `device.is_unlocked` guards in
`app/aboot/aboot.c` (cmd_flash, cmd_erase) to `if (0 && …)`.

### 4. Flash via EDL
Enter EDL (both volume keys + power). The firehose loader
(`prog_emmc_firehose_8953_ddr.mbn`, from the stock firmware or bkerler's loader
collection) is required.

```
edl w boot lk2nd-msm8953-signed.img          # the PATCHED signed lk2nd
```
> **Don't** try to write `userdata` over EDL — the firmware firehose loader
> **crashes on userdata writes** on this device. Use fastboot (next step).

> If `edl` hangs/goes slow: the host `qcserial` kernel driver grabs the 9008
> device and fights it — `config/51-edl.rules` + blacklisting `qcserial` fixes
> that. A **failing USB cable** causes the same symptoms; swap it.

### 5. Flash the rootfs over lk2nd fastboot (the flaky‑USB part)
Boot lk2nd fastboot (**Volume Down** + power). Flashing `userdata` with plain
`fastboot` fails with intermittent `urb Protocol error` (USB signal integrity
through the tablet's hub chain). Use the per‑slice flasher:

```
scripts/sparseflash.py qcom-msm8953.img --part userdata --slice-mib 4
```
It splits the image into 4 MiB sparse slices (skipping empty regions) and flashes
each independently with retries. Then boot the OS:
```
fastboot continue
```
(Subsequent normal power‑ons boot pmOS automatically — no `continue` needed.)

### 6. First boot & config
- Configure **NTP** (`config/chrony.conf.example`) — no RTC battery means the
  clock starts at 1970, which breaks TLS until corrected.
- Add the tablet's subnet to HA **`trusted_networks`** for passwordless
  auto‑login.
- Install the **kiosk launcher** (`scripts/kiosk-launch.sh` →
  `/etc/cage-ui/kiosk-launch.sh`, pointed to by `config/cage-ui-10-ha.sh`).

### 7. Touch‑to‑wake
```
install -m755 scripts/touchwake.py    /usr/local/bin/touchwake
install -m755 scripts/touchwake.openrc /etc/init.d/touchwake
cp config/touchwake.conf.example      /etc/conf.d/touchwake
rc-update add touchwake default && rc-service touchwake start
```

---

## Repo layout
```
scripts/
  kiosk-launch.sh    Chromium kiosk launcher (clock-wait + HA-Date fallback)
  sparseflash.py     per-slice fastboot flasher for flaky USB
  touchwake.py       idle backlight blank + touch-to-wake (swallows wake tap)
  touchwake.openrc   openrc service for touchwake
patches/
  0002-lk2nd-allow-fastboot-flashing.patch
config/
  51-edl.rules             udev: let non-root talk to the 9008 EDL device
  wifi.nmconnection.example
  chrony.conf.example
  cage-ui-10-ha.sh
  touchwake.conf.example
```

## Gotchas, in one place
- Modern **system WebView bootloops** this device → use pmOS + Chromium.
- lk2nd fastboot is **locked** and un‑unlockable here → **patch lk2nd**.
- **EDL can't write userdata** (loader crash) → flash userdata over **lk2nd fastboot**.
- USB is **signal‑marginal** (hub chain) → **sparse per‑slice flashing** + a good cable.
- Host **`qcserial`** fights edl → blacklist it.
- **No RTC** → boots at 1970 → **NTP** (+ launcher clock‑wait) or TLS breaks.

## Credits
- postmarketOS / the `qcom-msm8953` port and **Felix Kaechele** (device support).
- **lk2nd** (msm8916-mainline).
- **bkerler/edl**.
- XDA: **deadman96385** (firmware/EDL), **Chewie610** (Android root guide) — for
  the groundwork that mapped this device out.

## Disclaimer
Flashing an eMMC bootloader can brick a device. EDL is the recovery path (you can
always re‑flash). Everything here is provided as‑is; proceed at your own risk.
Back up your stock `boot` and keep the stock firmware package.
