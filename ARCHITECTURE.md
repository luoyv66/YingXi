# 应汐（YingXi）· 架构设计蓝图（Vault-First Personal Memory & AI OS）

> **品牌定位**：以 **Obsidian 知识库（应汐记忆库）为唯一真实源（SSOT）**，向外延伸本地只读感知（微信 / QQ）与智能执行（全模块 AI 副驾驶 / 四象限待办 / 双轨每日简报 / 跨群人物综合画像 / 倒置汇流主线脉络 / 内置小程序工坊），构建数据 100% 归用户本地所有的个人记忆与 AI 助理工作台。  
> **当前基准**：v2.3

---

## 一、核心原则（不可违背）

1. **Obsidian Vault 是唯一真实源（Vault-First SSOT）**
   - 所有具备长期价值的个人数据（待办、人脉档案、群生态、主线脉络、情报水系归档、简报复盘、专题沉淀、小程序源码）全部以**人类可读的本地 Markdown + YAML Frontmatter + `[[双链]]`** 沉淀在用户指定的本地知识库（默认 `应汐记忆库/`）。
   - `.data/` 仅为**纯运行缓存层**（SQLite FTS5 索引、头像缓存、媒体代理、分段分析缓存、临时会话流），删除后可由 Vault 与只读源重建。
2. **「人写」与「AI 写」分区保护契约**
   - 工作台是主交互入口，但用户随时会在 Obsidian 中直接阅读、批注、勾选或新建笔记。
   - AI 更新任何笔记时严格遵守分区协议：**仅更新 Frontmatter 受管字段与 `<!-- AI:AUTO:START --> ... <!-- AI:AUTO:END -->` 区块，绝不覆盖用户手写内容**。
3. **只读安全与零侵入边界**
   - 微信与 QQ 保持 **100% 本地只读快照读取**，绝不关闭 SIP、绝不修改或重签微信/QQ 客户端、绝不自动发送消息。
   - 严禁在日志、笔记、源码或前端界面中暴露任何 API Key、OAuth Token 或本地数据库密钥（敏感凭据仅存本机 `~/.quadrant_workbench/secrets/`，权限 `0600`）。

---

## 二、四层技术底座

```mermaid
flowchart TB
    subgraph L4["L4 交互视图层（macOS 原生极薄壳 + 零框架模块化前端）"]
        UI["20 个原生 CSS/JS 模块 → build_ui.py 单步拼装与 jsc 校验 → ui.html"]
        SHELL["QuadrantWidget.swift（Swift 5 + Cocoa + WKWebView：窗口/热键/系统桥接）"]
    end

    subgraph L3["L3 感知、认知与业务服务层（Python 3 本地微引擎 127.0.0.1:18791）"]
        CONN["只读感知器：微信 4.x / QQ NT 增量同步 + 媒体/头像托管 + 历史直读池"]
        AI["模型编排：应汐云中转多分组 API + 官方 CLI 登录 + 分模块独立模型记忆"]
        SVC["领域服务：四象限 / 双轨简报 / 跨群人物综合剖析 / 倒置汇流主线雷达 / 小程序工坊 / 后台队列"]
    end

    subgraph L2["L2 知识引擎层（Vault Engine）"]
        WATCH["文件监听 + SQLite FTS5 全文/标签/双链索引"]
        WRITER["安全分区写入器（Frontmatter + AI:AUTO 区块）"]
        GRAPH["统一实体与身份图谱（人 ↔ 跨群/多账号 ↔ 待办 ↔ 主线 ↔ 专题）"]
    end

    subgraph L1["L1 核心大脑层（Obsidian 应汐记忆库 — 唯一真实源）"]
        VAULT["00_总控台 | 01_关系库 | 02_专题库 | 03_生活与领域 | 04_灵感与知识 | 09_归档 | 99_系统与模板"]
        CACHE[".data/（可重建缓存：FTS5 索引 / 头像 / 媒体 / 分段缓存 / 身份图谱）"]
    end

    L4 <-->|"本地 HTTP + SSE：127.0.0.1:18791"| L3
    L3 <--> L2
    L2 <--> L1
```

---

## 三、Obsidian 记忆库目录规范

```text
应汐记忆库/
├── 00_总控台/
│   ├── 四象限待办.md              # 待办唯一真实源（支持工作台拖拽 + Obsidian 直接勾选）
│   ├── 每日简报/                  # YYYY-MM-DD_每日简报.md
│   └── 每周复盘/                  # YYYY-Www_每周复盘.md
├── 01_关系库/
│   └── 人物/                      # 单场景 & 跨群综合人物画像（含多场域交叉研判区块）
├── 02_专题库/
│   ├── 群聊档案/                  # 群生态定位、核心人物格局与参与策略
│   ├── 主线脉络/<主线名>/         # graph.json + 主线总览.md（Mermaid 倒置汇流图）+ 情报归档/
│   └── 自定义对话/                # AI 助理专题沉淀与产出文档
├── 03_生活与领域/                 # 长期生活与业务领域记录
├── 04_灵感与知识/                 # 剪藏、方法论与参考资料
├── 09_归档/                       # 已完成项目与历史归档
├── 99_系统与模板/                 # 模板、小程序源码与运行配置
└── .data/                         # 纯可重建运行缓存
```

### 「人写 vs AI 写」分区契约示例

```markdown
---
id: person_example_001
type: person_profile
source: wechat
tags: [关系库, 技术伙伴]
entities: ["[[产品技术交流群]]"]
updated: 2026-12-20T19:00:00+08:00
---

# 林致远-系统架构师

<!-- AI:AUTO:START -->
## 核心研判（AI 自动维护）
...
<!-- AI:AUTO:END -->

## 个人备注与人工批注（AI 只读、永不覆盖）
- 上周聊到架构重构方向，可约一次线上演示交流。
```

### 四象限待办 Markdown 双向契约示例

```markdown
## 重要紧急
- [ ] 【产品研发】确认跨端同步接口规范 📅 2026-12-24 🔁 每周一 <!-- id:8f2a1c -->
  - 来源会话：微信·产品研发群 | 发信人：陈默 | 时间：2026-12-22 10:51
  - 原消息：新版接口文档已经整理完，周四前确认字段即可联调。
  - 关联专题：[[跨端同步接口方案]]
```

---

## 四、代码库结构映射

### 4.1 后端 Python（`tools/`）

| 分层 | 核心模块 | 职责 |
| :--- | :--- | :--- |
| **Core 基础层** | `qw_common.py`, `providers_store.py`, `onboarding_check.py` | 路径解析、原子 I/O、多分组 API 密钥管理（0600 私有存储）、首次启动环境诊断与密钥导入 |
| **Vault 知识引擎** | `tools/vault/` (`engine.py`, `todo_md.py`, `index_fts.py`, `writer.py`) | Obsidian Markdown 双向解析、分区安全写入、SQLite FTS5 全文索引与实时监听 |
| **Connectors 感知层** | `sync_rion_wechat_to_archive.py`, `sync_qq_to_archive.py`, `db_history_reader.py`, `wx_archive.py`, `wx_emoji_assets.py` | 微信 4.x / QQ NT 本地只读增量同步、脏检查 0 写盘跳过、单连接直读池、头像与表情本地托管 |
| **AI 编排层** | `model_registry.py`, `ai_gateway.py`, `oauth_login.py` | 应汐云中转多分组模型目录聚合、官方 CLI OAuth 登录、思考强度路由与 SSE 流式转发 |
| **领域业务层** | `chat_assistant.py`, `daily_briefing.py`, `briefing_digest.py`, `person_profile.py`, `identity_graph.py`, `mainline_store.py`, `goal_radar.py`, `miniapp_engine.py`, `agent_runtime.py`, `task_manager.py` | 全模块副驾驶与 `@` 五域溯源、双轨每日简报、跨群人物交叉剖析、倒置汇流主线与 5 阶 LOD 目标雷达、沙箱小程序引擎、后台并发任务队列 |
| **HTTP/SSE 服务层** | `chat_stream_server.py` | 统一本地服务（`127.0.0.1:18791`），承载全部业务 API、流式对话与本地头像/媒体托管 |

### 4.2 前端模块化结构（`quadrant-app/src/ui/`）

零 Node 重型构建链，采用 **20 个原生 CSS/JS 模块**，通过 `python3 scripts/build_ui.py` 单步拼装并调用 Apple `jsc` 做静态语法校验，输出至 `quadrant-app/src/ui.html`：

- `shell.html`：宋韵灵印第 0 帧启动页（2.4s 生长动效 + 8 句诗语轮换）
- `styles/01~06*.css`：设计令牌、双栏布局、副驾驶/弹窗、小程序、引导向导、主线叶脉画布样式
- `js/01~11*.js`：全局状态与模型选择器、侧栏与媒体托管、卡片拖拽与 `@` 全域面板、AI 助理、四象限、微信/QQ 会话与跨群足迹、设置与应汐云多分组管理、根渲染与防闪滚动守护、桥接回调、任务中心与跨群分析台、小程序与浮层文档阅读器、首次引导与内置教程、主线倒置汇流画布、桌面组件与引导启动

---

## 五、核心架构亮点

### 5.1 双轨解耦的「每日简报 vs 主线目标雷达」
- **主轨（`daily_briefing.py`）**：严格按通用关注领域与黑白名单客观总结全天群聊/私聊动态，绝不被长期主线目标劫持注意力。
- **旁路（`goal_radar.py`）**：完全独立于每日简报运行；支持「阶段 A 直属群反向建档 → 阶段 B 跨群全库回溯（单连接直读池 + 4 路并发批量研判）」与「每日简报后自动增量雷达」，将捕获到的线索按 **地图 5 阶 LOD 情报水系（L1 全景 → L2 支流聚落 → L3 周度脉络 → L4 日度洞察 → L5 原始溯源）** 挂载在主线支流上，冷热分层归档至 Obsidian，绝不污染 `0/N` 真实任务进度。

### 5.2 跨群 / 跨账号统一人物综合剖析
- `identity_graph.py` 自动追踪同一人在所有微信/QQ 群聊与私聊中的足迹，并支持手动绑定跨平台/多小号身份组。
- `person_profile.py:ai_synthesize_cross_person()` 对各场域做均衡配额 + `±2` 句对话上下文采样，横向对比此人在不同群聊与私聊中的**核心底色、场域角色反差、隐性资源网与统一交往策略**，统一沉淀至 `01_关系库/人物/<统一称呼>.md`。

---

> 本文档为应汐（YingXi）项目架构说明；新增模块请遵循「Obsidian 单一真源 + 只读安全边界 + 模块化零重型依赖」原则。
