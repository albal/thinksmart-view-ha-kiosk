#!/bin/sh
# EDIT HA_BASE below (or set it in the environment) to your Home Assistant URL,
# and the dashboard path at the end of the URL.
# HA kiosk launcher: ensure a sane clock (no RTC battery -> boots at 1970),
# then launch Chromium at the HA kiosk dashboard.
URL="${HA_BASE:-https://homeassistant.local:8123}/lovelace/0"
HOST="${HA_BASE:-https://homeassistant.local:8123}/"

# 1) give chronyd/NTP a short chance
i=0
while [ "$(date +%Y)" -lt 2024 ] && [ "$i" -lt 8 ]; do sleep 2; i=$((i+1)); done

# 2) fallback: set the clock from HA's own HTTP Date header (cert check skipped
#    only for this probe; HA's server clock is authoritative)
if [ "$(date +%Y)" -lt 2024 ]; then
  for try in 1 2 3 4 5 6; do
    D=$(wget -S --no-check-certificate -O /dev/null -T 8 "$HOST" 2>&1 \
          | sed -n 's/^[[:space:]]*Date:[[:space:]]*//p' | head -1)
    if [ -n "$D" ]; then
      sudo date -u -s "$D" >/dev/null 2>&1 && break
    fi
    sleep 3
  done
fi

exec chromium \
  --ozone-platform=wayland \
  --no-sandbox \
  --kiosk \
  --start-fullscreen \
  --no-first-run \
  --fast --fast-start \
  --noerrdialogs \
  --disable-infobars \
  --disable-session-crashed-bubble \
  --disable-pinch \
  --overscroll-history-navigation=0 \
  --touch-events=enabled \
  --password-store=basic \
  --check-for-update-interval=31536000 \
  --user-data-dir=/home/user/.config/chromium-kiosk \
  "$URL"
