#!/bin/bash
# 由 radar-kiosk.service 在 cage 里启动：等雷达网页起来，再用 Chromium 全屏打开。
ROTATE=0
SCALE=auto
KIOSK_URL="http://localhost:8000/?kiosk=1"
[ -f /home/pi/radar/kiosk.env ] && . /home/pi/radar/kiosk.env

# 屏幕旋转（cage 支持 wlr-output-management，wlr-randr 可以转）
if [ "${ROTATE:-0}" != "0" ] && command -v wlr-randr >/dev/null; then
  for out in $(wlr-randr 2>/dev/null | awk '/^[^ ]/{print $1}'); do
    wlr-randr --output "$out" --transform "$ROTATE" || true
  done
fi

# 大屏放大：auto 时按当前分辨率的宽度，>=2500 → 2 倍，>=1800 → 1.5 倍，其余 1 倍（竖屏按转完后的宽度）
if [ "${SCALE:-auto}" = "auto" ]; then
  W=$(wlr-randr 2>/dev/null | awk '/current/{split($1,a,"x"); print a[1]; exit}')
  H=$(wlr-randr 2>/dev/null | awk '/current/{split($1,a,"x"); print a[2]; exit}')
  case "${ROTATE:-0}" in 90|270) W=$H ;; esac
  SCALE=1
  [ "${W:-0}" -ge 1800 ] 2>/dev/null && SCALE=1.5
  [ "${W:-0}" -ge 2500 ] 2>/dev/null && SCALE=2
fi
echo "kiosk: 分辨率宽 ${W:-?}，缩放 $SCALE，网址 $KIOSK_URL"

# radar-node 刚开机时要几秒才起来（摄像头 + YOLO 加载），最多等 90 秒
for _ in $(seq 1 90); do
  curl -sf -m 2 -o /dev/null http://localhost:8000/api/latest && break
  sleep 1
done

BROWSER="$(command -v chromium || command -v chromium-browser)"
exec "$BROWSER" \
  --kiosk "$KIOSK_URL" \
  --ozone-platform=wayland \
  --force-device-scale-factor="$SCALE" \
  --incognito \
  --noerrdialogs --disable-infobars --no-first-run --no-default-browser-check \
  --disable-session-crashed-bubble \
  --disable-features=Translate,TranslateUI,MediaRouter \
  --autoplay-policy=no-user-gesture-required \
  --overscroll-history-navigation=0 --disable-pinch \
  --check-for-update-interval=31536000 \
  --password-store=basic \
  --user-data-dir=/home/pi/.cache/radar-kiosk
