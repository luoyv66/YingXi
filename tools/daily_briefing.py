#!/usr/bin/env python3
r"""
四象限工作台 · AI 每日/每周双端简报生成器（支持三级信源出处规划、个人偏好加权与三档摘取深度）
功能：
  1. 支持日报（daily，默认增量或 24h）与周报（weekly，7天跨度深度综述）双模式；
  2. 三级信源出处规划（告别随机摘取凑数）：
     - ⭐ 核心必读信源（Tier 1：简报专属核心信源 + 任务中心重点优先白名单）→ 高配额采样、保留方案参数与观点交锋；
     - 📡 常规关注信源（Tier 2：普通未排除会话，可选「精选干货与链接」或「仅看核心信源+私聊」）；
     - 🚫 排除信源（Tier 3：简报排除信源 + 任务中心黑名单 + 羊毛购物群）→ 100% 零采样过滤；
  3. 个性化偏好与降噪：按用户勾选的关注领域、自定义关注关键词加权提优，按忽略话题词主动降噪，并支持极简/标准/深度三档颗粒度；
  4. 按时间戳 `YYYY-MM-DD_HH-MM.md`（周报为 `YYYY-MM-DD_HH-MM_weekly.md`）独立归档，绝不覆盖历史简报。
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR / "tools"))
import ai_gateway  # noqa: E402
import qw_common  # noqa: E402
import wx_archive  # noqa: E402

VAULT_DIR = qw_common.vault_root()
TODOS_FILE = VAULT_DIR / ".data" / "todos.json"
QUICK_NOTE_FILE = VAULT_DIR / "00_总控台" / "00_速记.md"
BRIEFING_DIR = VAULT_DIR / "00_总控台" / "复盘" / "每日简报"
STATE_FILE = VAULT_DIR / ".data" / "briefing_state.json"

URL_RE = re.compile(r"https?://[^\s<>\"'\]\)）】]+")
SECRET_RE = re.compile(r"(sk-[A-Za-z0-9_-]{8,})")
TECH_KW_RE = re.compile(
    r"claude|gpt|gemini|codex|cursor|mcp|skill|api|反代|中转|封号|pro|max|plus|token|模型|提示词|prompt|agent|部署|工具|开源|github|插件|脚本|代码|工作流|跨境|副业|教程|方案|配置|报错|解决|comfyui|blender|视频|漫剧|短剧",
    re.I,
)
NOISE_ONLY_RE = re.compile(
    r"^(?:\[[^\]]+\]\s*)+$|^(?:哈哈+|嗯+|哦+|行|好|好的|好嘞|ok|OK|收到|谢谢|感谢|牛|牛逼|666|草|1|\+1|\?+|？+|!+|！+|\.+|。+)$",
    re.I,
)
SHOPPING_SPAM_GROUP_RE = re.compile(r"捡漏|好价|优惠|返利|白菜|线报|羊毛|特卖|神价|免单|福利群|外卖|好物|团购")
SHOPPING_AFFILIATE_URL_RE = re.compile(r"https?://(?:u\.jd\.com|3\.cn|m\.tb\.cn|s\.click\.taobao\.com)\b", re.I)

PRESET_FOCUS_DOMAINS: dict[str, list[str]] = {
    "AI Agent 与多模型协同": ["agent", "claude", "gpt", "gemini", "codex", "mcp", "skill", "多智能体", "模型", "网关", "api", "prompt", "提示词"],
    "视频/漫剧与创作工作流": ["视频", "漫剧", "短剧", "分镜", "blender", "comfyui", "seedance", "画布", "剧本", "生成", "渲染", "剪辑"],
    "开源项目与开发工具": ["github", "开源", "仓库", "部署", "docker", "脚本", "插件", "工具", "自动化", "前端", "后端", "数据库"],
    "跨境电商与商业变现": ["跨境", "出海", "电商", "独立站", "收款", "客户", "报价", "变现", "合作", "订单", "销售", "外贸"],
    "行业人脉与项目机会": ["招人", "外包", "合作", "需求", "组队", "比赛", "内测", "邀请", "对接", "资源"],
}

DEFAULT_BRIEFING_CONFIG: dict[str, Any] = {
    "granularity": "balanced",  # "concise" | "balanced" | "deep"
    "focusDomains": [
        "AI Agent 与多模型协同",
        "视频/漫剧与创作工作流",
        "开源项目与开发工具",
        "跨境电商与商业变现",
    ],
    "customFocusKeywords": "",
    "ignoredKeywords": "拼好饭, 红包接龙, 砍一刀, 游戏开黑",
    "inheritSyncRules": True,
    "tier2Mode": "selected",  # "selected" (常规群精选干货与链接) | "core_only" (仅采集核心必读信源+私聊)
    "coreSources": [],        # [{ "key": str, "title": str, "platform": "wechat"|"qq", "chatType": "group"|"private" }]
    "excludedSources": [],    # [{ "key": str, "title": str, "platform": "wechat"|"qq", "chatType": "group"|"private" }]
    "dailyAutoEnabled": False,
    "dailyAutoTime": "21:30",
    "weeklyAutoEnabled": False,
    "weeklyAutoWeekday": 6,   # 0=周一 ... 6=周日
    "weeklyAutoTime": "21:00",
    "lastDailyAutoDate": "",
    "lastWeeklyAutoKey": "",
}


def _safe_cfg_dir() -> Path:
    try:
        return qw_common.data_dir()
    except PermissionError:
        d = VAULT_DIR / ".data" / "runtime_state"
        d.mkdir(parents=True, exist_ok=True)
        return d


def _briefing_cfg_file() -> Path:
    return _safe_cfg_dir() / "briefing_config.json"


def _clean_chat_title(t: str) -> str:
    return re.sub(r"^\[QQ\]\s*", "", str(t or ""), flags=re.I).strip()


def load_briefing_config() -> dict[str, Any]:
    out = dict(DEFAULT_BRIEFING_CONFIG)
    out["focusDomains"] = list(DEFAULT_BRIEFING_CONFIG["focusDomains"])
    out["coreSources"] = []
    out["excludedSources"] = []
    p = _briefing_cfg_file()
    if p.is_file():
        try:
            raw = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                for k, v in raw.items():
                    if k in DEFAULT_BRIEFING_CONFIG:
                        out[k] = v
        except Exception:
            pass
    if out.get("granularity") not in ("concise", "balanced", "deep"):
        out["granularity"] = "balanced"
    if out.get("tier2Mode") not in ("selected", "core_only"):
        out["tier2Mode"] = "selected"
    out["weeklyAutoWeekday"] = max(0, min(6, int(out.get("weeklyAutoWeekday") if out.get("weeklyAutoWeekday") is not None else 6)))
    if not isinstance(out.get("focusDomains"), list):
        out["focusDomains"] = list(DEFAULT_BRIEFING_CONFIG["focusDomains"])
    if not isinstance(out.get("coreSources"), list):
        out["coreSources"] = []
    if not isinstance(out.get("excludedSources"), list):
        out["excludedSources"] = []
    return out


def save_briefing_config(patch: dict[str, Any]) -> dict[str, Any]:
    cur = load_briefing_config()
    for k, v in (patch or {}).items():
        if k in DEFAULT_BRIEFING_CONFIG:
            cur[k] = v
    if cur.get("granularity") not in ("concise", "balanced", "deep"):
        cur["granularity"] = "balanced"
    if cur.get("tier2Mode") not in ("selected", "core_only"):
        cur["tier2Mode"] = "selected"
    cur["weeklyAutoWeekday"] = max(0, min(6, int(cur.get("weeklyAutoWeekday") if cur.get("weeklyAutoWeekday") is not None else 6)))
    p = _briefing_cfg_file()
    tmp = p.parent / f".briefing_config.{os.getpid()}.tmp"
    tmp.write_text(json.dumps(cur, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, p)
    return cur


def _split_keywords(raw: str) -> list[str]:
    return [x.strip().lower() for x in re.split(r"[,，、;；\n]+", str(raw or "")) if len(x.strip()) >= 2]


def _build_source_sets(cfg: dict[str, Any]) -> tuple[set[str], set[str]]:
    """返回 (core_keys_and_titles, excluded_keys_and_titles)。"""
    core_set: set[str] = set()
    excl_set: set[str] = set()

    def _collect(arr: list[Any], target: set[str]) -> None:
        for it in (arr or []):
            if isinstance(it, dict):
                k = str(it.get("key") or "").strip()
                t = str(it.get("title") or "").strip()
                if k:
                    target.add(k)
                if t:
                    target.add(t)
                    target.add(_clean_chat_title(t))
            elif isinstance(it, str) and it.strip():
                target.add(it.strip())
                target.add(_clean_chat_title(it.strip()))

    _collect(cfg.get("coreSources") or [], core_set)
    _collect(cfg.get("excludedSources") or [], excl_set)

    if cfg.get("inheritSyncRules", True):
        try:
            import task_manager
            pol = task_manager.load_sync_policy()
            _collect(pol.get("whitelist") or [], core_set)
            _collect(pol.get("blacklist") or [], excl_set)
        except Exception:
            pass
    return core_set, excl_set


def parse_msg_ts(time_str: str) -> int:
    s = (time_str or "").strip()
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M"):
        try:
            return int(dt.datetime.strptime(s, fmt).timestamp())
        except Exception:
            continue
    return 0


def load_todos_text() -> str:
    # 优先读取最新唯一真相源：00_总控台/四象限待办.md（vault/todo_md.py）
    try:
        from vault import todo_md
        store = todo_md.load_store()
        lines: list[str] = []
        for it in (store.get("items") or []):
            if not isinstance(it, dict) or it.get("completed"):
                continue
            lname = str(it.get("list") or "").strip()
            name = str(it.get("name") or "").strip()
            if not name:
                continue
            due = str(it.get("due") or "")[:10]
            due_s = f" (截止 {due})" if due else ""
            lines.append(f"- [{lname}] {name}{due_s}")
        if lines:
            return "\n".join(lines[:30])
    except Exception:
        pass
    if not TODOS_FILE.is_file():
        return "（暂无待办）"
    try:
        data = json.loads(TODOS_FILE.read_text(encoding="utf-8"))
    except Exception:
        return "（待办读取失败）"
    lines = []
    for it in data.get("items") or []:
        if not isinstance(it, dict) or it.get("completed"):
            continue
        lname = it.get("list") or ""
        name = (it.get("name") or "").strip()
        due = str(it.get("due") or "")[:10]
        due_s = f" (截止 {due})" if due else ""
        lines.append(f"- [{lname}] {name}{due_s}")
    return "\n".join(lines[:30]) if lines else "（暂无活跃待办）"


def load_quick_notes_text() -> str:
    if not QUICK_NOTE_FILE.is_file():
        return "（暂无速记）"
    lines = QUICK_NOTE_FILE.read_text(encoding="utf-8", errors="replace").splitlines()
    notes: list[str] = []
    in_fm = False
    for idx, raw in enumerate(lines):
        s = raw.strip()
        if idx == 0 and s == "---":
            in_fm = True
            continue
        if in_fm:
            if s == "---":
                in_fm = False
            continue
        if not s or s.startswith("#") or s.startswith(">"):
            continue
        notes.append(f"- {s}")
    return "\n".join(notes[:20]) if notes else "（暂无速记）"


def collect_window_corpus(
    since_ts: int,
    until_ts: int,
    period: str = "daily",
    cfg: dict[str, Any] | None = None,
) -> dict[str, Any]:
    bcfg = cfg or load_briefing_config()
    is_weekly = period == "weekly"
    gran = bcfg.get("granularity") or "balanced"
    max_total_chars = 400000 if (is_weekly or gran == "deep") else (180000 if gran == "concise" else 280000)

    core_set, excl_set = _build_source_sets(bcfg)
    focus_kws: list[str] = []
    for dom in (bcfg.get("focusDomains") or []):
        focus_kws.extend([k.lower() for k in PRESET_FOCUS_DOMAINS.get(dom, [])])
    focus_kws.extend(_split_keywords(bcfg.get("customFocusKeywords") or ""))
    focus_kws = list(dict.fromkeys([k for k in focus_kws if k]))
    ignore_kws = _split_keywords(bcfg.get("ignoredKeywords") or "")
    tier2_mode = bcfg.get("tier2Mode") or "selected"

    chats, _ = wx_archive.load_catalog()
    since_date = dt.datetime.fromtimestamp(since_ts).strftime("%Y-%m-%d")

    sections: list[tuple[int, str, list[str]]] = []
    all_urls: list[dict[str, str]] = []
    wx_chat_cnt = qq_chat_cnt = wx_msg_cnt = qq_msg_cnt = 0
    core_hit_cnt = regular_hit_cnt = excluded_skip_cnt = 0

    for c in chats:
        last_t = str(c.get("last_time") or "")
        if last_t and last_t[:10] < since_date:
            continue

        uname = str(c.get("username") or "").strip()
        raw_title = str(c.get("title") or c.get("name") or "")
        is_qq = uname.startswith("qq_") or raw_title.startswith("[QQ]")
        src = "QQ" if is_qq else "微信"
        clean_title = _clean_chat_title(raw_title)
        ctype = "群聊" if c.get("chat_type") == "group" else "私聊"

        is_core = (uname and uname in core_set) or (raw_title in core_set) or (clean_title in core_set)
        is_excl = ((uname and uname in excl_set) or (raw_title in excl_set) or (clean_title in excl_set)) and not is_core
        if is_excl or (ctype == "群聊" and not is_core and SHOPPING_SPAM_GROUP_RE.search(clean_title)):
            excluded_skip_cnt += 1
            continue
        if ctype == "群聊" and not is_core and tier2_mode == "core_only":
            excluded_skip_cnt += 1
            continue

        msgs = wx_archive.get_messages(c)
        win_msgs = []
        for m in msgs:
            mts = parse_msg_ts(str(m.get("time") or ""))
            if since_ts <= mts <= until_ts:
                win_msgs.append(m)
        if not win_msgs:
            continue

        kept: list[str] = []
        url_hits_in_chat = 0
        focus_hits_in_chat = 0

        for m in win_msgs:
            txt = str(m.get("content") or "").replace("\r", "").strip()
            if not txt:
                continue
            low_txt = txt.lower()
            urls = [u for u in URL_RE.findall(txt) if not SHOPPING_AFFILIATE_URL_RE.match(u)]

            # Drop user-configured ignored noise keywords unless carrying a valid URL
            if not urls and ignore_kws and any(ik in low_txt for ik in ignore_kws):
                continue

            if urls:
                url_hits_in_chat += len(urls)
                for u in urls:
                    all_urls.append(
                        {
                            "source": f"{src}{ctype}·{clean_title}",
                            "sender": str(m.get("sender") or ""),
                            "time": str(m.get("time") or "")[5:16],
                            "url": u,
                            "context": txt.replace("\n", " ")[:130],
                        }
                    )

            if not urls and NOISE_ONLY_RE.match(txt):
                continue

            has_focus = any(fk in low_txt for fk in focus_kws) if focus_kws else False
            has_tech = bool(TECH_KW_RE.search(txt))
            if has_focus:
                focus_hits_in_chat += 1

            # Tier-specific sampling granularity:
            # - Tier 1 (Core Sources) & Private Chats: preserve discussion flow (>=4 chars)
            # - Tier 2 (Regular Groups): strict high-signal filter (must have URL, file, focus keyword, tech keyword, or >=24 chars substantive statement)
            if ctype == "群聊":
                if is_core:
                    if not urls and len(txt) < 4 and "[文件" not in txt:
                        continue
                else:
                    if not (urls or "[文件" in txt or has_focus or has_tech or len(txt) >= 26):
                        continue

            t_short = str(m.get("time") or "")[5:16]
            sender = str(m.get("sender") or "")
            one_line = re.sub(r"\s+", " ", txt)
            one_line = SECRET_RE.sub("sk-***(已脱敏)", one_line)
            max_line_len = 460 if (is_core or gran == "deep") else 320
            if len(one_line) > max_line_len:
                one_line = one_line[:max_line_len] + "…"
            kept.append(f"[{t_short}] {sender}: {one_line}")

        if not kept:
            continue

        # Per-session line cap based on source tier & period (sized for 200k~1M context models, no morning truncation on 1k+ msg/day groups)
        if is_core:
            per_chat_cap = 3000 if is_weekly else (2000 if gran == "deep" else 1500)
            core_hit_cnt += 1
            tier_tag = "⭐核心必读信源"
        elif ctype == "私聊":
            per_chat_cap = 1200 if is_weekly else 800
            regular_hit_cnt += 1
            tier_tag = "👤私聊直连"
        else:
            per_chat_cap = 1500 if is_weekly else (500 if gran == "concise" else 800)
            regular_hit_cnt += 1
            tier_tag = "📡常规精选信源"

        if len(kept) > per_chat_cap:
            kept = kept[-per_chat_cap:]

        if is_qq:
            qq_chat_cnt += 1
            qq_msg_cnt += len(win_msgs)
        else:
            wx_chat_cnt += 1
            wx_msg_cnt += len(win_msgs)

        prio = (
            (600 if is_core else 0)
            + (140 if ctype == "私聊" else 15)
            + url_hits_in_chat * 22
            + focus_hits_in_chat * 18
            + min(len(kept), 90)
        )
        header = f"### [{tier_tag} | {src}{ctype}] {clean_title}（本时段原消息 {len(win_msgs)} 条，入库 {len(kept)} 条）"
        sections.append((prio, header, kept))

    sections.sort(key=lambda x: x[0], reverse=True)

    packed: list[str] = []
    section_blocks: list[dict[str, Any]] = []
    used_chars = 0
    for _, header, lines in sections:
        full_sec_text = "\n".join([header] + lines)
        section_blocks.append({"header": header, "text": full_sec_text, "chars": len(full_sec_text)})
        if used_chars >= max_total_chars:
            continue
        block = [header]
        for ln in lines:
            if used_chars + len(ln) + 1 > max_total_chars:
                block.append("...(超出单轮上下文上限，多轮 Map-Reduce 模式将完整覆盖全部批次)")
                break
            block.append(ln)
            used_chars += len(ln) + 1
        packed.append("\n".join(block))
        used_chars += len(header) + 2

    return {
        "corpus": "\n\n".join(packed),
        "section_blocks": section_blocks,
        "urls": all_urls,
        "wx_chats": wx_chat_cnt,
        "wx_msgs": wx_msg_cnt,
        "qq_chats": qq_chat_cnt,
        "qq_msgs": qq_msg_cnt,
        "core_chats": core_hit_cnt,
        "regular_chats": regular_hit_cnt,
        "excluded_skipped": excluded_skip_cnt,
        "selected_chats": len(section_blocks),
    }


def partition_briefing_batches(
    section_blocks: list[dict[str, Any]],
    batch_char_limit: int = 150000,
    max_chats_per_batch: int = 35,
) -> list[list[dict[str, Any]]]:
    """
    面向 20 万~百万上下文模型的均衡分批装箱：
    - 默认单批 15 万字 / 最多 35 个会话（约 10~13 万 Tokens），避免碎切成 6 批；
    - 超大单群（如周报单群 >15 万字）按时间顺切分成多段，绝不截断丢弃上午/早期讨论。
    """
    batches: list[list[dict[str, Any]]] = []
    cur: list[dict[str, Any]] = []
    cur_chars = 0
    for blk in section_blocks:
        txt = str(blk.get("text") or "")
        hdr = str(blk.get("header") or "")
        blen = len(txt)
        if not txt:
            continue
        if blen > batch_char_limit:
            if cur:
                batches.append(cur)
                cur = []
                cur_chars = 0
            # 按行切分超大单群，保证全时段零截断
            lines = txt.splitlines()
            part_idx = 1
            part_lines: list[str] = []
            part_chars = 0
            for ln in lines:
                if part_lines and part_chars + len(ln) + 1 > batch_char_limit:
                    batches.append([{"header": f"{hdr}（第{part_idx}段）", "text": "\n".join(part_lines), "chars": part_chars}])
                    part_idx += 1
                    part_lines = [f"{hdr}（续第{part_idx}段）"]
                    part_chars = len(part_lines[0])
                part_lines.append(ln)
                part_chars += len(ln) + 1
            if part_lines:
                batches.append([{"header": f"{hdr}（第{part_idx}段）", "text": "\n".join(part_lines), "chars": part_chars}])
            continue
        if cur and (cur_chars + blen > batch_char_limit or len(cur) >= max_chats_per_batch):
            batches.append(cur)
            cur = []
            cur_chars = 0
        cur.append(blk)
        cur_chars += blen
    if cur:
        batches.append(cur)
    return batches


def _emit_progress(msg: str, pct: int | None = None) -> None:
    try:
        if pct is not None:
            print(f"BRIEFING_PROGRESS: {max(0, min(100, int(pct)))}|{msg}", file=sys.stderr, flush=True)
        else:
            print(f"BRIEFING_PROGRESS: {msg}", file=sys.stderr, flush=True)
    except Exception:
        pass


def run_mapreduce_briefing(
    window_label: str,
    stats: dict[str, Any],
    todos_text: str,
    notes_text: str,
    period: str,
    bcfg: dict[str, Any],
    used_engine: str,
    used_model: str | None,
) -> tuple[bool, str, str, int]:
    """
    多轮 Map-Reduce 简报引擎：
    - 若总量 <= 1 批（<24k 字），直出单轮；
    - 若多批（活跃群聊多/周报），逐批 Map 提炼结构化干货并落盘缓存，最后 Reduce 终轮去重合成标准模板。
    返回: (ai_ok, body, final_engine, batch_count)
    """
    blocks = stats.get("section_blocks") or []
    batches = partition_briefing_batches(blocks, batch_char_limit=150000, max_chats_per_batch=35)
    if len(batches) <= 1:
        _emit_progress(f"单轮大上下文全量精炼中（{len(blocks)} 个活跃会话）...", 45)
        prompt = build_codex_prompt(window_label, stats, todos_text, notes_text, period=period, cfg=bcfg)
        ai_ok, ai_out, eng_out = ai_gateway.complete(prompt, engine=used_engine, model=used_model)
        _emit_progress("正在写入知识库...", 96)
        return ai_ok, (ai_out if ai_ok else build_fallback_body(stats, ai_out)), eng_out, 1

    import concurrent.futures

    focus_list = list(bcfg.get("focusDomains") or [])
    custom_kw = str(bcfg.get("customFocusKeywords") or "").strip()
    if custom_kw:
        focus_list.append(custom_kw)
    focus_desc = "、".join(focus_list) if focus_list else "技术工具、项目协作、行业实测与商业信息"
    ignore_desc = str(bcfg.get("ignoredKeywords") or "").strip() or "水群闲聊、红包拼单、无关八卦"

    cache_dir = VAULT_DIR / ".data" / "briefing_batches"
    cache_dir.mkdir(parents=True, exist_ok=True)
    run_tag = dt.datetime.now().strftime("%Y%m%d_%H") + f"_{period}"

    total_b = len(batches)
    map_outputs: list[str] = [""] * total_b
    final_eng = used_engine
    _emit_progress(f"启动 {min(3, total_b)} 路并发提炼（共 {total_b} 批，覆盖 {len(blocks)} 个活跃会话）...", 20)

    def _run_one_batch(idx: int, batch: list[dict[str, Any]]) -> tuple[int, str, str]:
        batch_corpus = "\n\n".join(str(b.get("text") or "") for b in batch)
        map_prompt = f"""你是个人知识助理，正在执行《{'每周' if period == 'weekly' else '每日'}双端简报》的第 {idx}/{total_b} 批初提炼任务（时间窗：{window_label}）。

【要求】
1. 重点关注：{focus_desc}；彻底忽略：{ignore_desc}。
2. 必须完整保留原始平台与会话出处标记（如 `[微信·群名]`、`[QQ·群名]` / 分享人），严禁混淆微信和 QQ。
3. 聊天中的有效 URL / GitHub 仓库 / 工具链接必须原样保留，不要截断。
4. 仅输出本批次的结构化要点（分 4 小节：核心干货与工具、链接清单、高价值观点、私聊/待办与承诺线索），如果没有某类内容就写“无”，不要写客套话。

【第 {idx}/{total_b} 批原始语料（含 {len(batch)} 个活跃会话）】
{batch_corpus}
"""
        ok_m, out_m, eng_m = ai_gateway.complete(map_prompt, engine=used_engine, model=used_model)
        if ok_m and out_m.strip():
            try:
                (cache_dir / f"{run_tag}_b{idx}.md").write_text(out_m.strip() + "\n", encoding="utf-8")
            except Exception:
                pass
            return idx, f"=== 第 {idx}/{total_b} 批提炼成果 ===\n{out_m.strip()}", eng_m or ""
        return idx, f"=== 第 {idx}/{total_b} 批（模型超时降级原文摘录）===\n{batch_corpus[:2000]}", eng_m or ""

    done_b = 0
    with concurrent.futures.ThreadPoolExecutor(max_workers=min(3, total_b)) as pool:
        futs = [pool.submit(_run_one_batch, idx, batch) for idx, batch in enumerate(batches, 1)]
        for fut in concurrent.futures.as_completed(futs):
            idx_r, txt_r, eng_r = fut.result()
            map_outputs[idx_r - 1] = txt_r
            if eng_r:
                final_eng = eng_r
            done_b += 1
            pct_b = min(88, 22 + int(done_b * 65 / max(1, total_b)))
            _emit_progress(f"并发提炼已完成 {done_b}/{total_b} 批...", pct_b)

    map_outputs = [x for x in map_outputs if x]

    if not map_outputs:
        return False, build_fallback_body(stats, "多轮分批提炼全部失败"), final_eng, total_b

    _emit_progress(f"全部 {total_b} 批初提炼完成，正在终轮汇总去重与成稿...", 90)
    combined_stats = dict(stats)
    combined_stats["corpus"] = "\n\n".join(map_outputs)
    reduce_prompt = build_codex_prompt(window_label, combined_stats, todos_text, notes_text, period=period, cfg=bcfg)
    reduce_prompt += "\n\n【终轮汇总特别指令】上方语料已经过分批初提炼，请你做跨批去重、合并同主题进展、按关注偏好排序，并严格按固定 4 节模板输出最终成稿。"
    ok_r, out_r, eng_r = ai_gateway.complete(reduce_prompt, engine=used_engine, model=used_model)
    if eng_r:
        final_eng = eng_r
    if ok_r and out_r.strip():
        return True, out_r, final_eng, total_b
    # 终轮失败时直接拼接各批成果作为兜底，不丢失已消耗的 Map 成果
    fallback_merged = "## 一、多轮分批提炼汇总（终轮合成超时，已保留各批成果）\n\n" + "\n\n".join(map_outputs)
    return True, fallback_merged, final_eng, total_b


def build_codex_prompt(
    window_label: str,
    stats: dict[str, Any],
    todos_text: str,
    notes_text: str,
    period: str = "daily",
    cfg: dict[str, Any] | None = None,
) -> str:
    bcfg = cfg or load_briefing_config()
    is_weekly = period == "weekly"
    gran = bcfg.get("granularity") or "balanced"
    focus_list = list(bcfg.get("focusDomains") or [])
    custom_kw = str(bcfg.get("customFocusKeywords") or "").strip()
    if custom_kw:
        focus_list.append(f"自定义重点词：{custom_kw}")
    focus_desc = "、".join(focus_list) if focus_list else "技术工具、项目协作、行业实测与有效商业信息"
    ignore_desc = str(bcfg.get("ignoredKeywords") or "").strip() or "闲聊水群、表情斗图、红包拼单、无关八卦"

    if gran == "concise":
        gran_rule = "【摘取深度：⚡ 极简速览】仅保留全时段最核心的 3~4 个高价值主题，每条核心要点严格 ≤40 字，一眼扫完结论。"
    elif gran == "deep":
        gran_rule = "【摘取深度：🔬 深度详实】提炼 8~12 个完整专题卡片；对于标注为「⭐核心必读信源」的内容，必须完整还原具体技术方案/配置参数、正反观点交锋、关键发言人实测结论与踩坑细节（每条核心要点可展开至 2~3 句完整干货）。"
    else:
        gran_rule = "【摘取深度：⚖️ 标准均衡】提炼 5~7 个高价值结构化卡片，兼顾结论清晰度与关键参数/踩坑提示（每条要点 1~2 句精炼干货）。"

    if is_weekly:
        role_intro = f"你是我的个人知识主编。请通读下面过去一周【{window_label}】按信源分级采集的微信与 QQ 记录，替我提炼一份**跨度 7 天、有脉络综述感的《每周双端深度周报》**。"
        tmpl_block = """【固定结构模板（请严格对齐层级与列名，前端会自动解析沉淀资源与跟进）】
## 一、本周核心主线与技术/业务演进
（不要写成零散流水账！请按专题归纳本周反复讨论或持续推进的核心主线，每个主线用 `### 序号. 专题名称`）：
### 1. 专题名称
- **来源**：必须标明平台前缀，格式为 `[QQ·群名/人名]` 或 `[微信·群名/人名]` / 关键贡献人
- **核心要点**：讲清本周围绕该专题达成了什么新方案、实测进展或关键工具组合
- **避坑/注意**：本周暴露出的关键风险、封号/限流/踩坑结论（无则省略）

## 二、链接与资源清单
严格使用 4 列 Markdown 表格（完整汇总本周全部高价值开源仓库、文档与工具 URL，严禁截断）：
| 资源名称 | 分享人 · 来源 | 链接 / 文件 | 一句话价值 |

## 三、关键人物观点与跨群信息碰撞
用 `### 序号. 议题名称` 提炼本周最有启发的人物独到打法或跨群互补线索：
- **来源**：`[QQ·群名]` 或 `[微信·群名]`
- **核心观点**：谁提出了什么实战方法论或真实行业数据
- **结论/启发**：对你当前项目或人脉协作的直接参考价值

## 四、私聊重点 & 下周优先跟进
严格使用 3 列 Markdown 表格（「对象 / 群」列带 `[QQ·...]` 或 `[微信·...]` 标识）：
| 对象 / 群 | 事情 | 建议动作 |"""
    else:
        role_intro = f"你是我的个人知识助理。请仔细阅读下面时间窗【{window_label}】按信源分级采集的本机微信与 QQ 记录，替我提炼一份**定制化、高信息密度的《每日双端简报》**。"
        tmpl_block = """【固定结构模板（请严格对齐层级与列名）】
## 一、核心知识与工具分享
每个主题固定用 `### 序号. 简短标题`：
### 1. 主题名称
- **来源**：必须标明平台前缀，格式为 `[QQ·群名/人名]` 或 `[微信·群名/人名]` / 分享人
- **核心要点**：讲清是什么工具/知识、解决什么问题、关键参数或实测结论
- **避坑/注意**：提示风险、成本或限制（无则省略此行）

## 二、链接与资源清单
严格使用 4 列 Markdown 表格（「分享人 · 来源」列请带上 `[QQ·...]` 或 `[微信·...]` 平台标识）：
| 资源名称 | 分享人 · 来源 | 链接 / 文件 | 一句话价值 |

## 三、高价值讨论与观点
用 `### 序号. 议题名称` 列出真正有启发的讨论：
- **来源**：`[QQ·群名]` 或 `[微信·群名]`
- **核心观点**：谁提出了什么打法/思路
- **结论/启发**：一句话总结对你的参考价值

## 四、私聊重点 & 待办跟进
严格使用 3 列 Markdown 表格（每行一条可执行动作，「对象 / 群」列带 `[QQ·...]` 或 `[微信·...]` 标识）：
| 对象 / 群 | 事情 | 建议动作 |"""

    return f"""{role_intro}

【个人偏好与出处权重规划（极其重要，严格执行）】
1. **信源优先级**：语料中带有 `[⭐核心必读信源]` 标记的群聊/联系人是我重点盯防的核心出处，必须优先完整提炼其中的核心方案与讨论；`[📡常规精选信源]` 仅提取明确符合我关注偏好的硬核干货或开源链接，绝不为了凑字数硬塞水群杂讯。
2. **我的重点关注偏好**：{focus_desc}。凡命中上述方向的内容请优先排在前面并写清细节。
3. **主动屏蔽与降噪**：彻底忽略 {ignore_desc}。
4. {gran_rule}
5. **链接原样保留 & 直接输出正文**：聊天里出现的有效 URL 必须完整原样放进「链接与资源清单」表格；直接从 `## 一、...` 开始输出 Markdown，不要 YAML frontmatter、不要客套开场白。

{tmpl_block}

---
【我当前的四象限待办】
{todos_text}

【我当前的速记本】
{notes_text}

【本时段分级采集语料】（核心信源 {stats['core_chats']} 个 + 常规信源 {stats['regular_chats']} 个，已排除 {stats['excluded_skipped']} 个；微信 {stats['wx_chats']} 会话/{stats['wx_msgs']} 条，QQ {stats['qq_chats']} 会话/{stats['qq_msgs']} 条）
{stats['corpus'] if stats['corpus'] else '（本时段无符合偏好规划的新增消息）'}
"""


def build_fallback_body(stats: dict[str, Any], error_msg: str) -> str:
    lines = [
        f"> ⚠️ **AI 自动提炼失败**（已降级为原始链接与线索清单，水位未推进，下次将重试）：`{error_msg}`",
        "",
        "## 本时段捕获到的链接与资源",
    ]
    if not stats["urls"]:
        lines.append("- 本时段未检测到外部链接")
    else:
        seen = set()
        for u in stats["urls"]:
            if u["url"] in seen:
                continue
            seen.add(u["url"])
            lines.append(f"- **{u['source']}** · {u['sender']}（{u['time']}）：{u['url']} — {u['context']}")
    return "\n".join(lines)


def generate_briefing(
    period: str = "daily",
    hours: float = 0,
    engine: str | None = None,
    model: str | None = None,
    no_ai: bool = False,
) -> dict[str, Any]:
    BRIEFING_DIR.mkdir(parents=True, exist_ok=True)
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)

    is_weekly = period == "weekly"
    bcfg = load_briefing_config()
    now_dt = dt.datetime.now()
    until_ts = int(now_dt.timestamp())

    state: dict[str, Any] = {}
    if STATE_FILE.is_file():
        try:
            state = json.loads(STATE_FILE.read_text(encoding="utf-8"))
        except Exception:
            state = {}

    if hours and hours > 0:
        since_ts = until_ts - int(hours * 3600)
    elif is_weekly:
        since_ts = until_ts - 7 * 24 * 3600
    elif state.get("last_until_ts"):
        last_ts = int(state["last_until_ts"])
        gap = until_ts - last_ts
        if gap < 600:
            since_ts = until_ts - 16 * 3600
        elif gap > 36 * 3600:
            since_ts = until_ts - 24 * 3600
        else:
            since_ts = last_ts
    else:
        since_ts = until_ts - 24 * 3600

    since_str = dt.datetime.fromtimestamp(since_ts).strftime("%Y-%m-%d %H:%M")
    until_str = now_dt.strftime("%Y-%m-%d %H:%M")
    window_label = f"{since_str} ～ {until_str}"

    # Pre-sync WeChat + QQ incremental archives on-demand so daily/weekly briefings always capture fresh messages
    wx_sync_script = ROOT_DIR / "tools" / "sync_rion_wechat_to_archive.py"
    qq_sync_script = ROOT_DIR / "tools" / "sync_qq_to_archive.py"
    rion_venv_py = Path.home() / ".local" / "share" / "rion-wechat-cli" / "venv" / "bin" / "python"
    sync_py = str(rion_venv_py) if rion_venv_py.is_file() else sys.executable
    qq_chained_ok = False
    if wx_sync_script.is_file():
        try:
            wx_proc = subprocess.run([sync_py, "-X", "utf8", str(wx_sync_script), "--quick"], capture_output=True, text=True, timeout=120)
            if wx_proc.returncode == 0 and '"qq_synced": true' in (wx_proc.stdout or ""):
                qq_chained_ok = True
        except Exception:
            pass
    if not qq_chained_ok and qq_sync_script.is_file():
        try:
            subprocess.run([sync_py, "-X", "utf8", str(qq_sync_script), "--quick"], capture_output=True, timeout=90)
        except Exception:
            pass

    todos_text = load_todos_text()
    notes_text = load_quick_notes_text()
    stats = collect_window_corpus(since_ts, until_ts, period=period, cfg=bcfg)

    used_engine = engine
    used_model = model
    if not used_engine:
        mod_eng, mod_mod = qw_common.resolve_module_engine_model("briefing")
        if mod_eng:
            used_engine = mod_eng
            if not used_model:
                used_model = mod_mod
    if not used_engine:
        used_engine = ai_gateway.get_gateway_cfg().get("backgroundEngine", "claude_cli")
    batch_count = 1
    if no_ai:
        ai_ok, body = False, build_fallback_body(stats, "用户指定 --no-ai")
    elif not stats.get("section_blocks") and not stats["corpus"]:
        ai_ok = True
        body = (
            "## 一、核心知识与工具分享\n- 本时段内核心与常规信源暂无符合偏好规划的新增干货消息。\n\n"
            "## 四、当前待办与速记提醒\n" + todos_text + "\n"
        )
    else:
        ai_ok, body, used_engine, batch_count = run_mapreduce_briefing(
            window_label, stats, todos_text, notes_text, period=period, bcfg=bcfg, used_engine=used_engine, used_model=used_model
        )

    base_id = now_dt.strftime("%Y-%m-%d_%H-%M")
    snap_id = f"{base_id}_weekly" if is_weekly else base_id
    md_path = BRIEFING_DIR / f"{snap_id}.md"
    if md_path.exists():
        sec_id = now_dt.strftime("%Y-%m-%d_%H-%M-%S")
        snap_id = f"{sec_id}_weekly" if is_weekly else sec_id
        md_path = BRIEFING_DIR / f"{snap_id}.md"

    gran_lbl = {"concise": "极简速览", "balanced": "标准均衡", "deep": "深度详实"}.get(bcfg.get("granularity") or "balanced", "标准均衡")
    title_prefix = "📅 每周双端深度周报" if is_weekly else "📰 每日双端简报"
    tag_type = "每周周报" if is_weekly else "每日简报"

    header = "\n".join(
        [
            "---",
            f"id: {snap_id}",
            f"period: {'weekly' if is_weekly else 'daily'}",
            f"granularity: {bcfg.get('granularity') or 'balanced'}",
            f"window: \"{window_label}\"",
            f"generated: {now_dt.strftime('%Y-%m-%d %H:%M:%S')}",
            f"ai_engine: {used_engine}",
            f"ai_ok: {'true' if ai_ok else 'false'}",
            f"tags: [{tag_type}, AI提炼]",
            "---",
            "",
            f"# {title_prefix} · {now_dt.strftime('%Y-%m-%d %H:%M')}",
            "",
            f"> 时间窗：{window_label} ｜ 模式：{tag_type}·{gran_lbl} ｜ 核心信源 {stats['core_chats']} + 常规 {stats['regular_chats']}（已排除 {stats['excluded_skipped']}） ｜ 微信 {stats['wx_chats']} 会话({stats['wx_msgs']} 条) + QQ {stats['qq_chats']} 会话({stats['qq_msgs']} 条) ｜ 捕获链接 {len(stats['urls'])} 条",
            "",
        ]
    )
    md_path.write_text(header + body.strip() + "\n", encoding="utf-8")

    if ai_ok and not is_weekly:
        state["last_until_ts"] = until_ts
        state["last_snap_id"] = snap_id
        state["last_updated"] = now_dt.strftime("%Y-%m-%d %H:%M:%S")
        STATE_FILE.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    elif ai_ok and is_weekly:
        state["last_weekly_until_ts"] = until_ts
        state["last_weekly_snap_id"] = snap_id
        STATE_FILE.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")

    # Sync permanent resource library md
    try:
        import briefing_digest
        briefing_digest.build_digest()
    except Exception:
        pass

    # Auto-sync briefing Section 4 actionable items to Quadrant Todos (Option A: Smart Routing + Strict Dedup)
    todos_sync_res = {"added": 0, "skipped_dup": 0, "items": []}
    if ai_ok and body.strip():
        try:
            todos_sync_res = sync_briefing_todos_to_quadrant(body, snap_id)
        except Exception:
            pass

    return {
        "ok": ai_ok,
        "id": snap_id,
        "period": "weekly" if is_weekly else "daily",
        "window": window_label,
        "md_path": str(md_path),
        "wx_chats": stats["wx_chats"],
        "wx_msgs": stats["wx_msgs"],
        "qq_chats": stats["qq_chats"],
        "qq_msgs": stats["qq_msgs"],
        "core_chats": stats["core_chats"],
        "regular_chats": stats["regular_chats"],
        "urls_captured": len(stats["urls"]),
        "todos_added": todos_sync_res.get("added", 0),
        "todos_skipped_dup": todos_sync_res.get("skipped_dup", 0),
    }


def _norm_todo_key(text: str) -> str:
    s = re.sub(r"\[(?:微信|QQ)[^\]]*\]|【[^】]*】", "", str(text or ""))
    s = re.sub(r"[\s`*_~·•,，。；;：:！？!?()（）\-—/]+", "", s).lower()
    return s[:40]


def sync_briefing_todos_to_quadrant(body: str, snap_id: str, max_add: int = 8) -> dict[str, Any]:
    """
    方案 A 智能分流：自动解析简报第 4 节「私聊重点 & 待办跟进」表格，去重后写入四象限待办.md：
      - 明确私聊跟进/承诺/回复/客户对接 → 「重要不紧急」
      - 群聊工具调研/体验/灵感探索 → 「灵感池」
      - 绝不自动写入「重要紧急」，避免打乱当前核心优先级。
    """
    from vault import todo_md

    m_sec = re.search(r"##\s*四[^\n]*\n([\s\S]*?)(?:\n##\s|$)", body or "")
    if not m_sec:
        return {"added": 0, "skipped_dup": 0, "items": []}
    sec_txt = m_sec.group(1)

    rows: list[tuple[str, str, str]] = []
    for raw_ln in sec_txt.splitlines():
        ln = raw_ln.strip()
        if not ln.startswith("|") or not ln.endswith("|"):
            continue
        cells = [c.strip().strip("*`") for c in ln.strip("|").split("|")]
        if len(cells) < 3:
            continue
        c0, c1, c2 = cells[0], cells[1], cells[2]
        if not c1 or set(c0) <= {"-", ":", " "} or "对象" in c0 or "事情" in c1:
            continue
        if any(x in (c0 + c1) for x in ("暂无", "无待办", "无新增", "（无）")) and len(c1) < 12:
            continue
        rows.append((c0, c1, c2))

    if not rows:
        return {"added": 0, "skipped_dup": 0, "items": []}

    store = todo_md.load_store()
    existing_keys: set[str] = set()
    for it in (store.get("items") or []):
        if isinstance(it, dict):
            k = _norm_todo_key(str(it.get("name") or ""))
            if k:
                existing_keys.add(k)

    research_re = re.compile(r"调研|试用|体验|部署|探索|研究|了解|参考|看看|学习|收藏|开源|工具|插件|工作流")
    followup_re = re.compile(r"私聊|回复|跟进|确认|发给|发送|约定|截止|汇报|对齐|联系|反馈|报价|合同|交付|核对|同步进度")

    added_items: list[dict[str, str]] = []
    skipped_dup = 0
    for src_col, matter, action in rows:
        if len(added_items) >= max_add:
            break
        clean_src = re.sub(r"\s+", " ", src_col).strip()
        title_core = matter.strip()
        if len(title_core) < 4 and action:
            title_core = action.strip()
        if not title_core:
            continue
        full_title = f"{clean_src}：{title_core}" if (clean_src and clean_src not in title_core) else title_core
        if len(full_title) > 90:
            full_title = full_title[:89] + "…"

        nk = _norm_todo_key(full_title)
        nk_core = _norm_todo_key(title_core)
        if any((nk and (nk in ek or ek in nk)) or (nk_core and len(nk_core) >= 8 and (nk_core in ek or ek in nk_core)) for ek in existing_keys):
            skipped_dup += 1
            continue

        combined = f"{clean_src} {matter} {action}"
        is_research = bool(research_re.search(combined)) and not bool(followup_re.search(combined))
        target_list = "灵感池" if is_research else "重要不紧急"
        note_body = f"来源简报：{snap_id} | 来源：{clean_src}" + (f"\n建议动作：{action}" if action else "")

        res = todo_md.execute_action("add", payload={"list": target_list, "name": full_title, "body": note_body})
        if res.get("ok", True) and res.get("id"):
            existing_keys.add(nk)
            if nk_core:
                existing_keys.add(nk_core)
            added_items.append({"list": target_list, "title": full_title})

    return {"added": len(added_items), "skipped_dup": skipped_dup, "items": added_items}


def main() -> None:
    parser = argparse.ArgumentParser(description="生成 AI 提炼版每日/每周双端简报（支持出处分级与个人偏好）")
    parser.add_argument("cmd", nargs="?", default="generate", help="可选子命令：generate（默认）| get-config")
    parser.add_argument("--period", choices=["daily", "weekly"], default="daily", help="daily=每日简报，weekly=7天深度周报")
    parser.add_argument("--hours", type=float, default=0, help="手动指定回看最近 N 小时")
    parser.add_argument("--engine", default=None, help="指定引擎")
    parser.add_argument("--model", default=None, help="指定具体模型 ID")
    parser.add_argument("--no-ai", action="store_true", help="跳过 AI 提炼，仅输出链接与原始统计")
    args = parser.parse_args()

    if args.cmd == "get-config":
        print(json.dumps(load_briefing_config(), ensure_ascii=False, indent=2))
        return

    res = generate_briefing(
        period=args.period,
        hours=args.hours,
        engine=args.engine,
        model=args.model,
        no_ai=args.no_ai,
    )
    print(json.dumps(res, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
