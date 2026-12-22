#!/bin/zsh
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
APP_SRC_DIR="${ROOT_DIR}/quadrant-app/src"
DIST_DIR="${ROOT_DIR}/dist"
APP_NAME="应汐"
APP_BUNDLE="${DIST_DIR}/${APP_NAME}.app"
CONTENTS_DIR="${APP_BUNDLE}/Contents"
MACOS_DIR="${CONTENTS_DIR}/MacOS"
RES_DIR="${CONTENTS_DIR}/Resources"
DMG_STAGE="${DIST_DIR}/dmg_stage"
DMG_OUT="${DIST_DIR}/${APP_NAME}-macOS.dmg"

STANDALONE_PY_SRC="${STANDALONE_PY_SRC:-${HOME}/.local/share/uv/python/cpython-3.12.14-macos-aarch64-none}"
RION_SRC="${HOME}/.local/share/rion-wechat-cli"

echo "=== [1/7] 构建并校验前端 ui.html ==="
python3 "${ROOT_DIR}/scripts/build_ui.py"

echo "=== [2/7] 初始化 dist/应汐.app 骨架 ==="
rm -rf "${APP_BUNDLE}" "${DMG_STAGE}" "${DMG_OUT}"
mkdir -p "${MACOS_DIR}" "${RES_DIR}/tools" "${RES_DIR}/rion" "${RES_DIR}/runtime" "${RES_DIR}/vault_template"

echo "=== [3/7] 编译原生 Swift 壳 (YingXi) ==="
MOD_CACHE="/tmp/yingxi-swift-module-cache"
mkdir -p "${MOD_CACHE}"
swiftc -swift-version 5 -O \
  -module-cache-path "${MOD_CACHE}" \
  -framework Cocoa \
  -framework WebKit \
  "${APP_SRC_DIR}/QuadrantWidget.swift" \
  -o "${MACOS_DIR}/YingXi"

cp "${APP_SRC_DIR}/ui.html" "${RES_DIR}/ui.html"

echo "=== [4/7] 绘制宋韵「灵印」矢量高清 AppIcon.icns ==="
TMP_ICON_WORK="$(mktemp -d "/tmp/yingxi_icon.XXXXXX")"
ICONSET_DIR="${TMP_ICON_WORK}/AppIcon.iconset"
mkdir -p "${ICONSET_DIR}"

cat > "${TMP_ICON_WORK}/gen_icon.swift" <<'SWIFT'
import Cocoa

let outDir = CommandLine.arguments[1]
let specs: [(String, CGFloat)] = [
    ("icon_16x16.png", 16), ("icon_16x16@2x.png", 32),
    ("icon_32x32.png", 32), ("icon_32x32@2x.png", 64),
    ("icon_128x128.png", 128), ("icon_128x128@2x.png", 256),
    ("icon_256x256.png", 256), ("icon_256x256@2x.png", 512),
    ("icon_512x512.png", 512), ("icon_512x512@2x.png", 1024),
]

for (name, sz) in specs {
    let rep = NSBitmapImageRep(
        bitmapDataPlanes: nil,
        pixelsWide: Int(sz), pixelsHigh: Int(sz),
        bitsPerSample: 8, samplesPerPixel: 4,
        hasAlpha: true, isPlanar: false,
        colorSpaceName: .deviceRGB,
        bytesPerRow: 0, bitsPerPixel: 0
    )!
    NSGraphicsContext.saveGraphicsState()
    NSGraphicsContext.current = NSGraphicsContext(bitmapImageRep: rep)
    guard let ctx = NSGraphicsContext.current?.cgContext else { continue }
    ctx.setAllowsAntialiasing(true)
    ctx.setShouldAntialias(true)

    let rect = CGRect(x: 0, y: 0, width: sz, height: sz)
    let inset = sz * 0.04
    let rRect = rect.insetBy(dx: inset, dy: inset)
    let corner = sz * 0.22
    let bgPath = CGPath(roundedRect: rRect, cornerWidth: corner, cornerHeight: corner, transform: nil)

    // 宋韵深黛月白渐变底
    ctx.saveGState()
    ctx.addPath(bgPath)
    ctx.clip()
    let cs = CGColorSpaceCreateDeviceRGB()
    let colors = [
        CGColor(red: 0.08, green: 0.13, blue: 0.24, alpha: 1.0),
        CGColor(red: 0.13, green: 0.23, blue: 0.42, alpha: 1.0),
        CGColor(red: 0.18, green: 0.34, blue: 0.58, alpha: 1.0)
    ] as CFArray
    if let grad = CGGradient(colorsSpace: cs, colors: colors, locations: [0.0, 0.58, 1.0]) {
        ctx.drawLinearGradient(grad, start: CGPoint(x: 0, y: 0), end: CGPoint(x: sz, y: sz), options: [])
    }
    // 柔光月晕
    let glowColors = [
        CGColor(red: 0.72, green: 0.87, blue: 1.0, alpha: 0.22),
        CGColor(red: 0.72, green: 0.87, blue: 1.0, alpha: 0.0)
    ] as CFArray
    if let glow = CGGradient(colorsSpace: cs, colors: glowColors, locations: [0.0, 1.0]) {
        ctx.drawRadialGradient(glow, startCenter: CGPoint(x: sz * 0.52, y: sz * 0.62), startRadius: 0,
                               endCenter: CGPoint(x: sz * 0.52, y: sz * 0.62), endRadius: sz * 0.46, options: [])
    }
    ctx.restoreGState()

    // 极细月白内描边
    ctx.addPath(bgPath)
    ctx.setStrokeColor(CGColor(red: 0.86, green: 0.93, blue: 1.0, alpha: 0.24))
    ctx.setLineWidth(max(1.0, sz * 0.012))
    ctx.strokePath()

    // 绘制「灵印」（叶脉 · 溪流分叉 · 数据流拓扑，Y 轴向上）
    func pt(_ nx: CGFloat, _ ny: CGFloat) -> CGPoint {
        return CGPoint(x: sz * (nx / 42.0), y: sz * ((42.0 - ny) / 42.0))
    }

    ctx.setLineCap(.round)
    ctx.setLineJoin(.round)

    // 主干
    ctx.setStrokeColor(CGColor(red: 0.95, green: 0.97, blue: 1.0, alpha: 0.96))
    ctx.setLineWidth(max(1.2, sz * 0.044))
    ctx.move(to: pt(21, 34))
    ctx.addLine(to: pt(21, 19))
    ctx.strokePath()

    // 左主分叉
    ctx.setStrokeColor(CGColor(red: 0.84, green: 0.93, blue: 1.0, alpha: 0.94))
    ctx.setLineWidth(max(1.1, sz * 0.038))
    ctx.move(to: pt(21, 26))
    ctx.addQuadCurve(to: pt(11.5, 15.5), control: pt(15.2, 22.8))
    ctx.strokePath()

    // 右主分叉
    ctx.move(to: pt(21, 22.5))
    ctx.addQuadCurve(to: pt(30.8, 12.2), control: pt(26.5, 19.2))
    ctx.strokePath()

    // 顶梢微弯分叉
    ctx.setStrokeColor(CGColor(red: 0.72, green: 0.88, blue: 1.0, alpha: 0.92))
    ctx.setLineWidth(max(1.0, sz * 0.034))
    ctx.move(to: pt(21, 19))
    ctx.addQuadCurve(to: pt(21.8, 7.8), control: pt(20.2, 13.5))
    ctx.strokePath()

    // 左右细支脉
    ctx.setStrokeColor(CGColor(red: 0.65, green: 0.84, blue: 1.0, alpha: 0.72))
    ctx.setLineWidth(max(0.8, sz * 0.025))
    ctx.move(to: pt(16.0, 21.3))
    ctx.addQuadCurve(to: pt(16.2, 14.2), control: pt(14.8, 17.8))
    ctx.strokePath()
    ctx.move(to: pt(26.0, 17.8))
    ctx.addQuadCurve(to: pt(27.5, 11.2), control: pt(27.8, 14.8))
    ctx.strokePath()

    // 节点月白光点
    let dots: [(CGFloat, CGFloat, CGFloat, CGFloat)] = [
        (21.8, 7.8, 2.2, 1.0),
        (11.5, 15.5, 1.9, 0.95),
        (30.8, 12.2, 2.0, 0.95),
        (21.0, 34.0, 1.8, 0.75)
    ]
    for (dx, dy, dr, a) in dots {
        let p = pt(dx, dy)
        let r = sz * (dr / 42.0)
        ctx.setFillColor(CGColor(red: 0.96, green: 0.98, blue: 1.0, alpha: a))
        ctx.fillEllipse(in: CGRect(x: p.x - r, y: p.y - r, width: r * 2, height: r * 2))
    }

    NSGraphicsContext.restoreGraphicsState()
    if let png = rep.representation(using: .png, properties: [:]) {
        try? png.write(to: URL(fileURLWithPath: "\(outDir)/\(name)"))
    }
}
SWIFT

swift "${TMP_ICON_WORK}/gen_icon.swift" "${ICONSET_DIR}"
iconutil -c icns "${ICONSET_DIR}" -o "${RES_DIR}/AppIcon.icns"
rm -rf "${TMP_ICON_WORK}"

echo "=== [5/7] 打包后端 tools、内置微信组件与脱敏知识库模板 ==="
rsync -a --exclude '__pycache__' --exclude '*.pyc' --exclude '.DS_Store' \
  "${ROOT_DIR}/tools/" "${RES_DIR}/tools/"

if [ -f "${RION_SRC}/rion_wechat_reader.py" ]; then
  cp "${RION_SRC}/rion_wechat_reader.py" "${RES_DIR}/rion/"
fi
if [ -f "${RION_SRC}/rion_wechat_access.py" ]; then
  cp "${RION_SRC}/rion_wechat_access.py" "${RES_DIR}/rion/"
fi

# 脱敏干净知识库模板（绝对不包含任何个人聊天/待办/密钥）
mkdir -p "${RES_DIR}/vault_template/00_总控台" \
         "${RES_DIR}/vault_template/01_关系库/人物" \
         "${RES_DIR}/vault_template/02_专题库/群聊档案" \
         "${RES_DIR}/vault_template/02_专题库/每日简报" \
         "${RES_DIR}/vault_template/04_灵感与知识"

cat > "${RES_DIR}/vault_template/00_总控台/四象限待办.md" <<'MD'
# 四象限待办

> 应汐（YingXi）与 Obsidian 双向同步真源。

## 重要紧急

## 重要不紧急
- [ ] 完成应汐首次授权与微信/QQ 双端同步体验

## 紧急不重要

## 不重要不紧急

## 灵感池
- [ ] 在 AI 助理中试试长按拖拽卡片引用，或让它现场做一个小工具
MD

echo "=== [6/7] 打包独立 Python 3.12 运行时与核心加密依赖 (sqlcipher3 / zstandard / pycryptodome) ==="
if [ ! -d "${STANDALONE_PY_SRC}" ]; then
  echo "[错误] 未找到独立 Python 源目录：${STANDALONE_PY_SRC}" >&2
  exit 1
fi
rsync -a --exclude '__pycache__' --exclude 'test' --exclude 'tests' --exclude 'idlelib' --exclude 'tkinter' --exclude 'turtledemo' \
  "${STANDALONE_PY_SRC}/" "${RES_DIR}/runtime/python/"

BUNDLED_PY="${RES_DIR}/runtime/python/bin/python3"
chmod +x "${BUNDLED_PY}"
rm -f "${RES_DIR}/runtime/python/lib/python3.12/EXTERNALLY-MANAGED"

# 安装微信/QQ 解密所需 3 个原生包到独立 Python 的 site-packages
if command -v uv >/dev/null 2>&1; then
  uv pip install --break-system-packages --python "${BUNDLED_PY}" sqlcipher3 zstandard pycryptodome
else
  "${BUNDLED_PY}" -m pip install --break-system-packages --no-cache-dir sqlcipher3 zstandard pycryptodome
fi

# 验证独立 Python 可直接导入全部核心依赖
"${BUNDLED_PY}" -c "import sqlcipher3, zstandard, Crypto; print('BUNDLED_PY_DEPS_OK:', sqlcipher3.__name__, zstandard.__name__, Crypto.__name__)"

echo "=== [7/7] 写入 Info.plist、签名并封装标准 DMG 镜像 ==="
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
    <string>YingXi</string>
    <key>CFBundleIconFile</key>
    <string>AppIcon</string>
    <key>CFBundleIdentifier</key>
    <string>com.yingxi.desktop</string>
    <key>CFBundleInfoDictionaryVersion</key>
    <string>6.0</string>
    <key>CFBundleName</key>
    <string>应汐</string>
    <key>CFBundlePackageType</key>
    <string>APPL</string>
    <key>CFBundleShortVersionString</key>
    <string>2.1.0</string>
    <key>CFBundleVersion</key>
    <string>20261216</string>
    <key>LSMinimumSystemVersion</key>
    <string>12.0</string>
    <key>NSHighResolutionCapable</key>
    <true/>
</dict>
</plist>
PLIST

codesign --force --deep --sign - "${APP_BUNDLE}" >/dev/null 2>&1 || true

mkdir -p "${DMG_STAGE}"
cp -R "${APP_BUNDLE}" "${DMG_STAGE}/"
ln -s /Applications "${DMG_STAGE}/Applications"

cat > "${DMG_STAGE}/应汐快速上手指南.md" <<'GUIDE'
# 应汐 · 个人记忆与 AI 助理（快速上手指南）

> 数据流动如潮 · 为值得留下的事提供归宿

## 一、安装与首次打开（重要）
1. 将 **`应汐.app`** 拖入右侧 **`Applications（应用程序）`** 文件夹。
2. 首次打开若 macOS 提示「无法验证开发者 / 已损坏」：
   - 方法 A：在「应用程序」中**右键点击 `应汐` → 选择「打开」**；
   - 方法 B：打开「终端」执行一行命令即可放行：
     ```bash
     xattr -cr /Applications/应汐.app
     ```

## 二、首次启动 4 步必选引导（内置自动化检测）
打开「应汐」后，引导向导会逐项亮绿灯带你配齐：
1. **开启完全磁盘访问权限**：点击向导中的「打开系统设置」，在「完全磁盘访问权限」勾选 `应汐` 并重启一次应用。
2. **微信 & QQ 双端接入**：
   - 保持微信和 QQ 桌面客户端处于已登录状态；
   - 微信 4.x 首次使用点向导内的「一键启动微信密钥授权」完成本地只读提取；
   - 点击「立即执行首次微信 + QQ 双端同步」（后续全程低磨损 WAL 差分同步，100% 本地只读，绝不改动原数据）。
3. **接入 AI 模型渠道**：
   - **推荐省心直连**：使用内置的 **应汐云中转（https://yingxi.org）**，国内直连、支持 Claude/GPT/Gemini 与图片、视频等模型，在引导页粘贴 API Key 即可一键启用；
   - 也同样支持在「设置 → 模型与渠道」登录官方账号 CLI（Antigravity / Codex / Claude）、填入其他 API Key 或接入本地网关。
4. **绑定 Obsidian 知识库**：默认自动创建 `~/Documents/应汐记忆库`，与 Obsidian 实时双向同步。

## 三、核心玩法速查
- **长按拖拽引用**：长按四象限待办、整个象限、每日简报卡片或聊天消息，直接拖入右侧 AI 副驾驶。
- **`@` 全域溯源**：输入框键入 `@` 可同时引用群聊、成员、待办、历史简报与 Obsidian 笔记；连按两次 `Backspace` 原子删除整条引用。
- **主副驾驶自由切换**：支持任意调整副驾驶宽度、一键主副屏对调，以及拖拽象限底部调高或单类「展开查看」。
- **内置帮助中心**：随时点击应用右上角「书本」图标查看完整使用教程，或重新运行初始化引导向导。
GUIDE

hdiutil create \
  -volname "${APP_NAME}" \
  -srcfolder "${DMG_STAGE}" \
  -ov -format UDZO \
  "${DMG_OUT}"

rm -rf "${DMG_STAGE}"

echo "=== 打包完成 ==="
ls -lh "${DMG_OUT}"
du -sh "${APP_BUNDLE}"
