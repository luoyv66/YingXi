#!/usr/bin/env python3
"""
四象限工作台 · 每日简报三层沉淀与按需检索索引器
功能：
  1. 扫描所有历史每日简报（00_总控台/复盘/每日简报/*.md），提取紧凑方块摘要（标题、一句话核心、链接数、待跟进数、是否未读、周归档分组）；
  2. 自动拆解并按 URL 去重沉淀到「永久资源库（resources）」；
  3. 自动汇总尚未处理的私聊跟进到「未处理跟进池（followups）」，直到用户转待办或忽略；
  4. 为 AI 对话提供轻量按需检索（search_knowledge），彻底避免把几十份历史简报原文堆进上下文。
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR / "tools"))
import qw_common  # noqa: E402

VAULT_DIR = qw_common.vault_root()
BRIEFING_DIR = VAULT_DIR / "00_总控台" / "复盘" / "每日简报"
DIGEST_STATE_FILE = VAULT_DIR / ".data" / "briefing_digest_state.json"

URL_RE = re.compile(r"https?://[^\s<>\"'\]\)）】|]+")


def load_user_state() -> dict[str, Any]:
    if DIGEST_STATE_FILE.is_file():
        try:
            d = json.loads(DIGEST_STATE_FILE.read_text(encoding="utf-8"))
            if isinstance(d, dict):
                return d
        except Exception:
            pass
    return {"readIds": [], "dismissedFollowups": []}


def save_user_state(st: dict[str, Any]) -> None:
    DIGEST_STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    DIGEST_STATE_FILE.write_text(json.dumps(st, ensure_ascii=False, indent=2), encoding="utf-8")


def categorize_resource(name: str, url: str, desc: str) -> str:
    blob = f"{name} {url} {desc}".lower()
    if "github.com" in blob or "开源" in blob or "仓库" in blob:
        return "开源项目"
    if any(k in blob for k in ("api", "gpt", "claude", "codex", "deepseek", "model", "ai", "mcp")):
        return "AI / 模型"
    if any(k in blob for k in ("漫剧", "视频", "blender", "bilibili", "douyin", "影视", "画布")):
        return "创作 / 视频"
    return "工具资源"


def parse_single_briefing(md_path: Path) -> dict[str, Any]:
    snap_id = md_path.stem
    raw = md_path.read_text(encoding="utf-8", errors="replace")
    body = raw
    is_weekly = snap_id.endswith("_weekly")
    if body.startswith("---"):
        parts = body.split("---", 2)
        if len(parts) == 3:
            if "period: weekly" in parts[1]:
                is_weekly = True
            body = parts[2].strip()

    lines = body.splitlines()
    meta_line = ""
    cur_sec = ""
    highlights: list[str] = []
    resources: list[dict[str, Any]] = []
    followups: list[dict[str, Any]] = []

    table_buf: list[list[str]] = []

    def flush_table() -> None:
        nonlocal table_buf
        if len(table_buf) >= 3:
            rows = table_buf[2:]
            if "链接" in cur_sec or "资源" in cur_sec:
                for r in rows:
                    if len(r) >= 3:
                        name = r[0].strip()
                        source = r[1].strip()
                        link_cell = r[2].strip()
                        desc = r[3].strip() if len(r) >= 4 else ""
                        m = URL_RE.search(link_cell)
                        url = m.group(0) if m else link_cell
                        if url:
                            resources.append({
                                "name": name or url,
                                "source": source,
                                "url": url,
                                "desc": desc,
                                "category": categorize_resource(name, url, desc),
                                "date": snap_id[:10],
                                "snapId": snap_id,
                            })
            elif "私聊" in cur_sec or "待办" in cur_sec or "跟进" in cur_sec:
                for r in rows:
                    if len(r) >= 2:
                        who = r[0].strip()
                        what = r[1].strip()
                        action = r[2].strip() if len(r) >= 3 else what
                        fid = hashlib.md5(f"{snap_id}|{who}|{what}".encode("utf-8")).hexdigest()[:12]
                        followups.append({
                            "id": fid,
                            "who": who,
                            "what": what,
                            "action": action,
                            "date": snap_id[:10],
                            "snapId": snap_id,
                        })
        table_buf = []

    for ln in lines:
        s = ln.strip()
        if not s:
            flush_table()
            continue
        if s.startswith("> ") and not meta_line:
            meta_line = s[2:].strip()
            continue
        if s.startswith("## "):
            flush_table()
            cur_sec = s[3:].strip()
            continue
        if s.startswith("|"):
            cells = [c.strip() for c in s.strip("|").split("|")]
            table_buf.append(cells)
            continue
        flush_table()
        if s.startswith("### "):
            t = re.sub(r"^\d+\.\s*", "", s[4:].strip())
            if t:
                highlights.append(t)
    flush_table()

    # Date & week grouping
    date_str = snap_id[:10]
    try:
        d_obj = dt.date.fromisoformat(date_str)
        iso_y, iso_w, _ = d_obj.isocalendar()
        week_key = f"{iso_y}-W{iso_w:02d}"
        age_days = (dt.date.today() - d_obj).days
    except Exception:
        week_key = "其他"
        age_days = 0

    one_liner = " · ".join(highlights[:3]) if highlights else (meta_line or "查看完整简报内容")

    clean_disp = re.sub(r"_weekly$", "", snap_id).replace("_", " ")
    return {
        "id": snap_id,
        "period": "weekly" if is_weekly else "daily",
        "date": date_str,
        "displayTime": clean_disp,
        "weekKey": week_key,
        "ageDays": age_days,
        "metaLine": meta_line,
        "summary": one_liner[:110],
        "highlights": highlights[:6],
        "resourceCount": len(resources),
        "followupCount": len(followups),
        "resources": resources,
        "followups": followups,
    }


def read_briefing_markdown(snap_id: str = "") -> tuple[str, str]:
    """读取指定 snap_id（或最新一份）简报的去 frontmatter Markdown 正文。"""
    if not BRIEFING_DIR.is_dir():
        return "", ""
    target: Path | None = None
    if snap_id:
        cand = BRIEFING_DIR / f"{snap_id}.md"
        if cand.is_file():
            target = cand
    if target is None:
        files = sorted(BRIEFING_DIR.glob("*.md"), key=lambda p: p.name, reverse=True)
        if files:
            target = files[0]
    if target is None:
        return "", ""
    raw = target.read_text(encoding="utf-8", errors="replace")
    if raw.startswith("---"):
        parts = raw.split("---", 2)
        if len(parts) == 3:
            raw = parts[2].strip()
    return target.stem, raw


def sync_resource_library_md(resources: list[dict[str, Any]]) -> None:
    """将去重后的永久资源库自动镜像为 Obsidian Markdown 笔记（00_总控台/复盘/永久资源库.md）。"""
    out_path = VAULT_DIR / "00_总控台" / "复盘" / "永久资源库.md"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    today = dt.date.today().isoformat()
    lines = [
        "---",
        "type: 资源库",
        f"date: {today}",
        "source: 每日简报自动沉淀",
        'entity: "[[00_总索引]]"',
        "tags: [资源库, 永久沉淀]",
        "status: 自动维护",
        "---",
        "",
        "# 🧰 永久资源库（每日简报自动去重沉淀）",
        "",
        f"> [!info] 由四象限助理从全部历史简报自动去重汇总（共 {len(resources)} 条，更新于 {dt.datetime.now().strftime('%Y-%m-%d %H:%M')}）。无需再翻 30 天前的旧简报，直接在此页检索即可。",
        "",
    ]
    cats = ["开源项目", "AI / 模型", "创作 / 视频", "工具资源"]
    for cat in cats:
        group = [r for r in resources if (r.get("category") or "工具资源") == cat]
        if not group:
            continue
        lines.append(f"## {cat}（{len(group)}）")
        lines.append("")
        lines.append("| 资源名称 | 链接 | 价值说明 | 来源 | 日期 |")
        lines.append("| --- | --- | --- | --- | --- |")
        for r in group:
            name = str(r.get("name") or "").replace("|", "\\|")
            url = str(r.get("url") or "").replace("|", "\\|")
            desc = str(r.get("desc") or "").replace("|", "\\|")
            src = str(r.get("source") or "").replace("|", "\\|")
            d = str(r.get("date") or "")
            lines.append(f"| {name} | {url} | {desc} | {src} | {d} |")
        lines.append("")
    with out_path.open("w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(lines) + "\n")


def build_digest() -> dict[str, Any]:
    st = load_user_state()
    read_set = set(st.get("readIds") or [])
    dismissed_set = set(st.get("dismissedFollowups") or [])

    files = sorted(BRIEFING_DIR.glob("*.md"), key=lambda p: p.name, reverse=True) if BRIEFING_DIR.is_dir() else []

    tiles: list[dict[str, Any]] = []
    seen_urls: set[str] = set()
    all_resources: list[dict[str, Any]] = []
    open_followups: list[dict[str, Any]] = []
    unread_tiles: list[dict[str, Any]] = []
    unread_highlights: list[str] = []
    unread_resources: list[dict[str, Any]] = []
    unread_followups: list[dict[str, Any]] = []

    for idx, f in enumerate(files):
        parsed = parse_single_briefing(f)
        # Latest briefing is treated as active/focused; older ones respect read_set
        is_read = (parsed["id"] in read_set)
        tile = {
            "id": parsed["id"],
            "period": parsed.get("period", "daily"),
            "date": parsed["date"],
            "displayTime": parsed["displayTime"],
            "weekKey": parsed["weekKey"],
            "ageDays": parsed["ageDays"],
            "isArchivedWeek": parsed["ageDays"] > 7,
            "isRead": is_read,
            "isLatest": idx == 0,
            "metaLine": parsed["metaLine"],
            "summary": parsed["summary"],
            "highlights": parsed["highlights"],
            "resourceCount": parsed["resourceCount"],
            "followupCount": parsed["followupCount"],
        }
        tiles.append(tile)

        for r in parsed["resources"]:
            u_norm = r["url"].rstrip("/")
            if u_norm not in seen_urls:
                seen_urls.add(u_norm)
                all_resources.append(r)

        for fu in parsed["followups"]:
            if fu["id"] not in dismissed_set:
                open_followups.append(fu)

        if not is_read:
            unread_tiles.append(tile)
            for h in parsed["highlights"]:
                if h not in unread_highlights:
                    unread_highlights.append(h)
            unread_resources.extend(parsed["resources"])
            for fu in parsed["followups"]:
                if fu["id"] not in dismissed_set:
                    unread_followups.append(fu)

    # Deduplicate unread resources
    ur_seen: set[str] = set()
    ur_dedup: list[dict[str, Any]] = []
    for r in unread_resources:
        u_norm = r["url"].rstrip("/")
        if u_norm not in ur_seen:
            ur_seen.add(u_norm)
            ur_dedup.append(r)

    try:
        sync_resource_library_md(all_resources)
    except Exception:
        pass

    return {
        "totalBriefings": len(tiles),
        "unreadCount": len(unread_tiles),
        "tiles": tiles,
        "resources": all_resources,
        "followups": open_followups,
        "unreadMerge": {
            "count": len(unread_tiles),
            "dates": [t["displayTime"] for t in unread_tiles],
            "highlights": unread_highlights[:10],
            "resources": ur_dedup[:12],
            "followups": unread_followups[:10],
        },
    }


def search_knowledge(query: str, limit: int = 5) -> dict[str, Any]:
    """On-demand lightweight retrieval for AI chat context (avoids dumping 30 briefings)."""
    dig = build_digest()
    q = (query or "").strip().lower()
    tokens = [t for t in re.split(r"[\s,，。、？?！!]+", q) if len(t) >= 2]

    matched_res = []
    for r in dig["resources"]:
        blob = f"{r['name']} {r['source']} {r['desc']} {r['url']} {r['category']}".lower()
        score = sum(2 for tok in tokens if tok in blob) + (3 if q and q in blob else 0)
        if score > 0:
            matched_res.append((score, r))
    matched_res.sort(key=lambda x: x[0], reverse=True)

    matched_fu = []
    for fu in dig["followups"]:
        blob = f"{fu['who']} {fu['what']} {fu['action']}".lower()
        score = sum(2 for tok in tokens if tok in blob) + (3 if q and q in blob else 0)
        if score > 0:
            matched_fu.append((score, fu))
    matched_fu.sort(key=lambda x: x[0], reverse=True)

    latest_summary = dig["tiles"][0]["summary"] if dig["tiles"] else ""
    return {
        "latestSummary": latest_summary,
        "totalResources": len(dig["resources"]),
        "openFollowupsCount": len(dig["followups"]),
        "matchedResources": [r for _, r in matched_res[:limit]],
        "matchedFollowups": [fu for _, fu in matched_fu[:limit]],
    }


def main() -> None:
    cmd = sys.argv[1] if len(sys.argv) > 1 else "get"
    st = load_user_state()

    if cmd == "mark-read" and len(sys.argv) >= 3:
        bid = sys.argv[2].strip()
        reads = set(st.get("readIds") or [])
        reads.add(bid)
        st["readIds"] = sorted(reads)
        save_user_state(st)
    elif cmd == "mark-all-read":
        files = list(BRIEFING_DIR.glob("*.md")) if BRIEFING_DIR.is_dir() else []
        reads = set(st.get("readIds") or [])
        for f in files:
            reads.add(f.stem)
        st["readIds"] = sorted(reads)
        save_user_state(st)
    elif cmd == "dismiss-followup" and len(sys.argv) >= 3:
        fid = sys.argv[2].strip()
        dis = set(st.get("dismissedFollowups") or [])
        dis.add(fid)
        st["dismissedFollowups"] = sorted(dis)
        save_user_state(st)
    elif cmd == "search" and len(sys.argv) >= 3:
        print(json.dumps(search_knowledge(" ".join(sys.argv[2:])), ensure_ascii=False))
        return

    print(json.dumps(build_digest(), ensure_ascii=False))


if __name__ == "__main__":
    main()
