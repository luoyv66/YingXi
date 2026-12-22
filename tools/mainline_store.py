#!/usr/bin/env python3
"""
应汐（YingXi）主线脉络引擎（倒置汇流树 / 叶脉拓扑 SSOT）

存储位置（Obsidian 知识库真源）：
  <vaultRoot>/02_专题库/主线脉络/<主线名>/
    ├── graph.json      # 完整倒置汇流树拓扑（主线 -> 支流 -> 细枝节点）
    └── 主线总览.md     # 自动同步生成的 Obsidian 可读总览（内置 Mermaid 倒置汇流图）

核心特性：
- 倒置汇流进度计算：上游细枝节点（todo / chat / radar / note / artifact / manual）汇入中游支流，
  多条支流再汇聚推向主线终点锚点；
- 与 00_总控台/四象限待办.md 实时联动：挂载的 todo 节点若在四象限或 Obsidian 中勾选完成，
  加载时自动点亮为 done 并重算进度；
- 线程安全读写，不丢失用户已有笔记。
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import re
import shutil
import sys
import threading
import uuid
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
import qw_common  # noqa: E402

_LOCK = threading.RLock()


def mainlines_root() -> Path:
    p = qw_common.vault_root() / "02_专题库" / "主线脉络"
    p.mkdir(parents=True, exist_ok=True)
    return p


def _safe_dir_name(name: str, fallback: str = "未命名主线") -> str:
    s = re.sub(r'[\\/:*?"<>|\r\n]+', "_", str(name or "").strip()).strip(". ")
    return (s[:48] or fallback)


def _now_str() -> str:
    return dt.datetime.now().strftime("%Y-%m-%d %H:%M")


def _today_str() -> str:
    return dt.datetime.now().strftime("%Y-%m-%d")


def _new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:10]}"


def _load_todo_completion_map() -> tuple[set[str], set[str], dict[str, dict[str, Any]]]:
    """返回 (active_todo_ids, done_todo_ids, active_todo_by_id)。"""
    active_ids: set[str] = set()
    done_ids: set[str] = set()
    active_map: dict[str, dict[str, Any]] = {}
    try:
        from vault import todo_md
        store = todo_md.load_store()
        for lst_name, items in (store.get("lists") or {}).items():
            for it in (items or []):
                tid = str(it.get("id") or "")
                if tid:
                    active_ids.add(tid)
                    active_map[tid] = {**it, "list": lst_name}
        for it in (store.get("done") or []):
            tid = str(it.get("id") or "")
            if tid:
                done_ids.add(tid)
    except Exception:
        pass
    return (active_ids, done_ids, active_map)


def _recompute_progress(ml: dict[str, Any], sync_todos: bool = True, ml_dir: Path | None = None) -> dict[str, Any]:
    """实时同步待办点亮状态，并自下而上计算每条支流进度与主线总进度（情报水系严格隔离，绝不计入进度分母）。"""
    active_ids, done_ids, active_map = _load_todo_completion_map() if sync_todos else (set(), set(), {})
    branches = ml.get("branches")
    if not isinstance(branches, list):
        branches = []
        ml["branches"] = branches

    total_weight = 0.0
    weighted_sum = 0.0
    total_nodes = 0
    done_nodes = 0
    inbox_count = 0
    blocked_branches = 0
    intel_total_all = 0
    intel_unread_all = 0

    for br in branches:
        if not isinstance(br, dict):
            continue
        nodes = br.get("nodes")
        if not isinstance(nodes, list):
            nodes = []
            br["nodes"] = nodes

        br_countable = 0
        br_done = 0
        br_inbox = 0

        for nd in nodes:
            if not isinstance(nd, dict):
                continue
            kind = str(nd.get("kind") or "manual")
            st = str(nd.get("status") or "pending")
            # 实时与四象限待办同步点亮状态
            if sync_todos and kind == "todo" and nd.get("todoId"):
                tid = str(nd.get("todoId"))
                if tid in done_ids:
                    nd["status"] = "done"
                    st = "done"
                elif tid in active_ids:
                    if st == "done":
                        nd["status"] = "pending"
                        st = "pending"
                    t_meta = active_map.get(tid) or {}
                    if t_meta.get("name"):
                        nd["title"] = t_meta["name"]
            if st == "inbox":
                br_inbox += 1
                inbox_count += 1
            else:
                br_countable += 1
                total_nodes += 1
                if st == "done":
                    br_done += 1
                    done_nodes += 1

        # 计算支流进度
        br_status = str(br.get("status") or "active")
        if br_status == "done":
            br_pct = 100
        elif br_countable > 0:
            br_pct = int(round((br_done / br_countable) * 100))
        else:
            br_pct = 0
        br["progress"] = br_pct
        br["doneCount"] = br_done
        br["totalCount"] = br_countable
        br["inboxCount"] = br_inbox

        # 汇总该支流的冷存情报水系轻量索引（供地图 L1/L2 与悬浮快览秒开，绝不污染上方进度）
        intel_sum = _compute_branch_intel_summary(ml_dir, br)
        br["intelSummary"] = intel_sum
        intel_total_all += int(intel_sum.get("total") or 0)
        intel_unread_all += int(intel_sum.get("unread") or 0)

        if br_status == "blocked":
            blocked_branches += 1

        w = float(br.get("weight") or 1.0)
        if w <= 0:
            w = 1.0
        total_weight += w
        weighted_sum += w * br_pct

    ml_status = str(ml.get("status") or "active")
    if ml_status == "done":
        ml["progress"] = 100
    elif total_weight > 0:
        ml["progress"] = int(round(weighted_sum / total_weight))
    else:
        ml["progress"] = 0

    ml["stats"] = {
        "branchCount": len(branches),
        "totalNodes": total_nodes,
        "doneNodes": done_nodes,
        "inboxCount": inbox_count,
        "blockedBranches": blocked_branches,
        "intelTotal": intel_total_all,
        "intelUnread": intel_unread_all,
    }
    return ml


def _sanitize_mermaid(text: str, max_len: int = 24) -> str:
    s = re.sub(r'["`\[\]\(\)\{\}<>\r\n]+', " ", str(text or "")).strip()
    s = re.sub(r"\s+", " ", s)
    if len(s) > max_len:
        s = s[: max_len - 1] + "…"
    return s or "节点"


def _render_overview_markdown(ml: dict[str, Any]) -> str:
    """生成 Obsidian 可读的 主线总览.md（含 Mermaid 倒置汇流图）。"""
    title = str(ml.get("title") or "未命名主线")
    vision = str(ml.get("vision") or "").strip()
    status = str(ml.get("status") or "active")
    deadline = str(ml.get("deadline") or "").strip()
    progress = int(ml.get("progress") or 0)
    updated = str(ml.get("updatedAt") or _now_str())
    branches = ml.get("branches") or []
    stats = ml.get("stats") or {}

    lines = [
        "---",
        f"title: {title}",
        "type: mainline",
        f"id: {ml.get('id', '')}",
        f"status: {status}",
        f"progress: {progress}",
        f"deadline: {deadline}",
        f"updated: {updated}",
        "---",
        "",
        f"# {title}",
        "",
        f"> **终极目标**：{vision or '（尚未填写目标愿景）'}",
        f"> **推进进度**：`{progress}%` · 支流 `{stats.get('branchCount', len(branches))}` 条 · 已点亮枝节 `{stats.get('doneNodes', 0)}/{stats.get('totalNodes', 0)}` · 待确认雷达线索 `{stats.get('inboxCount', 0)}` 条"
        + (f" · 目标日期 `{deadline}`" if deadline else ""),
        "",
        "## 倒置汇流脉络图（细枝 → 支流 → 主线终点）",
        "",
        "```mermaid",
        "flowchart LR",
        f'  GOAL(["终极目标：{ _sanitize_mermaid(title, 26) } ({progress}%)"])',
    ]

    for bi, br in enumerate(branches):
        bid = f"B{bi}"
        br_lbl = f"{_sanitize_mermaid(br.get('title', '支流'), 20)} ({int(br.get('progress') or 0)}%)"
        lines.append(f'  {bid}["{br_lbl}"] --> GOAL')
        nodes = br.get("nodes") or []
        for ni, nd in enumerate(nodes[:12]):
            nid = f"N{bi}_{ni}"
            st = str(nd.get("status") or "pending")
            prefix = "✓ " if st == "done" else ("? " if st == "inbox" else "· ")
            nlbl = prefix + _sanitize_mermaid(nd.get("title", "线索"), 18)
            arrow = "-->" if st == "done" else "-.->"
            lines.append(f'  {nid}("{nlbl}") {arrow} {bid}')

    lines.extend(["```", ""])

    # 主线级基本信息与资料区
    meta = ml.get("meta") if isinstance(ml.get("meta"), dict) else {}
    bg = str(meta.get("background") or "").strip()
    collabs = meta.get("collaborators") or []
    lchats = meta.get("linkedChats") or []
    res_list = meta.get("resources") or []
    if bg or collabs or lchats or res_list:
        lines.extend(["## 项目基本信息与资料", ""])
        if bg:
            lines.append(f"- **背景与约束**：{bg}")
        if collabs:
            lines.append(f"- **核心协作者**：{'、'.join(collabs)}")
        if lchats:
            chat_txts = [f"{'QQ' if c.get('platform')=='qq' else '微信'}·{c.get('title') or c.get('chatName')}" for c in lchats if isinstance(c, dict)]
            lines.append(f"- **核心关联群聊/联系人**：{'、'.join(chat_txts)}")
        if res_list:
            lines.append("- **挂载资料与参考链接**：")
            for rs in res_list:
                if not isinstance(rs, dict):
                    continue
                rk = str(rs.get("kind") or "link")
                rt = str(rs.get("title") or rs.get("target") or "资料")
                tg = str(rs.get("target") or "")
                if rk == "note" and tg:
                    lines.append(f"  - `笔记` [[{tg.removesuffix('.md')}|{rt}]]")
                elif rk == "link" and tg:
                    lines.append(f"  - `链接` [{rt}]({tg})")
                else:
                    lines.append(f"  - `资料` {rt}（`{tg}`）")
        lines.append("")

    lines.extend(["## 各支流推进详情", ""])
    if not branches:
        lines.append("_暂无支流，请在「应汐 · 主线」中手动添加或点击「AI 一键拆解支流」。_")
    else:
        status_cn = {"active": "推进中", "blocked": "有卡点", "done": "已汇入"}
        kind_cn = {
            "todo": "四象限待办",
            "chat": "聊天消息",
            "radar": "目标雷达",
            "note": "知识库笔记",
            "artifact": "AI产物",
            "manual": "里程碑",
        }
        for br in branches:
            bst = status_cn.get(str(br.get("status") or "active"), "推进中")
            kws = " / ".join(br.get("keywords") or [])
            srcs = " / ".join(br.get("sources") or [])
            lines.append(f"### {br.get('title', '未命名支流')}（{int(br.get('progress') or 0)}% · {bst}）")
            meta_parts = []
            if br.get("owner"):
                meta_parts.append(f"协作者：{br['owner']}")
            if srcs:
                meta_parts.append(f"关联群/人：{srcs}")
            if kws:
                meta_parts.append(f"雷达关键词：{kws}")
            if meta_parts:
                lines.append(f"- {' | '.join(meta_parts)}")
            isum = br.get("intelSummary") if isinstance(br.get("intelSummary"), dict) else {}
            if isum.get("total"):
                src_briefs = [
                    f"{s.get('sourceName')}({s.get('total')})"
                    for s in (isum.get("sources") or [])
                    if isinstance(s, dict) and s.get("total")
                ]
                rel_arch = isum.get("latestRelPath") or ""
                arch_link = f" · [[{rel_arch.removesuffix('.md')}|查看本月情报志]]" if rel_arch else ""
                lines.append(f"- **情报水系**（不计入进度）：共 `{isum.get('total')}` 条（未读 `{isum.get('unread', 0)}`）· {' / '.join(src_briefs)}{arch_link}")
            nodes = br.get("nodes") or []
            if not nodes:
                lines.append("- _暂未挂载上游细枝节点_")
            else:
                for nd in nodes:
                    st = str(nd.get("status") or "pending")
                    chk = "[x]" if st == "done" else "[ ]"
                    tag = kind_cn.get(str(nd.get("kind") or "manual"), "节点")
                    inbox_tag = " **[待确认雷达线索]**" if st == "inbox" else ""
                    src_txt = f"（来源：{nd.get('sourceLabel')}）" if nd.get("sourceLabel") else ""
                    lines.append(f"- {chk} `{tag}` {nd.get('title', '')}{src_txt}{inbox_tag}")
                    if nd.get("snippet"):
                        snip = str(nd["snippet"]).replace("\n", " ").strip()[:180]
                        lines.append(f"  > {snip}")
            lines.append("")

    return "\n".join(lines).rstrip() + "\n"


def _find_mainline_dir(mid: str) -> Path | None:
    root = mainlines_root()
    for d in root.iterdir():
        if not d.is_dir() or d.name.startswith("."):
            continue
        gf = d / "graph.json"
        if not gf.is_file():
            continue
        try:
            data = json.loads(gf.read_text(encoding="utf-8"))
            if isinstance(data, dict) and str(data.get("id") or "") == mid:
                return d
        except Exception:
            continue
    return None


def _save_mainline_dir(ml: dict[str, Any], existing_dir: Path | None = None) -> dict[str, Any]:
    root = mainlines_root()
    ml["updatedAt"] = _now_str()

    desired_name = _safe_dir_name(ml.get("title") or "未命名主线")
    target_dir = existing_dir
    if target_dir is None:
        cand = root / desired_name
        if cand.exists() and (cand / "graph.json").is_file():
            cand = root / f"{desired_name}_{str(ml.get('id') or '')[-4:]}"
        target_dir = cand
    else:
        # 若标题修改，顺带温和重命名文件夹（不覆盖已有同名）
        desired_dir = root / desired_name
        if desired_dir != target_dir and not desired_dir.exists():
            try:
                target_dir.rename(desired_dir)
                target_dir = desired_dir
            except Exception:
                pass

    target_dir.mkdir(parents=True, exist_ok=True)
    _recompute_progress(ml, sync_todos=True, ml_dir=target_dir)
    ml["dirName"] = target_dir.name
    ml["relOverviewPath"] = f"02_专题库/主线脉络/{target_dir.name}/主线总览.md"

    (target_dir / "graph.json").write_text(json.dumps(ml, ensure_ascii=False, indent=2), encoding="utf-8")
    (target_dir / "主线总览.md").write_text(_render_overview_markdown(ml), encoding="utf-8")
    return ml


def list_mainlines() -> list[dict[str, Any]]:
    with _LOCK:
        root = mainlines_root()
        out: list[dict[str, Any]] = []
        for d in sorted(root.iterdir(), key=lambda p: p.stat().st_mtime if p.exists() else 0, reverse=True):
            if not d.is_dir() or d.name.startswith("."):
                continue
            gf = d / "graph.json"
            if not gf.is_file():
                continue
            try:
                data = json.loads(gf.read_text(encoding="utf-8"))
                if not isinstance(data, dict):
                    continue
                if not data.get("id"):
                    data["id"] = _new_id("ml")
                data["dirName"] = d.name
                data["relOverviewPath"] = f"02_专题库/主线脉络/{d.name}/主线总览.md"
                _recompute_progress(data, sync_todos=True, ml_dir=d)
                out.append(data)
            except Exception:
                continue
        out.sort(key=lambda x: (0 if x.get("status") != "done" else 1, str(x.get("updatedAt") or "")), reverse=False)
        # Active sorted by updatedAt desc
        active = sorted([x for x in out if x.get("status") != "done"], key=lambda x: str(x.get("updatedAt") or ""), reverse=True)
        done = sorted([x for x in out if x.get("status") == "done"], key=lambda x: str(x.get("updatedAt") or ""), reverse=True)
        return active + done


def get_mainline(mid: str) -> dict[str, Any] | None:
    with _LOCK:
        d = _find_mainline_dir(mid)
        if not d:
            return None
        data = json.loads((d / "graph.json").read_text(encoding="utf-8"))
        data["dirName"] = d.name
        data["relOverviewPath"] = f"02_专题库/主线脉络/{d.name}/主线总览.md"
        return _recompute_progress(data, sync_todos=True, ml_dir=d)


def save_mainline(payload: dict[str, Any]) -> dict[str, Any]:
    with _LOCK:
        mid = str(payload.get("id") or "").strip()
        existing_dir = _find_mainline_dir(mid) if mid else None
        if existing_dir:
            ml = json.loads((existing_dir / "graph.json").read_text(encoding="utf-8"))
        else:
            ml = {
                "id": mid or _new_id("ml"),
                "title": "",
                "vision": "",
                "status": "active",
                "deadline": "",
                "createdAt": _now_str(),
                "updatedAt": _now_str(),
                "branches": [],
            }

        if "title" in payload and str(payload["title"]).strip():
            ml["title"] = str(payload["title"]).strip()
        if not ml.get("title"):
            ml["title"] = "未命名主线"
        if "vision" in payload:
            ml["vision"] = str(payload.get("vision") or "").strip()
        if "status" in payload and payload["status"] in ("active", "paused", "done"):
            ml["status"] = payload["status"]
        if "deadline" in payload:
            ml["deadline"] = str(payload.get("deadline") or "").strip()
        if isinstance(payload.get("meta"), dict):
            ml["meta"] = _normalize_meta(payload["meta"])
        elif not isinstance(ml.get("meta"), dict):
            ml["meta"] = _normalize_meta({})
        if isinstance(payload.get("radarProfile"), dict):
            ml["radarProfile"] = _normalize_radar_profile(payload["radarProfile"])
        elif not isinstance(ml.get("radarProfile"), dict):
            ml["radarProfile"] = _normalize_radar_profile({})
        if isinstance(payload.get("branches"), list):
            clean_branches = []
            for br in payload["branches"]:
                if not isinstance(br, dict):
                    continue
                clean_branches.append(_normalize_branch(br))
            ml["branches"] = clean_branches

        return _save_mainline_dir(ml, existing_dir)


def delete_mainline(mid: str) -> bool:
    with _LOCK:
        d = _find_mainline_dir(mid)
        if not d:
            return False
        shutil.rmtree(d, ignore_errors=True)
        return True


def _normalize_str_list(val: Any) -> list[str]:
    if isinstance(val, list):
        raw = [str(x).strip() for x in val if str(x).strip()]
    elif isinstance(val, str):
        raw = [s.strip() for s in re.split(r"[,，、;；\n]+", val) if s.strip()]
    else:
        raw = []
    seen: set[str] = set()
    out: list[str] = []
    for x in raw:
        if x not in seen:
            seen.add(x)
            out.append(x)
    return out


def _normalize_meta(raw: dict[str, Any]) -> dict[str, Any]:
    bg = str(raw.get("background") or "").strip()[:2000]
    collabs = _normalize_str_list(raw.get("collaborators"))
    lchats: list[dict[str, str]] = []
    seen_c: set[str] = set()
    for c in (raw.get("linkedChats") or []):
        if isinstance(c, str) and c.strip():
            cn = c.strip()
            if cn not in seen_c:
                seen_c.add(cn)
                is_q = cn.startswith("[QQ]")
                lchats.append({"chatName": cn, "title": re.sub(r"^\[QQ\]\s*", "", cn), "platform": "qq" if is_q else "wechat"})
        elif isinstance(c, dict):
            cn = str(c.get("chatName") or c.get("title") or "").strip()
            if cn and cn not in seen_c:
                seen_c.add(cn)
                lchats.append({
                    "chatName": cn,
                    "title": str(c.get("title") or re.sub(r"^\[QQ\]\s*", "", cn)).strip(),
                    "platform": str(c.get("platform") or ("qq" if cn.startswith("[QQ]") else "wechat")),
                })
    resources: list[dict[str, str]] = []
    for r in (raw.get("resources") or []):
        if not isinstance(r, dict):
            continue
        tg = str(r.get("target") or r.get("url") or r.get("relPath") or "").strip()
        tt = str(r.get("title") or tg).strip()[:120]
        if not tt and not tg:
            continue
        rk = str(r.get("kind") or "link").strip()
        if rk not in ("note", "link", "file", "artifact"):
            rk = "link"
        resources.append({
            "id": str(r.get("id") or _new_id("res")),
            "kind": rk,
            "title": tt,
            "target": tg[:500],
            "note": str(r.get("note") or "").strip()[:240],
        })
    return {
        "background": bg,
        "collaborators": collabs,
        "linkedChats": lchats,
        "resources": resources,
    }


def _normalize_node(nd: dict[str, Any]) -> dict[str, Any]:
    kind = str(nd.get("kind") or "manual").strip()
    if kind not in ("todo", "chat", "radar", "note", "artifact", "link", "manual"):
        kind = "manual"
    status = str(nd.get("status") or "pending").strip()
    if status not in ("pending", "done", "inbox"):
        status = "pending"
    return {
        "id": str(nd.get("id") or _new_id("nd")),
        "kind": kind,
        "title": str(nd.get("title") or "未命名节点").strip()[:140],
        "snippet": str(nd.get("snippet") or "").strip()[:600],
        "sourceLabel": str(nd.get("sourceLabel") or "").strip()[:80],
        "platform": str(nd.get("platform") or "").strip(),  # wechat | qq | ""
        "chatName": str(nd.get("chatName") or "").strip(),
        "todoId": str(nd.get("todoId") or "").strip(),
        "relPath": str(nd.get("relPath") or "").strip(),
        "url": str(nd.get("url") or "").strip()[:500],
        "status": status,
        "time": str(nd.get("time") or _today_str()).strip(),
        "dedupKey": str(nd.get("dedupKey") or "").strip(),
        "createdAt": str(nd.get("createdAt") or _now_str()),
    }


def _normalize_branch(br: dict[str, Any]) -> dict[str, Any]:
    st = str(br.get("status") or "active").strip()
    if st not in ("active", "blocked", "done"):
        st = "active"
    nodes = [_normalize_node(n) for n in (br.get("nodes") or []) if isinstance(n, dict)]
    out_br = {
        "id": str(br.get("id") or _new_id("br")),
        "title": str(br.get("title") or "未命名支流").strip()[:60],
        "owner": str(br.get("owner") or "").strip()[:60],
        "status": st,
        "keywords": _normalize_str_list(br.get("keywords")),
        "sources": _normalize_str_list(br.get("sources")),
        "weight": float(br.get("weight") or 1.0),
        "nodes": nodes,
    }
    if br.get("intelDirName"):
        out_br["intelDirName"] = str(br["intelDirName"]).strip()[:60]
    return out_br


def upsert_branch(mid: str, br_payload: dict[str, Any]) -> dict[str, Any] | None:
    with _LOCK:
        d = _find_mainline_dir(mid)
        if not d:
            return None
        ml = json.loads((d / "graph.json").read_text(encoding="utf-8"))
        branches = ml.setdefault("branches", [])
        bid = str(br_payload.get("id") or "").strip()
        hit = next((b for b in branches if str(b.get("id") or "") == bid), None) if bid else None
        if hit:
            if "title" in br_payload and str(br_payload["title"]).strip():
                hit["title"] = str(br_payload["title"]).strip()[:60]
            if "owner" in br_payload:
                hit["owner"] = str(br_payload.get("owner") or "").strip()[:60]
            if "status" in br_payload and br_payload["status"] in ("active", "blocked", "done"):
                hit["status"] = br_payload["status"]
            if "keywords" in br_payload:
                hit["keywords"] = _normalize_str_list(br_payload["keywords"])
            if "sources" in br_payload:
                hit["sources"] = _normalize_str_list(br_payload["sources"])
            if "weight" in br_payload:
                try:
                    hit["weight"] = max(0.2, float(br_payload["weight"]))
                except Exception:
                    pass
        else:
            branches.append(_normalize_branch(br_payload))
        return _save_mainline_dir(ml, d)


def delete_branch(mid: str, bid: str) -> dict[str, Any] | None:
    with _LOCK:
        d = _find_mainline_dir(mid)
        if not d:
            return None
        ml = json.loads((d / "graph.json").read_text(encoding="utf-8"))
        ml["branches"] = [b for b in (ml.get("branches") or []) if str(b.get("id") or "") != bid]
        return _save_mainline_dir(ml, d)


def add_node(mid: str, bid: str, node_payload: dict[str, Any]) -> tuple[dict[str, Any] | None, bool]:
    """向指定支流挂载一个上游细枝节点，自动按 dedupKey/todoId 去重。返回 (mainline, added)。"""
    with _LOCK:
        d = _find_mainline_dir(mid)
        if not d:
            return (None, False)
        ml = json.loads((d / "graph.json").read_text(encoding="utf-8"))
        branches = ml.get("branches") or []
        br = next((b for b in branches if str(b.get("id") or "") == bid), None)
        if not br and branches:
            br = branches[0]
        if not br:
            br = _normalize_branch({"title": "默认支流"})
            branches.append(br)
            ml["branches"] = branches

        nd = _normalize_node(node_payload)
        if not nd["dedupKey"]:
            sig = f"{nd['kind']}|{nd['todoId']}|{nd['chatName']}|{nd['title'][:48]}"
            nd["dedupKey"] = hashlib.md5(sig.encode("utf-8")).hexdigest()[:12]

        nodes = br.setdefault("nodes", [])
        for ex in nodes:
            if nd["todoId"] and ex.get("todoId") == nd["todoId"]:
                return (_recompute_progress(ml, sync_todos=True), False)
            if ex.get("dedupKey") and ex.get("dedupKey") == nd["dedupKey"]:
                return (_recompute_progress(ml, sync_todos=True), False)

        nodes.insert(0, nd)
        return (_save_mainline_dir(ml, d), True)


def update_node(mid: str, bid: str, nid: str, patch: dict[str, Any]) -> dict[str, Any] | None:
    with _LOCK:
        d = _find_mainline_dir(mid)
        if not d:
            return None
        ml = json.loads((d / "graph.json").read_text(encoding="utf-8"))
        br = next((b for b in (ml.get("branches") or []) if str(b.get("id") or "") == bid), None)
        if not br:
            return None
        nd = next((n for n in (br.get("nodes") or []) if str(n.get("id") or "") == nid), None)
        if not nd:
            return None

        for k in ("title", "snippet", "sourceLabel", "time"):
            if k in patch:
                nd[k] = str(patch[k] or "").strip()
        if "status" in patch and patch["status"] in ("pending", "done", "inbox"):
            nd["status"] = patch["status"]
            # 若该节点绑定了四象限待办，正向联动同步完成/重开四象限待办！
            if nd.get("kind") == "todo" and nd.get("todoId") and patch["status"] in ("done", "pending"):
                try:
                    from vault import todo_md
                    if patch["status"] == "done":
                        todo_md.complete_item(str(nd["todoId"]))
                    else:
                        todo_md.reopen_item(str(nd["todoId"]))
                except Exception:
                    pass

        return _save_mainline_dir(ml, d)


def delete_node(mid: str, bid: str, nid: str) -> dict[str, Any] | None:
    with _LOCK:
        d = _find_mainline_dir(mid)
        if not d:
            return None
        ml = json.loads((d / "graph.json").read_text(encoding="utf-8"))
        br = next((b for b in (ml.get("branches") or []) if str(b.get("id") or "") == bid), None)
        if not br:
            return None
        br["nodes"] = [n for n in (br.get("nodes") or []) if str(n.get("id") or "") != nid]
        return _save_mainline_dir(ml, d)


def build_copilot_context(mid: str = "") -> str:
    """为右侧「主线 AI 副驾驶」装配完整可执行的主线倒置汇流树上下文（含精确 ID、检索画像与情报条目）。"""
    mls = list_mainlines()
    if not mls:
        return "【主线脉络】当前尚未创建任何长期主线目标。可以引导用户先建立一条主线或用一句话让 AI 拆解支流。"
    target = next((m for m in mls if m.get("id") == mid), None) if mid else None
    if not target:
        target = mls[0]
    parts = [
        f"【当前聚焦主线】title=「{target.get('title')}」 | mainlineId={target.get('id')} | 总进度 {target.get('progress', 0)}% · 状态 {target.get('status')}",
        f"终极目标：{target.get('vision') or '未填写'}" + (f" · 目标日期：{target.get('deadline')}" if target.get("deadline") else ""),
    ]
    meta = target.get("meta") if isinstance(target.get("meta"), dict) else {}
    if meta.get("background"):
        parts.append(f"项目背景与约束：{meta['background']}")
    if meta.get("collaborators"):
        parts.append(f"核心协作者：{'、'.join(meta['collaborators'])}")
    if meta.get("linkedChats"):
        lc = [f"{'QQ' if c.get('platform')=='qq' else '微信'}·{c.get('title') or c.get('chatName')}" for c in meta["linkedChats"] if isinstance(c, dict)]
        parts.append(f"主线直属群/绑定信源（P0全史通读，独立于日报核心群）：{'、'.join(lc)}")
    if meta.get("resources"):
        rs = [f"{r.get('title')}({r.get('target')})" for r in meta["resources"][:8] if isinstance(r, dict)]
        parts.append(f"挂载资料：{'；'.join(rs)}")

    rp = _normalize_radar_profile(target.get("radarProfile") or {})
    parts.append(
        "【当前雷达检索画像】"
        + f"强锚点词：{'、'.join(rp['strongAnchors']) or '（尚未校准）'} | "
        + f"弱领域词(共现≥2)：{'、'.join(rp['weakSignals']) or '（未设）'} | "
        + f"科研加权词：{'、'.join(rp['researchSignals'][:8])} | "
        + f"负向排除词：{'、'.join(rp['negativeTerms']) or '（未设）'} | "
        + f"P1/P2回溯窗：{rp['lookbackDays']}天"
    )
    rs_state = load_radar_state(str(target.get("id") or ""))
    scanned_cnt = len(rs_state.get("sessions") or {})
    if scanned_cnt:
        parts.append(f"【雷达水位线状态】已完成 {scanned_cnt} 个会话的历史回溯建档（新群自动单群全扫，老群走增量），上次运行：{rs_state.get('lastRunAt') or '未知'}")

    parts.append("【各汇流支流与精确 ID】")
    for br in (target.get("branches") or []):
        parts.append(
            f"- branchId={br.get('id')} | 支流「{br.get('title')}」({br.get('progress', 0)}% · {br.get('status')})"
            + (f" | 协作者：{br.get('owner')}" if br.get("owner") else "")
            + (f" | 关注群：{','.join(br.get('sources') or [])}" if br.get("sources") else "")
            + (f" | 关键词：{','.join(br.get('keywords') or [])}" if br.get("keywords") else "")
        )
        for nd in (br.get("nodes") or [])[:10]:
            st_tag = {"done": "已点亮", "inbox": "待确认", "pending": "推进中"}.get(nd.get("status", "pending"), "推进中")
            parts.append(f"    * [{st_tag}/{nd.get('kind')}] {nd.get('title')} {('— ' + nd.get('snippet', '')[:100]) if nd.get('snippet') else ''}")
        isum = br.get("intelSummary") if isinstance(br.get("intelSummary"), dict) else {}
        if isum.get("total"):
            parts.append(f"    * [情报水系] 累计 {isum.get('total')} 条（未读 {isum.get('unread', 0)} 条，不计入进度分母）：")
            for src in (isum.get("sources") or [])[:4]:
                if not src.get("total"):
                    continue
                for p in (src.get("preview") or [])[:3]:
                    why_s = f"（关联依据：{p.get('whyRelevant')}）" if p.get("whyRelevant") else ""
                    parts.append(
                        f"      - intelId={p.get('id')} | 信源「{src.get('sourceName')}」[{p.get('date','')}/{p.get('tag','进展')}/{p.get('status','unread')}] "
                        f"{p.get('title','')}：{p.get('summary','')[:90]}{why_s}"
                    )
    if len(mls) > 1:
        others = [f"{m.get('title')}({m.get('progress', 0)}%)" for m in mls if m.get("id") != target.get("id")][:5]
        parts.append(f"【其他主线概览】{'、'.join(others)}")
    return "\n".join(parts)


# ==================== 地图式 5 级缩放「情报水系」冷热分离归档引擎 ====================
# 目录结构：
#   <vaultRoot>/02_专题库/主线脉络/<主线名>/情报归档/<支流目录名>/
#     ├── 2026-12.json    # 冷存结构化情报（L3 周期 → L4 要点 → L5 原文溯源）
#     └── 2026-12.md      # Obsidian 可读月度情报志

_INTEL_TAG_MAP = {
    "协作进度": "进展",
    "进展": "进展",
    "决策": "决策",
    "关键决策": "决策",
    "卡点": "卡点",
    "风险": "卡点",
    "风险卡点": "卡点",
    "助力线索": "助力线索",
    "雷达线索": "助力线索",
    "外部助力": "助力线索",
    "待办建议": "待办建议",
    "行动建议": "待办建议",
}


def _parse_date_meta(date_str: str = "") -> tuple[str, str, str, str]:
    """解析日期为 (YYYY-MM-DD, YYYY-MM, YYYY-Www, 'M月第N周 (MM/DD~MM/DD)')。"""
    s = str(date_str or "").strip()
    d_obj: dt.date | None = None
    m_full = re.search(r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})", s)
    if m_full:
        try:
            d_obj = dt.date(int(m_full.group(1)), int(m_full.group(2)), int(m_full.group(3)))
        except Exception:
            d_obj = None
    if d_obj is None:
        m_md = re.search(r"(\d{1,2})[-/.](\d{1,2})", s)
        if m_md:
            try:
                d_obj = dt.date(dt.date.today().year, int(m_md.group(1)), int(m_md.group(2)))
            except Exception:
                d_obj = None
    if d_obj is None:
        d_obj = dt.date.today()

    iso_y, iso_w, _ = d_obj.isocalendar()
    mon = d_obj - dt.timedelta(days=d_obj.weekday())
    sun = mon + dt.timedelta(days=6)
    week_of_month = (d_obj.day - 1) // 7 + 1
    ymd = d_obj.strftime("%Y-%m-%d")
    ym = d_obj.strftime("%Y-%m")
    wk_key = f"{iso_y}-W{iso_w:02d}"
    wk_label = f"{d_obj.month}月第{week_of_month}周 ({mon.month:02d}/{mon.day:02d}~{sun.month:02d}/{sun.day:02d})"
    return (ymd, ym, wk_key, wk_label)


def _canonical_source_tuple(platform: str, chat_name: str, source_name: str = "") -> tuple[str, str, str, str]:
    """返回 (platform, chatName, cleanSourceName, sourceKey)。"""
    raw_chat = str(chat_name or source_name or "").strip()
    is_qq = str(platform or "").lower() == "qq" or raw_chat.startswith("[QQ]")
    clean = re.sub(r"^\[QQ\]\s*", "", str(source_name or raw_chat)).strip() or "未命名信源"
    plat = str(platform or "").strip().lower()
    if plat not in ("wechat", "qq", "briefing", "note", "other"):
        plat = "qq" if is_qq else "wechat"
    full_chat = f"[QQ] {clean}" if (plat == "qq" and not raw_chat.startswith("[QQ]")) else (raw_chat or clean)
    src_key = f"{plat}::{clean}"
    return (plat, full_chat, clean, src_key)


def _normalize_intel_item(raw: dict[str, Any], branch_id: str) -> dict[str, Any]:
    plat, chat_name, src_name, src_key = _canonical_source_tuple(
        str(raw.get("platform") or ""),
        str(raw.get("chatName") or ""),
        str(raw.get("sourceName") or raw.get("sourceLabel") or ""),
    )
    ymd, ym, wk_key, wk_label = _parse_date_meta(str(raw.get("date") or raw.get("time") or ""))
    raw_tag = str(raw.get("tag") or "进展").strip()
    tag = _INTEL_TAG_MAP.get(raw_tag, raw_tag[:8] or "进展")
    st = str(raw.get("status") or "unread").strip()
    if st not in ("unread", "read", "promoted", "archived"):
        st = "unread"
    title = str(raw.get("title") or "主线情报要点").strip()[:100]
    summary = str(raw.get("summary") or raw.get("snippet") or "").strip()[:420]
    raw_excerpt = str(raw.get("rawExcerpt") or raw.get("context") or "").strip()[:600]
    why_rel = str(raw.get("whyRelevant") or "").strip()[:220]
    try:
        rel_score = max(1, min(5, int(raw.get("relevance") or 4)))
    except Exception:
        rel_score = 4
    speaker = str(raw.get("speaker") or "").strip()[:60]
    dedup = str(raw.get("dedupKey") or "").strip()
    if not dedup:
        sig = f"{branch_id}|{src_key}|{ymd}|{title[:40]}"
        dedup = hashlib.md5(sig.encode("utf-8")).hexdigest()[:12]
    return {
        "id": str(raw.get("id") or _new_id("int")),
        "branchId": branch_id,
        "platform": plat,
        "chatName": chat_name,
        "sourceName": src_name,
        "sourceKey": src_key,
        "date": ymd,
        "ym": ym,
        "weekKey": wk_key,
        "weekLabel": str(raw.get("weekLabel") or wk_label),
        "time": str(raw.get("time") or dt.datetime.now().strftime("%m-%d %H:%M")).strip(),
        "tag": tag,
        "title": title,
        "summary": summary,
        "whyRelevant": why_rel,
        "relevance": rel_score,
        "rawExcerpt": raw_excerpt,
        "speaker": speaker,
        "status": st,
        "promotedNodeId": str(raw.get("promotedNodeId") or "").strip(),
        "dedupKey": dedup,
        "createdAt": str(raw.get("createdAt") or _now_str()),
    }


def _intel_branch_dir(ml_dir: Path, br: dict[str, Any], create: bool = False) -> Path:
    base = ml_dir / "情报归档"
    dname = str(br.get("intelDirName") or "").strip()
    if not dname:
        dname = _safe_dir_name(br.get("title") or br.get("id") or "默认支流", fallback="默认支流")
    target = base / dname
    if create:
        target.mkdir(parents=True, exist_ok=True)
        br["intelDirName"] = dname
    return target


def _load_branch_intel_items(ml_dir: Path | None, br: dict[str, Any]) -> tuple[list[dict[str, Any]], list[str]]:
    """读取支流下所有冷存情报条目与相对 Markdown 归档路径列表。"""
    if not ml_dir or not ml_dir.is_dir():
        return ([], [])
    arch_root = ml_dir / "情报归档"
    if not arch_root.is_dir():
        return ([], [])

    bid = str(br.get("id") or "")
    bdir = _intel_branch_dir(ml_dir, br, create=False)
    cand_dirs: list[Path] = []
    if bdir.is_dir():
        cand_dirs.append(bdir)
    else:
        # 兼容支流改名后通过 branchId 找回冷存目录
        for sd in arch_root.iterdir():
            if not sd.is_dir():
                continue
            for jf in sd.glob("*.json"):
                try:
                    data = json.loads(jf.read_text(encoding="utf-8"))
                    if isinstance(data, dict) and str(data.get("branchId") or "") == bid:
                        cand_dirs.append(sd)
                        br["intelDirName"] = sd.name
                        break
                except Exception:
                    continue
            if cand_dirs:
                break

    items: list[dict[str, Any]] = []
    md_rel_paths: list[str] = []
    for sd in cand_dirs:
        for jf in sorted(sd.glob("*.json"), reverse=True):
            try:
                data = json.loads(jf.read_text(encoding="utf-8"))
                arr = data.get("items") if isinstance(data, dict) else (data if isinstance(data, list) else [])
                for it in (arr or []):
                    if isinstance(it, dict):
                        items.append(it)
            except Exception:
                continue
        for mf in sorted(sd.glob("*.md"), reverse=True):
            md_rel_paths.append(f"02_专题库/主线脉络/{ml_dir.name}/情报归档/{sd.name}/{mf.name}")

    items.sort(key=lambda x: (str(x.get("date") or ""), str(x.get("time") or ""), str(x.get("createdAt") or "")), reverse=True)
    return (items, md_rel_paths)


def _render_intel_month_md(ml_title: str, br_title: str, ym: str, items: list[dict[str, Any]]) -> str:
    """生成 Obsidian 可读的月度《情报志》，按 信源聚落 → 周期(周) → 单日要点 → 原文溯源 分层。"""
    active = [it for it in items if it.get("status") != "archived"]
    lines = [
        "---",
        f"title: {br_title} · {ym} 情报志",
        "type: mainline-intel",
        f"mainline: {ml_title}",
        f"branch: {br_title}",
        f"month: {ym}",
        f"count: {len(active)}",
        f"updated: {_now_str()}",
        "---",
        "",
        f"# {br_title} · {ym} 情报志",
        "",
        f"> 所属主线：`{ml_title}` · 本月归档 `{len(active)}` 条（严格隔离于任务进度分母，按「信源聚落 → 周期 → 每日要点 → 原文溯源」组织）",
        "",
    ]
    by_src: dict[str, list[dict[str, Any]]] = {}
    for it in active:
        sk = str(it.get("sourceKey") or "wechat::未分类")
        by_src.setdefault(sk, []).append(it)

    for sk, sitems in by_src.items():
        first = sitems[0]
        plat_cn = {"qq": "QQ", "wechat": "微信", "briefing": "简报", "note": "笔记"}.get(str(first.get("platform") or "wechat"), "信源")
        lines.append(f"## {plat_cn} · {first.get('sourceName') or sk}（{len(sitems)} 条）")
        lines.append("")
        by_wk: dict[str, list[dict[str, Any]]] = {}
        for it in sitems:
            wk = str(it.get("weekLabel") or it.get("weekKey") or it.get("date") or "本周")
            by_wk.setdefault(wk, []).append(it)
        for wk_lbl, witems in by_wk.items():
            lines.append(f"### {wk_lbl}（{len(witems)} 条）")
            for it in witems:
                st_badge = " `[已转任务]`" if it.get("status") == "promoted" else (" `[未读]`" if it.get("status") == "unread" else "")
                spk = f" · {it['speaker']}" if it.get("speaker") else ""
                lines.append(f"- **{it.get('date', '')}** `[{it.get('tag', '进展')}]` **{it.get('title', '')}**{spk}{st_badge}")
                if it.get("summary"):
                    lines.append(f"  - 摘要：{it['summary']}")
                if it.get("whyRelevant"):
                    lines.append(f"  - 关联依据：{it['whyRelevant']}")
                if it.get("rawExcerpt"):
                    raw_clean = str(it["rawExcerpt"]).replace("\n", " ").strip()[:240]
                    lines.append(f"  > 原文溯源：{raw_clean}")
            lines.append("")

    return "\n".join(lines).rstrip() + "\n"


def _save_intel_month_file(ml_dir: Path, ml_title: str, br: dict[str, Any], ym: str, items: list[dict[str, Any]]) -> str:
    bdir = _intel_branch_dir(ml_dir, br, create=True)
    items.sort(key=lambda x: (str(x.get("date") or ""), str(x.get("time") or ""), str(x.get("createdAt") or "")), reverse=True)
    payload = {
        "mainlineTitle": ml_title,
        "branchId": str(br.get("id") or ""),
        "branchTitle": str(br.get("title") or ""),
        "month": ym,
        "updatedAt": _now_str(),
        "items": items,
    }
    (bdir / f"{ym}.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    (bdir / f"{ym}.md").write_text(_render_intel_month_md(ml_title, str(br.get("title") or ""), ym, items), encoding="utf-8")
    return f"02_专题库/主线脉络/{ml_dir.name}/情报归档/{bdir.name}/{ym}.md"


def _compute_branch_intel_summary(ml_dir: Path | None, br: dict[str, Any]) -> dict[str, Any]:
    """为 graph.json 支流生成轻量情报索引（含每信源前 3 条快览，供 L1/L2 缩放与悬浮窗秒开）。"""
    items, md_paths = _load_branch_intel_items(ml_dir, br)
    active = [it for it in items if it.get("status") != "archived"]

    src_map: dict[str, dict[str, Any]] = {}
    # 1. 先注册用户在支流上显式配置的「重点关注信源」（即便 0 条情报也显示为 L2 信源聚落入口）
    for raw_s in (br.get("sources") or []):
        s = str(raw_s or "").strip()
        if not s:
            continue
        plat, chat_name, clean, sk = _canonical_source_tuple("", s, s)
        src_map[sk] = {
            "sourceKey": sk,
            "sourceName": clean,
            "chatName": chat_name,
            "platform": plat,
            "configured": True,
            "total": 0,
            "unread": 0,
            "latestDate": "",
            "latestTitle": "",
            "preview": [],
        }

    # 2. 汇入冷存归档情报条目（含跨群发现的新信源）
    unread_total = 0
    latest_date = ""
    for it in active:
        sk = str(it.get("sourceKey") or "")
        if not sk:
            _, _, _, sk = _canonical_source_tuple(str(it.get("platform") or ""), str(it.get("chatName") or ""), str(it.get("sourceName") or ""))
        ent = src_map.get(sk)
        if ent is None:
            plat, chat_name, clean, sk = _canonical_source_tuple(str(it.get("platform") or ""), str(it.get("chatName") or ""), str(it.get("sourceName") or ""))
            ent = {
                "sourceKey": sk,
                "sourceName": clean,
                "chatName": chat_name,
                "platform": plat,
                "configured": False,
                "total": 0,
                "unread": 0,
                "latestDate": "",
                "latestTitle": "",
                "preview": [],
            }
            src_map[sk] = ent
        ent["total"] += 1
        if it.get("status") == "unread":
            ent["unread"] += 1
            unread_total += 1
        d = str(it.get("date") or "")
        if d > ent["latestDate"]:
            ent["latestDate"] = d
        if d > latest_date:
            latest_date = d
        if not ent["latestTitle"]:
            ent["latestTitle"] = str(it.get("title") or "")
        if len(ent["preview"]) < 3:
            ent["preview"].append({
                "id": it.get("id", ""),
                "date": d,
                "time": it.get("time", ""),
                "tag": it.get("tag", "进展"),
                "title": it.get("title", ""),
                "summary": str(it.get("summary") or "")[:140],
                "whyRelevant": str(it.get("whyRelevant") or "")[:140],
                "relevance": int(it.get("relevance") or 4),
                "speaker": it.get("speaker", ""),
                "status": it.get("status", "unread"),
                "promotedNodeId": it.get("promotedNodeId", ""),
            })

    sources_list = sorted(
        src_map.values(),
        key=lambda x: (0 if x.get("unread", 0) > 0 else 1, 0 if x.get("configured") else 1, -int(x.get("total") or 0), x.get("sourceName") or ""),
    )
    return {
        "total": len(active),
        "unread": unread_total,
        "sourceCount": len(sources_list),
        "latestDate": latest_date,
        "latestRelPath": md_paths[0] if md_paths else "",
        "sources": sources_list,
    }


def add_intel_item(mid: str, bid: str, item_payload: dict[str, Any]) -> tuple[dict[str, Any] | None, bool, dict[str, Any] | None]:
    """向指定支流的冷存情报水系写入一条定制简报要点（按 dedupKey 去重，绝不污染任务进度）。"""
    with _LOCK:
        d = _find_mainline_dir(mid)
        if not d:
            return (None, False, None)
        ml = json.loads((d / "graph.json").read_text(encoding="utf-8"))
        branches = ml.get("branches") or []
        br = next((b for b in branches if str(b.get("id") or "") == bid), None)
        if not br and branches:
            br = branches[0]
        if not br:
            br = _normalize_branch({"title": "默认支流"})
            branches.append(br)
            ml["branches"] = branches

        item = _normalize_intel_item(item_payload, str(br.get("id") or ""))
        ym = item["ym"]
        bdir = _intel_branch_dir(d, br, create=True)
        mf = bdir / f"{ym}.json"
        existing: list[dict[str, Any]] = []
        if mf.is_file():
            try:
                raw_m = json.loads(mf.read_text(encoding="utf-8"))
                existing = list(raw_m.get("items") or []) if isinstance(raw_m, dict) else []
            except Exception:
                existing = []

        for ex in existing:
            if ex.get("dedupKey") and ex.get("dedupKey") == item["dedupKey"]:
                return (_recompute_progress(ml, sync_todos=True, ml_dir=d), False, ex)

        existing.insert(0, item)
        _save_intel_month_file(d, str(ml.get("title") or ""), br, ym, existing)
        saved_ml = _save_mainline_dir(ml, d)
        return (saved_ml, True, item)


def get_intel_tree(mid: str, bid: str = "", source_key: str = "", include_archived: bool = False) -> dict[str, Any]:
    """按地图层级返回完整情报树：L2 信源聚落 → L3 周期简报(周) → L4 单日要点 → L5 原文溯源。"""
    with _LOCK:
        d = _find_mainline_dir(mid)
        if not d:
            return {"ok": False, "error": "主线不存在"}
        ml = json.loads((d / "graph.json").read_text(encoding="utf-8"))
        branches = ml.get("branches") or []
        target_brs = [b for b in branches if (not bid or str(b.get("id") or "") == bid)]
        if not target_brs:
            return {"ok": False, "error": "支流不存在"}

        out_branches: list[dict[str, Any]] = []
        for br in target_brs:
            items, md_paths = _load_branch_intel_items(d, br)
            if not include_archived:
                items = [it for it in items if it.get("status") != "archived"]
            if source_key:
                items = [it for it in items if str(it.get("sourceKey") or "") == source_key]

            # L2 信源聚落映射（保留已配置的关注群，哪怕暂为 0 条）
            src_groups: dict[str, dict[str, Any]] = {}
            for raw_s in (br.get("sources") or []):
                s = str(raw_s or "").strip()
                if not s:
                    continue
                plat, chat_name, clean, sk = _canonical_source_tuple("", s, s)
                if source_key and sk != source_key:
                    continue
                src_groups[sk] = {
                    "sourceKey": sk,
                    "sourceName": clean,
                    "chatName": chat_name,
                    "platform": plat,
                    "configured": True,
                    "items": [],
                }

            for it in items:
                sk = str(it.get("sourceKey") or "")
                if sk not in src_groups:
                    src_groups[sk] = {
                        "sourceKey": sk,
                        "sourceName": str(it.get("sourceName") or sk),
                        "chatName": str(it.get("chatName") or it.get("sourceName") or sk),
                        "platform": str(it.get("platform") or "wechat"),
                        "configured": False,
                        "items": [],
                    }
                src_groups[sk]["items"].append(it)

            built_sources: list[dict[str, Any]] = []
            for sk, sg in src_groups.items():
                sitems = sg["items"]
                # L3 周期（按 ISO 周聚合成周期简报节点）
                wk_map: dict[str, dict[str, Any]] = {}
                for it in sitems:
                    wk_k = str(it.get("weekKey") or it.get("date") or "recent")
                    wk_l = str(it.get("weekLabel") or wk_k)
                    if wk_k not in wk_map:
                        wk_map[wk_k] = {
                            "periodKey": wk_k,
                            "periodLabel": wk_l,
                            "latestDate": str(it.get("date") or ""),
                            "total": 0,
                            "unread": 0,
                            "tagCounts": {},
                            "daysMap": {},
                        }
                    p = wk_map[wk_k]
                    p["total"] += 1
                    if it.get("status") == "unread":
                        p["unread"] += 1
                    if str(it.get("date") or "") > p["latestDate"]:
                        p["latestDate"] = str(it.get("date") or "")
                    tg = str(it.get("tag") or "进展")
                    p["tagCounts"][tg] = p["tagCounts"].get(tg, 0) + 1
                    day_k = str(it.get("date") or "未知日期")
                    p["daysMap"].setdefault(day_k, []).append(it)

                periods: list[dict[str, Any]] = []
                for p in sorted(wk_map.values(), key=lambda x: (x["latestDate"], x["periodKey"]), reverse=True):
                    tag_bits = [f"{cnt}{tg}" for tg, cnt in sorted(p["tagCounts"].items(), key=lambda kv: -kv[1])[:3]]
                    days_list = [
                        {"date": dk, "items": d_items}
                        for dk, d_items in sorted(p["daysMap"].items(), key=lambda kv: kv[0], reverse=True)
                    ]
                    periods.append({
                        "periodKey": p["periodKey"],
                        "periodLabel": p["periodLabel"],
                        "latestDate": p["latestDate"],
                        "total": p["total"],
                        "unread": p["unread"],
                        "summary": " · ".join(tag_bits) if tag_bits else f"{p['total']}条记录",
                        "days": days_list,
                    })

                built_sources.append({
                    "sourceKey": sk,
                    "sourceName": sg["sourceName"],
                    "chatName": sg["chatName"],
                    "platform": sg["platform"],
                    "configured": sg["configured"],
                    "total": len(sitems),
                    "unread": sum(1 for x in sitems if x.get("status") == "unread"),
                    "periods": periods,
                })

            built_sources.sort(key=lambda x: (0 if x["unread"] > 0 else 1, 0 if x["configured"] else 1, -x["total"], x["sourceName"]))
            out_branches.append({
                "branchId": str(br.get("id") or ""),
                "branchTitle": str(br.get("title") or ""),
                "archivePaths": md_paths,
                "sources": built_sources,
            })

        return {
            "ok": True,
            "mainlineId": mid,
            "mainlineTitle": str(ml.get("title") or ""),
            "branches": out_branches,
        }


def update_intel_status(
    mid: str,
    bid: str,
    intel_id: str = "",
    source_key: str = "",
    status: str = "read",
) -> dict[str, Any] | None:
    """更新单条情报或整个信源聚落的状态（read / unread / archived / delete）。"""
    with _LOCK:
        d = _find_mainline_dir(mid)
        if not d:
            return None
        ml = json.loads((d / "graph.json").read_text(encoding="utf-8"))
        br = next((b for b in (ml.get("branches") or []) if str(b.get("id") or "") == bid), None)
        if not br:
            return None

        bdir = _intel_branch_dir(d, br, create=False)
        if not bdir.is_dir():
            return _recompute_progress(ml, sync_todos=True, ml_dir=d)

        changed_any = False
        for jf in sorted(bdir.glob("*.json")):
            try:
                raw_m = json.loads(jf.read_text(encoding="utf-8"))
                items = list(raw_m.get("items") or []) if isinstance(raw_m, dict) else []
            except Exception:
                continue
            ym = jf.stem
            new_items: list[dict[str, Any]] = []
            changed_file = False
            for it in items:
                hit = (intel_id and str(it.get("id") or "") == intel_id) or (
                    (not intel_id) and source_key and str(it.get("sourceKey") or "") == source_key
                )
                if hit:
                    if status == "delete":
                        changed_file = True
                        continue
                    elif status in ("read", "unread", "archived", "promoted"):
                        if it.get("status") != status:
                            if status == "read" and it.get("status") == "promoted":
                                pass
                            else:
                                it["status"] = status
                                changed_file = True
                new_items.append(it)
            if changed_file:
                changed_any = True
                _save_intel_month_file(d, str(ml.get("title") or ""), br, ym, new_items)

        if changed_any:
            return _save_mainline_dir(ml, d)
        return _recompute_progress(ml, sync_todos=True, ml_dir=d)


def promote_intel_to_node(
    mid: str,
    bid: str,
    intel_id: str,
    add_to_quadrant: bool = False,
    quad_list: str = "紧急重要",
) -> dict[str, Any]:
    """将 L4 情报要点显式转化为执行轨任务节点（唯一跨越情报轨→执行轨的正式入口）。"""
    with _LOCK:
        d = _find_mainline_dir(mid)
        if not d:
            return {"ok": False, "error": "主线不存在"}
        ml = json.loads((d / "graph.json").read_text(encoding="utf-8"))
        br = next((b for b in (ml.get("branches") or []) if str(b.get("id") or "") == bid), None)
        if not br:
            return {"ok": False, "error": "支流不存在"}

        bdir = _intel_branch_dir(d, br, create=False)
        target_item: dict[str, Any] | None = None
        target_ym = ""
        target_items: list[dict[str, Any]] = []
        if bdir.is_dir():
            for jf in sorted(bdir.glob("*.json"), reverse=True):
                try:
                    raw_m = json.loads(jf.read_text(encoding="utf-8"))
                    arr = list(raw_m.get("items") or []) if isinstance(raw_m, dict) else []
                except Exception:
                    continue
                for it in arr:
                    if str(it.get("id") or "") == intel_id:
                        target_item = it
                        target_ym = jf.stem
                        target_items = arr
                        break
                if target_item:
                    break
        if not target_item:
            return {"ok": False, "error": "未找到对应情报条目"}

        todo_id = ""
        node_kind = "radar"
        if add_to_quadrant:
            try:
                from vault import todo_md
                created = todo_md.add_item(
                    quad_list or "紧急重要",
                    str(target_item.get("title") or "主线情报行动项"),
                    source=f"主线「{ml.get('title','')}」· {target_item.get('sourceName','')}",
                    detail=str(target_item.get("summary") or ""),
                )
                if isinstance(created, dict) and created.get("id"):
                    todo_id = str(created["id"])
                    node_kind = "todo"
            except Exception:
                pass

        plat_cn = "QQ" if target_item.get("platform") == "qq" else "微信"
        new_nd = _normalize_node({
            "kind": node_kind,
            "title": str(target_item.get("title") or "转化任务"),
            "snippet": str(target_item.get("summary") or ""),
            "sourceLabel": f"{plat_cn}·{target_item.get('sourceName') or '情报'}",
            "platform": str(target_item.get("platform") or ""),
            "chatName": str(target_item.get("chatName") or ""),
            "todoId": todo_id,
            "status": "pending",
            "time": str(target_item.get("date") or _today_str()),
            "dedupKey": f"prom_{intel_id}",
        })
        nodes = br.setdefault("nodes", [])
        if not any(n.get("dedupKey") == new_nd["dedupKey"] for n in nodes):
            nodes.insert(0, new_nd)
        else:
            existing_nd = next(n for n in nodes if n.get("dedupKey") == new_nd["dedupKey"])
            new_nd = existing_nd

        target_item["status"] = "promoted"
        target_item["promotedNodeId"] = new_nd["id"]
        _save_intel_month_file(d, str(ml.get("title") or ""), br, target_ym, target_items)
        saved_ml = _save_mainline_dir(ml, d)
        return {"ok": True, "mainline": saved_ml, "node": new_nd, "todoId": todo_id}


# ==================== 主线语义检索画像（radarProfile）+ 单会话水位线（radar_state.json） ====================
_DEFAULT_RESEARCH_SIGNALS = [
    "github.com", "arxiv", "论文", "开源", "架构方案", "实测", "踩坑", "基准测试", "源码", "协议", "插件", "sdk",
]


def _normalize_radar_profile(raw: Any) -> dict[str, Any]:
    d = raw if isinstance(raw, dict) else {}
    strong = _normalize_str_list(d.get("strongAnchors"))[:32]
    weak = _normalize_str_list(d.get("weakSignals"))[:40]
    res_sig = _normalize_str_list(d.get("researchSignals"))[:24] or list(_DEFAULT_RESEARCH_SIGNALS)
    neg = _normalize_str_list(d.get("negativeTerms"))[:32]
    try:
        lb = int(d.get("lookbackDays") if d.get("lookbackDays") is not None else 180)
    except Exception:
        lb = 180
    if lb < 0:
        lb = 0  # 0 表示不限天数（全史）
    elif lb > 3650:
        lb = 3650
    return {
        "strongAnchors": strong,
        "weakSignals": weak,
        "researchSignals": res_sig,
        "negativeTerms": neg,
        "lookbackDays": lb,
        "autoGenerated": bool(d.get("autoGenerated", False)),
        "updatedAt": str(d.get("updatedAt") or ""),
    }


def compute_branch_sig(ml: dict[str, Any]) -> str:
    """计算主线支流与检索画像指纹，用于判断新增支流/改动画像后是否需要针对新支流补扫历史。"""
    rp = _normalize_radar_profile(ml.get("radarProfile") or {})
    sig_obj = {
        "branches": [
            {
                "id": str(b.get("id") or ""),
                "title": str(b.get("title") or ""),
                "keywords": sorted(_normalize_str_list(b.get("keywords"))),
            }
            for b in (ml.get("branches") or [])
            if isinstance(b, dict)
        ],
        "strong": sorted(rp["strongAnchors"]),
        "weak": sorted(rp["weakSignals"]),
    }
    return hashlib.md5(json.dumps(sig_obj, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()[:12]


def load_radar_state(mid: str) -> dict[str, Any]:
    with _LOCK:
        d = _find_mainline_dir(mid)
        if not d:
            return {"sessions": {}, "lastRunAt": "", "fullBackfillDone": False}
        sf = d / "radar_state.json"
        if not sf.is_file():
            return {"sessions": {}, "lastRunAt": "", "fullBackfillDone": False}
        try:
            data = json.loads(sf.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                data.setdefault("sessions", {})
                return data
        except Exception:
            pass
        return {"sessions": {}, "lastRunAt": "", "fullBackfillDone": False}


def save_radar_state(mid: str, state: dict[str, Any]) -> bool:
    with _LOCK:
        d = _find_mainline_dir(mid)
        if not d:
            return False
        state["updatedAt"] = _now_str()
        sf = d / "radar_state.json"
        tmp = d / f".radar_state.{uuid.uuid4().hex[:6]}.tmp"
        try:
            tmp.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
            tmp.replace(sf)
            return True
        except Exception:
            try:
                if tmp.exists():
                    tmp.unlink()
            except Exception:
                pass
            return False


def mark_session_scanned(
    mid: str,
    session_key: str,
    last_ts: int,
    branch_sig: str,
    title: str = "",
    priority: str = "P2",
    hits_added: int = 0,
) -> None:
    """每扫完一个会话立即原子落盘水位线（天然支持断点续扫，且后续新群因无水位线自动触发单群全扫）。"""
    with _LOCK:
        st = load_radar_state(mid)
        sess = st.setdefault("sessions", {})
        prev = sess.get(session_key) if isinstance(sess.get(session_key), dict) else {}
        prev_ts = int(prev.get("lastScannedTs") or 0)
        eff_ts = max(prev_ts, int(last_ts or 0), int(dt.datetime.now().timestamp()) if last_ts <= 0 else 0)
        sess[session_key] = {
            "lastScannedTs": eff_ts,
            "branchSig": branch_sig,
            "title": title or prev.get("title", ""),
            "priority": priority,
            "hitsAdded": int(prev.get("hitsAdded") or 0) + int(hits_added or 0),
            "scannedAt": _now_str(),
        }
        st["lastRunAt"] = _now_str()
        save_radar_state(mid, st)


def update_radar_profile(mid: str, patch: dict[str, Any], mode: str = "replace") -> dict[str, Any] | None:
    """更新或合并主线的语义检索画像（radarProfile）。"""
    with _LOCK:
        d = _find_mainline_dir(mid)
        if not d:
            return None
        ml = json.loads((d / "graph.json").read_text(encoding="utf-8"))
        cur = _normalize_radar_profile(ml.get("radarProfile") or {})
        if mode == "merge":
            for k in ("strongAnchors", "weakSignals", "researchSignals", "negativeTerms"):
                if k in patch:
                    cur[k] = _normalize_str_list(list(cur.get(k) or []) + _normalize_str_list(patch.get(k)))
            for rem_k, target_k in (
                ("removeStrongAnchors", "strongAnchors"),
                ("removeWeakSignals", "weakSignals"),
                ("removeNegativeTerms", "negativeTerms"),
            ):
                if rem_k in patch:
                    rems = {x.lower() for x in _normalize_str_list(patch.get(rem_k))}
                    cur[target_k] = [x for x in (cur.get(target_k) or []) if x.lower() not in rems]
            if "lookbackDays" in patch and patch["lookbackDays"] is not None:
                cur["lookbackDays"] = patch["lookbackDays"]
        else:
            for k in ("strongAnchors", "weakSignals", "researchSignals", "negativeTerms", "lookbackDays", "autoGenerated"):
                if k in patch:
                    cur[k] = patch[k]
        cur["updatedAt"] = _now_str()
        ml["radarProfile"] = _normalize_radar_profile(cur)
        return _save_mainline_dir(ml, d)


def _resolve_branch_id(ml: dict[str, Any], bid: str = "", btitle: str = "") -> str:
    branches = ml.get("branches") or []
    if bid:
        hit = next((b for b in branches if str(b.get("id") or "") == bid), None)
        if hit:
            return str(hit["id"])
    if btitle:
        bt = btitle.strip().lower()
        hit = next((b for b in branches if str(b.get("title") or "").strip().lower() == bt), None)
        if hit:
            return str(hit["id"])
        hit = next((b for b in branches if bt in str(b.get("title") or "").strip().lower()), None)
        if hit:
            return str(hit["id"])
    return str(branches[0]["id"]) if branches else ""


def apply_copilot_actions(mid: str, actions: list[dict[str, Any]]) -> dict[str, Any]:
    """原子执行「主线 AI 副驾驶」提案卡中的所有结构化变更动作，并返回执行明细与是否需要触发雷达队列。"""
    with _LOCK:
        ml = get_mainline(mid)
        if not ml:
            return {"ok": False, "error": "主线不存在"}
        logs: list[str] = []
        radar_req: dict[str, Any] | None = None

        for act in (actions or []):
            if not isinstance(act, dict):
                continue
            kind = str(act.get("action") or "").strip()
            if kind == "update_mainline":
                patch: dict[str, Any] = {"id": mid}
                for f in ("title", "vision", "deadline", "status"):
                    if f in act and act[f] is not None:
                        patch[f] = act[f]
                ml = save_mainline(patch)
                logs.append(f"已更新主线目标「{ml.get('title')}」")

            elif kind == "upsert_branch":
                bid = _resolve_branch_id(ml, str(act.get("branchId") or act.get("id") or ""), str(act.get("matchTitle") or ""))
                # 若明确是新建支流（无 id 且未命中同名），不覆盖已有支流
                if not act.get("branchId") and not act.get("id") and not act.get("matchTitle"):
                    bt_check = str(act.get("title") or "").strip().lower()
                    exact = next((b for b in (ml.get("branches") or []) if str(b.get("title") or "").strip().lower() == bt_check), None)
                    bid = str(exact["id"]) if exact else ""
                br_p: dict[str, Any] = {}
                if bid:
                    br_p["id"] = bid
                for f in ("title", "owner", "status", "keywords", "sources", "weight"):
                    if f in act and act[f] is not None:
                        br_p[f] = act[f]
                updated = upsert_branch(mid, br_p)
                if updated:
                    ml = updated
                    logs.append(f"{'更新' if bid else '新增'}支流「{br_p.get('title') or bid}」")

            elif kind == "delete_branch":
                bid = _resolve_branch_id(ml, str(act.get("branchId") or ""), str(act.get("branchTitle") or act.get("title") or ""))
                if bid:
                    updated = delete_branch(mid, bid)
                    if updated:
                        ml = updated
                        logs.append(f"已移除支流 {act.get('branchTitle') or bid}")

            elif kind == "add_node":
                bid = _resolve_branch_id(ml, str(act.get("branchId") or ""), str(act.get("branchTitle") or ""))
                title = str(act.get("title") or "").strip()
                if title:
                    todo_id = ""
                    nd_kind = str(act.get("kind") or "manual")
                    if act.get("addToQuadrant"):
                        try:
                            from vault import todo_md
                            created = todo_md.add_item(
                                str(act.get("quadList") or "重要紧急"),
                                title,
                                source=f"主线「{ml.get('title', '')}」",
                                detail=str(act.get("snippet") or ""),
                            )
                            if isinstance(created, dict) and created.get("id"):
                                todo_id = str(created["id"])
                                nd_kind = "todo"
                        except Exception:
                            pass
                    updated, added = add_node(mid, bid, {
                        "kind": nd_kind,
                        "title": title,
                        "snippet": str(act.get("snippet") or ""),
                        "sourceLabel": str(act.get("sourceLabel") or "主线副驾驶"),
                        "todoId": todo_id,
                        "status": "pending",
                    })
                    if updated:
                        ml = updated
                        logs.append(f"{'已添加' if added else '已存在'}进度节点「{title}」")

            elif kind == "update_radar_profile":
                mode = str(act.get("mode") or "merge")
                updated = update_radar_profile(mid, act, mode=mode)
                if updated:
                    ml = updated
                    logs.append("已校准主线雷达语义检索画像")

            elif kind == "add_linked_chat":
                cname = str(act.get("chatName") or act.get("title") or "").strip()
                plat = str(act.get("platform") or ("qq" if cname.startswith("[QQ]") else "wechat"))
                if cname:
                    meta = dict(ml.get("meta") or {})
                    lchats = list(meta.get("linkedChats") or [])
                    clean_c = re.sub(r"^\[QQ\]\s*", "", cname).strip()
                    if not any(str(c.get("chatName") or "") == cname or str(c.get("title") or "") == clean_c for c in lchats if isinstance(c, dict)):
                        lchats.append({"chatName": cname, "title": clean_c, "platform": plat})
                        meta["linkedChats"] = lchats
                        ml = save_mainline({"id": mid, "meta": meta})
                    if act.get("branchId") or act.get("branchTitle"):
                        bid = _resolve_branch_id(ml, str(act.get("branchId") or ""), str(act.get("branchTitle") or ""))
                        br = next((b for b in (ml.get("branches") or []) if b.get("id") == bid), None)
                        if br:
                            srcs = list(br.get("sources") or [])
                            if cname not in srcs and clean_c not in srcs:
                                srcs.append(cname)
                                updated = upsert_branch(mid, {"id": bid, "sources": srcs})
                                if updated:
                                    ml = updated
                    logs.append(f"已挂载重点关注信源「{clean_c}」")

            elif kind == "promote_intel":
                iid = str(act.get("intelId") or "").strip()
                bid = _resolve_branch_id(ml, str(act.get("branchId") or ""), str(act.get("branchTitle") or ""))
                if iid and bid:
                    res = promote_intel_to_node(
                        mid,
                        bid,
                        iid,
                        add_to_quadrant=bool(act.get("addToQuadrant", False)),
                        quad_list=str(act.get("quadList") or "重要紧急"),
                    )
                    if res.get("ok") and res.get("mainline"):
                        ml = res["mainline"]
                        logs.append(f"已将情报转化为执行任务「{(res.get('node') or {}).get('title', iid)}」")

            elif kind == "trigger_radar":
                rm_raw = str(act.get("mode") or "").lower()
                rmode = rm_raw if rm_raw in ("full", "bootstrap", "incremental") else "incremental"
                lb = act.get("lookbackDays")
                radar_req = {"mainlineId": mid, "mode": rmode, "lookbackDays": lb}
                logs.append({"full": "已排入全库历史回溯队列", "bootstrap": "已排入直属群反向建档队列"}.get(rmode, "已排入增量目标雷达队列"))

        return {
            "ok": True,
            "mainline": ml,
            "mainlines": list_mainlines(),
            "logs": logs,
            "triggerRadar": radar_req,
        }
