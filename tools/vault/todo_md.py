#!/usr/bin/env python3
"""
Bidirectional Markdown Todo Engine (Obsidian Vault SSOT).
Single Source of Truth: vaults/四象限工作台/00_总控台/四象限待办.md
Cache mirror (rebuildable): vaults/四象限工作台/.data/todos.json

Supports full two-way sync:
  - Workbench -> Markdown: add, complete, reopen/undo, move, rename/edit, note,
    due, cleardue, weekly, abandon/drop, delete (atomic write).
  - Obsidian -> Workbench: ticking `- [x]`, un-ticking `- [ ]`, editing text/body,
    moving lines between quadrant headers, or typing brand-new `- [ ]` lines
    without `<!-- id:... -->` (auto-assigns UUID and normalizes cleanly).
"""

from __future__ import annotations

import base64
import datetime as dt
import json
import os
import re
import threading
import uuid
from pathlib import Path
from typing import Any

import qw_common
from .writer import atomic_write_text

LIST_NAMES = [
    "重要紧急",
    "重要不紧急",
    "紧急不重要",
    "不重要不紧急",
    "灵感池",
]

LIST_ICONS = {
    "重要紧急": "🔴",
    "重要不紧急": "🟠",
    "紧急不重要": "🟡",
    "不重要不紧急": "⚪",
    "灵感池": "💡",
}

_LOCK = threading.RLock()

_TASK_LINE_RE = re.compile(r"^- \[([ xX])\]\s+(.*)$")
_ID_COMMENT_RE = re.compile(r"\s*<!--\s*id:([A-Za-z0-9_-]+)\s*-->\s*")
_DUE_RE = re.compile(r"\s*(?:·\s*截止\s*`(\d{4}-\d{2}-\d{2})`|📅\s*(\d{4}-\d{2}-\d{2}))")
_WEEKLY_RE = re.compile(r"\s*(?:·\s*)?🔁\s*每周\s*(\d{1,2}:\d{2})")
_DONE_LIST_PREFIX_RE = re.compile(r"^\[([^\]]+)\]\s*")
_DONE_DATE_SUFFIX_RE = re.compile(r"\s*·\s*`(\d{4}-\d{2}-\d{2})`\s*$")
_INDENT_LINE_RE = re.compile(r"^(?:  |\t)-\s?(.*)$")


def _now_local() -> dt.datetime:
    return dt.datetime.now().astimezone()


def _now_iso() -> str:
    return _now_local().isoformat(timespec="seconds")


def _today_str() -> str:
    return _now_local().strftime("%Y-%m-%d")


def todo_md_path() -> Path:
    return qw_common.vault_root() / "00_总控台" / "四象限待办.md"


def legacy_snapshot_path() -> Path:
    return qw_common.vault_root() / "00_总控台" / "00_四象限待办快照.md"


def cache_json_path() -> Path:
    return qw_common.vault_root() / ".data" / "todos.json"


def _make_due_iso(ymd: str, hour: int = 9, minute: int = 0) -> str | None:
    s = str(ymd or "").strip()
    if not s or s.lower() == "none":
        return None
    try:
        d = dt.date.fromisoformat(s[:10])
    except ValueError:
        return None
    tz = _now_local().tzinfo
    return dt.datetime(d.year, d.month, d.day, hour, minute, 0, tzinfo=tz).isoformat(timespec="seconds")


def _load_cache_meta_by_id() -> dict[str, dict[str, Any]]:
    p = cache_json_path()
    if not p.is_file():
        return {}
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        return {
            str(it.get("id")): it
            for it in (data.get("items") or [])
            if isinstance(it, dict) and it.get("id")
        }
    except Exception:
        return {}


def _detect_section(heading_line: str) -> str | None:
    s = heading_line.strip()
    if not s.startswith("##"):
        return None
    # 按名称长度降序匹配，防止「重要不紧急」错误命中「不重要不紧急」
    for lname in sorted(LIST_NAMES, key=len, reverse=True):
        if lname in s:
            return lname
    if "已完成" in s or "放弃" in s or "归档" in s or "✅" in s:
        return "__DONE__"
    return None


def _parse_task_line(
    checked: bool,
    rest: str,
    section: str,
    cache_by_id: dict[str, dict[str, Any]],
) -> tuple[dict[str, Any], bool]:
    """Parse one `- [ ]` / `- [x]` line. Returns (item_dict, needs_rewrite)."""
    needs_rewrite = False
    raw = rest.rstrip()

    # 1. Extract hidden id anchor
    item_id = ""
    m_id = _ID_COMMENT_RE.search(raw)
    if m_id:
        item_id = m_id.group(1).strip()
        raw = _ID_COMMENT_RE.sub("", raw).strip()
    else:
        item_id = str(uuid.uuid4())
        needs_rewrite = True

    cached = cache_by_id.get(item_id, {})

    # 2. Extract weekly & due metadata
    weekly = None
    m_wk = _WEEKLY_RE.search(raw)
    if m_wk:
        hm = m_wk.group(1).split(":")
        weekly = f"{int(hm[0]):02d}:{int(hm[1]):02d}"
        raw = _WEEKLY_RE.sub("", raw).strip()

    due_iso = None
    m_due = _DUE_RE.search(raw)
    if m_due:
        ymd = m_due.group(1) or m_due.group(2)
        hour, minute = (9, 0)
        if weekly:
            hm = weekly.split(":")
            hour, minute = int(hm[0]), int(hm[1])
        elif cached.get("due") and str(cached["due"]).startswith(ymd):
            due_iso = str(cached["due"])
        if not due_iso:
            due_iso = _make_due_iso(ymd, hour, minute)
        raw = _DUE_RE.sub("", raw).strip()

    # 3. Handle done-section prefix `[象限名]` and done date suffix `· \`YYYY-MM-DD\``
    inferred_list = section if section in LIST_NAMES else str(cached.get("list") or LIST_NAMES[0])
    done_date_ymd = ""
    if section == "__DONE__":
        m_pre = _DONE_LIST_PREFIX_RE.match(raw)
        if m_pre:
            cand_list = m_pre.group(1).strip()
            if cand_list in LIST_NAMES:
                inferred_list = cand_list
            raw = raw[m_pre.end() :].strip()
        m_dd = _DONE_DATE_SUFFIX_RE.search(raw)
        if m_dd:
            done_date_ymd = m_dd.group(1).strip()
            raw = _DONE_DATE_SUFFIX_RE.sub("", raw).strip()

    # Determine completion state & whether user toggled checkbox in Obsidian
    completed = bool(checked)
    if section in LIST_NAMES and completed:
        # User ticked `- [x]` inside an active quadrant in Obsidian!
        needs_rewrite = True
    elif section == "__DONE__" and not completed:
        # User un-ticked `- [ ]` inside the Done section in Obsidian!
        needs_rewrite = True

    done_at = None
    if completed:
        if cached.get("completed") and cached.get("doneAt"):
            done_at = str(cached["doneAt"])
        elif done_date_ymd:
            done_at = _make_due_iso(done_date_ymd, 12, 0) or _now_iso()
        else:
            done_at = _now_iso()

    item = {
        "id": item_id,
        "list": inferred_list if inferred_list in LIST_NAMES else LIST_NAMES[0],
        "name": raw.strip() or "未命名待办",
        "body": "",
        "due": due_iso,
        "priority": int(cached.get("priority") or 0),
        "weekly": weekly,
        "completed": completed,
        "createdAt": str(cached.get("createdAt") or _now_iso()),
        "doneAt": done_at,
    }
    return item, needs_rewrite


def render_todo_markdown(store: dict[str, Any]) -> str:
    items = store.get("items") or []
    lines = [
        "---",
        "id: quadrant_todos_board",
        "type: todo_board",
        "source: vault_ssot",
        f"updated: {_now_iso()}",
        "---",
        "",
        "# 📋 四象限待办（双向唯一真实源）",
        "",
        "> [!tip] 本文件与 **macOS 四象限桌面看板** 实时双向同步：",
        "> - 在 Obsidian 中直接勾选 `- [x]`、取消勾选 `- [ ]`、修改标题或新增 `- [ ] 新待办`，工作台会在 3 秒内自动同步。",
        "> - 请勿手动删改行尾的 `<!-- id:... -->` 锚点（新增条目可不写，系统会自动补全）。",
        "",
    ]

    for lname in LIST_NAMES:
        icon = LIST_ICONS.get(lname, "")
        active = [it for it in items if not it.get("completed") and it.get("list") == lname]
        active.sort(key=lambda x: str(x.get("createdAt") or ""))
        lines.append(f"## {icon} {lname}（{len(active)}）")
        lines.append("")
        if not active:
            lines.append("- （暂无）")
        else:
            for it in active:
                due = f" · 截止 `{str(it['due'])[:10]}`" if it.get("due") else ""
                wk = f" · 🔁 每周 {it['weekly']}" if it.get("weekly") else ""
                lines.append(f"- [ ] {it['name']}{due}{wk}  <!-- id:{it['id']} -->")
                body = str(it.get("body") or "").rstrip()
                if body:
                    for bline in body.splitlines():
                        lines.append(f"  - {bline}" if bline else "  -")
        lines.append("")

    cutoff = _now_local() - dt.timedelta(days=30)
    recent_done = []
    for it in items:
        if not it.get("completed"):
            continue
        done_at = it.get("doneAt")
        if done_at:
            try:
                dat = dt.datetime.fromisoformat(str(done_at))
                if dat.tzinfo is None:
                    dat = dat.replace(tzinfo=_now_local().tzinfo)
                if dat < cutoff:
                    continue
            except ValueError:
                pass
        recent_done.append(it)
    recent_done.sort(key=lambda x: str(x.get("doneAt") or ""), reverse=True)

    lines.append(f"## ✅ 最近 30 天已完成 / 放弃（{len(recent_done)}）")
    lines.append("")
    if not recent_done:
        lines.append("- （暂无）")
    else:
        for it in recent_done:
            dstr = str(it.get("doneAt") or "")[:10]
            dpart = f" · `{dstr}`" if dstr else ""
            lname = it.get("list") or LIST_NAMES[0]
            lines.append(f"- [x] [{lname}] {it['name']}{dpart}  <!-- id:{it['id']} -->")
            body = str(it.get("body") or "").rstrip()
            if body:
                for bline in body.splitlines():
                    lines.append(f"  - {bline}" if bline else "  -")
    lines.append("")
    return "\n".join(lines)


def _write_legacy_pointer() -> None:
    snap = legacy_snapshot_path()
    pointer = (
        "---\n"
        "type: todo_redirect\n"
        f"updated: {_today_str()}\n"
        "---\n\n"
        "# 📋 四象限待办已升级为双向唯一真实源\n\n"
        "> [!important] 请直接打开并编辑 **[[四象限待办]]**（`00_总控台/四象限待办.md`）。\n"
        "> 在 `[[四象限待办]]` 中勾选 `- [x]`、修改内容或新增待办，都会在 3 秒内自动同步到四象限桌面看板。\n"
    )
    try:
        if not snap.is_file() or "todo_redirect" not in snap.read_text(encoding="utf-8", errors="replace"):
            atomic_write_text(snap, pointer)
    except Exception:
        pass


def save_store(store: dict[str, Any]) -> None:
    with _LOCK:
        store["updated"] = _now_iso()
        store["lists"] = list(LIST_NAMES)
        # 1. Write SSOT Markdown first
        md_text = render_todo_markdown(store)
        atomic_write_text(todo_md_path(), md_text)
        # 2. Mirror rebuildable JSON cache
        cpath = cache_json_path()
        cpath.parent.mkdir(parents=True, exist_ok=True)
        atomic_write_text(cpath, json.dumps(store, ensure_ascii=False, indent=2) + "\n")
        # 3. Keep legacy snapshot file as a clean pointer
        _write_legacy_pointer()


def _migrate_from_json_if_needed() -> None:
    md_p = todo_md_path()
    if md_p.is_file():
        return
    cpath = cache_json_path()
    if cpath.is_file():
        try:
            store = json.loads(cpath.read_text(encoding="utf-8"))
            if isinstance(store, dict) and isinstance(store.get("items"), list):
                save_store(store)
                return
        except Exception:
            pass
    save_store(
        {
            "version": 2,
            "account": "Obsidian Vault SSOT (四象限待办.md)",
            "lists": list(LIST_NAMES),
            "items": [],
            "updated": _now_iso(),
        }
    )


def load_store() -> dict[str, Any]:
    """Load todos from 00_总控台/四象限待办.md (SSOT), handling Obsidian manual edits seamlessly."""
    with _LOCK:
        _migrate_from_json_if_needed()
        md_p = todo_md_path()
        raw = md_p.read_text(encoding="utf-8", errors="replace")
        cache_by_id = _load_cache_meta_by_id()

        items: list[dict[str, Any]] = []
        current_section: str | None = None
        current_item: dict[str, Any] | None = None
        body_lines: list[str] = []
        needs_rewrite = False

        def flush_item() -> None:
            nonlocal current_item, body_lines
            if current_item is not None:
                if body_lines:
                    current_item["body"] = "\n".join(body_lines).rstrip()
                items.append(current_item)
                current_item = None
                body_lines = []

        for line in raw.splitlines():
            sec = _detect_section(line)
            if sec is not None:
                flush_item()
                current_section = sec
                continue
            if current_section is None:
                continue

            m_task = _TASK_LINE_RE.match(line)
            if m_task:
                flush_item()
                checked = m_task.group(1).lower() == "x"
                rest = m_task.group(2)
                if rest.strip() in ("（暂无）", "(暂无)"):
                    continue
                item, rw = _parse_task_line(checked, rest, current_section, cache_by_id)
                if rw:
                    needs_rewrite = True
                # Handle weekly recurring item ticked directly in Obsidian!
                if current_section in LIST_NAMES and checked and item.get("weekly") and item.get("due"):
                    done_copy = dict(item)
                    done_copy["id"] = str(uuid.uuid4())
                    done_copy["weekly"] = None
                    done_copy["completed"] = True
                    done_copy["doneAt"] = _now_iso()
                    items.append(done_copy)
                    item["completed"] = False
                    item["doneAt"] = None
                    try:
                        cur_dt = dt.datetime.fromisoformat(str(item["due"]))
                        item["due"] = (cur_dt + dt.timedelta(days=7)).isoformat(timespec="seconds")
                    except ValueError:
                        pass
                    needs_rewrite = True
                current_item = item
                continue

            if current_item is not None:
                m_ind = _INDENT_LINE_RE.match(line)
                if m_ind:
                    body_lines.append(m_ind.group(1))
                    continue

        flush_item()

        # Preserve older (>30d) completed items from cache so they aren't lost
        seen_ids = {it["id"] for it in items}
        cutoff = _now_local() - dt.timedelta(days=30)
        for cid, cit in cache_by_id.items():
            if cid in seen_ids or not cit.get("completed"):
                continue
            done_at = cit.get("doneAt")
            if done_at:
                try:
                    dat = dt.datetime.fromisoformat(str(done_at))
                    if dat.tzinfo is None:
                        dat = dat.replace(tzinfo=_now_local().tzinfo)
                    if dat < cutoff:
                        items.append(cit)
                except ValueError:
                    pass

        store = {
            "version": 2,
            "account": "Obsidian Vault SSOT (四象限待办.md)",
            "lists": list(LIST_NAMES),
            "items": items,
            "updated": _now_iso(),
        }
        if needs_rewrite:
            save_store(store)
        else:
            # Keep rebuildable JSON cache fresh if mtime differs
            cpath = cache_json_path()
            try:
                if not cpath.is_file() or md_p.stat().st_mtime > cpath.stat().st_mtime + 0.05:
                    cpath.parent.mkdir(parents=True, exist_ok=True)
                    atomic_write_text(cpath, json.dumps(store, ensure_ascii=False, indent=2) + "\n")
            except Exception:
                pass
        return store


def get_mtime() -> float:
    _migrate_from_json_if_needed()
    try:
        return float(todo_md_path().stat().st_mtime)
    except OSError:
        return 0.0


def fetch_payload(days: int = 30, since_mtime: float = 0.0) -> dict[str, Any]:
    with _LOCK:
        cur_mtime = get_mtime()
        if since_mtime > 0 and abs(cur_mtime - since_mtime) < 0.0005:
            return {"ok": True, "unchanged": True, "mtime": cur_mtime}

        store = load_store()
        cur_mtime = get_mtime()
        lists_map: dict[str, list[dict[str, Any]]] = {n: [] for n in LIST_NAMES}
        active = [it for it in store.get("items", []) if not it.get("completed")]
        active.sort(key=lambda x: str(x.get("createdAt") or ""))
        for it in active:
            lname = it.get("list")
            if lname in lists_map:
                lists_map[lname].append(
                    {
                        "id": it["id"],
                        "name": it.get("name", ""),
                        "body": it.get("body", ""),
                        "due": it.get("due"),
                        "priority": it.get("priority", 0),
                        "weekly": it.get("weekly"),
                        "createdAt": it.get("createdAt"),
                    }
                )

        cutoff = _now_local() - dt.timedelta(days=max(1, int(days or 30)))
        done_rows = []
        for it in store.get("items", []):
            if not it.get("completed"):
                continue
            done_at = it.get("doneAt")
            if done_at:
                try:
                    dat = dt.datetime.fromisoformat(str(done_at))
                    if dat.tzinfo is None:
                        dat = dat.replace(tzinfo=_now_local().tzinfo)
                    if dat < cutoff:
                        continue
                except ValueError:
                    pass
            done_rows.append(
                {
                    "id": it["id"],
                    "name": it.get("name", ""),
                    "body": it.get("body", ""),
                    "list": it.get("list", ""),
                    "doneAt": done_at,
                }
            )
        done_rows.sort(key=lambda x: str(x.get("doneAt") or ""), reverse=True)

        return {
            "ok": True,
            "unchanged": False,
            "updated": store.get("updated") or _now_iso(),
            "mtime": cur_mtime,
            "file": str(todo_md_path()),
            "lists": lists_map,
            "done": done_rows,
            "missing": [],
        }


def _maybe_decode_b64(val: str) -> str:
    """Accept plain UTF-8 or base64-encoded UTF-8 gracefully (used by legacy UI callers)."""
    s = str(val or "").strip()
    if not s:
        return ""
    if s in LIST_NAMES:
        return s
    # If it contains any non-ASCII or whitespace, it is definitely plain text
    if any(ord(ch) > 127 or ch.isspace() for ch in s):
        return s
    if len(s) >= 4 and re.fullmatch(r"[A-Za-z0-9+/=_-]+", s):
        padded = s + "=" * (-len(s) % 4)
        for fn in (lambda x: base64.b64decode(x, validate=True), base64.urlsafe_b64decode):
            try:
                dec = fn(padded).decode("utf-8")
                if dec and all(ord(c) >= 9 for c in dec):
                    return dec
            except Exception:
                pass
    return s


def execute_action(cmd: str, args: list[Any] | None = None, payload: dict[str, Any] | None = None) -> dict[str, Any]:
    """Execute any todo mutation via clean JSON or legacy args list, then return fresh board payload."""
    c = str(cmd or "").strip().lower()
    a = [str(x) if x is not None else "" for x in (args or [])]
    p = payload if isinstance(payload, dict) else {}

    with _LOCK:
        store = load_store()
        items = store.setdefault("items", [])

        def _find(item_id: str) -> dict[str, Any] | None:
            for it in items:
                if str(it.get("id")) == str(item_id):
                    return it
            return None

        if c == "add":
            raw_list = str(p.get("list") or (a[0] if len(a) > 0 else "重要紧急"))
            lname = _maybe_decode_b64(raw_list).strip()
            if lname not in LIST_NAMES:
                lname = LIST_NAMES[0]
            raw_title = str(p.get("name") or p.get("title") or (a[1] if len(a) > 1 else ""))
            title = _maybe_decode_b64(raw_title).strip()
            if not title:
                return {"ok": False, "error": "empty-title"}
            raw_due = str(p.get("due") or (a[2] if len(a) > 2 else "")).strip()
            due_iso = _make_due_iso(raw_due) if raw_due and raw_due != "none" else None
            raw_body = str(p.get("body") or (a[3] if len(a) > 3 else ""))
            body_txt = _maybe_decode_b64(raw_body).strip()
            new_id = str(uuid.uuid4())
            items.append(
                {
                    "id": new_id,
                    "list": lname,
                    "name": title,
                    "body": body_txt,
                    "due": due_iso,
                    "priority": 0,
                    "weekly": None,
                    "completed": False,
                    "createdAt": _now_iso(),
                    "doneAt": None,
                }
            )
            save_store(store)
            res = fetch_payload()
            res["id"] = new_id
            return res

        item_id = str(p.get("id") or (a[0] if len(a) > 0 else "")).strip()
        if not item_id:
            return {"ok": False, "error": "missing-id"}
        it = _find(item_id)
        if it is None:
            return {"ok": False, "error": "not-found"}

        if c in ("rename", "edit"):
            title = _maybe_decode_b64(str(p.get("name") or p.get("title") or (a[1] if len(a) > 1 else ""))).strip()
            if not title:
                return {"ok": False, "error": "empty-title"}
            it["name"] = title
        elif c == "note":
            raw_note = _maybe_decode_b64(str(p.get("body") or p.get("note") or (a[1] if len(a) > 1 else ""))).strip()
            if p.get("replace") is True:
                it["body"] = raw_note
            else:
                it["body"] = raw_note
        elif c == "complete":
            if it.get("weekly") and it.get("due") and not it.get("completed"):
                done_copy = dict(it)
                done_copy["id"] = str(uuid.uuid4())
                done_copy["weekly"] = None
                done_copy["completed"] = True
                done_copy["doneAt"] = _now_iso()
                items.append(done_copy)
                try:
                    cur_dt = dt.datetime.fromisoformat(str(it["due"]))
                    it["due"] = (cur_dt + dt.timedelta(days=7)).isoformat(timespec="seconds")
                except ValueError:
                    pass
            else:
                it["completed"] = True
                it["doneAt"] = _now_iso()
        elif c in ("reopen", "undo"):
            it["completed"] = False
            it["doneAt"] = None
        elif c == "move":
            lname = _maybe_decode_b64(str(p.get("list") or p.get("targetList") or (a[1] if len(a) > 1 else ""))).strip()
            if lname not in LIST_NAMES:
                return {"ok": False, "error": "no-list"}
            it["list"] = lname
        elif c == "due":
            val = str(p.get("due") or (a[1] if len(a) > 1 else "")).strip()
            if not val or val == "none":
                it["due"] = None
                it["weekly"] = None
            else:
                it["due"] = _make_due_iso(val, 9, 0)
        elif c == "cleardue":
            it["due"] = None
            it["weekly"] = None
        elif c in ("abandon", "drop"):
            why = _maybe_decode_b64(str(p.get("reason") or (a[1] if len(a) > 1 else ""))).strip()
            old = str(it.get("body") or "")
            entry = f"{_today_str()} 放弃" + (f"：{why}" if why else "")
            it["body"] = (old + "\n" + entry) if old else entry
            it["completed"] = True
            it["doneAt"] = _now_iso()
        elif c == "weekly":
            due_s = str(p.get("due") or (a[1] if len(a) > 1 else "")).strip()
            hm_s = str(p.get("weekly") or (a[2] if len(a) > 2 else "09:00")).strip()
            hm = hm_s.split(":")
            hour = int(hm[0])
            minute = int(hm[1]) if len(hm) > 1 else 0
            it["due"] = _make_due_iso(due_s, hour, minute)
            it["weekly"] = f"{hour:02d}:{minute:02d}"
        elif c == "delete":
            store["items"] = [x for x in items if str(x.get("id")) != item_id]
        else:
            return {"ok": False, "error": f"unknown-cmd:{c}"}

        save_store(store)
        return fetch_payload()
