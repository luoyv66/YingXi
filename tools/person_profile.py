#!/usr/bin/env python3
"""
Obsidian 关系库人物卡（01_关系库/人物/*.md）读写 + 智能增量画像更新引擎。
- 100% 兼容 01_关系库/系统与归档/模板/TPL_人物卡.md 的 14 项 YAML 笔记属性与四段式结构；
- 自动对接 01_关系库/人物/人物库.base；
- 支持「有新聊天才触发、无新聊天零消耗」的增量更新状态追踪（.data/profile_sync_state.json）；
- 严格遵守 01_关系库/AGENTS.md 红线：AI 增量更新绝不覆盖用户手填字段，绝不写入密码/验证码等隐私。
"""
from __future__ import annotations

import argparse
import concurrent.futures
import datetime as dt
import fcntl
import hashlib
import json
import os
import re
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any

_SYNC_STATE_LOCK = threading.Lock()
_PERSON_IDX_LOCK = threading.Lock()
_PERSON_IDX_CACHE: dict[str, Any] = {"sig": None, "map": {}}

TOOLS_DIR = Path(__file__).resolve().parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import ai_gateway
import qw_common
import wx_archive

YAML_ORDER = [
    "aliases",
    "wechat_remark",
    "gender",
    "age",
    "city",
    "phone",
    "company",
    "role",
    "source",
    "friction_stage",
    "tags",
    "status",
    "last_contact",
    "next_step",
]
LIST_FIELDS = {"aliases", "tags"}
FRICTION_STAGES = ["仅认识", "闲聊熟悉[橡皮靠近]", "单次摩擦", "双向互助", "核心桥梁"]
STATUS_CHOICES = ["常联系", "跟进中", "自然保留"]
_MEDIA_TAG_RE = re.compile(r"\[\[(IMG|FILE|VIDEO|FACE)\|([^\]]+)\]\]")


def _persons_dir() -> Path:
    d = qw_common.vault_root() / "01_关系库" / "人物"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _groups_dir() -> Path:
    d = qw_common.vault_root() / "02_专题库" / "群聊档案"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _list_group_members(msgs: list[dict[str, Any]], limit: int = 18) -> list[dict[str, Any]]:
    """统计群聊中真实活跃成员（排除本人），用于精准分流查看/剖析每个人的独立档案。"""
    skip_names = qw_common.owner_skip_names()
    counts: dict[str, int] = {}
    last_date: dict[str, str] = {}
    for m in msgs:
        s = str(m.get("sender") or "").strip()
        if s in skip_names:
            continue
        counts[s] = counts.get(s, 0) + 1
        d = str(m.get("time") or "")[:10]
        if d:
            last_date[s] = d
    ranked = sorted(counts.items(), key=lambda kv: kv[1], reverse=True)[:limit]
    out = []
    for name, cnt in ranked:
        has_card = find_person_file(name) is not None
        out.append({"name": name, "count": cnt, "lastDate": last_date.get(name, ""), "hasCard": has_card})
    return out


MAX_PROFILE_MSGS = 65000
MAX_TOTAL_CHARS = 500000   # 硬顶约 45~60 万 Tokens，兼顾百万上下文与费用可控
CHUNK_CHARS = 100000       # 单次/单段约 8~12 万 Tokens，减少分段提速且兼容 200K 通道
_NOISE_EXACT = {
    "[图片]", "[表情]", "[动画表情]", "[视频]", "[语音]", "[卡片消息]", "[红包]", "[通话]",
    "哈哈", "哈哈哈", "哈哈哈哈", "嗯", "嗯嗯", "哦", "哦哦", "好", "好的", "好哒", "行", "ok", "OK",
    "收到", "+1", "1", "?", "？", "。", "...", "……", "6", "666", "牛", "厉害", "谢谢", "感谢", "早", "晚安",
}
_RION_VENV_PY = Path.home() / ".local" / "share" / "rion-wechat-cli" / "venv" / "bin" / "python"


def _chunks_cache_dir() -> Path:
    d = qw_common.vault_root() / ".data" / "profile_chunks"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _fetch_direct_group_members(username: str) -> tuple[bool, list[dict[str, Any]], int, int]:
    """直连原库毫秒级拉取群聊全量成员花名册（含未发言潜水和历史全量发言数统计）。"""
    if not username:
        return False, [], 0, 0
    reader = TOOLS_DIR / "db_history_reader.py"
    if not reader.is_file():
        return False, [], 0, 0
    try:
        py_exe = str(_RION_VENV_PY) if _RION_VENV_PY.is_file() else sys.executable
        proc = subprocess.run(
            [py_exe, "-X", "utf8", str(reader), username, "--members-only"],
            capture_output=True,
            text=True,
            timeout=18,
        )
        if proc.returncode != 0 or not proc.stdout.strip():
            return False, [], 0, 0
        data = json.loads(proc.stdout)
        if not data.get("ok") or not isinstance(data.get("members"), list):
            return False, [], 0, 0
        return (
            True,
            data["members"],
            int(data.get("totalAll") or 0),
            int(data.get("latestTs") or 0),
        )
    except Exception:
        return False, [], 0, 0


def _fetch_direct_db_messages(username: str, after_ts: int = 0, max_msgs: int = MAX_PROFILE_MSGS) -> tuple[bool, list[dict[str, Any]], int]:
    """直连本地只读库拉取单会话全量/零缺口增量消息（QQ/微信通用，失败则优雅回退 .md 归档）。"""
    if not username:
        return False, [], 0
    reader = TOOLS_DIR / "db_history_reader.py"
    if not reader.is_file():
        return False, [], 0
    try:
        py_exe = str(_RION_VENV_PY) if _RION_VENV_PY.is_file() else sys.executable
        proc = subprocess.run(
            [py_exe, "-X", "utf8", str(reader), username, "--after-ts", str(max(0, int(after_ts))), "--max-msgs", str(max_msgs)],
            capture_output=True,
            text=True,
            timeout=25,
        )
        if proc.returncode != 0 or not proc.stdout.strip():
            return False, [], 0
        data = json.loads(proc.stdout)
        if not data.get("ok"):
            return False, [], 0
        msgs = data.get("messages") or []
        total_all = int(data.get("totalAll") or len(msgs))
        return True, msgs, total_all
    except Exception:
        return False, [], 0


def _denoise_and_merge_msgs(msgs: list[dict[str, Any]], max_per_msg: int = 360) -> tuple[list[str], int]:
    """本地零成本去噪与连发合并：过滤纯媒体/水贴，合并 2 分钟内同人连发，通常可省 50~65% Token。"""
    merged_items: list[tuple[str, int, str, list[str]]] = []
    raw_valid = 0
    for m in msgs:
        raw_c = _clean_media_line(m.get("content") or "")
        # 去掉纯表情/媒体占位后检查是否还有实质文字
        stripped = re.sub(r"\[(?:图片|表情|动画表情|视频|语音|卡片消息|红包|通话)\]", "", raw_c).strip()
        if not stripped or stripped in _NOISE_EXACT or (len(stripped) <= 2 and not any(ch.isdigit() for ch in stripped)):
            continue
        raw_valid += 1
        sender = str(m.get("sender") or "").strip() or "未知"
        t_str = str(m.get("time") or "")[5:16]
        ts = int(m.get("ts") or 0) or _msg_ts(m)
        piece = stripped[:max_per_msg]
        if merged_items and merged_items[-1][2] == sender and abs(ts - merged_items[-1][1]) <= 120 and len(merged_items[-1][3]) < 5:
            if piece != merged_items[-1][3][-1]:
                merged_items[-1][3].append(piece)
        else:
            merged_items.append((t_str, ts, sender, [piece]))
    lines = [f"[{t}] {s}: {'；'.join(parts)}" for t, _, s, parts in merged_items]
    return lines, raw_valid


def _split_into_chunks(lines: list[str], chunk_chars: int = CHUNK_CHARS) -> list[list[str]]:
    chunks: list[list[str]] = []
    cur: list[str] = []
    acc = 0
    for ln in lines:
        ln_len = len(ln) + 1
        if cur and acc + ln_len > chunk_chars:
            chunks.append(cur)
            cur = [ln]
            acc = ln_len
        else:
            cur.append(ln)
            acc += ln_len
    if cur:
        chunks.append(cur)
    return chunks


def _summarize_chunk_cached(
    cache_namespace: str,
    chunk_idx: int,
    total_chunks: int,
    chunk_lines: list[str],
    subject_desc: str,
    focus_instruction: str,
    engine: str | None,
    model: str | None,
) -> tuple[bool, str, bool]:
    """带本地磁盘缓存的分段 Map 提炼：已提炼过的历史分段零成本复用。"""
    text_block = "\n".join(chunk_lines)
    h = hashlib.md5(f"{cache_namespace}|{focus_instruction[:80]}|{text_block}".encode("utf-8")).hexdigest()[:20]
    cf = _chunks_cache_dir() / f"chunk_{h}.json"
    if cf.is_file():
        try:
            cached = json.loads(cf.read_text(encoding="utf-8"))
            if cached.get("summary"):
                return True, str(cached["summary"]), True
        except Exception:
            pass

    t_first = chunk_lines[0][:14] if chunk_lines else ""
    t_last = chunk_lines[-1][:14] if chunk_lines else ""
    prompt = f"""你是用户的深度档案提炼助手。正在对「{subject_desc}」的全量历史进行分段提炼（当前为第 {chunk_idx}/{total_chunks} 段，时间跨度 {t_first} ~ {t_last}）。
{focus_instruction}

请用简洁高密度的要点总结本阶段（约 400~700 字），严格基于原话保留：
1. 本阶段暴露出的真实性格/行事风格/语气特征（附具体表现）；
2. 核心所求、痛点、关注议题或关键项目；
3. 明显的偏好/喜欢 与 反感/雷区；
4. 关键互动对象、群内生态位/口碑变化、或值得验证的承诺与行为规律。

【第 {chunk_idx}/{total_chunks} 段去噪聊天记录（共 {len(chunk_lines)} 行）】
{text_block}"""

    ok, out, _ = ai_gateway.complete(prompt, engine=engine, model=model)
    if not ok:
        return False, out, False
    summary = out.strip()
    try:
        cf.write_text(
            json.dumps({"idx": chunk_idx, "span": f"{t_first}~{t_last}", "summary": summary}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    except Exception:
        pass
    return True, summary, False


def _pack_full_history(lines: list[str], max_chars: int = MAX_TOTAL_CHARS) -> tuple[list[str], bool]:
    """保留全部聊天脉络；仅在超大历史超过上限时，按「早期15% + 中期15% + 近期70%」保底全周期视角。"""
    if not lines:
        return [], False
    total_len = sum(len(x) + 1 for x in lines)
    if total_len <= max_chars:
        return lines, False
    # 分段取样：确保既能看到初次接触的基线，又能完整覆盖近期全部互动
    b_early = int(max_chars * 0.15)
    b_mid = int(max_chars * 0.15)
    b_recent = max_chars - b_early - b_mid

    early: list[str] = []
    acc = 0
    for ln in lines:
        if acc + len(ln) + 1 > b_early:
            break
        early.append(ln)
        acc += len(ln) + 1

    recent: list[str] = []
    acc = 0
    for ln in reversed(lines):
        if acc + len(ln) + 1 > b_recent:
            break
        recent.append(ln)
        acc += len(ln) + 1
    recent.reverse()

    mid_start = len(early)
    mid_end = max(mid_start, len(lines) - len(recent))
    mid: list[str] = []
    if mid_end > mid_start:
        mid_pool = lines[mid_start:mid_end]
        step = max(1, len(mid_pool) // 200)
        acc = 0
        for ln in mid_pool[::step]:
            if acc + len(ln) + 1 > b_mid:
                break
            mid.append(ln)
            acc += len(ln) + 1

    packed = (
        early
        + [f"--- [早期与中期之间省略部分记录，以下为中期脉络抽样] ---"]
        + mid
        + [f"--- [以下为近期完整聊天记录] ---"]
        + recent
    )
    return packed, True


_GENERIC_ALIAS_STOPWORDS = {
    "北京", "上海", "深圳", "广州", "杭州", "成都", "南京", "武汉", "宁波", "佛山", "苏州", "天津", "重庆", "长沙", "郑州", "西安",
    "河南", "河北", "浙江", "江苏", "广东", "四川", "湖南", "湖北", "山东", "福建", "江西", "安徽", "赣州",
    "工业", "工程师", "销售", "运营", "经理", "总监", "设计", "开发", "产品", "老板", "大客户", "跨境电商", "跨境",
    "电商", "医疗", "视频", "外贸", "公司", "专员", "自由职业", "学生", "老师", "导演", "制片", "剪辑", "文案",
    "AI", "ai", "FDE", "fde", "CEO", "ceo", "CTO", "cto", "PM", "pm",
}


def _is_self_msg(cur: dict[str, Any]) -> bool:
    if cur.get("is_self"):
        return True
    s = str(cur.get("sender") or "").strip()
    return qw_common.is_owner_sender(s)


def _extract_member_aliases(member_name: str) -> list[str]:
    """从群成员昵称提取本地 0-Token 称呼匹配词（全名 + 有效 2 字以上核心简称，过滤地名/职位通用词）。"""
    full = str(member_name or "").strip()
    if not full:
        return []
    aliases: list[str] = [full]
    for seg in re.split(r"[-_—–/|｜·\s()（）\[\]【】]+", full):
        seg = seg.strip()
        if len(seg) < 2 or seg == full:
            continue
        if seg in _GENERIC_ALIAS_STOPWORDS or seg.lower() in _GENERIC_ALIAS_STOPWORDS:
            continue
        if seg.isdigit():
            continue
        if seg not in aliases:
            aliases.append(seg)
    return aliases[:4]


def _extract_member_msgs_with_ctx(
    msgs: list[dict[str, Any]],
    member_name: str,
    after_ts: int = 0,
    limit: int = 10000,
    before_win: int = 10,
    after_win: int = 10,
    full_text_threshold_chars: int = 350_000,
) -> tuple[list[dict[str, Any]], list[str]]:
    """
    以目标群成员为主观视角提取群聊完整语境：
    - 严格区分 [★主视角·成员]、[我·本人]、[群友·xxx] 三方身份；
    - 中小体量群聊（去噪后全文 <= 35 万字，约 28~40 万 Token）：直接输出全群完整对话，零裁剪无损；
    - 超大群聊（> 35 万字）：本地 0-Token 双锚点（本人发言 + 他人提及称呼）+ 前后 10 句自动合并成完整话题场景。
    """
    n = len(msgs)
    own_indices = [
        i for i, m in enumerate(msgs)
        if str(m.get("sender") or "").strip() == member_name and (after_ts <= 0 or _msg_ts(m) > after_ts)
    ]
    own_msgs = [msgs[i] for i in own_indices]
    aliases = _extract_member_aliases(member_name)
    aliases_lower = [a.lower() for a in aliases]

    def _fmt_line(cur: dict[str, Any]) -> str:
        cc = _clean_media_line(cur.get("content") or "")
        if not cc:
            return ""
        sender = str(cur.get("sender") or "").strip()
        t_str = str(cur.get("time", ""))[5:16]
        if sender == member_name:
            return f"[{t_str}] [★主视角·{member_name}]: {cc[:400]}"
        if _is_self_msg(cur):
            return f"[{t_str}] [我·本人]: {cc[:300]}"
        return f"[{t_str}] [群友·{sender}]: {cc[:220]}"

    # 1) Quick size check: if whole denoised group fits within 180k chars, feed 100% lossless full group history!
    est_chars = 0
    for m in msgs:
        if after_ts > 0 and _msg_ts(m) <= after_ts:
            continue
        est_chars += min(len(str(m.get("content") or "")), 260) + 28
        if est_chars > full_text_threshold_chars:
            break

    if est_chars <= full_text_threshold_chars:
        lines: list[str] = []
        for m in msgs:
            if after_ts > 0 and _msg_ts(m) <= after_ts:
                continue
            ln = _fmt_line(m)
            if ln:
                lines.append(ln)
        return own_msgs, lines

    # 2) Giant group (>180k chars): 0-Token dual-anchor scan (own messages + others mentioning their name/alias)
    anchor_set: set[int] = set(own_indices[-limit:])
    mention_indices: list[int] = []
    if aliases_lower:
        for i, m in enumerate(msgs):
            if i in anchor_set:
                continue
            if after_ts > 0 and _msg_ts(m) <= after_ts:
                continue
            content_low = str(m.get("content") or "").lower()
            if not content_low:
                continue
            if any(al in content_low for al in aliases_lower):
                mention_indices.append(i)
    for idx in mention_indices[-min(limit, 800):]:
        anchor_set.add(idx)

    picked = sorted(anchor_set)
    if not picked:
        return own_msgs, []

    # 合并重叠或相邻的对话窗口，形成连贯的群聊互动场景，避免把孤立发言拼在一起造成误读
    ranges: list[list[int]] = []
    for idx in picked:
        lo = max(0, idx - before_win)
        hi = min(n - 1, idx + after_win)
        if ranges and lo <= ranges[-1][1] + 2:
            ranges[-1][1] = max(ranges[-1][1], hi)
        else:
            ranges.append([lo, hi])

    lines = []
    for r_i, (lo, hi) in enumerate(ranges):
        if r_i > 0:
            lines.append("--- [另一段群聊互动场景] ---")
        for i in range(lo, hi + 1):
            ln = _fmt_line(msgs[i])
            if ln:
                lines.append(ln)
    return own_msgs, lines


def parse_group_eval_from_body(body: str) -> dict[str, str]:
    summary = ""
    m_sum = re.search(r">\s*\*\*群生态总评\*\*[：:]\s*(.*)", body)
    if m_sum:
        summary = m_sum.group(1).strip()
    return {
        "summary": summary,
        "positioning": _extract_bullet(body, "群定位与信息价值"),
        "topics": _extract_bullet(body, "近期核心话题与风向"),
        "key_people": _extract_bullet(body, "群内核心人物格局"),
        "strategy": _extract_bullet(body, "我的参与与链接策略"),
        "rules_risk": _extract_bullet(body, "群氛围与禁忌雷区"),
    }


def build_default_group_body(title: str, today: str) -> str:
    return f"""# {title}（群聊生态档案）

> **群生态总评**：（尚未生成，点击「✨ 深度剖析本群」自动提炼群定位、话题风向与核心人物格局）

## 一、群聊生态画像

- **群定位与信息价值**：
- **近期核心话题与风向**：
- **群内核心人物格局**：
- **我的参与与链接策略**：
- **群氛围与禁忌雷区**：

## 二、群动态时间线

### {today} · 初次建档
- 从聊天工作台创建群聊生态档案。
"""


def _sync_state_path() -> Path:
    d = qw_common.vault_root() / ".data"
    d.mkdir(parents=True, exist_ok=True)
    return d / "profile_sync_state.json"


def _sync_state_lock_path() -> Path:
    p = _sync_state_path()
    return p.parent / ".profile_sync_state.lock"


def _read_sync_state_unlocked() -> dict[str, Any]:
    p = _sync_state_path()
    if not p.is_file():
        return {}
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _write_sync_state_atomic_unlocked(st: dict[str, Any]) -> None:
    p = _sync_state_path()
    tmp = p.parent / f".profile_sync_state.{os.getpid()}.{threading.get_ident()}.tmp"
    tmp.write_text(json.dumps(st, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, p)


def _load_sync_state() -> dict[str, Any]:
    with _SYNC_STATE_LOCK:
        return _read_sync_state_unlocked()


def _save_sync_state(st: dict[str, Any]) -> None:
    """Thread-safe & process-safe merge-and-atomic-replace save (never clobbers concurrent workers)."""
    if not isinstance(st, dict):
        return
    with _SYNC_STATE_LOCK:
        lock_p = _sync_state_lock_path()
        with lock_p.open("a+", encoding="utf-8") as lfh:
            fcntl.flock(lfh.fileno(), fcntl.LOCK_EX)
            try:
                cur = _read_sync_state_unlocked()
                cur.update(st)
                _write_sync_state_atomic_unlocked(cur)
            finally:
                fcntl.flock(lfh.fileno(), fcntl.LOCK_UN)


def _update_sync_state_entry(st_key: str, entry: dict[str, Any]) -> None:
    """Atomically re-read fresh sync state from disk, update a single key, and replace."""
    if not st_key or not isinstance(entry, dict):
        return
    with _SYNC_STATE_LOCK:
        lock_p = _sync_state_lock_path()
        with lock_p.open("a+", encoding="utf-8") as lfh:
            fcntl.flock(lfh.fileno(), fcntl.LOCK_EX)
            try:
                cur = _read_sync_state_unlocked()
                cur[st_key] = entry
                _write_sync_state_atomic_unlocked(cur)
            finally:
                fcntl.flock(lfh.fileno(), fcntl.LOCK_UN)


def reconcile_sync_state_from_vault() -> dict[str, Any]:
    """
    Self-heal missing or incomplete entries in profile_sync_state.json from existing Obsidian
    group & person .md archives on disk so previously archived chats never reappear as unbuilt
    or fake-massive updates.
    """
    chats, _ = wx_archive.load_catalog()
    existing_groups = {p.stem: p for p in _groups_dir().glob("*.md")}
    existing_persons = {p.stem: p for p in _persons_dir().glob("*.md") if p.name != "示例联系人.md"}
    repaired_groups = 0
    repaired_persons = 0
    patches: dict[str, dict[str, Any]] = {}

    cur = _load_sync_state()
    for c in chats:
        ctype = str(c.get("chat_type") or "private")
        title = str(c.get("title") or c.get("name") or c.get("username") or "").strip()
        clean = _clean_chat_title(title)
        if not clean:
            continue
        safe = _safe_filename(clean)
        if ctype == "group":
            md_path = existing_groups.get(safe)
            st_key = f"group::{clean}"
        else:
            md_path = existing_persons.get(safe) or find_person_file(clean)
            st_key = clean
        if not md_path or not md_path.is_file():
            continue

        old = cur.get(st_key) if isinstance(cur.get(st_key), dict) else {}
        md_mtime = int(md_path.stat().st_mtime)
        total_msgs = int(c.get("message_count") or 0)
        last_time_str = str(c.get("last_time") or "")
        sess_last_ts = 0
        if last_time_str:
            try:
                sess_last_ts = int(dt.datetime.strptime(last_time_str[:19], "%Y-%m-%d %H:%M:%S").timestamp())
            except Exception:
                sess_last_ts = 0

        old_cnt = int(old.get("last_msg_count") or 0)
        old_ts = int(old.get("last_msg_ts") or 0)
        old_upd = str(old.get("last_updated") or "")
        old_upd_ts = 0
        if old_upd:
            try:
                old_upd_ts = int(dt.datetime.strptime(old_upd[:16], "%Y-%m-%d %H:%M").timestamp())
            except Exception:
                old_upd_ts = 0

        missing_fields = not (old_cnt > 0 and old_ts > 0 and old_upd)
        stale_mtime = bool(old_upd_ts > 0 and md_mtime > old_upd_ts + 300)
        eff_profile_ts = max(md_mtime, old_upd_ts)
        impossible_count_lag = bool(
            total_msgs > old_cnt
            and sess_last_ts > 0
            and eff_profile_ts > 0
            and sess_last_ts <= eff_profile_ts + 180
        )
        if not (missing_fields or stale_mtime or impossible_count_lag):
            continue

        if sess_last_ts <= 0 or sess_last_ts <= eff_profile_ts + 180:
            est_cnt = max(total_msgs, old_cnt, 1)
            est_ts = max(sess_last_ts, eff_profile_ts, old_ts)
        else:
            # Session received newer messages after the archive file was written; count only post-mtime delta
            try:
                local_msgs = wx_archive.get_messages(c)
                delta = sum(1 for m in local_msgs if _msg_ts(m) > eff_profile_ts)
            except Exception:
                delta = 1
            delta = max(1, delta)
            est_cnt = max(1, total_msgs - delta) if total_msgs > delta else max(1, old_cnt or 1)
            est_ts = max(eff_profile_ts, old_ts)

        new_upd = (
            dt.datetime.fromtimestamp(md_mtime).strftime("%Y-%m-%d %H:%M")
            if (stale_mtime or not old_upd)
            else old_upd
        )
        patches[st_key] = {
            "chat_name": str(old.get("chat_name") or title),
            "member_name": str(old.get("member_name") or ""),
            "last_msg_ts": est_ts,
            "last_msg_count": est_cnt,
            "last_updated": new_upd,
            "engine": str(old.get("engine") or "vault_reconciled"),
        }
        if ctype == "group":
            repaired_groups += 1
        else:
            repaired_persons += 1

    if patches:
        _save_sync_state(patches)
    return {
        "ok": True,
        "repairedGroups": repaired_groups,
        "repairedPersons": repaired_persons,
        "totalRepaired": len(patches),
    }


def _clean_chat_title(chat_name: str) -> str:
    return re.sub(r"^\[QQ\]\s*", "", str(chat_name or "")).strip()


def _safe_filename(name: str) -> str:
    s = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "_", name).strip(". ")
    return (s or "未命名联系人")[:50]


def _clean_media_line(text: str) -> str:
    def _rep(m: re.Match[str]) -> str:
        kind = m.group(1)
        raw = m.group(2)
        kv = {}
        for seg in raw.split("|"):
            if "=" in seg:
                k, v = seg.split("=", 1)
                kv[k.strip()] = v.strip()
        name = kv.get("name") or ""
        if kind == "FACE":
            return f"[{name or '表情'}]"
        if kind == "IMG":
            return "[表情]" if kv.get("sticker") == "1" else "[图片]"
        if kind == "FILE":
            return f"[文件: {name}]" if name else "[文件]"
        if kind == "VIDEO":
            return "[视频]"
        return ""
    return _MEDIA_TAG_RE.sub(_rep, str(text or "")).strip()


def parse_frontmatter(md_text: str) -> tuple[dict[str, Any], str]:
    """解析 Obsidian YAML 属性头与正文（零第三方依赖，支持行内数组与多行数组）。"""
    props: dict[str, Any] = {
        "aliases": [],
        "wechat_remark": "",
        "gender": "",
        "age": "",
        "city": "",
        "phone": "",
        "company": "",
        "role": "",
        "source": "",
        "friction_stage": "仅认识",
        "tags": [],
        "status": "自然保留",
        "last_contact": "",
        "next_step": "",
    }
    text = md_text.replace("\r\n", "\n")
    m = re.match(r"^---\n(.*?)\n---\n?(.*)$", text, flags=re.S)
    if not m:
        return props, text
    fm_block, body = m.group(1), m.group(2)
    cur_list_key: str | None = None
    for line in fm_block.splitlines():
        if cur_list_key and re.match(r"^\s+-\s+", line):
            val = re.sub(r"^\s+-\s+", "", line).strip().strip('"').strip("'")
            if val:
                props[cur_list_key].append(val)
            continue
        cur_list_key = None
        if ":" not in line:
            continue
        k, v = line.split(":", 1)
        k = k.strip()
        v = v.strip()
        if k not in props:
            continue
        if k in LIST_FIELDS:
            if not v or v == "[]":
                props[k] = []
                cur_list_key = k if not v else None
            elif v.startswith("[") and v.endswith("]"):
                inner = v[1:-1].strip()
                items = [x.strip().strip('"').strip("'") for x in inner.split(",") if x.strip()]
                props[k] = [x for x in items if x]
            else:
                props[k] = [v.strip('"').strip("'")]
        else:
            props[k] = v.strip('"').strip("'")
    return props, body


def _yaml_quote(s: str) -> str:
    v = str(s or "").replace("\n", " ").replace('"', '\\"').strip()
    return f'"{v}"' if v else '""'


def dump_frontmatter(props: dict[str, Any]) -> str:
    lines = ["---"]
    for k in YAML_ORDER:
        v = props.get(k)
        if k in LIST_FIELDS:
            arr = [str(x).strip() for x in (v if isinstance(v, list) else []) if str(x).strip()]
            if not arr:
                lines.append(f"{k}: []")
            else:
                lines.append(f"{k}:")
                for item in arr:
                    lines.append(f"  - {_yaml_quote(item)}")
        else:
            lines.append(f"{k}: {_yaml_quote(str(v or ''))}")
    lines.append("---")
    return "\n".join(lines)


def _extract_bullet(body: str, label: str) -> str:
    m = re.search(rf"-\s*\*\*{re.escape(label)}\*\*[：:]\s*(.*)", body)
    return m.group(1).strip() if m else ""


def _set_bullet(body: str, label: str, value: str, only_if_empty: bool = False) -> str:
    val = str(value or "").replace("\n", " ").strip()
    if not val:
        return body
    pat = re.compile(rf"(-\s*\*\*{re.escape(label)}\*\*[：:])(.*)")
    m = pat.search(body)
    if m:
        existing = m.group(2).strip()
        if only_if_empty and existing:
            return body
        return pat.sub(rf"\1 {val}", body, count=1)
    return body


def parse_evaluation_from_body(body: str) -> dict[str, str]:
    summary = ""
    m_sum = re.search(r">\s*\*\*AI\s*综合评价\*\*[：:]\s*(.*)", body)
    if m_sum:
        summary = m_sum.group(1).strip()
    return {
        "summary": summary,
        "personality": _extract_bullet(body, "性格与行事风格"),
        "desires": _extract_bullet(body, "对方最在意的价值追求") or _extract_bullet(body, "眼下痛点与长期目标") or _extract_bullet(body, "当前业务重点 / KPI"),
        "likes": _extract_bullet(body, "偏好与喜欢（爱聊 / 吃这一套）") or _extract_bullet(body, "引以为傲的成就 / 爱聊话题") or _extract_bullet(body, "兴趣爱好 / 运动休闲"),
        "dislikes": _extract_bullet(body, "个人边界与忌讳雷区"),
        "prediction": _extract_bullet(body, "行为倾向与反应预测") or _extract_bullet(body, "驱动分析（收益项 vs 成本项）"),
        "verification": _extract_bullet(body, "言行核验（场面话 vs 认真兑现）"),
        "friction_hook": _extract_bullet(body, "下一步摩擦切口设计"),
    }


def parse_cross_synthesis_from_body(body: str) -> dict[str, str]:
    m = re.search(r"##\s*五、跨群综合画像[^\n]*\n(.*)", body, flags=re.S)
    if not m:
        return {}
    sec = m.group(1)
    res = {
        "scene_summary": _extract_bullet(sec, "覆盖场域与账号"),
        "core_identity": _extract_bullet(sec, "跨场域核心底色"),
        "scene_masks": _extract_bullet(sec, "分群/私聊表现差异"),
        "resource_network": _extract_bullet(sec, "隐性资源网与真实诉求"),
        "unified_strategy": _extract_bullet(sec, "统一交往与链接策略"),
        "updated_at": _extract_bullet(sec, "综合研判时间"),
    }
    return res if any(res.values()) else {}


def parse_timeline_from_body(body: str) -> list[str]:
    m = re.search(r"##\s*四、互动时间线[^\n]*\n(.*)", body, flags=re.S)
    if not m:
        return []
    entries = []
    cur_head = ""
    for line in m.group(1).splitlines():
        s = line.strip()
        if s.startswith("### "):
            cur_head = s[4:].strip()
        elif s.startswith("- ") and len(s) > 2:
            txt = s[2:].strip()
            entries.append(f"{cur_head}：{txt}" if cur_head else txt)
            if len(entries) >= 8:
                break
    return entries


def build_default_body(title: str, remark: str, today: str) -> str:
    return f"""# {title}

> **AI 综合评价**：（尚未生成，点击「智能增量更新」结合聊天上下文自动提炼）

## 一、基础身份档案（留空项可随时手填）

- **真实姓名**：
- **微信昵称 / 备注**：{remark}
- **性别 / 年龄（年代）**：
- **籍贯 / 常驻城市**：
- **手机 / 其他联络**：
- **认识渠道 / 引荐人**：
- **毕业院校 / 专业**：
- **婚姻与家庭概况**：

## 二、麦凯 66 全景画像

### 1. 职业背景与决策位置
- **所在公司与行业**：
- **职务与实际权限**：
- **工龄与过往履历（前东家）**：
- **所属商会 / 社群 / 圈层**：
- **当前业务重点 / KPI**：
- **眼下痛点与长期目标**：

### 2. 性格、爱好与交往偏好
- **性格与行事风格**：
- **偏好与喜欢（爱聊 / 吃这一套）**：
- **个人边界与忌讳雷区**：
- **沟通习惯与方便联系时间**：
- **兴趣爱好 / 运动休闲**：
- **饮食 / 饮酒 / 烟茶习惯**：
- **引以为傲的成就 / 爱聊话题**：

### 3. 关系连接与互惠账本
- **对方最在意的价值追求**：
- **我能提供的支点 / 帮助**：
- **对方可连接 / 帮到我的资源**：
- **外部竞争或替代方案情况**：
- **历史恩情与承诺兑现记录**：

## 三、识人与摩擦诊断

- **当前摩擦刻度**：`仅认识` *（可选：仅认识 / 闲聊熟悉[橡皮靠近] / 单次摩擦 / 双向互助 / 核心桥梁）*
- **行为倾向与反应预测**：
- **识人观察假设**（待实战验证修正，不贴死标签）：
  - **外向度与社交密度**：
  - **平台能量与行业辐射力**：
  - **是否桥梁型人物**：
  - **言行核验（场面话 vs 认真兑现）**：
- **驱动分析（收益项 vs 成本项）**：
- **下一步摩擦切口设计**：

## 四、互动时间线（倒序精简，定期清理）

### {today} · 初次建档
- 从聊天工作台创建人物档案。
"""


def _get_person_name_index() -> dict[str, Path]:
    """Cached O(1) lookup index for 01_关系库/人物/*.md (stem, wechat_remark, aliases)."""
    pdir = _persons_dir()
    try:
        entries = [
            (p, p.stat().st_mtime_ns)
            for p in pdir.glob("*.md")
            if p.name != "示例联系人.md"
        ]
    except Exception:
        entries = []
    sig = (str(pdir), len(entries), max((mt for _, mt in entries), default=0))
    with _PERSON_IDX_LOCK:
        if _PERSON_IDX_CACHE.get("sig") == sig and isinstance(_PERSON_IDX_CACHE.get("map"), dict):
            return _PERSON_IDX_CACHE["map"]

    idx: dict[str, Path] = {}
    for f, _ in sorted(entries, key=lambda x: x[0].name):
        stem_low = f.stem.lower()
        idx.setdefault(stem_low, f)
        try:
            # Read only frontmatter header (first 2KB is enough for YAML properties)
            with f.open("r", encoding="utf-8", errors="ignore") as fh:
                head = fh.read(2048)
            props, _ = parse_frontmatter(head)
            rmk = str(props.get("wechat_remark") or "").strip().lower()
            if rmk:
                idx.setdefault(rmk, f)
            for a in (props.get("aliases") or []):
                al = str(a).strip().lower()
                if al:
                    idx.setdefault(al, f)
        except Exception:
            continue

    with _PERSON_IDX_LOCK:
        _PERSON_IDX_CACHE["sig"] = sig
        _PERSON_IDX_CACHE["map"] = idx
    return idx


def find_person_file(chat_name: str) -> Path | None:
    clean = _clean_chat_title(chat_name)
    if not clean:
        return None
    pdir = _persons_dir()
    direct = pdir / f"{_safe_filename(clean)}.md"
    if direct.is_file():
        return direct
    low = clean.lower()
    idx = _get_person_name_index()
    hit = idx.get(low)
    if hit and hit.is_file():
        return hit
    return None


def _get_chat_messages(chat_name: str) -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:
    chats, _ = wx_archive.load_catalog()
    clean = _clean_chat_title(chat_name)
    for c in chats:
        t = str(c.get("title") or c.get("name") or "")
        if t == chat_name or _clean_chat_title(t) == clean:
            return c, wx_archive.get_messages(c)
    return None, []


def _msg_ts(m: dict[str, Any]) -> int:
    t = str(m.get("time") or "").strip()
    if len(t) >= 19:
        try:
            return int(dt.datetime.strptime(t[:19], "%Y-%m-%d %H:%M:%S").timestamp())
        except Exception:
            pass
    return 0


def _get_full_group_member_stats(
    username: str,
    fallback_msgs: list[dict[str, Any]],
    limit: int = 3000,
) -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]], int]:
    """直读本地原库统计全史每一位群成员的真实发言总数（支持千人群全量成员检索，带 5 分钟磁盘缓存）。"""
    skip_names = qw_common.owner_skip_names()
    fallback_latest_ts = max((_msg_ts(m) for m in fallback_msgs[-10:]), default=0) if fallback_msgs else 0
    cache_file = _chunks_cache_dir() / f"_member_stats_{hashlib.md5((username or 'none').encode('utf-8')).hexdigest()[:12]}.json"
    now = time.time()

    if username and cache_file.is_file():
        try:
            cached = json.loads(cache_file.read_text(encoding="utf-8"))
            if (
                isinstance(cached, dict)
                and int(cached.get("v") or 1) >= 4
                and bool(cached.get("fromDb"))
                and (now - float(cached.get("ts") or 0)) < 300
                and int(cached.get("latestTs") or 0) >= fallback_latest_ts
                and isinstance(cached.get("members"), list)
            ):
                existing_cards = {p.stem for p in _persons_dir().glob("*.md")}
                members = []
                for m_item in cached["members"][:limit]:
                    nm = str(m_item.get("name") or "")
                    has_c = (_safe_filename(nm) in existing_cards) or (find_person_file(nm) is not None)
                    members.append({**m_item, "hasCard": has_c})
                return members, (cached.get("counts") or {}), int(cached.get("totalAll") or 0)
        except Exception:
            pass

    # Primary fast path: SQL GROUP BY + WeChat chatroom roster (<100ms, 100% complete members!)
    if username:
        m_ok, raw_mems, db_total, db_latest_ts = _fetch_direct_group_members(username)
        if m_ok and raw_mems:
            existing_cards = {p.stem for p in _persons_dir().glob("*.md")}
            counts_map_fast: dict[str, dict[str, Any]] = {}
            members_out_fast: list[dict[str, Any]] = []
            for rm in raw_mems[:limit]:
                nm = str(rm.get("name") or "").strip()
                if not nm or nm in skip_names:
                    continue
                cnt = int(rm.get("count") or 0)
                ld = str(rm.get("lastDate") or "")
                av = str(rm.get("avatar") or "")
                counts_map_fast[nm] = {"count": cnt, "lastDate": ld, "lastTs": db_latest_ts}
                has_c = (_safe_filename(nm) in existing_cards) or (find_person_file(nm) is not None)
                m_entry: dict[str, Any] = {"name": nm, "count": cnt, "lastDate": ld, "hasCard": has_c}
                if av:
                    m_entry["avatar"] = av
                members_out_fast.append(m_entry)
            eff_total = max(db_total, len(fallback_msgs))
            eff_latest = max(db_latest_ts, fallback_latest_ts)
            try:
                cache_file.write_text(
                    json.dumps(
                        {
                            "v": 4,
                            "fromDb": True,
                            "ts": now,
                            "latestTs": eff_latest,
                            "totalAll": eff_total,
                            "members": members_out_fast,
                            "counts": counts_map_fast,
                        },
                        ensure_ascii=False,
                    ),
                    encoding="utf-8",
                )
            except Exception:
                pass
            return members_out_fast, counts_map_fast, eff_total

    src_msgs = fallback_msgs
    total_all = len(fallback_msgs)
    used_db = False
    if username:
        db_ok, db_msgs, db_total = _fetch_direct_db_messages(username, after_ts=0, max_msgs=MAX_PROFILE_MSGS)
        if db_ok and db_msgs:
            src_msgs = db_msgs
            total_all = max(db_total, len(db_msgs))
            used_db = True

    counts_map: dict[str, dict[str, Any]] = {}
    latest_all_ts = fallback_latest_ts
    for m in src_msgs:
        s = str(m.get("sender") or "").strip()
        ts = int(m.get("ts") or 0) or _msg_ts(m)
        if ts > latest_all_ts:
            latest_all_ts = ts
        if s in skip_names:
            continue
        d = str(m.get("time") or "")[:10]
        rec = counts_map.get(s)
        if not rec:
            counts_map[s] = {"count": 1, "lastDate": d, "lastTs": ts}
        else:
            rec["count"] += 1
            if ts >= rec["lastTs"]:
                rec["lastTs"] = ts
                if d:
                    rec["lastDate"] = d

    ranked = sorted(counts_map.items(), key=lambda kv: kv[1]["count"], reverse=True)[:limit]
    members_out = [
        {
            "name": name,
            "count": info["count"],
            "lastDate": info["lastDate"],
            "hasCard": find_person_file(name) is not None,
        }
        for name, info in ranked
    ]

    if username and src_msgs and used_db:
        try:
            cache_file.write_text(
                json.dumps(
                    {
                        "v": 4,
                        "fromDb": True,
                        "ts": now,
                        "latestTs": latest_all_ts,
                        "totalAll": total_all,
                        "members": members_out,
                        "counts": counts_map,
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
        except Exception:
            pass

    return members_out, counts_map, total_all


_BG_WARM_LOCK = None
_BG_WARMING_USERS: set[str] = set()


def get_group_members_fast(chat_name: str, limit: int = 3000) -> dict[str, Any]:
    """
    毫秒级返回群成员列表（供 @ 引用大面板瞬时展示，绝不卡死或空屏）：
    1. 若磁盘已有原库全量成员缓存（_member_stats_*.json），直接毫秒级返回全量成员（若超过 10 分钟则后台静默刷新）；
    2. 若尚无全量缓存，立即基于本地 .md 归档毫秒级返回近期活跃成员（绝不空白），同时后台单线程静默预热全库缓存。
    """
    import threading
    global _BG_WARM_LOCK
    if _BG_WARM_LOCK is None:
        _BG_WARM_LOCK = threading.Lock()

    clean = _clean_chat_title(chat_name)
    chat_meta, msgs = _get_chat_messages(chat_name)
    username = str((chat_meta or {}).get("username") or "").strip()
    safe = _safe_filename(clean)
    gf = _groups_dir() / f"{safe}.md"
    has_group_card = gf.is_file()

    skip_names = qw_common.owner_skip_names()
    cache_file = _chunks_cache_dir() / f"_member_stats_{hashlib.md5((username or 'none').encode('utf-8')).hexdigest()[:12]}.json"
    now = time.time()

    def _schedule_bg_warm() -> None:
        if not username or username in _BG_WARMING_USERS:
            return
        _BG_WARMING_USERS.add(username)

        def _worker() -> None:
            try:
                with _BG_WARM_LOCK:
                    _get_full_group_member_stats(username, msgs, limit=limit)
            except Exception:
                pass
            finally:
                _BG_WARMING_USERS.discard(username)

        threading.Thread(target=_worker, daemon=True).start()

    # Fast path 1: existing full-DB disk cache (v4+)
    if username and cache_file.is_file():
        try:
            cached = json.loads(cache_file.read_text(encoding="utf-8"))
            if (
                isinstance(cached, dict)
                and int(cached.get("v") or 1) >= 4
                and bool(cached.get("fromDb"))
                and isinstance(cached.get("members"), list)
                and len(cached["members"]) > 0
            ):
                existing_cards = {p.stem for p in _persons_dir().glob("*.md")}
                members = []
                for m_item in cached["members"][:limit]:
                    nm = str(m_item.get("name") or "")
                    has_c = (_safe_filename(nm) in existing_cards) or (find_person_file(nm) is not None)
                    members.append({**m_item, "hasCard": has_c})
                if (now - float(cached.get("ts") or 0)) > 600:
                    _schedule_bg_warm()
                return {
                    "ok": True,
                    "chatName": chat_name,
                    "hasGroupCard": has_group_card,
                    "totalMsgs": int(cached.get("totalAll") or len(msgs)),
                    "isPartial": False,
                    "members": members,
                }
        except Exception:
            pass

    # Fast path 1.5: SQL GROUP BY + roster via _get_full_group_member_stats is now <120ms — run directly!
    if username:
        full_mems, _, full_tot = _get_full_group_member_stats(username, msgs, limit=limit)
        if full_mems:
            return {
                "ok": True,
                "chatName": chat_name,
                "hasGroupCard": has_group_card,
                "totalMsgs": full_tot,
                "isPartial": False,
                "members": full_mems,
            }

    # Fast path 2: instant .md archive aggregation (<3ms) + background DB warmup
    counts_map: dict[str, dict[str, Any]] = {}
    for m in msgs:
        s = str(m.get("sender") or "").strip()
        if s in skip_names:
            continue
        d = str(m.get("time") or "")[:10]
        rec = counts_map.get(s)
        if not rec:
            counts_map[s] = {"count": 1, "lastDate": d}
        else:
            rec["count"] += 1
            if d:
                rec["lastDate"] = d
    ranked = sorted(counts_map.items(), key=lambda kv: kv[1]["count"], reverse=True)[:limit]
    existing_cards = {p.stem for p in _persons_dir().glob("*.md")}
    fast_members = [
        {
            "name": nm,
            "count": info["count"],
            "lastDate": info["lastDate"],
            "hasCard": (_safe_filename(nm) in existing_cards) or (find_person_file(nm) is not None),
        }
        for nm, info in ranked
    ]
    _schedule_bg_warm()
    return {
        "ok": True,
        "chatName": chat_name,
        "hasGroupCard": has_group_card,
        "totalMsgs": int((chat_meta or {}).get("message_count") or len(msgs)),
        "isPartial": True,
        "members": fast_members,
    }


def get_profile(chat_name: str, member_name: str = "") -> dict[str, Any]:
    clean = _clean_chat_title(chat_name)
    member = str(member_name or "").strip()
    chat_meta, msgs = _get_chat_messages(chat_name)
    username = str((chat_meta or {}).get("username") or "").strip()
    is_group = ((chat_meta or {}).get("chat_type") == "group")
    if is_group:
        members, member_counts_map, full_group_total = _get_full_group_member_stats(username, msgs, limit=3000)
    else:
        members, member_counts_map, full_group_total = [], {}, len(msgs)

    # 1. 群聊总览模式（单独归档到 02_专题库/群聊档案/，绝不把全群混成一个人）
    if is_group and not member:
        safe = _safe_filename(clean)
        gf = _groups_dir() / f"{safe}.md"
        total_msgs = max(len(msgs), full_group_total)
        latest_ts = max((_msg_ts(m) for m in msgs[-10:]), default=0) if msgs else 0
        latest_date = str(msgs[-1].get("time") or "")[:10] if msgs else ""
        sync_state = _load_sync_state()
        st_key = f"group::{clean}"
        st = sync_state.get(st_key) or {}
        last_synced_ts = int(st.get("last_msg_ts") or 0)
        last_updated = str(st.get("last_updated") or "")
        if gf.is_file() and last_synced_ts <= 0:
            md_mtime = int(gf.stat().st_mtime)
            last_synced_ts = md_mtime
            if not last_updated:
                last_updated = dt.datetime.fromtimestamp(md_mtime).strftime("%Y-%m-%d %H:%M")
        new_msgs = sum(1 for m in msgs if _msg_ts(m) > last_synced_ts) if last_synced_ts > 0 else total_msgs

        if gf.is_file():
            raw = gf.read_text(encoding="utf-8", errors="ignore")
            props, body = parse_frontmatter(raw)
            g_eval = parse_group_eval_from_body(body)
            timeline = parse_timeline_from_body(body)
            exists = True
        else:
            props = {
                "aliases": [clean],
                "wechat_remark": clean,
                "gender": "", "age": "", "city": "", "phone": "", "company": "", "role": "",
                "source": "QQ 群聊" if str(chat_name).startswith("[QQ]") else "微信群聊",
                "friction_stage": "群聊场域",
                "tags": [],
                "status": "常关注",
                "last_contact": latest_date or dt.date.today().isoformat(),
                "next_step": "",
            }
            g_eval = {"summary": "", "positioning": "", "topics": "", "key_people": "", "strategy": "", "rules_risk": ""}
            timeline = []
            exists = False

        if total_msgs == 0:
            sync_hint = "暂无本地群聊记录"
        elif not exists:
            sync_hint = f"本群共 {len(members)} 位活跃发言人 · 点上方成员可单独剖析个人，或点下方剖析本群生态"
        elif new_msgs == 0:
            sync_hint = f"群档案已是最新（上次更新 {last_updated or '近期'}，暂无新消息，零消耗）"
        else:
            sync_hint = f"本群新增 {new_msgs} 条消息（上次更新 {last_updated or '未知'}），可增量更新群生态"

        return {
            "ok": True,
            "profileKind": "group",
            "memberName": "",
            "members": members,
            "exists": exists,
            "chatName": chat_name,
            "title": clean,
            "relPath": f"02_专题库/群聊档案/{safe}.md",
            "absPath": str(gf),
            "props": props,
            "groupEval": g_eval,
            "evaluation": {},
            "timeline": timeline,
            "syncMeta": {
                "totalMsgs": total_msgs,
                "newMsgs": new_msgs,
                "latestTs": latest_ts,
                "latestDate": latest_date,
                "lastUpdated": last_updated,
                "needsUpdate": (not exists and total_msgs > 0) or (new_msgs > 0),
                "hint": sync_hint,
                "chatType": "group",
            },
        }

    # 2. 个人模式（私聊联系人 OR 群聊中选中的具体某一位成员）
    target_person = member if (is_group and member) else clean
    f = find_person_file(target_person)
    if is_group and member:
        person_msgs = [m for m in msgs if str(m.get("sender") or "").strip() == member]
        full_m_info = member_counts_map.get(member) or {}
        total_msgs = max(len(person_msgs), int(full_m_info.get("count") or 0))
        latest_ts = max(
            max((_msg_ts(m) for m in person_msgs[-10:]), default=0) if person_msgs else 0,
            int(full_m_info.get("lastTs") or 0),
        )
        latest_date = str(full_m_info.get("lastDate") or "") or (str(person_msgs[-1].get("time") or "")[:10] if person_msgs else "")
    else:
        person_msgs = msgs
        total_msgs = len(person_msgs)
        latest_ts = max((_msg_ts(m) for m in person_msgs[-10:]), default=0) if person_msgs else 0
        latest_date = str(person_msgs[-1].get("time") or "")[:10] if person_msgs else ""

    sync_state = _load_sync_state()
    st_key = f"member::{clean}::{target_person}" if (is_group and member) else target_person
    st = sync_state.get(st_key) or sync_state.get(target_person) or {}
    last_synced_ts = int(st.get("last_msg_ts") or 0)
    last_updated = str(st.get("last_updated") or "")
    if f and f.is_file() and last_synced_ts <= 0:
        md_mtime = int(f.stat().st_mtime)
        last_synced_ts = md_mtime
        if not last_updated:
            last_updated = dt.datetime.fromtimestamp(md_mtime).strftime("%Y-%m-%d %H:%M")
    if last_synced_ts > 0:
        new_msgs = sum(1 for m in person_msgs if _msg_ts(m) > last_synced_ts)
        if new_msgs == 0 and latest_ts > last_synced_ts + 180:
            new_msgs = 1
    else:
        new_msgs = total_msgs

    if f and f.is_file():
        raw = f.read_text(encoding="utf-8", errors="ignore")
        props, body = parse_frontmatter(raw)
        evaluation = parse_evaluation_from_body(body)
        cross_synthesis = parse_cross_synthesis_from_body(body)
        timeline = parse_timeline_from_body(body)
        exists = True
        rel_path = f"01_关系库/人物/{f.name}"
        abs_path = str(f)
        title = f.stem
    else:
        src_str = f"群聊：{clean}" if (is_group and member) else ("QQ 私聊" if str(chat_name).startswith("[QQ]") else "微信私聊")
        props = {
            "aliases": [target_person] if target_person else [],
            "wechat_remark": target_person,
            "gender": "",
            "age": "",
            "city": "",
            "phone": "",
            "company": "",
            "role": "",
            "source": src_str,
            "friction_stage": "仅认识",
            "tags": [],
            "status": "自然保留",
            "last_contact": latest_date or dt.date.today().isoformat(),
            "next_step": "",
        }
        evaluation = {"summary": "", "personality": "", "desires": "", "likes": "", "dislikes": "", "prediction": "", "verification": "", "friction_hook": ""}
        cross_synthesis = {}
        timeline = []
        exists = False
        safe = _safe_filename(target_person)
        rel_path = f"01_关系库/人物/{safe}.md"
        abs_path = str(_persons_dir() / f"{safe}.md")
        title = target_person

    needs_update = (not exists and total_msgs > 0) or (new_msgs > 0)
    if total_msgs == 0:
        sync_hint = "暂无该成员的本地发言记录"
    elif not exists:
        sync_hint = f"尚未建档 · 原库全史共收录「{target_person}」{total_msgs} 条发言，首次剖析将直读原库全盘分段总结"
    elif new_msgs == 0:
        sync_hint = f"已是最新（全史共 {total_msgs} 条 · 上次更新 {last_updated or '近期'}，暂无新发言，零消耗）"
    else:
        sync_hint = f"「{target_person}」新增 {new_msgs} 条未分析发言（全史共 {total_msgs} 条 · 上次更新 {last_updated or '未知'}），可增量更新或全库重扫"

    return {
        "ok": True,
        "profileKind": "member" if (is_group and member) else "person",
        "memberName": member if is_group else "",
        "members": members,
        "exists": exists,
        "chatName": chat_name,
        "title": title,
        "relPath": rel_path,
        "absPath": abs_path,
        "props": props,
        "evaluation": evaluation,
        "crossSynthesis": cross_synthesis,
        "groupEval": {},
        "timeline": timeline,
        "syncMeta": {
            "totalMsgs": total_msgs,
            "newMsgs": new_msgs,
            "latestTs": latest_ts,
            "latestDate": latest_date,
            "lastUpdated": last_updated,
            "needsUpdate": needs_update,
            "hint": sync_hint,
            "chatType": (chat_meta or {}).get("chat_type") or "private",
        },
    }


def save_group_profile(
    chat_name: str,
    props_patch: dict[str, Any] | None = None,
    group_eval_patch: dict[str, Any] | None = None,
    timeline_note: str = "",
) -> dict[str, Any]:
    clean = _clean_chat_title(chat_name)
    today = dt.date.today().isoformat()
    safe = _safe_filename(clean)
    target = _groups_dir() / f"{safe}.md"
    if target.is_file():
        props, body = parse_frontmatter(target.read_text(encoding="utf-8", errors="ignore"))
    else:
        props = {
            "aliases": [clean], "wechat_remark": clean,
            "gender": "", "age": "", "city": "", "phone": "", "company": "", "role": "",
            "source": "QQ 群聊" if str(chat_name).startswith("[QQ]") else "微信群聊",
            "friction_stage": "群聊场域", "tags": [], "status": "常关注",
            "last_contact": today, "next_step": "",
        }
        body = build_default_group_body(clean, today)

    for k, v in (props_patch or {}).items():
        if k not in YAML_ORDER:
            continue
        if k in LIST_FIELDS:
            incoming = v if isinstance(v, list) else [x.strip() for x in re.split(r"[,，、\s]+", str(v or "")) if x.strip()]
            props[k] = [x for x in incoming if x][:10]
        else:
            sv = str(v or "").strip()
            if sv:
                props[k] = sv

    ge = group_eval_patch or {}
    if ge.get("summary"):
        s_txt = str(ge["summary"]).replace("\n", " ").strip()
        if re.search(r">\s*\*\*群生态总评\*\*[：:].*", body):
            body = re.sub(r">\s*\*\*群生态总评\*\*[：:].*", f"> **群生态总评**：{s_txt}", body, count=1)
        else:
            body = re.sub(r"(#\s+[^\n]+\n)", rf"\1\n> **群生态总评**：{s_txt}\n", body, count=1)

    for key, label in [
        ("positioning", "群定位与信息价值"),
        ("topics", "近期核心话题与风向"),
        ("key_people", "群内核心人物格局"),
        ("strategy", "我的参与与链接策略"),
        ("rules_risk", "群氛围与禁忌雷区"),
    ]:
        if ge.get(key):
            body = _set_bullet(body, label, str(ge[key]), only_if_empty=False)

    if timeline_note:
        note_clean = str(timeline_note).replace("\n", " ").strip()
        block = f"\n### {today} · 增量观察\n- {note_clean}\n"
        if re.search(r"##\s*二、群动态时间线[^\n]*\n", body):
            body = re.sub(r"(##\s*二、群动态时间线[^\n]*\n)", rf"\1{block}", body, count=1)
        else:
            body = body.rstrip() + f"\n\n## 二、群动态时间线\n{block}"

    full_md = dump_frontmatter(props) + "\n" + body.lstrip("\n")
    with target.open("w", encoding="utf-8", newline="\n") as fh:
        fh.write(full_md)
    return get_profile(chat_name, member_name="")


def save_profile(
    chat_name: str,
    props_patch: dict[str, Any] | None = None,
    eval_patch: dict[str, Any] | None = None,
    timeline_note: str = "",
    preserve_user_fields: bool = False,
    member_name: str = "",
    cross_synthesis_patch: dict[str, Any] | None = None,
) -> dict[str, Any]:
    clean = _clean_chat_title(chat_name)
    member = str(member_name or "").strip()
    chat_meta, _ = _get_chat_messages(chat_name)
    is_group = ((chat_meta or {}).get("chat_type") == "group")
    if is_group and not member:
        return save_group_profile(chat_name, props_patch, eval_patch, timeline_note)

    target_person = member if (is_group and member) else clean
    today = dt.date.today().isoformat()
    f = find_person_file(target_person)
    if f and f.is_file():
        props, body = parse_frontmatter(f.read_text(encoding="utf-8", errors="ignore"))
        target = f
    else:
        safe = _safe_filename(target_person)
        target = _persons_dir() / f"{safe}.md"
        src_str = f"群聊：{clean}" if (is_group and member) else ("QQ 私聊" if str(chat_name).startswith("[QQ]") else "微信私聊")
        props = {
            "aliases": [target_person] if target_person else [],
            "wechat_remark": target_person,
            "gender": "",
            "age": "",
            "city": "",
            "phone": "",
            "company": "",
            "role": "",
            "source": src_str,
            "friction_stage": "仅认识",
            "tags": [],
            "status": "自然保留",
            "last_contact": today,
            "next_step": "",
        }
        body = build_default_body(target_person, target_person, today)

    # 合并 YAML 属性
    dynamic_ok_overwrite = {"last_contact", "friction_stage", "status", "next_step"}
    for k, v in (props_patch or {}).items():
        if k not in YAML_ORDER:
            continue
        if k in LIST_FIELDS:
            incoming = v if isinstance(v, list) else [x.strip() for x in re.split(r"[,，、\s]+", str(v or "")) if x.strip()]
            if preserve_user_fields:
                merged_list = list(props.get(k) or [])
                for item in incoming:
                    if item and item not in merged_list:
                        merged_list.append(item)
                props[k] = merged_list[:10]
            else:
                props[k] = [x for x in incoming if x][:10]
        else:
            sv = str(v or "").strip()
            if preserve_user_fields and k not in dynamic_ok_overwrite and str(props.get(k) or "").strip():
                continue
            if sv or not preserve_user_fields:
                props[k] = sv

    # 合并多维评价与正文槽位
    ep = eval_patch or {}
    if ep.get("summary"):
        sum_txt = str(ep["summary"]).replace("\n", " ").strip()
        if re.search(r">\s*\*\*AI\s*综合评价\*\*[：:].*", body):
            body = re.sub(r">\s*\*\*AI\s*综合评价\*\*[：:].*", f"> **AI 综合评价**：{sum_txt}", body, count=1)
        else:
            body = re.sub(r"(#\s+[^\n]+\n)", rf"\1\n> **AI 综合评价**：{sum_txt}\n", body, count=1)

    field_map = [
        ("personality", "性格与行事风格"),
        ("desires", "对方最在意的价值追求"),
        ("likes", "偏好与喜欢（爱聊 / 吃这一套）"),
        ("dislikes", "个人边界与忌讳雷区"),
        ("prediction", "行为倾向与反应预测"),
        ("verification", "言行核验（场面话 vs 认真兑现）"),
        ("friction_hook", "下一步摩擦切口设计"),
    ]
    for key, label in field_map:
        if ep.get(key):
            before = body
            body = _set_bullet(body, label, str(ep[key]), only_if_empty=preserve_user_fields)
            # 若旧版人物卡缺少新增槽位（如「偏好与喜欢」「行为倾向与反应预测」），自动补插入对应位置
            if body == before and not re.search(rf"-\s*\*\*{re.escape(label)}\*\*[：:]", body):
                val_clean = str(ep[key]).replace("\n", " ").strip()
                if key == "likes" and "- **性格与行事风格**" in body:
                    body = re.sub(r"(-\s*\*\*性格与行事风格\*\*[^\n]*\n)", rf"\1- **{label}**：{val_clean}\n", body, count=1)
                elif key == "prediction" and "- **当前摩擦刻度**" in body:
                    body = re.sub(r"(-\s*\*\*当前摩擦刻度\*\*[^\n]*\n)", rf"\1- **{label}**：{val_clean}\n", body, count=1)

    if props.get("company"):
        body = _set_bullet(body, "所在公司与行业", str(props["company"]), only_if_empty=preserve_user_fields)
    if props.get("role"):
        body = _set_bullet(body, "职务与实际权限", str(props["role"]), only_if_empty=preserve_user_fields)
    if props.get("city"):
        body = _set_bullet(body, "籍贯 / 常驻城市", str(props["city"]), only_if_empty=preserve_user_fields)
    if props.get("friction_stage"):
        body = re.sub(
            r"(-\s*\*\*当前摩擦刻度\*\*[：:]\s*)`[^`]*`",
            rf"\1`{props['friction_stage']}`",
            body,
            count=1,
        )

    if timeline_note:
        note_clean = str(timeline_note).replace("\n", " ").strip()
        block = f"\n### {today} · 增量更新\n- {note_clean}\n"
        if re.search(r"##\s*四、互动时间线[^\n]*\n", body):
            body = re.sub(r"(##\s*四、互动时间线[^\n]*\n)", rf"\1{block}", body, count=1)
        else:
            body = body.rstrip() + f"\n\n## 四、互动时间线（倒序精简，定期清理）\n{block}"

    if cross_synthesis_patch and isinstance(cross_synthesis_patch, dict):
        cs = cross_synthesis_patch
        now_hm = dt.datetime.now().strftime("%Y-%m-%d %H:%M")
        cs_lines = [
            "## 五、跨群综合画像（多场域交叉研判）",
            f"- **覆盖场域与账号**：{str(cs.get('scene_summary') or '').replace(chr(10), ' ').strip()}",
            f"- **跨场域核心底色**：{str(cs.get('core_identity') or '').replace(chr(10), ' ').strip()}",
            f"- **分群/私聊表现差异**：{str(cs.get('scene_masks') or '').replace(chr(10), ' ').strip()}",
            f"- **隐性资源网与真实诉求**：{str(cs.get('resource_network') or '').replace(chr(10), ' ').strip()}",
            f"- **统一交往与链接策略**：{str(cs.get('unified_strategy') or '').replace(chr(10), ' ').strip()}",
            f"- **综合研判时间**：{str(cs.get('updated_at') or now_hm).strip()}",
        ]
        cs_block = "\n".join(cs_lines) + "\n"
        if re.search(r"##\s*五、跨群综合画像[^\n]*\n.*", body, flags=re.S):
            body = re.sub(r"##\s*五、跨群综合画像[^\n]*\n.*", cs_block, body, count=1, flags=re.S)
        else:
            body = body.rstrip() + "\n\n" + cs_block

    full_md = dump_frontmatter(props) + "\n" + body.lstrip("\n")
    with target.open("w", encoding="utf-8", newline="\n") as fh:
        fh.write(full_md)

    return get_profile(chat_name, member_name=member)


def ai_synthesize_cross_person(
    canonical_name: str,
    platform: str = "all",
    account_id: str = "",
    group_id: str = "",
    chat_name: str = "",
    engine: str | None = None,
    model: str | None = None,
    progress_cb: Any = None,
) -> dict[str, Any]:
    """
    真正的「跨群/跨账号综合人物剖析」：
    将同一人在多个群聊、私聊以及手动关联的小号/跨平台账号中的上下文发言均衡汇聚，
    做跨场域交叉印证（核心底色 vs 分群角色差异 vs 资源网与诉求 vs 统一交往策略），
    并统一沉淀到 Obsidian 01_关系库/人物/<统一称呼>.md。
    """
    import identity_graph

    def _prog(pct: int, text: str) -> None:
        if callable(progress_cb):
            try:
                progress_cb(max(0, min(100, int(pct))), text)
            except Exception:
                pass

    cname = str(canonical_name or "").strip()
    _prog(10, f"正在扫描「{cname}」在全量群聊与私聊中的跨场域足迹...")
    dos = identity_graph.collect_cross_scene_dossier(
        target_name=cname,
        platform=platform,
        account_id=account_id,
        group_id=group_id,
        max_scenes=10,
        max_lines_per_scene=65,
    )
    fp = dos.get("footprint") or {}
    real_cname = str(fp.get("canonicalName") or cname).strip()
    if not dos.get("ok") or not dos.get("dossier"):
        return {
            "ok": False,
            "skipped": True,
            "reason": f"未在本地微信/QQ 记录中找到「{real_cname}」的有效跨场域发言",
            "footprint": fp,
        }

    scenes = fp.get("scenes") or []
    scene_summaries = dos.get("sceneSummaries") or []
    total_msgs = int(fp.get("totalMsgs") or 0)
    sampled_lines = int(dos.get("totalSampledLines") or 0)
    primary_chat = chat_name or (scenes[0]["chatName"] if scenes else real_cname)
    primary_is_grp = bool(scenes and scenes[0]["chatType"] == "group") and (primary_chat == scenes[0]["chatName"])

    _prog(35, f"已汇聚 {len(scenes)} 个场域（{total_msgs} 条记录，抽样 {sampled_lines} 行上下文），正在交叉研判...")
    existing_f = find_person_file(real_cname)
    existing_hint = ""
    if existing_f and existing_f.is_file():
        _, ex_body = parse_frontmatter(existing_f.read_text(encoding="utf-8", errors="ignore"))
        ex_eval = parse_evaluation_from_body(ex_body)
        if ex_eval.get("summary"):
            existing_hint = f"\n【已有单场景档案摘要（请在此基础上做跨场域升级与纠偏）】\n{ex_eval['summary']}\n"

    use_eng = engine if (engine and not str(engine).startswith("app:")) else None
    use_model = model if (use_eng and model and str(model).isascii()) else (None if use_eng == "codex_cli" else (model if use_eng else None))
    if not use_eng:
        fb_e, fb_m = qw_common.resolve_module_engine_model("profile")
        if fb_e:
            use_eng = fb_e
            if not use_model:
                use_model = fb_m

    owner_disp = qw_common.owner_display_name()
    latest_date = max((str(s.get("lastTime") or "")[:10] for s in scenes if s.get("lastTime")), default=dt.date.today().isoformat())
    aliases_list = sorted({str(a.get("label") or "").strip() for a in (fp.get("linkedAccounts") or []) if str(a.get("label") or "").strip()})

    prompt = f"""你是用户的顶级跨场域人际洞察与关系策略分析师（用户本人称呼为「{owner_disp}」）。
现在你需要对同一个人「{real_cname}」进行**跨群 + 私聊 + 关联账号**的综合交叉剖析。
下方素材已按不同场域分组，群聊中带 `★` 的是此人本人发言，其余为触发对话的上下文。

【人物足迹总览】
- 统一称呼：{real_cname}
- 已知别名/账号：{'、'.join(aliases_list) or real_cname}
- 分布场域（共 {len(scenes)} 处，累计 {total_msgs} 条发言）：{'；'.join(scene_summaries)}
{existing_hint}
【多场域真实对话语境素材（共 {sampled_lines} 行）】
{dos['dossier'][:95000]}

【剖析纪律】
1. 严禁把单群碎片当全貌，必须**横向对比**他在不同群聊与私聊中的角色定位、发言风格和情绪阈值；
2. 明确区分「跨场域不变的内核性格」与「因群定位/对象不同展现出的场域面具」；
3. 从他在多个群暴露出的项目、工具、人脉和痛点中，交叉推演其真实资源网与当前核心诉求；
4. 所有判断必须紧扣上方真实记录，不要编造未出现的事实。

请**只输出一个合法 JSON 对象**（不要 markdown 代码块围栏）：
{{
  "props": {{
    "aliases": {json.dumps(aliases_list, ensure_ascii=False)},
    "company": "",
    "role": "",
    "city": "",
    "source": "跨场域综合（{' / '.join([s['cleanTitle'] for s in scenes[:3]])}）",
    "friction_stage": "仅认识",
    "tags": ["核心标签1", "核心标签2", "核心标签3"],
    "status": "自然保留",
    "last_contact": "{latest_date}",
    "next_step": "一句话统一跟进/破冰建议"
  }},
  "evaluation": {{
    "summary": "2~3句一针见血的跨场域综合研判：此人跨多群印证出的真实内核、能力层级与合作价值",
    "personality": "性格与行事风格（结合跨群与私聊的一致特征举例）",
    "desires": "核心所求与当下痛点（跨群交叉印证出的真实目标）",
    "likes": "偏好与喜欢（爱聊的话题、吃哪一套沟通方式）",
    "dislikes": "讨厌与雷区（多群中显露的防备点与反感行为）",
    "prediction": "行为倾向与反应预测（合作/利益/请求时的典型权衡方式）",
    "verification": "言行核验（跨群承诺兑现度与可信边界）",
    "friction_hook": "最佳沟通与推进切口（私聊怎么开场、群内怎么配合最顺畅）"
  }},
  "cross_synthesis": {{
    "core_identity": "跨场域核心底色：在所有群和私聊里始终不变的底层人格、专业主线与行事原则（100~180字）",
    "scene_masks": "分群/私聊表现差异：具体对比他在不同群聊（点名具体群名）及私聊中的角色、活跃度与态度反差（120~220字）",
    "resource_network": "隐性资源网与真实诉求：跨群线索拼出的他手头的筹码、合作圈层、正在推进的事与潜在交换价值（100~180字）",
    "unified_strategy": "统一交往与链接策略：结合私聊与群聊双轨，给出 2~3 条清晰可执行的长期相处与合作建议（100~180字）"
  }},
  "timeline_note": "完成跨 {len(scenes)} 个场域（{' / '.join([s['cleanTitle'] for s in scenes[:3]])} 等）综合人物交叉研判"
}}"""

    _prog(72, f"正在调用大模型交叉对比 {len(scenes)} 个场域的发言特征...")
    ok, out, used_eng = ai_gateway.complete(prompt, engine=use_eng, model=use_model)
    if not ok:
        return {"ok": False, "skipped": False, "reason": f"AI 通道暂未连通：{out[:140]}", "footprint": fp}

    m_js = re.search(r"\{.*\}", out.strip(), flags=re.S)
    if not m_js:
        return {"ok": False, "skipped": False, "reason": f"AI 返回格式非 JSON：{out[:120]}", "footprint": fp}
    try:
        parsed = json.loads(m_js.group(0))
    except Exception as exc:
        return {"ok": False, "skipped": False, "reason": f"JSON 解析失败：{exc}", "footprint": fp}

    _prog(92, f"正在将跨群综合画像写入 Obsidian 人物档案「{real_cname}」...")
    cs_patch = dict(parsed.get("cross_synthesis") or {})
    cs_patch["scene_summary"] = f"跨 {len(scenes)} 个场域（共 {total_msgs} 条）：" + "、".join(scene_summaries[:6])
    cs_patch["updated_at"] = dt.datetime.now().strftime("%Y-%m-%d %H:%M")

    updated = save_profile(
        primary_chat,
        props_patch=parsed.get("props") or {},
        eval_patch=parsed.get("evaluation") or {},
        timeline_note=str(parsed.get("timeline_note") or "").strip(),
        preserve_user_fields=bool(existing_f and existing_f.is_file()),
        member_name=real_cname if primary_is_grp else "",
        cross_synthesis_patch=cs_patch,
    )

    _update_sync_state_entry(
        f"xperson::{real_cname}",
        {
            "canonical_name": real_cname,
            "scene_count": len(scenes),
            "total_msgs": total_msgs,
            "last_updated": cs_patch["updated_at"],
            "engine": used_eng,
        },
    )
    _prog(100, f"已完成「{real_cname}」跨 {len(scenes)} 个场域综合剖析")
    return {
        "ok": True,
        "skipped": False,
        "engine": used_eng,
        "mode": f"跨 {len(scenes)} 个场域综合研判（{total_msgs} 条记录）",
        "analyzedMsgs": total_msgs,
        "profile": updated,
        "footprint": fp,
    }


def ai_update_profile(
    chat_name: str,
    engine: str | None = None,
    model: str | None = None,
    force: bool = False,
    member_name: str = "",
    progress_cb: Any = None,
) -> dict[str, Any]:
    def _prog(pct: int, text: str) -> None:
        if callable(progress_cb):
            try:
                progress_cb(max(0, min(100, int(pct))), text)
            except Exception:
                pass

    member = str(member_name or "").strip()
    _prog(8, f"正在定位「{member or _clean_chat_title(chat_name)}」历史记录...")
    prof = get_profile(chat_name, member_name=member)
    kind = prof.get("profileKind") or "person"
    meta = prof["syncMeta"]
    clean = _clean_chat_title(chat_name)
    if meta["totalMsgs"] == 0:
        return {"ok": False, "skipped": True, "reason": "暂无本地聊天记录，无法生成档案", "profile": prof}
    if not force and prof["exists"] and meta["newMsgs"] <= 0:
        return {"ok": True, "skipped": True, "reason": "自上次更新以来没有新聊天记录，已跳过以节省额度", "profile": prof}

    chat_meta, archive_msgs = _get_chat_messages(chat_name)
    username = str((chat_meta or {}).get("username") or "").strip()
    sync_state = _load_sync_state()
    if kind == "group":
        st_key = f"group::{clean}"
    elif kind == "member":
        st_key = f"member::{clean}::{member}"
    else:
        st_key = clean
    st = sync_state.get(st_key) or {}
    last_synced_ts = int(st.get("last_msg_ts") or 0)
    is_incremental = (last_synced_ts > 0 and prof["exists"] and not force)

    # 零缺口直读本地原库：无论全盘重扫还是新增超过 300 条的增量更新，绝不遗漏任何消息！
    _prog(18, "正在直读本地原库全量/增量消息...")
    db_after_ts = last_synced_ts if is_incremental else 0
    db_ok, db_msgs, db_total_all = _fetch_direct_db_messages(username, after_ts=db_after_ts, max_msgs=MAX_PROFILE_MSGS)
    if db_ok and (db_msgs or is_incremental):
        msgs = db_msgs
        source_tag = f"直读原库({db_total_all}条总史)" if not is_incremental else f"直读原库零缺口增量"
    else:
        msgs = [m for m in archive_msgs if _msg_ts(m) > last_synced_ts] if is_incremental else archive_msgs
        source_tag = "本地归档"

    if not msgs:
        return {"ok": True, "skipped": True, "reason": "自上次更新以来原库中暂无新聊天记录，已跳过以节省额度", "profile": prof}

    latest_real_ts = max((int(m.get("ts") or 0) or _msg_ts(m) for m in msgs[-10:]), default=meta["latestTs"])
    latest_real_date = str(msgs[-1].get("time") or "")[:10] if msgs else (meta["latestDate"] or dt.date.today().isoformat())

    use_eng = engine if (engine and not str(engine).startswith("app:")) else None
    use_model = model if (use_eng and model and str(model).isascii()) else (None if use_eng == "codex_cli" else (model if use_eng else None))

    # 分流 A：群聊生态总览剖析（直读全库 + 本地去噪 + 自动缓存 Map-Reduce，硬顶 60 万 Tokens）
    if kind == "group":
        _prog(32, f"正在对 {len(msgs)} 条群聊消息做去噪与分段打包...")
        raw_lines, valid_cnt = _denoise_and_merge_msgs(msgs, max_per_msg=320)
        if not raw_lines:
            return {"ok": False, "skipped": True, "reason": "去噪后无有效群聊文本（全为图片/表情/水贴）", "profile": prof}
        packed_lines, was_sampled = _pack_full_history(raw_lines, max_chars=MAX_TOTAL_CHARS)
        chunks = _split_into_chunks(packed_lines, chunk_chars=CHUNK_CHARS)
        analyzed_cnt = len(msgs)
        top_m_str = "、".join(f"{x['name']}({x['count']}条)" for x in (prof.get("members") or [])[:12])

        if len(chunks) > 1:
            stage_memos: list[str] = [""] * len(chunks)
            cache_hits = 0
            focus_inst = f"这是多人【群聊：{clean}】，请严格区分不同发言人，提炼该阶段群内核心话题、风向变化、核心活跃人物及其角色，绝不要把全群混为一人。"
            with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
                futs = {
                    pool.submit(
                        _summarize_chunk_cached,
                        f"group::{clean}", i + 1, len(chunks), ch, f"群聊·{clean}", focus_inst, use_eng, use_model
                    ): i
                    for i, ch in enumerate(chunks)
                }
                done_chunks = 0
                for fut in concurrent.futures.as_completed(futs):
                    idx = futs[fut]
                    ok_c, txt_c, hit = fut.result()
                    done_chunks += 1
                    _prog(40 + int(done_chunks * 42 / max(1, len(chunks))), f"群聊分段提炼 {done_chunks}/{len(chunks)} 段（缓存命中 {cache_hits}）...")
                    if ok_c:
                        stage_memos[idx] = f"### 第 {idx + 1}/{len(chunks)} 阶段\n{txt_c}"
                        if hit:
                            cache_hits += 1
                    else:
                        stage_memos[idx] = f"### 第 {idx + 1}/{len(chunks)} 阶段（提炼跳过：{txt_c[:80]}）"
            body_input = "\n\n".join(stage_memos)
            mode_desc = f"{source_tag} · 分 {len(chunks)} 段归并（原始 {analyzed_cnt} 条 → 去噪 {valid_cnt} 条，命中缓存 {cache_hits} 段）"
            input_label = f"【按时间顺序分 {len(chunks)} 段提炼的全周期阶段摘要】"
        else:
            body_input = "\n".join(chunks[0])
            mode_desc = f"{source_tag} · 单次全量（原始 {analyzed_cnt} 条 → 去噪 {valid_cnt} 条）"
            input_label = f"【去噪后的群聊记录（共 {len(chunks[0])} 合并行）】"

        prompt = f"""你是用户的社群生态分析师。请基于群聊「{clean}」的完整脉络，以【{mode_desc}】方式剖析这个群的生态价值与人物格局。
重要：这是一个多人【群聊】，请严格区分不同发言人，绝不要把全群混同为一个人！

【本群活跃发言人统计】{top_m_str or '无'}
【当前已有群档案】{json.dumps(prof.get("groupEval") or {}, ensure_ascii=False)}
{input_label}
{body_input}

请**只输出一个合法 JSON 对象**（不要 markdown 代码块围栏）：
{{
  "props": {{
    "tags": ["群主题标签1", "标签2", "标签3"],
    "status": "常关注",
    "last_contact": "{latest_real_date}",
    "next_step": "一句话建议：我在这个群里下一步该怎么做或重点链接谁"
  }},
  "groupEval": {{
    "summary": "2~3句一针见血的群生态总评：这个群质量如何、核心价值是什么、值不值得投入注意力",
    "positioning": "群定位与信息信噪比：这是资源群、实战交流群、情报群还是闲聊水群？核心价值点在哪",
    "topics": "近期与全周期核心话题与风向：大家反复讨论的痛点、热点或机会是什么",
    "key_people": "群内核心人物格局：点名列出 3~5 位最有分量/最活跃的真实成员（用原昵称），简述各自在群里的角色（如群主、实干派、KOL、资源桥梁）",
    "strategy": "我的参与与链接策略：我在这个群怎么发声容易建立影响力？建议私聊链接哪位成员、用什么切口",
    "rules_risk": "群氛围与禁忌雷区：群里反感什么行为或话题（如硬广、伸手党等）"
  }},
  "timeline_note": "一句话概括本轮全盘/增量分析发现的最有价值动向"
}}"""
        _prog(86, f"正在终轮综合剖析群聊「{clean}」生态档案...")
        ok, out, used_eng = ai_gateway.complete(prompt, engine=use_eng, model=use_model)
        if not ok:
            return {"ok": False, "skipped": False, "reason": f"AI 通道暂未连通：{out[:140]}", "profile": prof}
        m_js = re.search(r"\{.*\}", out.strip(), flags=re.S)
        if not m_js:
            return {"ok": False, "skipped": False, "reason": f"AI 返回非 JSON：{out[:120]}", "profile": prof}
        parsed = json.loads(m_js.group(0))
        _prog(96, "正在写入 Obsidian 群档案与更新水位线...")
        save_group_profile(
            chat_name,
            props_patch=parsed.get("props") or {},
            group_eval_patch=parsed.get("groupEval") or {},
            timeline_note=str(parsed.get("timeline_note") or "").strip(),
        )
        eff_total_cnt = max(
            int(db_total_all or 0),
            int(meta.get("totalMsgs") or 0),
            int((chat_meta or {}).get("message_count") or 0),
            int(analyzed_cnt or 0),
        )
        _update_sync_state_entry(
            st_key,
            {
                "chat_name": chat_name,
                "last_msg_ts": latest_real_ts or int(time.time()),
                "last_msg_count": eff_total_cnt,
                "last_updated": dt.datetime.now().strftime("%Y-%m-%d %H:%M"),
                "engine": used_eng,
            },
        )
        return {"ok": True, "skipped": False, "engine": used_eng, "mode": mode_desc, "analyzedMsgs": analyzed_cnt, "profile": get_profile(chat_name, member_name="")}

    # 分流 B：个人深度识人剖析（私聊全库 OR 群成员主观视角全库，均支持去噪 + 自动分段缓存 Map-Reduce）
    target_person = member if kind == "member" else clean
    if kind == "member":
        own_msgs, raw_lines = _extract_member_msgs_with_ctx(msgs, member, after_ts=0, limit=MAX_PROFILE_MSGS)
        analyzed_cnt = len(own_msgs)
        if not raw_lines:
            return {"ok": False, "skipped": True, "reason": f"原库中暂无「{member}」的新发言记录", "profile": prof}
        packed_lines, _ = _pack_full_history(raw_lines, max_chars=MAX_TOTAL_CHARS)
        extra_guard = (
            f"\n⚠️ 群聊主观视角与语义关系分析纪律（极其重要）：\n"
            f"1. 下方记录已严格标注三类角色：**[★主视角·{member}]**（被剖析的目标成员）、**[我·本人]**（用户本人）、**[群友·xxx]**（其他群成员）；记录不仅包含他本人发言，也包含他人谈及/评价他的上下文。\n"
            f"2. 请严格以 **[★主视角·{member}]** 为中心看待整场群聊：他在什么话题下冒头？他回应了谁、忽略了谁？其他群友（[群友·xxx]）对他的发言或背地提及是追捧、请教、附和还是冷处理？以此判断他在群里的真实生态位、口碑与诉求。\n"
            f"3. **判定「他与 [我·本人] 的关系」严禁以是否出现 `@` 作为门槛！**真实日常聊天中，一来一回接话顺畅时通常不会 `@` 对方（往往是人不在才 `@`）。请完全基于**上下文语义连贯性**来判断你们的真实互动深度：他是否主动回应过 [我·本人] 的发言/截图/产品/提问、是否与 [我·本人] 有连续多轮讨论、互助反馈、玩笑熟络度或合作意愿。\n"
            f"4. 绝不要把 [群友·xxx] 或 [我·本人] 的观点性格张冠李戴到「{member}」身上，而是把他们的发言作为理解「{member}」动机与关系位置的参照系！"
        )
    else:
        raw_lines, valid_cnt = _denoise_and_merge_msgs(msgs, max_per_msg=400)
        analyzed_cnt = len(msgs)
        if not raw_lines:
            return {"ok": False, "skipped": True, "reason": "去噪后无有效私聊文本", "profile": prof}
        packed_lines, _ = _pack_full_history(raw_lines, max_chars=MAX_TOTAL_CHARS)
        extra_guard = ""

    # 跨群自动关联（同账号跨群）+ 用户手动绑定跨账号/跨平台关联语境
    linked_summary = ""
    try:
        import identity_graph
        cur_plat = "qq" if (username.startswith("qq_") or str(chat_name).upper().startswith("[QQ]")) else "wechat"
        _prog(30, f"正在自动汇聚「{target_person}」的跨群发言与手动关联账号记录...")
        ig_res = identity_graph.collect_cross_group_and_linked_messages(
            chat_name=chat_name,
            target_name=target_person,
            platform=cur_plat,
            account_id=username if kind != "member" else target_person,
            max_total_lines=220,
        )
        ig_lines = ig_res.get("lines") or []
        linked_summary = str(ig_res.get("summary") or "").strip()
        if ig_lines:
            packed_lines = list(packed_lines) + [
                f"\n--- 【跨群自动关联 & 手动绑定账号综合发言补充（{linked_summary}）】 ---",
                *ig_lines,
            ]
            extra_guard += (
                f"\n🔗 跨群/跨账号综合身份说明：下方已同时汇聚此人【{linked_summary}】的真实发言，"
                f"请将他在不同群聊、私聊以及手动关联的小号/跨平台账号中的表现做交叉印证与综合研判！"
            )
    except Exception:
        linked_summary = ""

    chunks = _split_into_chunks(packed_lines, chunk_chars=CHUNK_CHARS)
    if len(chunks) > 1:
        stage_memos = [""] * len(chunks)
        cache_hits = 0
        focus_inst = f"严格聚焦「{target_person}」本人的性格作风、所求痛点、喜欢与讨厌、行为规律与互动变化。{extra_guard}"
        with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
            futs = {
                pool.submit(
                    _summarize_chunk_cached,
                    st_key, i + 1, len(chunks), ch, target_person, focus_inst, use_eng, use_model
                ): i
                for i, ch in enumerate(chunks)
            }
            done_chunks_p = 0
            for fut in concurrent.futures.as_completed(futs):
                idx = futs[fut]
                ok_c, txt_c, hit = fut.result()
                done_chunks_p += 1
                _prog(45 + int(done_chunks_p * 37 / max(1, len(chunks))), f"人物分段提炼 {done_chunks_p}/{len(chunks)} 段（缓存命中 {cache_hits}）...")
                if ok_c:
                    stage_memos[idx] = f"### 第 {idx + 1}/{len(chunks)} 阶段\n{txt_c}"
                    if hit:
                        cache_hits += 1
                else:
                    stage_memos[idx] = f"### 第 {idx + 1}/{len(chunks)} 阶段（提炼跳过：{txt_c[:80]}）"
        body_input = "\n\n".join(stage_memos)
        mode_desc = f"{source_tag} · 分 {len(chunks)} 段归并（共 {analyzed_cnt} 条记录，命中缓存 {cache_hits} 段）"
        input_label = f"【按时间顺序分 {len(chunks)} 段提炼的全周期阶段摘要】"
    else:
        body_input = "\n".join(chunks[0])
        mode_desc = f"{source_tag} · 单次全量（共 {analyzed_cnt} 条记录）"
        input_label = f"【待分析的聊天记录（共 {len(chunks[0])} 行，用户本人称呼：{qw_common.owner_display_name()}）】"

    existing_brief = json.dumps({"props": prof["props"], "evaluation": prof["evaluation"]}, ensure_ascii=False)
    prompt = f"""你是用户的顶级识人顾问与沟通心理分析搭档。请基于与「{target_person}」的真实聊天记录，以【{mode_desc}】方式深度剖析这个人的真实特质、心理偏好与行为预测。{extra_guard}

【核心分析原则（最重要！）】
- 不要流于表面的“填通讯录”，重点是从聊天字里行间（语气、回应节奏、提问方式、情绪波动、利益权衡、主动/被动程度）提炼出**真正能帮我读懂这个人、预判他反应的深度洞察**！
- 区分「从聊天直接看出的事实」与「基于线索的合理推测（标注如“倾向于/推测”）」，绝不凭空编造未出现的信息；如果某项信息聊天里确实完全看不出，直接写“暂未显现，待后续观察”或留空。
- 隐私红线：绝不写入账号密码、验证码、银行卡号或支付口令。
- friction_stage 必须从以下 5 项之一选择：仅认识 / 闲聊熟悉[橡皮靠近] / 单次摩擦 / 双向互助 / 核心桥梁；
- status 必须从以下 3 项之一选择：常联系 / 跟进中 / 自然保留。

【当前已有档案（增量演进，尊重已有非空观察并随新聊天修正）】
{existing_brief}

{input_label}
{body_input}

请**只输出一个合法 JSON 对象**（不要 markdown 代码块围栏，不要多余解释）：
{{
  "props": {{
    "company": "",
    "role": "",
    "city": "",
    "source": "{f'群聊：{clean}' if kind == 'member' else ''}",
    "friction_stage": "仅认识",
    "tags": ["性格或圈层关键词1", "关键词2", "关键词3"],
    "status": "自然保留",
    "last_contact": "{latest_real_date}",
    "next_step": "一句话沟通建议或触发条件（无事可留空）"
  }},
  "evaluation": {{
    "summary": "2~3句一针见血的综合识人研判：这人本质上是什么风格、底层驱动是什么、跟我当前处于什么关系位置",
    "personality": "性格与行事风格：从聊天节奏、措辞、情绪和决策习惯看出的真实作风（举出具体表现特征）",
    "desires": "核心所求与痛点：他真正在意什么、当下最缺/最想解决什么、什么价值最能打动他",
    "likes": "偏好与喜欢：他爱聊什么、喜欢什么样的沟通方式、吃哪一套",
    "dislikes": "讨厌与雷区：他明显反感/回避什么、哪些说话方式或行为会让他冷淡或产生防备",
    "prediction": "行为倾向与反应预测：在面对不确定性、利益/合作、或我提出请求时，他大概率会怎么权衡、怎么反应（写清推测依据）",
    "verification": "言行核验：他是说到做到型还是场面客套型？哪些承诺可信、哪些需要再观察",
    "friction_hook": "最佳沟通与推进切口：下次联系怎么切入最自然、最容易获得正向回应"
  }},
  "timeline_note": "一句话概括本轮聊天暴露出的新信息或关系变化"
}}"""

    _prog(86, f"正在调用模型生成「{target_person}」综合识人档案...")
    ok, out, used_eng = ai_gateway.complete(prompt, engine=use_eng, model=use_model)
    if not ok:
        return {"ok": False, "skipped": False, "reason": f"AI 通道暂未连通：{out[:140]}", "profile": prof}

    raw_json = out.strip()
    m_js = re.search(r"\{.*\}", raw_json, flags=re.S)
    if not m_js:
        return {"ok": False, "skipped": False, "reason": f"AI 返回格式非 JSON：{raw_json[:120]}", "profile": prof}
    try:
        parsed = json.loads(m_js.group(0))
    except Exception as exc:
        return {"ok": False, "skipped": False, "reason": f"JSON 解析失败：{exc}", "profile": prof}

    _prog(96, "正在写入 Obsidian 人物档案与更新水位线...")
    save_profile(
        chat_name,
        props_patch=parsed.get("props") or {},
        eval_patch=parsed.get("evaluation") or {},
        timeline_note=str(parsed.get("timeline_note") or "").strip(),
        preserve_user_fields=prof["exists"],
        member_name=member,
    )

    eff_total_cnt_p = max(
        int(db_total_all or 0) if kind != "member" else 0,
        int(meta.get("totalMsgs") or 0),
        int((chat_meta or {}).get("message_count") or 0) if kind != "member" else 0,
        int(analyzed_cnt or 0),
    )
    _update_sync_state_entry(
        st_key,
        {
            "chat_name": chat_name,
            "member_name": member,
            "last_msg_ts": latest_real_ts or int(time.time()),
            "last_msg_count": eff_total_cnt_p,
            "last_updated": dt.datetime.now().strftime("%Y-%m-%d %H:%M"),
            "engine": used_eng,
        },
    )
    updated = get_profile(chat_name, member_name=member)
    return {"ok": True, "skipped": False, "engine": used_eng, "mode": mode_desc, "analyzedMsgs": analyzed_cnt, "profile": updated}


def auto_update_active(min_new_msgs: int = 5, max_contacts: int = 5) -> dict[str, Any]:
    """每日定时增量更新：只更新已有档案且新增有效聊天 >= min_new_msgs 的联系人，无新聊天零消耗。"""
    pdir = _persons_dir()
    updated_list = []
    skipped_list = []
    for f in sorted(pdir.glob("*.md")):
        if f.name == "示例联系人.md":
            continue
        if len(updated_list) >= max_contacts:
            break
        prof = get_profile(f.stem)
        if prof["syncMeta"]["newMsgs"] >= min_new_msgs:
            res = ai_update_profile(prof["chatName"], force=False)
            if res.get("ok") and not res.get("skipped"):
                updated_list.append(f.stem)
            else:
                skipped_list.append({"name": f.stem, "reason": res.get("reason", "")})
        else:
            skipped_list.append({"name": f.stem, "reason": f"新消息仅 {prof['syncMeta']['newMsgs']} 条，未达阈值"})
    return {"ok": True, "updated": updated_list, "skippedCount": len(skipped_list)}


def main() -> None:
    parser = argparse.ArgumentParser(description="Obsidian 人物关系卡读写与智能增量画像更新")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p_get = sub.add_parser("get")
    p_get.add_argument("chat_name")
    p_upd = sub.add_parser("update")
    p_upd.add_argument("chat_name")
    p_upd.add_argument("--engine", default="")
    p_upd.add_argument("--model", default="")
    p_upd.add_argument("--force", action="store_true")
    p_auto = sub.add_parser("auto-update")
    p_auto.add_argument("--min-new", type=int, default=5)
    p_auto.add_argument("--max-contacts", type=int, default=5)
    args = parser.parse_args()

    if args.cmd == "get":
        print(json.dumps(get_profile(args.chat_name), ensure_ascii=False, indent=2))
    elif args.cmd == "update":
        print(json.dumps(ai_update_profile(args.chat_name, args.engine or None, args.model or None, force=args.force), ensure_ascii=False, indent=2))
    elif args.cmd == "auto-update":
        print(json.dumps(auto_update_active(args.min_new, args.max_contacts), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
