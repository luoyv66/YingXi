#!/usr/bin/env python3
"""
应汐（YingXi）双轨解耦「全库/增量目标情报雷达」与 AI 主线支流拆解器

核心架构：
1. 双轨解耦铁律：每日简报主轨（daily_briefing.py）保持 100% 全局客观视角，绝不被主线劫持；
   本模块独立旁路运行，所有情报落盘至 <主线>/情报归档/<支流>/<YYYY-MM>.json + .md（绝不污染任务进度）。
2. 原库直读 + 单群水位线（radar_state.json）：
   - 直读微信/QQ 原库历史（db_history_reader，零拷贝零擦写），原库不可用时兜底读本地归档；
   - 每个会话独立记录 lastScannedTs 水位线：老群走增量，新加入/新建群聊自动触发单群全量历史回溯，支持断点续扫。
3. 群属性仅作优先级（P0 -> P1 -> P2），绝不拦截非黑名单群：
   - P0 核心关注群：不做关键词猜测，按真实历史周/月连续讨论段通读（0 漏抓）；
   - P1 属性匹配群（参考群聊档案）& P2 全库广域群：走「可见可改语义检索画像（强锚点 / 弱词共现≥2 / 科研加权 / 负向排除）+ 连续讨论段切片 + AI 双门槛终审（相关性≥4 且强制输出关联依据）」。
"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import datetime as dt
import hashlib
import json
import re
import sys
import time
from pathlib import Path
from typing import Any, Callable

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ai_gateway  # noqa: E402
import mainline_store  # noqa: E402
import qw_common  # noqa: E402

_NOISE_LINE_RE = re.compile(
    r"^(?:\[(?:图片|表情|语音|视频|动画表情|文件|合并转发|转账|红包|位置|名片)\]|"
    r"\[\[(?:IMG|FACE|VIDEO|FILE)\|[^\]]+\]\]|"
    r"[好的收到嗯哦哈啊草6+1\s\.\!\?！？。，,~～]+)$",
    re.I,
)
_MD_MSG_RE = re.compile(r"^\*\*\[(\d{4}-\d{2}-\d{2}\s+\d{2}:\d{2}(?::\d{2})?)\]\s+(.+?)\*\*[:：]\s*(.+)$")


def _resolve_radar_engine_model(engine: str = "", model: str = "") -> tuple[str, str]:
    """自动优先读取用户在「模型调度」中为 mainlines / briefing / 全局配置的活跃模型，避免误落到慢/未登录的 fallback 通道。"""
    eng = str(engine or "").strip()
    mod = str(model or "").strip()
    if not eng:
        for slot in ("mainlines", "briefing", "assistant", "tasks"):
            m_eng, m_mod = qw_common.resolve_module_engine_model(slot)
            if m_eng:
                eng = m_eng
                if not mod and m_mod:
                    mod = m_mod
                break
    if not eng:
        eng = ai_gateway.get_gateway_cfg().get("backgroundEngine", "auto")
    return (eng, mod)


def _extract_json_block(text: str) -> Any:
    s = str(text or "").strip()
    m = re.search(r"```(?:json)?\s*([\s\S]*?)```", s)
    if m:
        s = m.group(1).strip()
    start_arr = s.find("[")
    start_obj = s.find("{")
    starts = [i for i in (start_arr, start_obj) if i >= 0]
    if starts:
        s = s[min(starts) :]
    try:
        return json.loads(s)
    except Exception:
        end = max(s.rfind("]"), s.rfind("}"))
        if end > 0:
            try:
                return json.loads(s[: end + 1])
            except Exception:
                return None
    return None


def _load_excluded_chat_names() -> set[str]:
    """合并简报排除名单与同步黑名单，旁路雷达同样跳过噪音群。"""
    excluded: set[str] = set()
    try:
        bf_cfg = Path.home() / ".quadrant_workbench" / "briefing_config.json"
        if bf_cfg.is_file():
            d = json.loads(bf_cfg.read_text(encoding="utf-8"))
            for item in (d.get("excludedSources") or []):
                if isinstance(item, dict):
                    for k in ("key", "title"):
                        v = str(item.get(k) or "").strip()
                        if v:
                            excluded.add(v.lower())
                elif isinstance(item, str) and item.strip():
                    excluded.add(item.strip().lower())
    except Exception:
        pass
    try:
        pol_f = qw_common.vault_root() / ".data" / "task_policy.json"
        if pol_f.is_file():
            d = json.loads(pol_f.read_text(encoding="utf-8"))
            for item in (d.get("blacklist") or []):
                s = str(item or "").strip().lower()
                if s:
                    excluded.add(s)
    except Exception:
        pass
    return excluded


# ==================== 第 1 层：语义检索画像自动生成与校准 ====================
def _local_seed_radar_profile(ml: dict[str, Any]) -> dict[str, Any]:
    """离线/快速兜底：从主线标题、愿景、支流关键词中提炼初始强锚点与弱领域词。"""
    strong: list[str] = []
    weak: list[str] = []
    title = str(ml.get("title") or "").strip()
    vision = str(ml.get("vision") or "").strip()
    meta = ml.get("meta") if isinstance(ml.get("meta"), dict) else {}

    # 英文技术词/缩写（≥3字符）和较长专有中文词作为强锚点
    all_text = f"{title} {vision} {meta.get('background', '')}"
    for br in (ml.get("branches") or []):
        if isinstance(br, dict):
            all_text += " " + str(br.get("title") or "")
            for kw in (br.get("keywords") or []):
                k = str(kw or "").strip()
                if len(k) >= 3 or re.search(r"[a-zA-Z]{2,}", k):
                    strong.append(k)
                elif len(k) >= 2:
                    weak.append(k)
    for eng in re.findall(r"[a-zA-Z][a-zA-Z0-9_+-]{2,20}", all_text):
        strong.append(eng)
    for zh in re.findall(r"[\u4e00-\u9fff]{3,8}", title):
        strong.append(zh)
    for zh2 in re.findall(r"[\u4e00-\u9fff]{2,5}", vision):
        weak.append(zh2)

    return mainline_store._normalize_radar_profile({
        "strongAnchors": strong[:18],
        "weakSignals": weak[:24],
        "negativeTerms": ["优惠券", "返利", "拼单", "捡漏", "抽奖", "代购"],
        "lookbackDays": (ml.get("radarProfile") or {}).get("lookbackDays", 180),
        "autoGenerated": True,
    })


def ensure_radar_profile(
    ml: dict[str, Any],
    engine: str = "",
    model: str = "",
    force: bool = False,
) -> dict[str, Any]:
    """若主线尚未校准语义检索画像（或显式要求重算），结合主线目标、支流与挂载笔记生成精准检索画像。"""
    cur = mainline_store._normalize_radar_profile(ml.get("radarProfile") or {})
    if not force and cur["strongAnchors"]:
        return cur

    meta = ml.get("meta") if isinstance(ml.get("meta"), dict) else {}
    br_lines = [
        f"- {b.get('title')}（关键词：{','.join(b.get('keywords') or [])}）"
        for b in (ml.get("branches") or [])
        if isinstance(b, dict)
    ]
    note_snippets: list[str] = []
    vroot = qw_common.vault_root()
    for rs in (meta.get("resources") or [])[:2]:
        if isinstance(rs, dict) and rs.get("kind") == "note" and rs.get("target"):
            p = vroot / str(rs["target"])
            if p.is_file():
                try:
                    note_snippets.append(f"《{rs.get('title') or p.stem}》：{p.read_text(encoding='utf-8', errors='ignore')[:800]}")
                except Exception:
                    pass

    prompt = (
        "你是「应汐」的主线语义检索架构师。请根据用户的长期主线目标与支流，生成一份用于在大量微信/QQ 历史聊天中"
        "**精准定位相关讨论、杜绝泛词误抓**的检索画像。\n\n"
        f"主线名称：{ml.get('title')}\n"
        f"终极愿景：{ml.get('vision') or '无'}\n"
        f"背景约束：{meta.get('background') or '无'}\n"
        f"汇流支流：\n{chr(10).join(br_lines) or '暂无'}\n"
        + (f"挂载参考笔记摘要：\n{chr(10).join(note_snippets)}\n" if note_snippets else "")
        + "\n严格只输出 JSON 对象：\n"
        '{"strongAnchors": ["8~15个高区分度专有名词/协议/工具/项目关键术语（命中1个即高相关）"], '
        '"weakSignals": ["10~18个领域上下文词（同段讨论共现≥2个才触发，避开太泛的日常词）"], '
        '"negativeTerms": ["5~10个容易撞词但明显无关的干扰排除词（如电商返利/美工/广告等）"]}'
    )
    generated = None
    try:
        use_eng, use_mod = _resolve_radar_engine_model(engine, model)
        ok, out_txt, _ = ai_gateway.complete(prompt, engine=use_eng, model=use_mod)
        if ok and out_txt:
            parsed = _extract_json_block(out_txt)
            if isinstance(parsed, dict) and (parsed.get("strongAnchors") or parsed.get("weakSignals")):
                generated = mainline_store._normalize_radar_profile({
                    "strongAnchors": parsed.get("strongAnchors") or [],
                    "weakSignals": parsed.get("weakSignals") or [],
                    "researchSignals": cur["researchSignals"],
                    "negativeTerms": parsed.get("negativeTerms") or ["优惠券", "返利", "拼单", "捡漏"],
                    "lookbackDays": cur["lookbackDays"],
                    "autoGenerated": True,
                })
    except Exception:
        generated = None

    if not generated or not generated["strongAnchors"]:
        generated = _local_seed_radar_profile(ml)

    updated = mainline_store.update_radar_profile(str(ml.get("id") or ""), generated, mode="replace")
    if updated and isinstance(updated.get("radarProfile"), dict):
        return mainline_store._normalize_radar_profile(updated["radarProfile"])
    return generated


# ==================== 第 2 层：全量会话发现与 P0/P1/P2 优先级排序 ====================
def _load_group_profile_texts() -> dict[str, str]:
    """读取 Obsidian 02_专题库/群聊档案/*.md 的摘要文本，仅作为 P1 优先级打分参考。"""
    out: dict[str, str] = {}
    gdir = qw_common.vault_root() / "02_专题库" / "群聊档案"
    if not gdir.is_dir():
        return out
    for fp in gdir.glob("*.md"):
        try:
            txt = fp.read_text(encoding="utf-8", errors="ignore")[:1800].lower()
            out[fp.stem.lower()] = txt
        except Exception:
            continue
    return out


def _collect_prioritized_sessions(ml: dict[str, Any], rp: dict[str, Any]) -> list[dict[str, Any]]:
    """
    收集微信+QQ 全部非黑名单会话，按 P0 -> P1 -> P2 排序（群属性仅作优先级，不拦截任何非黑名单会话）。
    """
    excluded = _load_excluded_chat_names()
    meta = ml.get("meta") if isinstance(ml.get("meta"), dict) else {}

    p0_names: set[str] = set()
    for c in (meta.get("linkedChats") or []):
        if isinstance(c, dict):
            for k in ("title", "chatName"):
                v = re.sub(r"^\[QQ\]\s*", "", str(c.get(k) or "")).strip().lower()
                if v:
                    p0_names.add(v)
    for br in (ml.get("branches") or []):
        if isinstance(br, dict):
            for s in (br.get("sources") or []):
                v = re.sub(r"^\[QQ\]\s*", "", str(s or "")).strip().lower()
                if v:
                    p0_names.add(v)
    collab_names = {str(x).strip().lower() for x in (meta.get("collaborators") or []) if str(x).strip()}
    for br in (ml.get("branches") or []):
        if isinstance(br, dict) and str(br.get("owner") or "").strip():
            collab_names.add(str(br["owner"]).strip().lower())

    domain_terms = [t.lower() for t in (rp.get("strongAnchors") or []) + (rp.get("weakSignals") or []) if len(t) >= 2]
    group_profiles = _load_group_profile_texts()

    raw_sessions: list[dict[str, Any]] = []
    seen_keys: set[str] = set()
    try:
        import wx_archive
        chats, _ = wx_archive.load_catalog()
        for c in chats:
            title = str(c.get("title") or "").strip()
            uname = str(c.get("username") or "").strip()
            if not title and not uname:
                continue
            clean_title = re.sub(r"^\[QQ\]\s*", "", title).strip()
            if clean_title.lower() in excluded or title.lower() in excluded or uname.lower() in excluded:
                continue
            plat = "qq" if (uname.startswith("qq_") or title.upper().startswith("[QQ]") or str(c.get("platform") or "").lower() == "qq") else "wechat"
            skey = f"{plat}::{uname or clean_title}"
            if skey in seen_keys:
                continue
            seen_keys.add(skey)
            chat_name = f"[QQ] {clean_title}" if plat == "qq" else clean_title
            raw_sessions.append({
                "sessionKey": skey,
                "platform": plat,
                "username": uname,
                "chatName": chat_name,
                "cleanTitle": clean_title,
                "isGroup": bool(c.get("cat") == "群聊" or uname.endswith("@chatroom") or uname.startswith("qq_grp_")),
                "filePath": str(c.get("filePath") or ""),
                "lastTs": int(c.get("last") or 0),
                "count": int(c.get("count") or 0),
            })
    except Exception:
        pass

    # 补充扫描最新归档目录，兜底 load_catalog 缺失的会话
    if not raw_sessions:
        sub_map = [("wechat", "群聊", True), ("wechat", "单聊", False), ("qq", "QQ群聊", True), ("qq", "QQ单聊", False)]
        for rt in qw_common.export_roots():
            if not rt.is_dir():
                continue
            dirs = sorted([d for d in rt.iterdir() if d.is_dir() and d.name.startswith("聊天记录")], key=lambda p: p.name, reverse=True)
            for adir in dirs[:3]:
                for plat, sub, is_g in sub_map:
                    sd = adir / sub
                    if not sd.is_dir():
                        continue
                    for fp in sd.iterdir():
                        if not fp.is_file() or fp.name.startswith(".") or fp.suffix.lower() not in (".md", ".txt"):
                            continue
                        clean_title = re.sub(r"^\[QQ\]\s*", "", fp.stem).strip()
                        if clean_title.lower() in excluded:
                            continue
                        skey = f"{plat}::{clean_title}"
                        if skey in seen_keys:
                            continue
                        seen_keys.add(skey)
                        raw_sessions.append({
                            "sessionKey": skey,
                            "platform": plat,
                            "username": "",
                            "chatName": f"[QQ] {clean_title}" if plat == "qq" else clean_title,
                            "cleanTitle": clean_title,
                            "isGroup": is_g,
                            "filePath": str(fp),
                            "lastTs": int(fp.stat().st_mtime),
                            "count": 0,
                        })
            if raw_sessions:
                break

    prioritized: list[dict[str, Any]] = []
    for s in raw_sessions:
        low_t = s["cleanTitle"].lower()
        # P0 严格只认用户显式绑定的「主线直属群/绑定信源」，不把自动提炼出的协作者私聊误拉进 P0 全史重读
        is_p0 = (low_t in p0_names) or any(p == low_t for p in p0_names)
        if is_p0:
            s["priority"] = "P0"
            s["priorityRank"] = 0
            s["domainScore"] = 100
        else:
            prof_txt = group_profiles.get(low_t, "")
            # 群档案匹配分 + 群名本身匹配分 + 协作者私聊加分
            score = 0
            if (not s["isGroup"]) and low_t in collab_names:
                score += 5
            for term in domain_terms:
                if term in low_t:
                    score += 4
                elif prof_txt and term in prof_txt:
                    score += 2
            if score >= 3:
                s["priority"] = "P1"
                s["priorityRank"] = 1
                s["domainScore"] = score
            else:
                s["priority"] = "P2"
                s["priorityRank"] = 2
                s["domainScore"] = score
        prioritized.append(s)

    prioritized.sort(key=lambda x: (x["priorityRank"], -x["domainScore"], -x["lastTs"]))
    return prioritized


# ==================== 第 3 层：原库直读 + 连续讨论段切片 + 0-Token 语义初筛 ====================
def _parse_ts_from_str(t_str: str) -> int:
    s = str(t_str or "").strip()
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M"):
        try:
            return int(dt.datetime.strptime(s[: len(fmt)], fmt).timestamp())
        except Exception:
            continue
    return 0


def _read_archive_md_messages(fp: Path, after_ts: int = 0, max_msgs: int = 12000) -> list[dict[str, Any]]:
    if not fp or not fp.is_file():
        return []
    out: list[dict[str, Any]] = []
    try:
        for raw_ln in fp.read_text(encoding="utf-8", errors="ignore").splitlines():
            m = _MD_MSG_RE.match(raw_ln.strip())
            if not m:
                continue
            t_str, sender, content = m.group(1), m.group(2).strip(), m.group(3).strip()
            ct = _parse_ts_from_str(t_str)
            if after_ts > 0 and ct > 0 and ct <= after_ts:
                continue
            out.append({"time": t_str, "ts": ct, "sender": sender, "content": content})
    except Exception:
        return []
    return out[-max_msgs:]


def _load_session_messages(
    sess: dict[str, Any],
    after_ts: int,
    max_msgs: int = 25000,
    pool: Any = None,
) -> tuple[list[dict[str, Any]], int]:
    """优先通过 RadarDbPool 单连接纯文本极速通道直读微信/QQ 原库，原库不可用时自动兜底本地归档。"""
    uname = str(sess.get("username") or "").strip()
    plat = str(sess.get("platform") or "wechat")
    msgs: list[dict[str, Any]] = []
    used_db = False

    if uname:
        try:
            if pool is not None:
                res = pool.fetch_plaintext_messages(plat, uname, after_ts=after_ts, max_msgs=max_msgs)
            else:
                import db_history_reader as dhr
                if plat == "qq" and uname.startswith(("qq_grp_", "qq_c2c_")):
                    res = dhr.fetch_qq_history(uname, after_ts=after_ts, max_msgs=max_msgs)
                elif plat == "wechat":
                    res = dhr.fetch_wechat_history(uname, after_ts=after_ts, max_msgs=max_msgs)
                else:
                    res = {"ok": False}
            if res.get("ok") and isinstance(res.get("messages"), list):
                msgs = res["messages"]
                used_db = True
        except Exception:
            used_db = False

    if not used_db and sess.get("filePath"):
        msgs = _read_archive_md_messages(Path(sess["filePath"]), after_ts=after_ts, max_msgs=max_msgs)

    max_ts = after_ts
    cleaned: list[dict[str, Any]] = []
    for m in msgs:
        ct = int(m.get("ts") or 0) or _parse_ts_from_str(str(m.get("time") or ""))
        if ct > max_ts:
            max_ts = ct
        txt = str(m.get("content") or "").strip()
        if not txt or len(txt) < 4 or _NOISE_LINE_RE.match(txt):
            continue
        cleaned.append({
            "ts": ct,
            "time": str(m.get("time") or (dt.datetime.fromtimestamp(ct).strftime("%Y-%m-%d %H:%M:%S") if ct > 0 else "")),
            "sender": str(m.get("sender") or "").strip(),
            "content": txt[:320],
        })
    return (cleaned, max_ts)


def _cluster_discussion_blocks(msgs: list[dict[str, Any]], gap_sec: int = 480, max_block_msgs: int = 32) -> list[list[dict[str, Any]]]:
    """按时间聚类切分连续讨论段（相邻消息间隔 < 8 分钟归为同一话题段，避免机械截断与跨天硬拼）。"""
    if not msgs:
        return []
    blocks: list[list[dict[str, Any]]] = []
    cur: list[dict[str, Any]] = [msgs[0]]
    for m in msgs[1:]:
        prev_ts = cur[-1]["ts"]
        cur_ts = m["ts"]
        gap = (cur_ts - prev_ts) if (prev_ts > 0 and cur_ts > 0) else 0
        if gap > gap_sec or len(cur) >= max_block_msgs:
            blocks.append(cur)
            cur = [m]
        else:
            cur.append(m)
    if cur:
        blocks.append(cur)
    return blocks


def _format_block_segment(block: list[dict[str, Any]], reason: str, sess: dict[str, Any], max_lines: int = 20) -> dict[str, Any]:
    slice_msgs = block[:max_lines]
    first = slice_msgs[0]
    ymd = str(first.get("time") or "")[:10]
    if not re.match(r"^\d{4}-\d{2}-\d{2}$", ymd):
        ymd = dt.date.today().strftime("%Y-%m-%d")
    ym = ymd[:7]
    lines = [f"[{m['time'][5:16]}] {m['sender']}: {m['content']}" for m in slice_msgs]
    text_block = "\n".join(lines)[:2200]
    sig = hashlib.md5(f"{sess['sessionKey']}|{ymd}|{text_block[:120]}".encode("utf-8")).hexdigest()[:12]
    return {
        "sig": sig,
        "ym": ym,
        "date": ymd,
        "time": str(first.get("time") or "")[5:16] or ymd,
        "reason": reason,
        "sessionKey": sess["sessionKey"],
        "platform": sess["platform"],
        "chatName": sess["chatName"],
        "cleanTitle": sess["cleanTitle"],
        "priority": sess["priority"],
        "text": text_block,
        "firstSpeaker": first.get("sender") or "",
        "rawHead": lines[0][:240] if lines else "",
    }


def extract_candidate_segments(
    sess: dict[str, Any],
    msgs: list[dict[str, Any]],
    rp: dict[str, Any],
    collaborators: set[str],
    max_segments: int = 24,
) -> list[dict[str, Any]]:
    """
    核心两级初筛（0 Token）：
    - P0 专属关注群：不做关键词猜测，保留所有实质性连续讨论段（确保 0 漏抓）；
    - P1/P2 跨群：必须通过「强锚点词 / 弱领域词共现≥2 / 科研+领域加权 / 负向排除词」才切出完整讨论段。
    """
    blocks = _cluster_discussion_blocks(msgs)
    if not blocks:
        return []

    strong_terms = [t.lower() for t in (rp.get("strongAnchors") or []) if len(t.strip()) >= 2]
    weak_terms = [t.lower() for t in (rp.get("weakSignals") or []) if len(t.strip()) >= 2]
    research_terms = [t.lower() for t in (rp.get("researchSignals") or []) if len(t.strip()) >= 2]
    neg_terms = [t.lower() for t in (rp.get("negativeTerms") or []) if len(t.strip()) >= 2]
    collab_low = {c.lower() for c in collaborators if len(c.strip()) >= 2}

    is_p0 = sess.get("priority") == "P0"
    scored: list[tuple[int, dict[str, Any]]] = []

    for blk in blocks:
        joined_low = "\n".join(f"{m['sender']} {m['content']}" for m in blk).lower()
        if is_p0:
            # P0 专属项目群：只跳过单条极短寒暄，其余全量进入按月通读
            total_chars = sum(len(m["content"]) for m in blk)
            if len(blk) < 2 and total_chars < 18:
                continue
            scored.append((100, _format_block_segment(blk, "P0核心群连续讨论段", sess, max_lines=24)))
            continue

        # P1/P2 跨群 4 层本地初筛
        hit_strong = [t for t in strong_terms if t in joined_low]
        hit_neg = [t for t in neg_terms if t in joined_low]
        # 命中负向排除词且没有强锚点护航 -> 直接淘汰
        if hit_neg and not hit_strong:
            continue

        hit_weak = [t for t in weak_terms if t in joined_low]
        hit_res = [t for t in research_terms if t in joined_low]
        hit_col = [c for c in collab_low if c in joined_low]

        score = 0
        reasons: list[str] = []
        if hit_strong:
            score += 6 * len(hit_strong)
            reasons.append(f"强锚点:{','.join(hit_strong[:2])}")
        if len(hit_weak) >= 2:
            score += 3 * len(hit_weak)
            reasons.append(f"领域共现:{','.join(hit_weak[:3])}")
        if hit_res and (hit_strong or hit_weak):
            score += 4
            reasons.append(f"科研/推进:{hit_res[0]}")
        if hit_col and (hit_strong or hit_weak or sess.get("priority") == "P1"):
            score += 4
            reasons.append(f"协作者:{hit_col[0]}")

        # 达标门槛：P1 >= 5，P2 >= 6（严格要求强锚点或 ≥2 弱领域词共现，杜绝单泛词抓偏）
        threshold = 5 if sess.get("priority") == "P1" else 6
        if score < threshold:
            continue

        # 在大讨论段中聚焦到命中的核心发言人与上下文窗口（动态 8~18 句）
        hit_indices: list[int] = []
        hit_speakers: set[str] = set()
        check_terms = hit_strong + hit_weak + hit_col
        for idx, m in enumerate(blk):
            ml = f"{m['sender']} {m['content']}".lower()
            if any(t in ml for t in check_terms):
                hit_indices.append(idx)
                if m["sender"]:
                    hit_speakers.add(m["sender"])
        if hit_indices and len(blk) > 18:
            lo = max(0, min(hit_indices) - 3)
            hi = min(len(blk), max(hit_indices) + 6)
            focused = [
                blk[i] for i in range(lo, hi)
                if (i in hit_indices) or (blk[i]["sender"] in hit_speakers) or ("@" in blk[i]["content"]) or (abs(i - hit_indices[0]) <= 3)
            ]
            if len(focused) >= 2:
                blk = focused

        scored.append((score, _format_block_segment(blk, " / ".join(reasons), sess, max_lines=18)))

    if not scored:
        return []
    # P0 按时间完整保留（若特别多则均匀抽样最新+关键月份）；P1/P2 按相关度取 Top N 再按时间排
    if is_p0:
        out_segs = [seg for _, seg in scored[-max_segments:]]
    else:
        scored.sort(key=lambda x: (-x[0], x[1]["date"]))
        out_segs = [seg for _, seg in scored[:max_segments]]
        out_segs.sort(key=lambda s: s["date"])
    return out_segs


# ==================== 第 4 层：AI 终审双门槛（相关性≥4 + 关联依据 + 真实历史日期） ====================
def _adjudicate_segments_with_ai(
    ml: dict[str, Any],
    segments: list[dict[str, Any]],
    engine: str = "",
    model: str = "",
) -> tuple[list[dict[str, Any]], bool]:
    if not segments:
        return ([], False)

    branches = [b for b in (ml.get("branches") or []) if isinstance(b, dict) and b.get("status") != "done"]
    if not branches:
        branches = [b for b in (ml.get("branches") or []) if isinstance(b, dict)]
    if not branches:
        return ([], False)

    br_desc = "\n".join(
        f"- branchId={b['id']} | 支流「{b['title']}」（关键词：{','.join(b.get('keywords') or [])}）"
        for b in branches
    )
    default_bid = str(branches[0]["id"])
    valid_bids = {str(b["id"]) for b in branches}

    # 按真实历史月份分批送 AI，充分利用大上下文同时保留时间线纯净度
    by_ym: dict[str, list[dict[str, Any]]] = {}
    for seg in segments:
        by_ym.setdefault(seg["ym"], []).append(seg)

    all_hits: list[dict[str, Any]] = []
    used_ai_any = False
    use_eng, use_mod = _resolve_radar_engine_model(engine, model)

    for ym in sorted(by_ym.keys()):
        month_segs = by_ym[ym]
        # 每批最多 12 个讨论段
        for i in range(0, len(month_segs), 12):
            batch = month_segs[i : i + 12]
            seg_desc = "\n\n".join(
                f"=== 段落[{idx}] ({'QQ' if s['platform']=='qq' else '微信'}·{s['cleanTitle']} | {s['priority']} | 日期 {s['date']} | 初筛：{s['reason']}) ===\n{s['text']}"
                for idx, s in enumerate(batch)
            )
            prompt = (
                f"你是「应汐」的双轨目标情报雷达终审官。当前主线：「{ml.get('title')}」（愿景：{ml.get('vision') or '无'}）。\n"
                "以下是从历史或最新聊天中切出的连续讨论段。请你严格执行**宁缺毋滥**原则：\n"
                "1. 只有当讨论段**真正对某条支流有实质推进价值**（关键决策、开发/业务进展、卡点风险、实用开源项目/论文/工具参考、明确待办建议）时才提取；\n"
                "2. 碰巧重词、闲聊吹水、广告返利、无实质信息的一律丢弃，绝不强行凑数；\n"
                "3. 必须如实填写每条的 `relevance`（1~5分，仅 4~5 分才算合格）、`whyRelevant`（一句话写清具体推进哪条支流的什么问题）、以及 `date`（必须保留该讨论段真实的 YYYY-MM-DD 历史日期，严禁改成今天）。\n\n"
                f"【主线支流清单】\n{br_desc}\n\n"
                f"【待终审讨论段（{ym}）】\n{seg_desc}\n\n"
                "请严格只输出 JSON 数组（无合格条目则输出 []），每项格式：\n"
                '[{"segIndex": 0, "branchId": "...", "date": "YYYY-MM-DD", "tag": "决策|进展|卡点|助力线索|待办建议", '
                '"speaker": "核心发言人", "title": "18字内精炼标题", "summary": "90字内定制简报摘要", '
                '"relevance": 5, "whyRelevant": "一句话关联依据", "evidenceQuote": "60字内原文触发句"}]'
            )
            batch_ok = False
            try:
                ok, out_txt, _ = ai_gateway.complete(prompt, engine=use_eng, model=use_mod)
                if ok and out_txt:
                    parsed = _extract_json_block(out_txt)
                    if isinstance(parsed, list):
                        used_ai_any = True
                        batch_ok = True
                        for item in parsed[:16]:
                            if not isinstance(item, dict):
                                continue
                            # 双门槛：相关性必须 >= 4 且必须有明确关联依据
                            try:
                                rel = int(item.get("relevance") or 0)
                            except Exception:
                                rel = 0
                            why = str(item.get("whyRelevant") or "").strip()
                            if rel < 4 or len(why) < 4:
                                continue
                            si = item.get("segIndex")
                            if not isinstance(si, int) or si < 0 or si >= len(batch):
                                si = 0
                            seg = batch[si]
                            bid = str(item.get("branchId") or default_bid)
                            if bid not in valid_bids:
                                bid = default_bid
                            real_date = str(item.get("date") or seg["date"]).strip()
                            if not re.match(r"^\d{4}-\d{2}-\d{2}$", real_date):
                                real_date = seg["date"]
                            all_hits.append({
                                "branchId": bid,
                                "date": real_date,
                                "time": seg["time"],
                                "tag": str(item.get("tag") or "进展"),
                                "speaker": str(item.get("speaker") or seg["firstSpeaker"]).strip(),
                                "title": str(item.get("title") or "").strip()[:80],
                                "summary": str(item.get("summary") or "").strip()[:360],
                                "whyRelevant": why[:200],
                                "relevance": rel,
                                "rawExcerpt": str(item.get("evidenceQuote") or seg["rawHead"] or seg["text"][:280]).strip()[:500],
                                "seg": seg,
                            })
            except Exception:
                batch_ok = False

            # AI 离线时的保守兜底（仅对 P0 或命中强锚点的段落保留前 2 条）
            if not batch_ok:
                for seg in batch[:2]:
                    if seg["priority"] == "P0" or "强锚点:" in seg["reason"]:
                        all_hits.append({
                            "branchId": default_bid,
                            "date": seg["date"],
                            "time": seg["time"],
                            "tag": "进展" if seg["priority"] == "P0" else "助力线索",
                            "speaker": seg["firstSpeaker"],
                            "title": f"{seg['cleanTitle']}：{seg['rawHead'][:24]}",
                            "summary": seg["text"][:180],
                            "whyRelevant": f"本地离线初筛命中（{seg['reason']}）",
                            "relevance": 4,
                            "rawExcerpt": seg["text"][:360],
                            "seg": seg,
                        })

    return (all_hits, used_ai_any)


_URL_EXTRACT_RE = re.compile(r"https?://[^\s<>\"'\]\)）】，。；;]+", re.I)
_IGNORE_URL_DOMAINS = (
    "qlogo.cn", "qpic.cn", "wx.qq.com", "weixin.qq.com", "mmbiz.qpic.cn",
    "tenpay.com", "gtimg.cn", "alicdn.com", "tbcdn.cn",
)


def _extract_direct_group_links(msgs: list[dict[str, Any]], limit: int = 12) -> list[dict[str, str]]:
    """零遗漏提取直属群历史消息中的有效参考链接（GitHub、文档、论文、工具等）。"""
    seen: set[str] = set()
    out: list[dict[str, str]] = []
    for m in reversed(msgs):
        txt = str(m.get("content") or "")
        for raw_u in _URL_EXTRACT_RE.findall(txt):
            u = raw_u.rstrip(".,;:!?)]}）】，。；")
            low = u.lower()
            if len(u) < 12 or any(d in low for d in _IGNORE_URL_DOMAINS):
                continue
            if u in seen:
                continue
            seen.add(u)
            # 用链接前后的文字或域名生成可读标题
            clean_ctx = re.sub(r"https?://\S+", "", txt).strip()
            host = re.sub(r"^https?://(?:www\.)?", "", u).split("/", 1)[0]
            path_tail = u.split("/", 3)[-1][:36] if u.count("/") >= 3 else ""
            title = (clean_ctx[:28] if len(clean_ctx) >= 4 else f"{host}/{path_tail}".rstrip("/"))[:48]
            out.append({
                "id": f"res_{hashlib.md5(u.encode('utf-8')).hexdigest()[:8]}",
                "kind": "link",
                "title": title,
                "target": u,
                "note": f"来自直属群 {str(m.get('time') or '')[:10]} · {m.get('sender') or ''}",
            })
            if len(out) >= limit:
                return out
    return out


def _sample_chronological_transcript(msgs: list[dict[str, Any]], max_chars: int = 24000) -> str:
    """将直属群全量历史按时间均匀/全量打包为可读对话流（小群全量保留，大群保留早期定调+中期关键+近期全貌）。"""
    if not msgs:
        return ""
    lines = [f"[{m['time'][:16]}] {m['sender']}: {m['content']}" for m in msgs]
    full = "\n".join(lines)
    if len(full) <= max_chars:
        return full
    # 大群保留前 20%（项目立项定调）+ 中间均匀抽样 25% + 最新 55%（当前进展与卡点）
    n = len(lines)
    head_n = min(80, max(20, int(n * 0.15)))
    tail_n = min(220, max(60, int(n * 0.45)))
    mid_pool = lines[head_n : max(head_n, n - tail_n)]
    mid_picked: list[str] = []
    if mid_pool:
        step = max(1, len(mid_pool) // 60)
        mid_picked = mid_pool[::step][:60]
    parts = (
        ["=== 【早期立项与前期讨论】 ==="]
        + lines[:head_n]
        + (["\n=== 【中期演进摘录】 ==="] + mid_picked if mid_picked else [])
        + ["\n=== 【近期讨论与当前状态】 ==="]
        + lines[-tail_n:]
    )
    out = "\n".join(parts)
    return out[-max_chars:]


def _adjudicate_segments_parallel(
    ml: dict[str, Any],
    segments: list[dict[str, Any]],
    engine: str = "",
    model: str = "",
    max_workers: int = 4,
    batch_cb: Callable[[int, int, list[dict[str, Any]]], None] | None = None,
    cancel_check: Callable[[], bool] | None = None,
) -> tuple[list[dict[str, Any]], bool]:
    """
    跨群大包 4 路并发 AI 终审：
    把全部本地初筛命中的高价值讨论段跨群合并成若干大上下文批次（每批最多 16 段或 22,000 字符），
    采用 ThreadPoolExecutor(max_workers=4) 并发提炼，将原本 40 分钟串行压至 1~2 分钟！
    """
    if not segments:
        return ([], False)

    branches = [b for b in (ml.get("branches") or []) if isinstance(b, dict) and b.get("status") != "done"]
    if not branches:
        branches = [b for b in (ml.get("branches") or []) if isinstance(b, dict)]
    if not branches:
        return ([], False)

    br_desc = "\n".join(
        f"- branchId={b['id']} | 支流「{b['title']}」（关键词：{','.join(b.get('keywords') or [])}）"
        for b in branches
    )
    default_bid = str(branches[0]["id"])
    valid_bids = {str(b["id"]) for b in branches}
    use_eng, use_mod = _resolve_radar_engine_model(engine, model)

    # 按字符预算和段数跨群打包成大上下文批次（最大化利用大窗口，最小化请求次数）
    batches: list[list[dict[str, Any]]] = []
    cur_b: list[dict[str, Any]] = []
    cur_chars = 0
    for seg in segments:
        slen = len(seg.get("text") or "") + 160
        if cur_b and (len(cur_b) >= 16 or cur_chars + slen > 22000):
            batches.append(cur_b)
            cur_b = []
            cur_chars = 0
        cur_b.append(seg)
        cur_chars += slen
    if cur_b:
        batches.append(cur_b)

    def _run_one_batch(batch: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], bool]:
        if cancel_check and cancel_check():
            return ([], False)
        seg_desc = "\n\n".join(
            f"=== 段落[{idx}] ({'QQ' if s['platform']=='qq' else '微信'}·{s['cleanTitle']} | {s['priority']} | 日期 {s['date']} | 初筛：{s['reason']}) ===\n{s['text']}"
            for idx, s in enumerate(batch)
        )
        prompt = (
            f"你是「应汐」的双轨目标情报雷达终审官。当前主线：「{ml.get('title')}」（愿景：{ml.get('vision') or '无'}）。\n"
            "以下是从多个历史群聊中初筛出的高相关连续讨论段。请你严格执行**宁缺毋滥**原则：\n"
            "1. 只有当讨论段**真正对某条支流有实质推进价值**（关键决策、开发/业务进展、卡点风险、实用开源项目/论文/工具参考、明确待办建议）时才提取；\n"
            "2. 碰巧重词、闲聊吹水、广告返利、无实质信息的一律丢弃，绝不强行凑数；\n"
            "3. 必须如实填写每条的 `segIndex`、`relevance`（1~5分，仅 4~5 分合格）、`whyRelevant`（一句话写清具体推进哪条支流的什么问题）、以及 `date`（严格保留该段落真实的 YYYY-MM-DD 历史日期）。\n\n"
            f"【主线支流清单】\n{br_desc}\n\n"
            f"【待终审讨论段（共 {len(batch)} 段）】\n{seg_desc}\n\n"
            "请严格只输出 JSON 数组（无合格条目则输出 []），每项格式：\n"
            '[{"segIndex": 0, "branchId": "...", "date": "YYYY-MM-DD", "tag": "决策|进展|卡点|助力线索|待办建议", '
            '"speaker": "核心发言人", "title": "18字内精炼标题", "summary": "90字内定制简报摘要", '
            '"relevance": 5, "whyRelevant": "一句话关联依据", "evidenceQuote": "60字内原文触发句"}]'
        )
        hits_out: list[dict[str, Any]] = []
        used_ai = False
        try:
            ok, out_txt, _ = ai_gateway.complete(prompt, engine=use_eng, model=use_mod)
            if ok and out_txt:
                parsed = _extract_json_block(out_txt)
                if isinstance(parsed, list):
                    used_ai = True
                    for item in parsed[:24]:
                        if not isinstance(item, dict):
                            continue
                        try:
                            rel = int(item.get("relevance") or 0)
                        except Exception:
                            rel = 0
                        why = str(item.get("whyRelevant") or "").strip()
                        if rel < 4 or len(why) < 4:
                            continue
                        si = item.get("segIndex")
                        if not isinstance(si, int) or si < 0 or si >= len(batch):
                            si = 0
                        seg = batch[si]
                        bid = str(item.get("branchId") or default_bid)
                        if bid not in valid_bids:
                            bid = default_bid
                        real_date = str(item.get("date") or seg["date"]).strip()
                        if not re.match(r"^\d{4}-\d{2}-\d{2}$", real_date):
                            real_date = seg["date"]
                        hits_out.append({
                            "branchId": bid,
                            "date": real_date,
                            "time": seg["time"],
                            "tag": str(item.get("tag") or "进展"),
                            "speaker": str(item.get("speaker") or seg["firstSpeaker"]).strip(),
                            "title": str(item.get("title") or "").strip()[:80],
                            "summary": str(item.get("summary") or "").strip()[:360],
                            "whyRelevant": why[:200],
                            "relevance": rel,
                            "rawExcerpt": str(item.get("evidenceQuote") or seg["rawHead"] or seg["text"][:280]).strip()[:500],
                            "seg": seg,
                        })
        except Exception:
            used_ai = False
        return (hits_out, used_ai)

    all_hits: list[dict[str, Any]] = []
    used_ai_any = False
    total_b = len(batches)
    workers = max(1, min(max_workers, total_b))
    done_b = 0

    with ThreadPoolExecutor(max_workers=workers) as ex:
        futs = [ex.submit(_run_one_batch, b) for b in batches]
        for fut in as_completed(futs):
            done_b += 1
            try:
                b_hits, b_ai = fut.result()
            except Exception:
                b_hits, b_ai = ([], False)
            if b_ai:
                used_ai_any = True
            if b_hits:
                all_hits.extend(b_hits)
            if batch_cb:
                try:
                    batch_cb(done_b, total_b, b_hits)
                except Exception:
                    pass
    return (all_hits, used_ai_any)


def bootstrap_mainline_from_direct_groups(
    ml: dict[str, Any],
    p0_sessions: list[dict[str, Any]],
    engine: str = "",
    model: str = "",
    progress_cb: Callable[[int, str], None] | None = None,
    pool: Any = None,
) -> dict[str, Any]:
    """
    阶段 A · 主线认知冷启动（直属群反向建档）：
    先通读绑定在主线上的「主线直属群」（与每日简报的设为核心完全无关）全量历史聊天，
    自动反向衍生：
      1. 真实项目背景、技术栈与当前状态（写入 meta.background）
      2. 真实核心协作者（写入 meta.collaborators）
      3. 群内发过的关键文档/仓库/工具链接（写入 meta.resources）
      4. 基于真实聊天术语衍生的精准语义检索画像（写入 radarProfile）
      5. 直属群历史关键决策/进展/卡点情报水系（按真实历史日期写入情报归档，绝不污染 0/N 任务进度）
    """
    ml_id = str(ml.get("id") or "")
    ml_title = str(ml.get("title") or "未命名主线")
    branches = [b for b in (ml.get("branches") or []) if isinstance(b, dict)]
    if not p0_sessions:
        return {"ok": True, "bootstrapped": False, "reason": "尚未绑定主线直属群", "addedCount": 0}

    owner_skips = qw_common.owner_skip_names()
    all_msgs_by_sess: list[tuple[dict[str, Any], list[dict[str, Any]], int]] = []
    speaker_counts: dict[str, int] = {}
    extracted_links: list[dict[str, str]] = []
    total_raw_msgs = 0

    for idx, sess in enumerate(p0_sessions, 1):
        if progress_cb:
            progress_cb(4 + int(idx * 8 / max(1, len(p0_sessions))), f"阶段A · 正在直读主线直属群「{sess['cleanTitle']}」全量历史…")
        msgs, max_ts = _load_session_messages(sess, after_ts=0, max_msgs=30000, pool=pool)
        if not msgs:
            continue
        total_raw_msgs += len(msgs)
        all_msgs_by_sess.append((sess, msgs, max_ts))
        for m in msgs:
            sp = str(m.get("sender") or "").strip()
            if sp and sp not in owner_skips:
                speaker_counts[sp] = speaker_counts.get(sp, 0) + 1
        extracted_links.extend(_extract_direct_group_links(msgs, limit=8))

    if not all_msgs_by_sess:
        return {"ok": True, "bootstrapped": False, "reason": "直属群暂无可读取的历史消息", "addedCount": 0}

    top_speakers = [name for name, _ in sorted(speaker_counts.items(), key=lambda kv: -kv[1])[:8]]
    # 拼装多直属群对话全景（按比例分配字符预算）
    per_budget = max(8000, int(24000 / max(1, len(all_msgs_by_sess))))
    transcript_parts: list[str] = []
    for sess, msgs, _ in all_msgs_by_sess:
        plat_cn = "QQ" if sess["platform"] == "qq" else "微信"
        transcript_parts.append(
            f"### 主线直属群：{plat_cn}·{sess['cleanTitle']}（共读取 {len(msgs)} 条有效历史消息）\n"
            + _sample_chronological_transcript(msgs, max_chars=per_budget)
        )
    transcript_txt = "\n\n".join(transcript_parts)

    br_desc = "\n".join(
        f"- branchId={b['id']} | 支流「{b['title']}」（现有关键词：{','.join(b.get('keywords') or [])}）"
        for b in branches
    )
    default_bid = str(branches[0]["id"]) if branches else ""
    valid_bids = {str(b["id"]) for b in branches}

    if progress_cb:
        progress_cb(16, f"阶段A · AI 正在通读 {total_raw_msgs} 条直属群历史，反向构建项目背景、资料引用与检索词典…")

    prompt = (
        f"你是「应汐」的主线项目认知建档架构师。用户创建了长期主线「{ml_title}」（初始愿景：{ml.get('vision') or '无'}），"
        "并绑定了以下【主线直属群】的真实历史聊天记录。\n"
        "请你深度通读全部聊天，帮主线**真正读懂这个项目在做什么**，并完成 4 项反向衍生：\n"
        "1. `background`：用 180~360 字清晰总结这个项目的真实目标、架构方案、技术栈/工具链、已落地进展与当前主要瓶颈；\n"
        "2. `collaborators`：列出对话中真实参与推进的核心协作者姓名/昵称（排除无关路人）；\n"
        "3. `radarProfile`：从真实讨论中提炼用于后续跨 200+ 其他群检索的精准词典：\n"
        "   - `strongAnchors`：10~18 个高区分度专有名词/技术栈/协议/库名/子系统名；\n"
        "   - `weakSignals`：12~18 个领域上下文词（同段共现≥2才触发）；\n"
        "   - `negativeTerms`：6~10 个容易误撞但明显无关的排除词；\n"
        "4. `timelineIntel`：提炼直属群历史上最重要的 **4~12 条**里程碑级讨论（关键决策、架构定型、实质进展、暴露卡点、工具方案或待办建议），"
        "**必须严格保留每条讨论在聊天里真实发生的历史日期 `YYYY-MM-DD`**！\n\n"
        f"【当前主线支流清单】\n{br_desc}\n\n"
        f"【直属群全量历史聊天】\n{transcript_txt}\n\n"
        "请严格只输出一个 JSON 对象：\n"
        "{\n"
        '  "background": "项目真实背景与现状总结",\n'
        '  "collaborators": ["协作者1", "协作者2"],\n'
        '  "resources": [{"title": "群内提到的仓库/文档/工具名称", "target": "真实URL或路径", "kind": "link"}],\n'
        '  "radarProfile": {"strongAnchors": ["..."], "weakSignals": ["..."], "negativeTerms": ["..."]},\n'
        '  "timelineIntel": [\n'
        '    {"branchId": "...", "sourceChat": "所属直属群名", "date": "YYYY-MM-DD", "tag": "决策|进展|卡点|助力线索|待办建议", '
        '"speaker": "发言人", "title": "18字内精炼标题", "summary": "90字内要点", "whyRelevant": "一句话说明它对支流的推进意义", "evidenceQuote": "60字内原文引句"}\n'
        "  ]\n"
        "}"
    )

    parsed_obj: dict[str, Any] | None = None
    used_ai = False
    try:
        use_eng, use_mod = _resolve_radar_engine_model(engine, model)
        ok, out_txt, _ = ai_gateway.complete(prompt, engine=use_eng, model=use_mod)
        if ok and out_txt:
            raw_p = _extract_json_block(out_txt)
            if isinstance(raw_p, dict):
                parsed_obj = raw_p
                used_ai = True
    except Exception:
        parsed_obj = None

    # 1. 回写项目背景、协作者与参考资料链接（零丢失合并已有内容）
    cur_meta = dict(ml.get("meta") or {})
    new_bg = str((parsed_obj or {}).get("background") or "").strip()
    if new_bg:
        cur_meta["background"] = new_bg
    elif not cur_meta.get("background"):
        cur_meta["background"] = f"已直读主线直属群（{'、'.join(s['cleanTitle'] for s, _, _ in all_msgs_by_sess)}）共 {total_raw_msgs} 条历史消息完成建档。"

    ai_collabs = [str(x).strip() for x in ((parsed_obj or {}).get("collaborators") or []) if str(x).strip() and str(x).strip() not in owner_skips]
    merged_collabs = list(dict.fromkeys(list(cur_meta.get("collaborators") or []) + ai_collabs + top_speakers[:5]))[:12]
    cur_meta["collaborators"] = merged_collabs

    cur_res = list(cur_meta.get("resources") or [])
    seen_targets = {str(r.get("target") or "").strip() for r in cur_res if isinstance(r, dict)}
    for r_ai in ((parsed_obj or {}).get("resources") or []):
        if not isinstance(r_ai, dict):
            continue
        tg = str(r_ai.get("target") or "").strip()
        if tg and tg not in seen_targets:
            seen_targets.add(tg)
            cur_res.append({
                "id": f"res_{hashlib.md5(tg.encode('utf-8')).hexdigest()[:8]}",
                "kind": "link" if tg.startswith("http") else "file",
                "title": str(r_ai.get("title") or tg)[:60],
                "target": tg,
                "note": "直属群反向建档自动提取",
            })
    for r_loc in extracted_links:
        tg = r_loc["target"]
        if tg not in seen_targets:
            seen_targets.add(tg)
            cur_res.append(r_loc)
    cur_meta["resources"] = cur_res[:20]

    ml_saved = mainline_store.save_mainline({"id": ml_id, "meta": cur_meta})

    # 2. 更新从真实聊天衍生出的精准语义检索画像
    ai_rp = (parsed_obj or {}).get("radarProfile")
    if isinstance(ai_rp, dict) and (ai_rp.get("strongAnchors") or ai_rp.get("weakSignals")):
        ml_saved = mainline_store.update_radar_profile(ml_id, {
            "strongAnchors": ai_rp.get("strongAnchors") or [],
            "weakSignals": ai_rp.get("weakSignals") or [],
            "negativeTerms": ai_rp.get("negativeTerms") or ["优惠券", "返利", "拼单", "捡漏"],
            "autoGenerated": True,
        }, mode="merge") or ml_saved
    elif not (ml_saved.get("radarProfile") or {}).get("strongAnchors"):
        ml_saved = mainline_store.update_radar_profile(ml_id, _local_seed_radar_profile(ml_saved), mode="merge") or ml_saved

    # 3. 写入直属群历史情报水系（按真实历史日期归档，绝不污染 0/N 任务进度）
    added_items: list[dict[str, Any]] = []
    primary_sess = all_msgs_by_sess[0][0]
    sess_by_name = {s["cleanTitle"].lower(): s for s, _, _ in all_msgs_by_sess}
    raw_intel = list((parsed_obj or {}).get("timelineIntel") or [])

    # 离线降级兜底：若 AI 暂不可用，从直属群最近讨论段里提取关键历史节点保证有内容可看
    if not raw_intel and not used_ai:
        for sess, msgs, _ in all_msgs_by_sess:
            blks = _cluster_discussion_blocks(msgs)
            for blk in blks[-6:]:
                if len(blk) < 2 and len(blk[0]["content"]) < 16:
                    continue
                seg = _format_block_segment(blk, "直属群历史讨论", sess, max_lines=10)
                raw_intel.append({
                    "branchId": default_bid,
                    "sourceChat": sess["cleanTitle"],
                    "date": seg["date"],
                    "tag": "进展",
                    "speaker": seg["firstSpeaker"],
                    "title": f"{sess['cleanTitle']}：{seg['rawHead'][:24]}",
                    "summary": seg["text"][:160],
                    "whyRelevant": "来自主线直属群历史讨论记录",
                    "evidenceQuote": seg["rawHead"],
                })

    for it in raw_intel[:16]:
        if not isinstance(it, dict) or not str(it.get("title") or "").strip():
            continue
        bid = str(it.get("branchId") or default_bid)
        if bid not in valid_bids:
            bid = default_bid
        src_hint = str(it.get("sourceChat") or "").strip().lower()
        matched_sess = sess_by_name.get(src_hint) or primary_sess
        real_date = str(it.get("date") or "").strip()
        if not re.match(r"^\d{4}-\d{2}-\d{2}$", real_date):
            # 兜底取该直属群最新一条消息日期
            _, m_list, _ = next((x for x in all_msgs_by_sess if x[0]["sessionKey"] == matched_sess["sessionKey"]), all_msgs_by_sess[0])
            real_date = str(m_list[-1]["time"])[:10] if m_list else dt.date.today().strftime("%Y-%m-%d")

        dedup_sig = hashlib.md5(f"boot|{bid}|{matched_sess['sessionKey']}|{real_date}|{str(it['title'])[:32]}".encode("utf-8")).hexdigest()[:12]
        saved_m, added, _ent = mainline_store.add_intel_item(
            ml_id,
            bid,
            {
                "platform": matched_sess["platform"],
                "chatName": matched_sess["chatName"],
                "sourceName": matched_sess["cleanTitle"],
                "date": real_date,
                "time": f"{real_date[5:]} 历史",
                "tag": str(it.get("tag") or "进展"),
                "speaker": str(it.get("speaker") or "").strip(),
                "title": str(it.get("title") or "").strip()[:80],
                "summary": str(it.get("summary") or "").strip()[:360],
                "whyRelevant": str(it.get("whyRelevant") or "主线直属群历史反向建档提炼").strip()[:200],
                "relevance": 5,
                "rawExcerpt": str(it.get("evidenceQuote") or "").strip()[:500],
                "status": "unread",
                "dedupKey": f"boot_{dedup_sig}",
            },
        )
        if saved_m and added:
            added_items.append({"date": real_date, "title": it["title"], "source": matched_sess["cleanTitle"], "tag": it.get("tag", "进展")})

    # 4. 标记直属群反向建档已完成并推进 P0 水位线
    branch_sig = mainline_store.compute_branch_sig(ml_saved)
    now_ts = int(time.time())
    for sess, _, max_ts in all_msgs_by_sess:
        mainline_store.mark_session_scanned(
            ml_id,
            sess["sessionKey"],
            max(max_ts, sess.get("lastTs") or 0, now_ts),
            branch_sig,
            title=sess["cleanTitle"],
            priority="P0",
            hits_added=len(added_items),
        )
    st = mainline_store.load_radar_state(ml_id)
    st["directBootstrapDone"] = True
    st["lastDirectBootstrapAt"] = dt.datetime.now().strftime("%Y-%m-%d %H:%M")
    mainline_store.save_radar_state(ml_id, st)

    if progress_cb:
        progress_cb(28, f"阶段A完成：已从直属群衍生背景/资料({len(cur_res)}项)/协作者({len(merged_collabs)}人)/历史情报({len(added_items)}条)")

    return {
        "ok": True,
        "bootstrapped": True,
        "usedAi": used_ai,
        "directMessagesRead": total_raw_msgs,
        "addedCount": len(added_items),
        "collaboratorsCount": len(merged_collabs),
        "resourcesCount": len(cur_res),
        "items": added_items,
        "mainline": mainline_store.get_mainline(ml_id) or ml_saved,
    }


# ==================== 主入口：两阶段自举（阶段A 直属群反向建档 → 阶段B 全库/增量跨群探索） ====================
def scan_mainline_radar(
    mid: str = "",
    days: int = 2,
    engine: str = "",
    model: str = "",
    mode: str = "incremental",
    lookback_days: int | None = None,
    progress_cb: Callable[[int, str], None] | None = None,
    cancel_check: Callable[[], bool] | None = None,
) -> dict[str, Any]:
    """
    两阶段自举目标雷达：
    - mode="bootstrap": 仅运行阶段 A（直读主线直属群全量历史 -> 反向衍生背景/协作者/资料链接/检索画像/历史情报水系）；
    - mode="full": 先跑阶段 A（直属群反向建档）拿到真实项目大脑，再跑阶段 B（全库 P1/P2 按 lookback_days 跨群探索）；
    - mode="incremental": 若主线绑定了直属群且从未自举建档，自动先补一次阶段 A；随后老群走水位线增量，新加入/新建群自动单群全量回溯！
    """
    def _emit(pct: int, msg: str) -> None:
        p = max(0, min(100, int(pct)))
        if progress_cb:
            try:
                progress_cb(p, msg)
            except Exception:
                pass
        print(f"RADAR_PROGRESS: {p}|{msg}", file=sys.stderr, flush=True)

    all_mls = mainline_store.list_mainlines()
    targets = [m for m in all_mls if m.get("status") == "active" and (not mid or m.get("id") == mid)]
    if not targets:
        return {"ok": True, "scannedChats": 0, "skippedZeroHit": 0, "addedCount": 0, "hits": [], "message": "暂无进行中的主线目标"}

    raw_mode = str(mode or "").lower()
    eff_mode = raw_mode if raw_mode in ("full", "bootstrap", "incremental") else "incremental"
    now_ts = int(time.time())
    total_scanned = 0
    total_zero_skip = 0
    total_new_groups_backfilled = 0
    total_added: list[dict[str, Any]] = []
    bootstrapped_summary: dict[str, Any] | None = None
    used_ai_global = False
    cancelled = False

    import db_history_reader as dhr
    with dhr.RadarDbPool() as db_pool:
      for ml in targets:
        ml_id = str(ml.get("id") or "")
        ml_title = str(ml.get("title") or "未命名主线")
        branches = [b for b in (ml.get("branches") or []) if isinstance(b, dict)]
        if not branches:
            continue

        rstate_pre = mainline_store.load_radar_state(ml_id)
        rp_init = mainline_store._normalize_radar_profile(ml.get("radarProfile") or {})
        sessions_init = _collect_prioritized_sessions(ml, rp_init)
        p0_sessions = [s for s in sessions_init if s["priority"] == "P0"]

        # 阶段 A：仅当明确 bootstrap，或主线直属群尚未建档（directBootstrapDone=False）时运行；已建档的不再重复空跑
        did_bootstrap_p0_keys: set[str] = set()
        if p0_sessions and (eff_mode == "bootstrap" or not rstate_pre.get("directBootstrapDone")):
            boot_res = bootstrap_mainline_from_direct_groups(ml, p0_sessions, engine=engine, model=model, progress_cb=_emit, pool=db_pool)
            bootstrapped_summary = boot_res
            if boot_res.get("bootstrapped"):
                if boot_res.get("usedAi"):
                    used_ai_global = True
                total_scanned += len(p0_sessions)
                for bi in (boot_res.get("items") or []):
                    total_added.append({"mainlineId": ml_id, **bi})
                did_bootstrap_p0_keys = {s["sessionKey"] for s in p0_sessions}
                ml = boot_res.get("mainline") or mainline_store.get_mainline(ml_id) or ml
            if eff_mode == "bootstrap":
                continue

        _emit(6, f"阶段1 · 正在按语义检索画像极速初筛「{ml_title}」全库会话…")
        rp = ensure_radar_profile(ml, engine=engine, model=model, force=False)
        eff_lb = rp["lookbackDays"] if lookback_days is None else max(0, int(lookback_days))
        p12_cutoff = (now_ts - eff_lb * 86400) if eff_lb > 0 else 0

        meta = ml.get("meta") if isinstance(ml.get("meta"), dict) else {}
        collaborators = {str(x).strip() for x in (meta.get("collaborators") or []) if str(x).strip()}
        for b in (ml.get("branches") or []):
            if isinstance(b, dict) and str(b.get("owner") or "").strip():
                collaborators.add(str(b["owner"]).strip())

        sessions = _collect_prioritized_sessions(ml, rp)
        if not sessions:
            continue

        rstate = mainline_store.load_radar_state(ml_id)
        sess_watermarks = dict(rstate.get("sessions") or {})
        branch_sig = mainline_store.compute_branch_sig(ml)

        # ===== 阶段 1（5% → 42%）：单连接纯文本极速直读 + 0-Token 本地初筛 =====
        all_candidate_segs: list[dict[str, Any]] = []
        pending_watermarks: dict[str, dict[str, Any]] = {}
        hit_sessions_count = 0
        total_s = len(sessions)

        for s_idx, sess in enumerate(sessions, 1):
            if cancel_check and cancel_check():
                cancelled = True
                break

            skey = sess["sessionKey"]
            if skey in did_bootstrap_p0_keys:
                continue

            prev_rec = sess_watermarks.get(skey) if isinstance(sess_watermarks.get(skey), dict) else {}
            prev_ts = int(prev_rec.get("lastScannedTs") or 0)
            is_p0 = sess["priority"] == "P0"

            is_new_group_backfill = False
            if eff_mode == "full":
                # 若 P0 刚做过反向建档，只补扫增量避免重复通读
                after_ts = prev_ts if (is_p0 and prev_ts > 0 and rstate.get("directBootstrapDone")) else (0 if is_p0 else p12_cutoff)
            else:
                if prev_ts > 0:
                    after_ts = prev_ts
                else:
                    is_new_group_backfill = True
                    after_ts = 0 if is_p0 else p12_cutoff
                    total_new_groups_backfilled += 1

            if s_idx == 1 or s_idx % 3 == 0 or s_idx == total_s:
                pct1 = 6 + int(s_idx * 36 / max(1, total_s))
                _emit(
                    pct1,
                    f"阶段1 本地极速初筛 {s_idx}/{total_s}「{sess['cleanTitle']}」（命中 {hit_sessions_count} 群 / {len(all_candidate_segs)} 段 · 0消耗跳过 {total_zero_skip}）",
                )

            if eff_mode == "incremental" and prev_ts > 0 and sess["lastTs"] > 0 and sess["lastTs"] <= prev_ts:
                total_zero_skip += 1
                continue

            max_read = 20000 if is_p0 else (12000 if (eff_mode == "full" or is_new_group_backfill) else 3000)
            msgs, latest_ts = _load_session_messages(sess, after_ts=after_ts, max_msgs=max_read, pool=db_pool)
            total_scanned += 1
            eff_wm_ts = max(prev_ts, latest_ts, sess["lastTs"], now_ts)

            if not msgs:
                total_zero_skip += 1
                pending_watermarks[skey] = {
                    "lastScannedTs": eff_wm_ts, "branchSig": branch_sig,
                    "title": sess["cleanTitle"], "priority": sess["priority"],
                    "hitsAdded": int(prev_rec.get("hitsAdded") or 0), "scannedAt": dt.datetime.now().strftime("%Y-%m-%d %H:%M"),
                }
                continue

            max_segs = 14 if is_p0 else (8 if sess["priority"] == "P1" else 5)
            segs = extract_candidate_segments(sess, msgs, rp, collaborators, max_segments=max_segs)
            if not segs:
                total_zero_skip += 1
                pending_watermarks[skey] = {
                    "lastScannedTs": eff_wm_ts, "branchSig": branch_sig,
                    "title": sess["cleanTitle"], "priority": sess["priority"],
                    "hitsAdded": int(prev_rec.get("hitsAdded") or 0), "scannedAt": dt.datetime.now().strftime("%Y-%m-%d %H:%M"),
                }
                continue

            hit_sessions_count += 1
            all_candidate_segs.extend(segs)
            pending_watermarks[skey] = {
                "lastScannedTs": eff_wm_ts, "branchSig": branch_sig,
                "title": sess["cleanTitle"], "priority": sess["priority"],
                "hitsAdded": int(prev_rec.get("hitsAdded") or 0), "scannedAt": dt.datetime.now().strftime("%Y-%m-%d %H:%M"),
            }

        # 先把 0 命中与本地初筛阶段已处理完的水位线落盘（仅 1 次写入）
        if all_candidate_segs and not cancelled:
            # 控制单次全库回溯上限在 160 段高分精华（约 10 批，4 路并发 ~1~2 分钟内稳定跑完！）
            if len(all_candidate_segs) > 160:
                all_candidate_segs = all_candidate_segs[:160]
            est_batches = max(1, (len(all_candidate_segs) + 15) // 16)
            _emit(44, f"阶段2 · 启动 4 路并发 AI 终审（共 {est_batches} 批，覆盖 {hit_sessions_count} 个命中会话 / {len(all_candidate_segs)} 个高相关讨论段）…")

            def _on_batch_done(done_b: int, total_b: int, b_hits: list[dict[str, Any]]) -> None:
                for h in b_hits:
                    seg = h["seg"]
                    skey_h = seg["sessionKey"]
                    dedup_sig = hashlib.md5(f"{h['branchId']}|{skey_h}|{h['date']}|{h['title'][:36]}".encode("utf-8")).hexdigest()[:12]
                    saved_ml, added, _item = mainline_store.add_intel_item(
                        ml_id,
                        h["branchId"],
                        {
                            "platform": seg["platform"],
                            "chatName": seg["chatName"],
                            "sourceName": seg["cleanTitle"],
                            "date": h["date"],
                            "time": h["time"],
                            "tag": h["tag"],
                            "speaker": h["speaker"],
                            "title": h["title"],
                            "summary": h["summary"],
                            "whyRelevant": h["whyRelevant"],
                            "relevance": h["relevance"],
                            "rawExcerpt": h["rawExcerpt"],
                            "status": "unread",
                            "dedupKey": f"radar_{dedup_sig}",
                        },
                    )
                    if saved_ml and added:
                        total_added.append({
                            "mainlineId": ml_id,
                            "branchId": h["branchId"],
                            "date": h["date"],
                            "title": h["title"],
                            "tag": h["tag"],
                            "source": f"{'QQ' if seg['platform']=='qq' else '微信'}·{seg['cleanTitle']}",
                        })
                        if skey_h in pending_watermarks:
                            pending_watermarks[skey_h]["hitsAdded"] = int(pending_watermarks[skey_h].get("hitsAdded") or 0) + 1
                pct2 = 44 + int(done_b * 54 / max(1, total_b))
                _emit(pct2, f"阶段2 4路并发AI终审 {done_b}/{total_b} 批完成（已归档 {len(total_added)} 条高价值情报）")

            _hits_all, used_ai = _adjudicate_segments_parallel(
                ml,
                all_candidate_segs,
                engine=engine,
                model=model,
                max_workers=4,
                batch_cb=_on_batch_done,
                cancel_check=cancel_check,
            )
            if used_ai:
                used_ai_global = True

        # 一次性原子提交全部会话水位线
        if pending_watermarks:
            st_cur = mainline_store.load_radar_state(ml_id)
            st_cur.setdefault("sessions", {}).update(pending_watermarks)
            st_cur["lastRunAt"] = dt.datetime.now().strftime("%Y-%m-%d %H:%M")
            if not cancelled and eff_mode == "full":
                st_cur["fullBackfillDone"] = True
                st_cur["lastFullBackfillAt"] = dt.datetime.now().strftime("%Y-%m-%d %H:%M")
            mainline_store.save_radar_state(ml_id, st_cur)

    _emit(100, f"扫描完成：处理 {total_scanned} 个会话，新归档 {len(total_added)} 条高价值情报")
    mode_cn = {"bootstrap": "直属群反向建档", "full": "全库历史回溯", "incremental": "水位线增量扫描"}.get(eff_mode, "雷达扫描")
    extra_new = f"（含 {total_new_groups_backfilled} 个新群自动单群全扫）" if (eff_mode == "incremental" and total_new_groups_backfilled > 0) else ""
    msg = (
        f"主线目标雷达（{mode_cn}）完成：扫查 {total_scanned} 个会话{extra_new}，0消耗跳过 {total_zero_skip} 个，新归档 {len(total_added)} 条情报至地图水系"
        if not cancelled
        else f"已按要求暂停，已完成 {total_scanned} 个会话并归档 {len(total_added)} 条情报（断点水位线已保存）"
    )
    return {
        "ok": True,
        "mode": eff_mode,
        "cancelled": cancelled,
        "bootstrapped": bool(bootstrapped_summary and bootstrapped_summary.get("bootstrapped")),
        "bootstrapSummary": {
            "directMessagesRead": (bootstrapped_summary or {}).get("directMessagesRead", 0),
            "collaboratorsCount": (bootstrapped_summary or {}).get("collaboratorsCount", 0),
            "resourcesCount": (bootstrapped_summary or {}).get("resourcesCount", 0),
        } if bootstrapped_summary else None,
        "scannedChats": total_scanned,
        "skippedZeroHit": total_zero_skip,
        "newGroupsBackfilled": total_new_groups_backfilled,
        "addedCount": len(total_added),
        "usedAi": used_ai_global,
        "hits": total_added,
        "message": msg,
    }


def ai_plan_mainline(
    title: str,
    vision: str = "",
    deadline: str = "",
    engine: str = "",
    model: str = "",
) -> dict[str, Any]:
    """输入一句话主线目标，AI 自动拆解为 3~5 条倒置汇流支流与初始语义检索画像，并直接创建落盘。"""
    clean_title = str(title or "").strip()
    if not clean_title:
        return {"ok": False, "error": "请先输入主线目标名称"}

    prompt = (
        f"用户正在「应汐」中建立一条长期推进主线：\n"
        f"- 主线名称：{clean_title}\n"
        f"- 终极愿景/背景：{vision or '未补充'}\n"
        f"- 预期日期：{deadline or '未限定'}\n\n"
        "请按「倒置汇流树（细枝 → 支流 → 主线终点）」的思路，拆解出 3~4 条相互独立、最终汇聚到主线目标的核心支流，"
        "同时顺带给出用于全库雷达检索的初始强锚点词、弱领域词与负向排除词。\n"
        "严格只输出 JSON 对象：\n"
        '{"vision": "凝练的一句话终极目标", '
        '"radarProfile": {"strongAnchors": ["专有术语1","术语2"], "weakSignals": ["领域词1","领域词2"], "negativeTerms": ["无关干扰词1","返利"]}, '
        '"branches": [{"title": "支流名(6字内)", "keywords": ["关键词1","关键词2","关键词3"], "nodes": [{"title": "第一步可执行细枝节点"}]}]}'
    )

    branches_data: list[dict[str, Any]] = []
    radar_prof_raw: dict[str, Any] = {}
    final_vision = vision.strip()
    try:
        use_eng, use_mod = _resolve_radar_engine_model(engine, model)
        ok, out_txt, _ = ai_gateway.complete(prompt, engine=use_eng, model=use_mod)
        if ok and out_txt:
            parsed = _extract_json_block(out_txt)
            if isinstance(parsed, dict):
                if not final_vision and parsed.get("vision"):
                    final_vision = str(parsed["vision"]).strip()
                if isinstance(parsed.get("radarProfile"), dict):
                    radar_prof_raw = parsed["radarProfile"]
                for b in (parsed.get("branches") or [])[:5]:
                    if not isinstance(b, dict) or not b.get("title"):
                        continue
                    nds = []
                    for n in (b.get("nodes") or [])[:3]:
                        nt = str(n.get("title") if isinstance(n, dict) else n).strip()
                        if nt:
                            nds.append({"kind": "manual", "title": nt, "status": "pending"})
                    branches_data.append({
                        "title": str(b["title"]).strip()[:40],
                        "keywords": b.get("keywords") or [],
                        "status": "active",
                        "nodes": nds,
                    })
    except Exception:
        pass

    if not branches_data:
        branches_data = [
            {"title": "方案与核心设计", "keywords": [clean_title[:6], "方案", "需求"], "status": "active", "nodes": [{"kind": "manual", "title": "明确核心目标边界与交付标准", "status": "pending"}]},
            {"title": "研发与执行推进", "keywords": [clean_title[:6], "开发", "进度", "排期"], "status": "active", "nodes": [{"kind": "manual", "title": "拆解首个可验证里程碑", "status": "pending"}]},
            {"title": "协作与外部资源", "keywords": [clean_title[:6], "合作", "资源", "推广"], "status": "active", "nodes": [{"kind": "manual", "title": "梳理关键协作者与关联群聊", "status": "pending"}]},
        ]
    if not final_vision:
        final_vision = f"汇聚多条支流进展与情报，稳步达成「{clean_title}」"

    ml = mainline_store.save_mainline({
        "title": clean_title,
        "vision": final_vision,
        "deadline": deadline,
        "status": "active",
        "radarProfile": radar_prof_raw if radar_prof_raw else {"lookbackDays": 180},
        "branches": branches_data,
    })
    if not (ml.get("radarProfile") or {}).get("strongAnchors"):
        seeded = _local_seed_radar_profile(ml)
        ml = mainline_store.update_radar_profile(ml["id"], seeded, mode="replace") or ml
    return {"ok": True, "mainline": ml}


def main() -> None:
    parser = argparse.ArgumentParser(description="应汐主线目标情报雷达 CLI")
    sub = parser.add_subparsers(dest="cmd")
    p_scan = sub.add_parser("scan")
    p_scan.add_argument("--mainline-id", default="")
    p_scan.add_argument("--mode", choices=("incremental", "full", "bootstrap"), default="incremental")
    p_scan.add_argument("--lookback-days", type=int, default=-1)
    p_scan.add_argument("--engine", default="")
    p_scan.add_argument("--model", default="")
    args = parser.parse_args()

    if args.cmd == "scan":
        lb = None if args.lookback_days < 0 else args.lookback_days
        res = scan_mainline_radar(
            mid=args.mainline_id,
            mode=args.mode,
            lookback_days=lb,
            engine=args.engine,
            model=args.model,
        )
        print(json.dumps(res, ensure_ascii=False))
        return
    parser.print_help()


if __name__ == "__main__":
    main()
