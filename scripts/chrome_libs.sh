#!/usr/bin/env bash
# 容器里无头 Chrome 起不来（缺 libgbm / libxkbcommon 等）时运行：不用 root，把系统库解到 /tmp/chrome-libs/root。
# lib.mjs 启动 Chrome 时会自动把这里加进 LD_LIBRARY_PATH（也可以用 CHROME_LIBS 指定别的目录）。
set -e
DEST=${CHROME_LIBS:-/tmp/chrome-libs/root}
mkdir -p "$DEST" && cd "$(dirname "$DEST")"
PKGS="libasound2 libatk-bridge2.0-0 libatk1.0-0 libatspi2.0-0 libcairo2 libcups2 libdbus-1-3 libdrm2 libgbm1 libnspr4 libnss3 libpango-1.0-0 libwayland-server0 libx11-6 libxcb1 libxcomposite1 libxdamage1 libxext6 libxfixes3 libxi6 libxkbcommon0 libxrandr2"
apt-get download $PKGS 2>&1 | tail -2 || true
for d in *.deb; do dpkg-deb -x "$d" "$DEST"; done
echo "已解到 $DEST"
