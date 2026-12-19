#!/bin/bash
# 树莓派接显示屏，开机直接全屏显示雷达网页（展示屏 / kiosk）。
#
# 做法：不装完整桌面，用 cage（只跑一个程序的极简 Wayland 显示服务）+ Chromium 全屏。
#   radar-kiosk.service 占用 tty1 → cage → kiosk.sh 等 radar-node 网页起来 → Chromium --kiosk
#   打开 http://localhost:8000/?kiosk=1（网页的展示屏模式：一屏放下、不显示鼠标、限 30 帧、自动开报警声音）
#
# 用法（在树莓派上，用户 pi）：
#   bash setup_kiosk.sh            安装并启用，立即开始显示
#   sudo systemctl stop radar-kiosk      临时关掉展示屏（回到命令行）
#   sudo systemctl disable --now radar-kiosk   不再开机显示
# 显示器转向：编辑 ~/radar/kiosk.env，写 ROTATE=90（或 180 / 270），再 sudo systemctl restart radar-kiosk
set -euo pipefail

RADAR_DIR=/home/pi/radar
SRC_DIR="$(cd "$(dirname "$0")" && pwd)"

echo "== 1/4 安装 cage、Chromium、中文字体、截图工具"
PKGS="cage fonts-noto-cjk grim wlr-randr"
if apt-cache show chromium >/dev/null 2>&1; then PKGS="$PKGS chromium"; else PKGS="$PKGS chromium-browser"; fi
sudo timeout 300 apt-get update -o Acquire::Retries=2 || echo "apt-get update 有报错，继续用现有索引"
sudo DEBIAN_FRONTEND=noninteractive timeout 1800 apt-get install -y $PKGS

echo "== 2/4 用户组（显卡、触摸、声音）"
sudo usermod -aG video,render,input,audio pi

echo "== 3/4 写启动脚本和服务"
install -m 755 "$SRC_DIR/kiosk.sh" "$RADAR_DIR/kiosk.sh"
[ -f "$RADAR_DIR/kiosk.env" ] || cat > "$RADAR_DIR/kiosk.env" <<'EOF'
# 展示屏设置，改完 sudo systemctl restart radar-kiosk
# 屏幕旋转：0 / 90 / 180 / 270
ROTATE=0
# 放大倍数：auto 按分辨率自动（1080p 屏 1.5 倍），也可以写 1 / 1.25 / 1.5 / 2
SCALE=auto
# 打开的网址
KIOSK_URL=http://localhost:8000/?kiosk=1
EOF
sudo install -m 644 "$SRC_DIR/radar-kiosk.pam" /etc/pam.d/radar-kiosk
sudo install -m 644 "$SRC_DIR/radar-kiosk.service" /etc/systemd/system/radar-kiosk.service
# 显示器插拔后自动重启展示屏（开机没接屏、后插上也能显示）
sudo install -m 755 "$SRC_DIR/radar-kiosk-hotplug" /usr/local/bin/radar-kiosk-hotplug
echo 'ACTION=="change", SUBSYSTEM=="drm", RUN+="/usr/local/bin/radar-kiosk-hotplug"' | sudo tee /etc/udev/rules.d/99-radar-kiosk.rules >/dev/null
sudo udevadm control --reload
cat /sys/class/drm/card*-*/status 2>/dev/null | tr '\n' ' ' | sudo tee /run/radar-kiosk-outputs >/dev/null

# 装了桌面的话，桌面会和展示屏抢显示器：关掉桌面自启（可恢复，见下面提示）
for dm in lightdm gdm3 sddm greetd; do
  if systemctl is-enabled "$dm" >/dev/null 2>&1; then
    echo "检测到桌面登录管理器 $dm，关闭它的开机自启（恢复：sudo systemctl enable $dm && sudo systemctl set-default graphical.target）"
    sudo systemctl disable --now "$dm"
    sudo systemctl set-default multi-user.target
  fi
done

echo "== 4/4 启用并启动"
sudo systemctl daemon-reload
sudo systemctl enable radar-kiosk.service
sudo systemctl restart radar-kiosk.service
sleep 3
systemctl --no-pager --lines=5 status radar-kiosk.service || true
echo
echo "显示器连接状态："
for c in /sys/class/drm/card*-*; do [ -f "$c/status" ] && echo "  $(basename "$c"): $(cat "$c/status")"; done
echo "完成。之后每次开机会自动全屏显示雷达网页。"
