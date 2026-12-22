#!/usr/bin/env python3
r"""
macOS 四象限待办命令行工具（对齐原 macOS rem.swift 接口）

数据文件默认：<工作区根目录>/vaults/四象限工作台/.data/todos.json
同步镜像默认：<工作区根目录>/vaults/四象限工作台/00_总控台/00_四象限待办快照.md

支持命令：
  setup
  fetch
  done [days=30]
  add [--plain] <list> <title> [YYYY-MM-DD]
  note [--plain] <id> <text>
  edit [--plain] <id> <title>
  complete <id>
  undo <id>
  move [--plain] <id> <list>
  due <id> <YYYY-MM-DD|none>
  drop [--plain] <id> [reason]
  weekly <id> <YYYY-MM-DD> <HH:mm>
  delete <id>
"""

from __future__ import annotations

import base64
import datetime as dt
import json
import os
import re
import sys
import uuid
from pathlib import Path
from typing import Any

LIST_NAMES = ["重要紧急", "重要不紧急", "紧急不重要", "不重要不紧急", "灵感池"]
LIST_ICONS = {
    "重要紧急": "🔴",
    "重要不紧急": "🟠",
    "紧急不重要": "🟡",
    "不重要不紧急": "⚪",
    "灵感池": "💡",
}

sys.path.insert(0, str(Path(__file__).resolve().parent))
import qw_common  # noqa: E402

ROOT_DIR = qw_common.ROOT_DIR
DEFAULT_VAULT = qw_common.vault_root()
DATA_FILE = Path(os.environ.get("QUADRANT_TODO_FILE", str(DEFAULT_VAULT / ".data" / "todos.json")))
SNAPSHOT_FILE = Path(
    os.environ.get("QUADRANT_SNAPSHOT_FILE", str(DEFAULT_VAULT / "00_总控台" / "00_四象限待办快照.md"))
)


def configure_stdio() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")


def out_json(obj: Any) -> None:
    sys.stdout.write(json.dumps(obj, ensure_ascii=False))
    sys.stdout.flush()


def out_text(text: str) -> None:
    sys.stdout.write(text)
    sys.stdout.flush()


def fail(msg: str) -> None:
    out_json({"error": msg})
    sys.exit(1)


def now_local() -> dt.datetime:
    return dt.datetime.now().astimezone()


def now_iso() -> str:
    return now_local().isoformat(timespec="seconds")


def today_str() -> str:
    return now_local().strftime("%Y-%m-%d")


def parse_date(s: str) -> dt.date | None:
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", s):
        return None
    try:
        return dt.date.fromisoformat(s)
    except ValueError:
        return None


def make_due_iso(date_str: str, hour: int = 9, minute: int = 0) -> str:
    d = parse_date(date_str)
    if d is None:
        fail("bad-date")
    tz = now_local().tzinfo
    return dt.datetime(d.year, d.month, d.day, hour, minute, 0, tzinfo=tz).isoformat(timespec="seconds")


def decode_arg(val: str, plain: bool) -> str:
    if plain:
        return val
    # Try standard / urlsafe base64 first (compatible with rem.swift)
    raw = val.strip()
    if not raw:
        return ""
    padded = raw + "=" * (-len(raw) % 4)
    try:
        b = base64.b64decode(padded, validate=True)
        return b.decode("utf-8")
    except Exception:
        try:
            b = base64.urlsafe_b64decode(padded)
            return b.decode("utf-8")
        except Exception:
            fail("bad-base64")


def default_store() -> dict[str, Any]:
    return {
        "version": 1,
        "account": "Local (macOS JSON)",
        "lists": list(LIST_NAMES),
        "items": [],
        "updated": now_iso(),
    }


def load_store(auto_create: bool = False) -> dict[str, Any]:
    try:
        from vault import todo_md
        return todo_md.load_store()
    except Exception:
        pass
    if not DATA_FILE.exists():
        if auto_create:
            st = default_store()
            save_store(st)
            return st
        fail("not-initialized")
    try:
        return json.loads(DATA_FILE.read_text(encoding="utf-8"))
    except Exception as exc:
        fail(f"corrupt-store:{exc}")


def write_snapshot(store: dict[str, Any]) -> None:
    """Write a read-only Obsidian markdown mirror for quick viewing inside Obsidian."""
    try:
        SNAPSHOT_FILE.parent.mkdir(parents=True, exist_ok=True)
        items = store.get("items", [])
        lines = [
            "---",
            f"updated: {today_str()}",
            "type: todo_snapshot",
            "---",
            "",
            "# 📋 四象限待办快照（自动生成）",
            "",
            "> [!info] 本页由 `rem.py` 自动同步生成，仅用于 Obsidian 内浏览与检索。",
            "> 新增、移动、汇报进展或标完成，请使用 **macOS 四象限桌面看板** 或 `tools/rem`。",
            "",
        ]
        for lname in LIST_NAMES:
            icon = LIST_ICONS.get(lname, "")
            active = [it for it in items if not it.get("completed") and it.get("list") == lname]
            lines.append(f"## {icon} {lname}（{len(active)}）")
            lines.append("")
            if not active:
                lines.append("- （暂无）")
            else:
                for it in active:
                    due = f" · 截止 `{it['due'][:10]}`" if it.get("due") else ""
                    wk = f" · 🔁 每周 {it['weekly']}" if it.get("weekly") else ""
                    lines.append(f"- [ ] {it['name']}{due}{wk}  <!-- id:{it['id']} -->")
                    body = (it.get("body") or "").strip()
                    if body:
                        for bline in body.splitlines():
                            lines.append(f"  - {bline}")
            lines.append("")

        cutoff = now_local() - dt.timedelta(days=30)
        recent_done = []
        for it in items:
            if it.get("completed") and it.get("doneAt"):
                try:
                    dat = dt.datetime.fromisoformat(it["doneAt"])
                    if dat.tzinfo is None:
                        dat = dat.replace(tzinfo=now_local().tzinfo)
                    if dat >= cutoff:
                        recent_done.append((dat, it))
                except ValueError:
                    pass
        recent_done.sort(key=lambda x: x[0], reverse=True)
        lines.append(f"## ✅ 最近 30 天已完成 / 放弃（{len(recent_done)}）")
        lines.append("")
        if not recent_done:
            lines.append("- （暂无）")
        else:
            for dat, it in recent_done[:50]:
                dropped = bool(re.search(r"\d{4}-\d{2}-\d{2} 放弃", it.get("body") or ""))
                tag = "（放弃）" if dropped else ""
                lines.append(f"- [x] [{it.get('list', '')}] {it['name']}{tag} · `{dat.strftime('%Y-%m-%d')}`")
        lines.append("")

        tmp = SNAPSHOT_FILE.with_suffix(".md.tmp")
        with tmp.open("w", encoding="utf-8", newline="\n") as _f:
            _f.write("\n".join(lines))
        os.replace(tmp, SNAPSHOT_FILE)
    except Exception:
        # Mirror failure must never break primary todo storage
        pass


def save_store(store: dict[str, Any]) -> None:
    try:
        from vault import todo_md
        todo_md.save_store(store)
        return
    except Exception:
        pass
    store["updated"] = now_iso()
    DATA_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = DATA_FILE.with_suffix(".json.tmp")
    with tmp.open("w", encoding="utf-8", newline="\n") as _f:
        _f.write(json.dumps(store, ensure_ascii=False, indent=2) + "\n")
    os.replace(tmp, DATA_FILE)
    write_snapshot(store)


def find_item(store: dict[str, Any], item_id: str) -> dict[str, Any]:
    for it in store.get("items", []):
        if it.get("id") == item_id:
            return it
    fail("not-found")


def main() -> None:
    configure_stdio()
    raw_args = sys.argv[1:]
    cmd = raw_args[0] if raw_args else "fetch"
    rest = raw_args[1:]

    plain = False
    if "--plain" in rest:
        plain = True
        rest = [a for a in rest if a != "--plain"]

    if cmd == "setup":
        if DATA_FILE.exists():
            store = load_store()
            existing = set(store.get("lists", []))
            created = [n for n in LIST_NAMES if n not in existing]
            store["lists"] = list(LIST_NAMES)
            save_store(store)
        else:
            store = default_store()
            created = list(LIST_NAMES)
            save_store(store)
        out_json({"created": created, "account": store.get("account", "Local (macOS JSON)"), "file": str(DATA_FILE)})
        return

    if cmd == "fetch":
        store = load_store(auto_create=True)
        existing_lists = set(store.get("lists", LIST_NAMES))
        lists_map: dict[str, list[dict[str, Any]]] = {n: [] for n in LIST_NAMES}
        active = [it for it in store.get("items", []) if not it.get("completed")]
        active.sort(key=lambda x: x.get("createdAt", ""))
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
        missing = [n for n in LIST_NAMES if n not in existing_lists]
        out_json({"updated": now_iso(), "lists": lists_map, "missing": missing})
        return

    if cmd == "done":
        store = load_store(auto_create=True)
        days = 30
        if rest:
            try:
                days = max(1, int(rest[0]))
            except ValueError:
                fail("bad-days")
        cutoff = now_local() - dt.timedelta(days=days)
        rows = []
        for it in store.get("items", []):
            if not it.get("completed"):
                continue
            done_at = it.get("doneAt")
            if done_at:
                try:
                    dat = dt.datetime.fromisoformat(done_at)
                    if dat.tzinfo is None:
                        dat = dat.replace(tzinfo=now_local().tzinfo)
                    if dat < cutoff:
                        continue
                except ValueError:
                    pass
            rows.append(
                {
                    "id": it["id"],
                    "name": it.get("name", ""),
                    "body": it.get("body", ""),
                    "list": it.get("list", ""),
                    "doneAt": done_at,
                }
            )
        rows.sort(key=lambda x: x.get("doneAt") or "", reverse=True)
        out_json({"done": rows})
        return

    if cmd == "add":
        if len(rest) < 2:
            fail("bad-args")
        store = load_store(auto_create=True)
        raw_lname = rest[0].strip()
        lname = raw_lname if raw_lname in LIST_NAMES else decode_arg(raw_lname, plain).strip()
        title = decode_arg(rest[1], plain).strip()
        if lname not in LIST_NAMES:
            fail("no-list")
        if not title:
            fail("empty-title")
        due_iso = make_due_iso(rest[2]) if len(rest) >= 3 and rest[2] and rest[2] != "none" else None
        body_txt = decode_arg(rest[3], plain).strip() if len(rest) >= 4 and rest[3] else ""
        new_id = str(uuid.uuid4())
        store.setdefault("items", []).append(
            {
                "id": new_id,
                "list": lname,
                "name": title,
                "body": body_txt,
                "due": due_iso,
                "priority": 0,
                "weekly": None,
                "completed": False,
                "createdAt": now_iso(),
                "doneAt": None,
            }
        )
        save_store(store)
        out_text(new_id)
        return

    if cmd == "edit":
        if len(rest) < 2:
            fail("bad-args")
        store = load_store()
        it = find_item(store, rest[0])
        title = decode_arg(rest[1], plain).strip()
        if not title:
            fail("empty-title")
        it["name"] = title
        save_store(store)
        out_text("ok")
        return

    if cmd == "note":
        if len(rest) < 2:
            fail("bad-args")
        store = load_store()
        it = find_item(store, rest[0])
        note_text = decode_arg(rest[1], plain).strip()
        if not note_text:
            fail("empty-note")
        old = it.get("body") or ""
        entry = f"{today_str()} 进展：{note_text}"
        it["body"] = (old + "\n" + entry) if old else entry
        save_store(store)
        out_text("ok")
        return

    if cmd == "complete":
        if len(rest) < 1:
            fail("bad-args")
        store = load_store()
        it = find_item(store, rest[0])
        if it.get("weekly") and it.get("due") and not it.get("completed"):
            # Record a completed snapshot copy and advance recurring item by 7 days
            done_copy = dict(it)
            done_copy["id"] = str(uuid.uuid4())
            done_copy["weekly"] = None
            done_copy["completed"] = True
            done_copy["doneAt"] = now_iso()
            store["items"].append(done_copy)
            try:
                cur_dt = dt.datetime.fromisoformat(it["due"])
                it["due"] = (cur_dt + dt.timedelta(days=7)).isoformat(timespec="seconds")
            except ValueError:
                pass
        else:
            it["completed"] = True
            it["doneAt"] = now_iso()
        save_store(store)
        out_text("ok")
        return

    if cmd == "undo":
        if len(rest) < 1:
            fail("bad-args")
        store = load_store()
        it = find_item(store, rest[0])
        it["completed"] = False
        it["doneAt"] = None
        save_store(store)
        out_text("ok")
        return

    if cmd == "move":
        if len(rest) < 2:
            fail("bad-args")
        store = load_store()
        it = find_item(store, rest[0])
        lname = decode_arg(rest[1], plain).strip()
        if lname not in LIST_NAMES:
            fail("no-list")
        it["list"] = lname
        save_store(store)
        out_text("ok")
        return

    if cmd == "due":
        if len(rest) < 2:
            fail("bad-args")
        store = load_store()
        it = find_item(store, rest[0])
        val = rest[1].strip()
        if val == "none" or val == "":
            it["due"] = None
            it["weekly"] = None
        else:
            it["due"] = make_due_iso(val, 9, 0)
        save_store(store)
        out_text("ok")
        return

    if cmd == "drop":
        if len(rest) < 1:
            fail("bad-args")
        store = load_store()
        it = find_item(store, rest[0])
        why = decode_arg(rest[1], plain).strip() if len(rest) >= 2 and rest[1] else ""
        old = it.get("body") or ""
        entry = f"{today_str()} 放弃" + (f"：{why}" if why else "")
        it["body"] = (old + "\n" + entry) if old else entry
        it["completed"] = True
        it["doneAt"] = now_iso()
        save_store(store)
        out_text("ok")
        return

    if cmd == "weekly":
        if len(rest) < 3:
            fail("bad-args")
        store = load_store()
        it = find_item(store, rest[0])
        hm = rest[2].split(":")
        try:
            hour = int(hm[0])
            minute = int(hm[1]) if len(hm) > 1 else 0
            if not (0 <= hour <= 23 and 0 <= minute <= 59):
                fail("bad-time")
        except ValueError:
            fail("bad-time")
        it["due"] = make_due_iso(rest[1], hour, minute)
        it["weekly"] = f"{hour:02d}:{minute:02d}"
        save_store(store)
        out_text("ok")
        return

    if cmd == "delete":
        if len(rest) < 1:
            fail("bad-args")
        store = load_store()
        before = len(store.get("items", []))
        store["items"] = [it for it in store.get("items", []) if it.get("id") != rest[0]]
        if len(store["items"]) == before:
            fail("not-found")
        save_store(store)
        out_text("ok")
        return

    fail("unknown")


if __name__ == "__main__":
    main()
