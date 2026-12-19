#!/usr/bin/env bash
# 生成 HTML，并用 Windows 上的 Chrome（无头模式）打印成 PDF。
set -euo pipefail
SRC_DIR="$(cd "$(dirname "$0")" && pwd)"
OUT_PDF="$SRC_DIR/../WiFi与毫米波感知原理图解.pdf"
CHROME="/mnt/c/Program Files/Google/Chrome/Application/chrome.exe"
WIN_TMP_LINUX="/mnt/c/Users/efim/AppData/Local/Temp/claude_pdf_build"

python3 "$SRC_DIR/build.py"
mkdir -p "$WIN_TMP_LINUX"
cp "$SRC_DIR/principles.html" "$WIN_TMP_LINUX/principles.html"
rm -f "$WIN_TMP_LINUX/out.pdf"
WIN_TMP="$(wslpath -w "$WIN_TMP_LINUX")"
URL="file:///$(echo "$WIN_TMP" | sed 's#\\#/#g')/principles.html"

"$CHROME" --headless=new --disable-gpu --no-pdf-header-footer \
  --user-data-dir="$WIN_TMP\\profile" \
  --virtual-time-budget=3000 \
  --print-to-pdf="$WIN_TMP\\out.pdf" "$URL" 2>/dev/null || true

for _ in $(seq 1 30); do
  [ -s "$WIN_TMP_LINUX/out.pdf" ] && break
  sleep 1
done
cp "$WIN_TMP_LINUX/out.pdf" "$OUT_PDF"
echo "PDF -> $OUT_PDF"
