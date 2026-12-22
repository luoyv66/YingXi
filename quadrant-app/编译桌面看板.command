#!/bin/zsh
set -euo pipefail

APP_DIR="$(cd "$(dirname "$0")" && pwd)"
APP_BUNDLE="${APP_DIR}/应汐.app"
CONTENTS_DIR="${APP_BUNDLE}/Contents"
MACOS_DIR="${CONTENTS_DIR}/MacOS"
RES_DIR="${CONTENTS_DIR}/Resources"
SRC_SWIFT="${APP_DIR}/src/QuadrantWidget.swift"
SRC_HTML="${APP_DIR}/src/ui.html"

if ! command -v swiftc >/dev/null 2>&1; then
  echo "[错误] 未检测到 swiftc。请先运行 xcode-select --install 安装 Apple 命令行开发工具。" >&2
  exit 1
fi

pkill -x "QuadrantWidget" >/dev/null 2>&1 || true
pkill -x "YingXi" >/dev/null 2>&1 || true

mkdir -p "${MACOS_DIR}" "${RES_DIR}"

echo "正在使用 Apple Swift 编译器构建原生四象限桌面看板..."
MOD_CACHE="/tmp/quadrant-swift-module-cache"
mkdir -p "${MOD_CACHE}"
swiftc -swift-version 5 -O \
  -module-cache-path "${MOD_CACHE}" \
  -framework Cocoa \
  -framework WebKit \
  "${SRC_SWIFT}" \
  -o "${MACOS_DIR}/QuadrantWidget"

cp "${SRC_HTML}" "${RES_DIR}/ui.html"

# 生成四色象限应用图标 AppIcon.icns（若 iconutil 可用）
if command -v iconutil >/dev/null 2>&1 && command -v python3 >/dev/null 2>&1; then
  TMP_ICONSET="$(mktemp -d "/tmp/quadicon.XXXXXX")/AppIcon.iconset"
  mkdir -p "${TMP_ICONSET}"
  python3 - "${TMP_ICONSET}" <<'PY' || true
import struct, sys, zlib
from pathlib import Path

out_dir = Path(sys.argv[1])

def make_png(size: int) -> bytes:
    pad = max(2, size // 10)
    gap = max(1, size // 16)
    half = size // 2
    c_bg = (28, 30, 40, 245)
    c1 = (229, 72, 77, 255)
    c2 = (245, 165, 36, 255)
    c3 = (233, 196, 106, 255)
    c4 = (142, 124, 195, 255)
    rad = max(2, size // 5)

    rows = []
    for y in range(size):
        row = bytearray([0])
        for x in range(size):
            # outer rounded rect check
            dx = max(rad - x, 0, x - (size - 1 - rad))
            dy = max(rad - y, 0, y - (size - 1 - rad))
            if dx * dx + dy * dy > rad * rad:
                row.extend((0, 0, 0, 0))
                continue
            if pad <= x < half - gap and pad <= y < half - gap:
                row.extend(c1)
            elif half + gap <= x < size - pad and pad <= y < half - gap:
                row.extend(c2)
            elif pad <= x < half - gap and half + gap <= y < size - pad:
                row.extend(c3)
            elif half + gap <= x < size - pad and half + gap <= y < size - pad:
                row.extend(c4)
            else:
                row.extend(c_bg)
        rows.append(bytes(row))

    raw = b"".join(rows)
    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b"")

specs = [
    ("icon_16x16.png", 16),
    ("icon_16x16@2x.png", 32),
    ("icon_32x32.png", 32),
    ("icon_32x32@2x.png", 64),
    ("icon_128x128.png", 128),
    ("icon_128x128@2x.png", 256),
    ("icon_256x256.png", 256),
    ("icon_256x256@2x.png", 512),
    ("icon_512x512.png", 512),
    ("icon_512x512@2x.png", 1024),
]
for fname, sz in specs:
    (out_dir / fname).write_bytes(make_png(sz))
PY
  iconutil -c icns "${TMP_ICONSET}" -o "${RES_DIR}/AppIcon.icns" >/dev/null 2>&1 || true
  rm -rf "$(dirname "${TMP_ICONSET}")" >/dev/null 2>&1 || true
fi

cat > "${CONTENTS_DIR}/Info.plist" <<'PLIST'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>CFBundleDevelopmentRegion</key>
    <string>zh_CN</string>
    <key>CFBundleDisplayName</key>
    <string>应汐</string>
    <key>CFBundleExecutable</key>
    <string>QuadrantWidget</string>
    <key>CFBundleIconFile</key>
    <string>AppIcon</string>
    <key>CFBundleIdentifier</key>
    <string>com.yingxi.desktop.dev</string>
    <key>CFBundleInfoDictionaryVersion</key>
    <string>6.0</string>
    <key>CFBundleName</key>
    <string>应汐</string>
    <key>CFBundlePackageType</key>
    <string>APPL</string>
    <key>CFBundleShortVersionString</key>
    <string>2.0.0</string>
    <key>CFBundleVersion</key>
    <string>20261213</string>
    <key>LSMinimumSystemVersion</key>
    <string>12.0</string>
    <key>NSHighResolutionCapable</key>
    <true/>
</dict>
</plist>
PLIST

if command -v codesign >/dev/null 2>&1; then
  codesign --force --deep --sign - "${APP_BUNDLE}" >/dev/null 2>&1 || true
fi

echo "Build OK -> ${APP_BUNDLE}"
