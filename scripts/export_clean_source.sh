#!/bin/zsh
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
DIST_DIR="${ROOT_DIR}/dist"
GH_DIR="${DIST_DIR}/YingXi-GitHub"
ZIP_OUT="${DIST_DIR}/应汐-source.zip"

echo "=== [1/5] 校验并构建最新前端 ui.html ==="
python3 "${ROOT_DIR}/scripts/build_ui.py"

echo "=== [2/5] 组装纯净 GitHub 仓库目录（100% 排除个人数据、聊天归档与密钥） ==="
rm -rf "${GH_DIR}"
mkdir -p "${DIST_DIR}" "${GH_DIR}/quadrant-app" "${GH_DIR}/tools" "${GH_DIR}/scripts"

rsync -a --exclude '__pycache__' --exclude '*.pyc' --exclude '.DS_Store' \
  "${ROOT_DIR}/quadrant-app/src/" "${GH_DIR}/quadrant-app/src/"
if [ -f "${ROOT_DIR}/quadrant-app/config.template.json" ]; then
  cp "${ROOT_DIR}/quadrant-app/config.template.json" "${GH_DIR}/quadrant-app/"
fi
if [ -f "${ROOT_DIR}/quadrant-app/编译桌面看板.command" ]; then
  cp "${ROOT_DIR}/quadrant-app/编译桌面看板.command" "${GH_DIR}/quadrant-app/"
fi

rsync -a --exclude '__pycache__' --exclude '*.pyc' --exclude '.DS_Store' \
  "${ROOT_DIR}/tools/" "${GH_DIR}/tools/"

rsync -a --exclude '__pycache__' --exclude '*.pyc' --exclude '.DS_Store' \
  "${ROOT_DIR}/scripts/" "${GH_DIR}/scripts/"

if [ -f "${ROOT_DIR}/ARCHITECTURE.md" ]; then
  cp "${ROOT_DIR}/ARCHITECTURE.md" "${GH_DIR}/"
fi

echo "=== [3/5] 生成 GitHub 规范 .gitignore、LICENSE 与高转化 README.md ==="
cat > "${GH_DIR}/.gitignore" <<'GITIGNORE'
# 个人隐私数据与运行态文件（严禁提交）
vaults/
Wechat text/
backups/
quadrant-app/config.json
quadrant-app/widget-state.json
quadrant-app/*.app/
dist/
*.dmg
*.zip
*.sqlite
*.sqlite-shm
*.sqlite-wal
*keys*.json
*dbkey*.json
providers.json

# 系统与编译缓存
.DS_Store
__pycache__/
*.py[cod]
.venv/
venv/
.planning/
GITIGNORE

cat > "${GH_DIR}/LICENSE" <<'LICENSE'
MIT License

Copyright (c) 2026 YingXi (应汐) Contributors

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
LICENSE

cat > "${GH_DIR}/README.md" <<'README'
<div align="center">

# 应汐 · YingXi

### 个人记忆与 AI 助理（Local-First Personal Memory & AI Copilot）

*「汐落，万象澄。以时为脉，留住当留之念。」*

[![Platform](https://img.shields.io/badge/macOS-Apple%20Silicon%20%7C%20Intel-111827?style=flat-square&logo=apple)](#快速开始)
[![Vault](https://img.shields.io/badge/Obsidian-Vault--First%20SSOT-7c3aed?style=flat-square&logo=obsidian)](#核心底座与架构)
[![Relay](https://img.shields.io/badge/应汐云中转-国内直连多模型-2563eb?style=flat-square)](https://yingxi.org)
[![License](https://img.shields.io/badge/License-MIT-059669?style=flat-square)](./LICENSE)

**完全免费开源 · 100% 本地只读安全 · 数据永久沉淀在你自己的 Obsidian 记忆库**

[核心功能](#核心功能全景) · [模型接入（应汐云中转）](#模型接入与应汐云中转) · [技术底座](#核心底座与架构) · [快速开始](#快速开始) · [Windows 移植指南](#windows-移植指南)

</div>

---

## 为什么做「应汐」？

「**汐**」取意**潮汐与时间的波动**。

我们每天都在几十上百个微信群、QQ 群和私聊里消耗注意力：重要承诺埋在 99+ 未读里、优质干货划过就忘、同一个合作方在不同群里露出的关键信息拼不成完整画像、一个持续推进数周的项目线索散落在各个聊天角落。

**应汐（YingXi）** 不是又一个普通聊天套壳，而是一套**本地优先（Local-First）的个人记忆操作系统与 AI 副驾驶**：

- **零侵入只读采集**：在本地只读解析 macOS 微信 4.x 与 QQ NT 聊天记录（绝不关 SIP、绝不改客户端、绝不自动发消息），把流动的对话变成可检索、可回溯的个人数字资产。
- **Obsidian 单一真源（SSOT）**：你的四象限待办、每日/每周简报、群生态、人物跨群画像、主线脉络与文档产物，全部以标准 Markdown + YAML + `[[双链]]` 落盘在你本地的 **Obsidian 应汐记忆库**，彻底告别平台锁定。
- **全模块实时 AI 副驾驶**：不是单开一个孤立聊天窗，而是让 AI 副驾驶常驻在**AI 助理 / 四象限 / 主线 / 微信 / QQ** 五大核心场景旁，随时结合上下文帮你复盘、提待办、析人物、推项目。

---

## 核心功能全景

### 1. 微信 & QQ 双端本地只读聚合（原生流畅体验）
- **低磨损脏检查增量同步**：未变更会话 0 写盘秒跳，自动处理群聊改名与旧文件清理，支持信源白名单（核心关注）与黑名单（屏蔽广告/旧群）。
- **原生级阅读体验**：上滑接近顶部自动无缝加载更早历史并精准锚定当前阅读位置；支持完整表情、图片/视频/文件附件按需授权读取与本地头像托管；阅读文档或翻阅历史时自动静默防闪、绝不重置滚动条。

### 2. 双轨 AI 每日/每周简报 & 四象限待办（Obsidian 双向同步）
- **多轮 Map-Reduce 深度简报**：自动过滤噪声群与寒暄水话，提炼每日高价值资讯、工具资源、未闭环承诺与行动建议，并沉淀至 `00_总控台/每日简报/`。
- **四象限 + 灵感池双向同步**：工作台拖拽换象限、周期循环、手动调节象限高度、原聊天上下文一键跳转，与 Obsidian `00_总控台/四象限待办.md` 毫秒双向同步。

### 3. 全模块统一 AI 副驾驶 & `@` 五域全域溯源
- **全场景常驻**：在 AI 助理、四象限、主线、微信（群聊/私聊）、QQ（群聊/私聊）均配有可调宽度、可主副切换的 AI 副驾驶。
- **五模块 `@ 全域引用`**：随时在任意对话或微信/QQ 副驾驶中 `@` 引用「AI 助理简报 / 四象限待办 / Obsidian 知识库笔记 / 其他微信群与人 / 其他 QQ 群与人」，支持拖拽待办卡片/整象限进入引用，并可开启**全库深扫**直读原库全量历史。

### 4. 群聊生态剖析 & 跨群/跨账号人物综合画像
- **群人与人自动分流**：群聊总览分析群定位、话题风向与核心人物格局（存 `02_专题库/群聊档案/`）；点选任意成员则独立提取本人发言与前后对话上下文生成人物档案（存 `01_关系库/人物/`）。
- **跨群足迹 & 多场域交叉研判**：自动发现同一个人在多个群聊与私聊中的足迹，支持手动绑定「QQ 主号 + 小号 / 微信 + QQ」跨账号身份；一键发起**跨群综合深度剖析**，均衡采样各场域对话语境，横向对比此人的**跨场域核心底色、分群/私聊表现反差、隐性资源网与统一交往策略**。

### 5. 主线脉络（倒置汇流树）与地图级 5 阶 LOD 情报水系
- **面向长期目标的推进面板**：不再只有零散待办，用「倒置汇流树」将数周/数月的长期项目拆解为多条支流，支持平移、缩放、关联四象限待办实时点亮进度，并配备可执行架构提案的**主线 AI 副驾驶**。
- **双轨解耦的目标雷达**：每日简报保持全局客观视角绝不被单一目标劫持；独立旁路目标雷达支持「直属群反向建档 → 全库历史回溯（单连接直读池 + 并发批量研判）→ 每日增量捕获」，并像地图缩放一样分 **L1 全景 → L2 支流聚落 → L3 周度脉络 → L4 日度洞察 → L5 原始溯源** 逐级展开，冷热分层归档至 Obsidian。

### 6. 内置小程序与文档工坊
- 在 AI 助理自定义专题里用自然语言直接生成交互式 HTML 小程序或长文方案，主面板沙箱实时运行、对话迭代、版本回溯，并支持在任意模块浮层渲染预览 Markdown 文档。

---

## 模型接入与应汐云中转

**应汐软件本体完全免费开源**，不包含任何会员收费墙。为降低大家配置多模型与网络环境的门槛，客户端精简收口为两种接入方式：

### 方式一（推荐 · 零折腾国内直连）：[应汐云中转（yingxi.org）](https://yingxi.org)

> **关于作者与持续维护**：应汐是作者长期打磨的个人开源项目，软件永久免费。如果你没有海外原生账号或不愿折腾代理与命令行，欢迎直接通过作者维护的 **[应汐云中转（https://yingxi.org）](https://yingxi.org)** 接入模型——这既是最省心的开箱方案，也是对作者持续免费迭代「应汐」的直接支持。

- **国内直连免代理**：一个站点一站式调用 **Claude / GPT / Gemini** 以及 **图片、视频** 等全系模型。
- **深度内置「多分组 API Key 管理中心」**：
  - 支持在设置页按中转站分组添加**多组 API Key**（例如：`主力对话组`、`官转高端组`、`特惠轻量组`、`图片视频组`）；
  - 每组独立自动拉取真实可用模型，支持按模型家族（Claude / GPT / Gemini / DeepSeek / 图片视频）筛选浏览；
  - 在全应用模型选择器中自动归拢在 **`应汐云中转 → 各分组`** 下，并可到 **「模块模型调度」** 为 7 大功能模块（日常对话、每日简报、人物剖析、主线雷达等）分别指定不同分组的模型，兼顾质量与成本。
- **接入步骤**：访问 [https://yingxi.org](https://yingxi.org) 注册获取令牌 → 打开应汐「新手引导」或「设置 → 模型与渠道 → API 模式」→ 粘贴 API Key 一键同步模型即可使用。

### 方式二（自带海外订阅）：官方账号 CLI 登录
- 支持在应用内一键唤起浏览器完成 **Antigravity / Gemini**、**OpenAI Codex**、**Anthropic Claude** 官方账号 OAuth 登录，零终端命令直接调用官方订阅额度。

---

## 核心底座与架构

应汐刻意放弃了动辄数百 MB 内存的 Electron 与臃肿前端构建链，采用**极简、透明、可审计的四层原生底座**（详细设计见 [ARCHITECTURE.md](./ARCHITECTURE.md)）：

| 架构层 | 技术选型 | 核心优势 |
| :--- | :--- | :--- |
| **L4 原生桌面壳** | `Swift 5 + Cocoa + WKWebView` (`QuadrantWidget.swift`) | 轻量原生 macOS 体验，低内存占用；壳层极薄，仅承担窗口、系统桥接与外链 |
| **L4 模块化前端** | 20 个纯原生 `HTML / CSS / JS` 模块（`quadrant-app/src/ui/`） | 零 Node / Webpack 依赖，通过 `scripts/build_ui.py` 1 秒组装并经 Apple `jsc` 静态语法校验 |
| **L3 本地微引擎** | `Python 3` 本地服务（`127.0.0.1:18791` HTTP + SSE） | 承担流式对话、双端只读同步、后台多并发队列、简报/档案/主线雷达与媒体托管 |
| **L2 & L1 记忆底座** | `Obsidian Vault (Markdown + YAML + [[双链]])` + `SQLite FTS5` | 数据 100% 留在本机可读文件里；「人写/AI写」严格分区互不覆盖，随时脱离软件也可正常阅读 |

### 安全与隐私承诺
- **100% 本地只读**：微信/QQ 同步模块仅做只读快照解析，绝不向微信/QQ 客户端写入任何数据，绝不自动发消息。
- **密钥零泄露**：API Key 与本地数据库密钥仅保存在用户本机 `~/.quadrant_workbench/secrets/`（`0600` 权限），不会进入 Obsidian 笔记或任何日志。
- **AI 仅按需出网**：只有在你主动发起对话、简报、人物剖析或主线雷达时，才会将本次上下文发送到你选定的模型渠道。

---

## 目录结构

```text
YingXi/
├── README.md                              # 项目总览与使用文档
├── ARCHITECTURE.md                        # 四层架构与 Vault 契约蓝图
├── LICENSE                                # MIT 开源协议
├── quadrant-app/
│   ├── config.template.json               # 配置模板
│   └── src/
│       ├── QuadrantWidget.swift           # macOS 原生 Cocoa + WKWebView 壳
│       ├── ui/                            # 20 个纯原生前端模块（零框架依赖）
│       │   ├── shell.html                 # 宋韵灵印第 0 帧启动页
│       │   ├── styles/                    # 01~06 样式模块
│       │   └── js/                        # 01~11 业务与交互模块
│       └── ui.html                        # build_ui.py 组装产物
├── tools/                                 # 跨平台 Python 3 后端引擎（127.0.0.1:18791）
│   ├── chat_stream_server.py              # 主本地 HTTP/SSE 服务
│   ├── task_manager.py                    # 后台多并发任务队列与定时调度
│   ├── daily_briefing.py                  # 双端每日/每周 Map-Reduce 简报
│   ├── chat_assistant.py                  # 全模块副驾驶与 @ 五域溯源上下文引擎
│   ├── person_profile.py                  # 群生态、单人及跨群综合人物剖析
│   ├── identity_graph.py                  # 跨群足迹与跨账号身份图谱
│   ├── mainline_store.py                  # 倒置汇流树主线与 5 阶 LOD 情报冷热归档
│   ├── goal_radar.py                      # 双轨解耦目标情报雷达
│   ├── miniapp_engine.py                  # 内置小程序沙箱与版本管理
│   ├── model_registry.py                  # 模型目录与应汐云多分组聚合
│   ├── providers_store.py                 # 本机 0600 多分组 API Key 安全存储
│   ├── onboarding_check.py                # 6 步新手引导检测与微信密钥导入
│   ├── db_history_reader.py               # 单连接高速原库只读历史池
│   ├── sync_rion_wechat_to_archive.py     # macOS 微信 4.x 只读增量同步
│   ├── sync_qq_to_archive.py              # QQ NT 只读增量同步
│   └── vault/                             # Obsidian Markdown 双向引擎与 FTS5 索引
└── scripts/
    ├── build_ui.py                        # 前端组装 + jsc 语法校验脚本
    ├── build_yingxi_release.sh            # macOS 独立重包（.app + .dmg）打包脚本
    └── export_clean_source.sh             # 脱敏源码导出与隐私审计脚本
```

---

## 快速开始

### 普通用户（推荐 · macOS 独立安装包）
1. 前往本仓库 **Releases** 下载最新 `应汐-macOS.dmg`（已内置独立 Python 3.12 与全部加密依赖，零环境配置）。
2. 将 **应汐.app** 拖入「应用程序（Applications）」并打开。
3. 跟随内置的 **6 步新手引导** 完成：
   - 授予 macOS「完全磁盘访问权限」（用于本地只读解析微信/QQ 数据库）
   - 接入微信 4.x（支持自动检测或直接导入 WorkBuddy / WeFlow 等工具已提取的密钥）与 QQ NT
   - 填入 **[应汐云中转（yingxi.org）](https://yingxi.org)** API Key（或登录官方 CLI 账号）
   - 选择或新建你的本地 **Obsidian 应汐记忆库** 目录

### 开发者本地构建（macOS）

```bash
# 1. 克隆仓库
git clone https://github.com/luoyv66/YingXi.git
cd YingXi

# 2. 修改前端 src/ui/ 后单步组装并校验 JS 语法
python3 scripts/build_ui.py

# 3. 编译并打包独立 macOS .app 与 .dmg（需安装 Xcode Command Line Tools）
./scripts/build_yingxi_release.sh
```

> 提示：若只想热更新前端界面而不重签 Swift 二进制（避免重置 macOS 完全磁盘访问权限），运行 `python3 scripts/build_ui.py` 即可自动热同步至 `.app/Contents/Resources/ui.html`。

---

## Windows 移植指南

本项目的前端 `quadrant-app/src/ui/` 与核心 Python 后端 `tools/` 约 **90% 代码可直接跨平台复用**，欢迎社区共建 Windows 版本，只需完成 3 处适配：

1. **桌面壳替换（替代 `QuadrantWidget.swift`）**：使用 **PyWebView / Tauri / Electron / WebView2** 加载 `quadrant-app/src/ui.html`，启动时拉起 `python -X utf8 tools/chat_stream_server.py`（`127.0.0.1:18791`），并承接 `01_state_and_bridge.js` 中的少量系统原生桥接动作（`openUrl`、`openObsidian`、`saveProvider`、`syncChats`、`ready`）。
2. **双端本地库读取适配**：
   - `tools/sync_qq_to_archive.py` 已包含 Windows QQ NT 路径基础，校对 `%USERPROFILE%\Documents\Tencent Files\<QQ号>\nt_qq\nt_db\` 读取即可；
   - 微信同步只需将 Windows 微信本地记录导出为相同的 `聊天记录YYYYMMDD/{单聊,群聊}/` + `_index.json` 格式，即可无缝复用全部简报、识人档案、`@` 溯源与主线雷达功能。
3. **引导环境检测适配**：在 `tools/onboarding_check.py` 中对 `os.name == "nt"` 跳过 macOS 完全磁盘访问权限检测，并改用 Windows 应用路径检测即可。

---

## 开源协议与致谢

- 本项目基于 [MIT License](./LICENSE) 开源。
- 欢迎提 Issue / PR 一起完善功能、Windows 移植与更多本地数据源插件。
- 如果 **应汐** 帮你在信息洪流中省下了时间，欢迎点一颗 **Star**，也欢迎在 **[应汐云中转（https://yingxi.org）](https://yingxi.org)** 体验一站式多模型直连支持作者持续迭代。
README

echo "=== [4/5] 封装脱敏源码压缩包 ==="
rm -f "${ZIP_OUT}"
(cd "${DIST_DIR}" && zip -rq "${ZIP_OUT}" "YingXi-GitHub")

echo "=== [5/5] 双层脱敏审计（文件名 + 全文内容零个人隐私/密钥泄露校验） ==="
if unzip -l "${ZIP_OUT}" | grep -E "config\.json|widget-state|聊天记录|qq_keys|qq_dbkey|chat_threads|providers\.json|\.sqlite"; then
  echo "[警告] 检测到疑似敏感文件，请立即排查！" >&2
  exit 1
fi

if grep -rnE "/Users/[A-Za-z0-9._-]+/|sk-[A-Za-z0-9]{16,}|AIza[A-Za-z0-9_-]{20,}|ghp_[A-Za-z0-9]{20,}|[0-9]{6,11}@qq\.com|obsidian仓库" "${GH_DIR}" --exclude="export_clean_source.sh" ; then
  echo "[警告] 检测到疑似本机绝对路径或硬编码密钥，请立即排查！" >&2
  exit 1
fi

echo "SANITIZE_SOURCE_OK: 文件名 + 全文内容 100% 通过零个人数据与密钥泄露校验"
echo "GitHub 可直接推送目录: ${GH_DIR}"
ls -lh "${ZIP_OUT}"
