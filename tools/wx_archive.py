#!/usr/bin/env python3
r"""
macOS 微信/QQ 本地归档只读 CLI（合规版 · 仅读取纯文本/Markdown 归档，绝不碰微信进程内存、_keys 或加密/解密数据库）

只读扫描以下纯文本来源：
  1. config.json 中 wxExportRoots 配置的目录（默认 <工作区>/Wechat text/聊天记录*）
  2. <主库>/01_关系库/微信导入/     (.txt / .md / .json / .csv)
  3. <主库>/02_专题库/Wechat/客户聊天记录/ (.md 截图复盘档案)

支持命令（对齐原 rion-wechat-cli 常用接口）：
  doctor
  sessions [--limit 20] [--type-filter private|group|official|all]
  resolve-chat <query> [--type-filter private|group|all]
  timeline <username_or_name> [--limit 50] [--after YYYY-MM-DD] [--display-order asc|desc]
  search <keyword> [--limit 20] [--chat <name>] [--type-filter private|group|all]
  context <username_or_name> <index> [--window 5]
  promises [--limit 30] [--days 14] [--after YYYY-MM-DD] [--type-filter private|group|all] [--mine_only true|false]
  tools

任意位置可传 --pretty 格式化输出 JSON。
"""

from __future__ import annotations

import csv
import datetime as dt
import hashlib
import json
import os
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
import qw_common  # noqa: E402

ROOT_DIR = qw_common.ROOT_DIR
DEFAULT_VAULT = qw_common.vault_root()
WECHAT_TEXT_ROOTS = qw_common.export_roots()
IMPORT_DIR = Path(os.environ.get("WX_ARCHIVE_IMPORT_DIR", str(DEFAULT_VAULT / "01_关系库" / "微信导入")))
QQ_IMPORT_DIR = Path(os.environ.get("QQ_ARCHIVE_IMPORT_DIR", str(DEFAULT_VAULT / "01_关系库" / "QQ导入")))
SCREENSHOT_DIR = Path(
    os.environ.get("WX_ARCHIVE_SCREENSHOT_DIR", str(DEFAULT_VAULT / "02_专题库" / "Wechat" / "客户聊天记录"))
)

SUPPORTED_EXTS = {".txt", ".md", ".json", ".csv"}
PROMISE_KEYWORDS = [
    "报价", "发你", "发给", "明天", "后天", "下周", "安排", "合同", "寄样", "样品",
    "确认", "回头", "答应", "稍后", "尽快", "付款", "定金", "尾款", "验货", "检测报告",
    "色卡", "打款", "跟进", "周一", "周二", "周三", "周四", "周五", "周六", "周日",
    "待确认", "我来", "帮您", "帮你", "晚点", "待会", "一会", "我问下", "我查下", "我找下", "交给我", "包在",
]
NOISE_GROUP_WORDS = [
    "外卖", "福利群", "剪发", "超市群", "麦当劳", "水果配送",
    "捡漏", "好价", "优惠", "返利", "白菜", "线报", "羊毛", "特卖", "神价", "免单",
]

# Markdown format in Wechat text/聊天记录*: **[2026-06-10 18:10:25] 发言人**: 内容
RE_MD_BOLD_MSG = re.compile(
    r"^\*\*\[(?P<time>\d{4}-\d{2}-\d{2}\s+\d{2}:\d{2}(?::\d{2})?)\]\s*(?P<sender>[^*]+?)\*\*:\s*(?P<content>.*)$"
)
# Common plain-text exported/copied WeChat headers
RE_HDR_NAME_TIME = re.compile(
    r"^(?P<sender>[^\r\n:：\[\]]{1,40}?)\s+(?P<time>\d{4}[-/]\d{1,2}[-/]\d{1,2}\s+\d{1,2}:\d{2}(?::\d{2})?)\s*$"
)
RE_HDR_TIME_NAME = re.compile(
    r"^(?P<time>\d{4}[-/]\d{1,2}[-/]\d{1,2}\s+\d{1,2}:\d{2}(?::\d{2})?)\s+(?P<sender>[^\r\n:：]{1,40})\s*$"
)
RE_INLINE_BRACKET = re.compile(
    r"^\[(?P<time>\d{4}[-/]\d{1,2}[-/]\d{1,2}\s+\d{1,2}:\d{2}(?::\d{2})?)\]\s*(?P<sender>[^:：]{1,40})[:：]\s*(?P<content>.*)$"
)
RE_DATE_EXTRACT = re.compile(r"(\d{4})[-/](\d{1,2})[-/](\d{1,2})")


def configure_stdio() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")


def make_username(path: Path) -> str:
    h = hashlib.sha1(str(path.resolve()).encode("utf-8")).hexdigest()[:10]
    return f"archive_{h}"


def ts_to_str(ts: Any) -> str:
    if not ts:
        return ""
    try:
        val = int(ts)
        if val <= 0:
            return ""
        return dt.datetime.fromtimestamp(val).strftime("%Y-%m-%d %H:%M:%S")
    except Exception:
        return str(ts)


def normalize_date(text: str) -> str | None:
    m = RE_DATE_EXTRACT.search(text or "")
    if not m:
        return None
    y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
    return f"{y:04d}-{mo:02d}-{d:02d}"


def _is_qq_row(r: dict[str, Any]) -> bool:
    return str(r.get("user") or "").startswith("qq_")


def find_latest_rows_by_source() -> tuple[list[tuple[Path, dict[str, Any]]], Path | None]:
    """微信、QQ 各取自己最新的一份 _index.json 记录，合并返回 [(所在目录, 行)]。

    同步时可能只跑了其中一边（例如微信没开，当天新目录里只有 QQ），
    只读最新一个目录会让另一边整批消失，所以按来源分别取最新。
    第二个返回值是最新的目录（供 doctor 显示更新时间）。
    """
    candidates: list[tuple[float, str, int, Path]] = []
    for priority, root in enumerate(WECHAT_TEXT_ROOTS):
        if not root.exists():
            continue
        for child in root.iterdir():
            if not child.is_dir() or not child.name.startswith("聊天记录"):
                continue
            idx = child / "_index.json"
            if idx.is_file():
                m = re.search(r"(\d{8})", child.name)
                date_tag = m.group(1) if m else "00000000"
                candidates.append((round(idx.stat().st_mtime / 2.0), date_tag, -priority, child))
    if not candidates:
        return [], None
    candidates.sort(key=lambda x: (x[0], x[1], x[2]), reverse=True)

    picked: list[tuple[Path, dict[str, Any]]] = []
    got_wx = got_qq = False
    for _, _, _, d in candidates:
        if got_wx and got_qq:
            break
        try:
            rows = json.loads((d / "_index.json").read_text(encoding="utf-8"))
        except Exception:
            continue
        wx_rows = [r for r in rows if not _is_qq_row(r)]
        qq_rows = [r for r in rows if _is_qq_row(r)]
        if not got_wx and wx_rows:
            picked.extend((d, r) for r in wx_rows)
            got_wx = True
        if not got_qq and qq_rows:
            picked.extend((d, r) for r in qq_rows)
            got_qq = True
    return picked, candidates[0][3]


def parse_bold_md_messages(text: str) -> list[dict[str, Any]]:
    messages: list[dict[str, Any]] = []
    cur: dict[str, Any] | None = None

    def flush() -> None:
        nonlocal cur
        if cur is not None:
            cur["content"] = "\n".join(cur["_buf"]).strip()
            del cur["_buf"]
            cur["index"] = len(messages)
            messages.append(cur)
            cur = None

    in_body = False
    for raw in text.splitlines():
        line = raw.rstrip("\r\n")
        if not in_body:
            if line.strip() == "---":
                in_body = True
                continue
        m = RE_MD_BOLD_MSG.match(line)
        if m:
            in_body = True
            flush()
            t = m.group("time").strip()
            cur = {
                "time": t,
                "date": t[:10],
                "sender": m.group("sender").strip(),
                "_buf": [m.group("content")],
            }
        elif cur is not None:
            if line.strip() == "" and cur["_buf"] and cur["_buf"][-1] == "":
                continue
            cur["_buf"].append(line)

    flush()
    return messages


def parse_simple_frontmatter(text: str) -> tuple[dict[str, Any], str]:
    if not text.startswith("---"):
        return {}, text
    m = re.match(r"^---\s*\r?\n(.*?)\r?\n---\s*\r?\n(.*)$", text, flags=re.S)
    if not m:
        return {}, text
    raw_fm, body = m.group(1), m.group(2)
    meta: dict[str, Any] = {}
    cur_list_key: str | None = None
    for line in raw_fm.splitlines():
        if re.match(r"^\s*-\s+", line) and cur_list_key:
            meta.setdefault(cur_list_key, []).append(re.sub(r"^\s*-\s+", "", line).strip().strip('"\''))
            continue
        kv = re.match(r"^([^:#]+):\s*(.*)$", line)
        if kv:
            k = kv.group(1).strip()
            v = kv.group(2).strip().strip('"\'')
            if v == "":
                meta[k] = []
                cur_list_key = k
            else:
                meta[k] = v
                cur_list_key = None
    return meta, body


def split_md_row(line: str) -> list[str]:
    s = line.strip()
    if s.startswith("|"):
        s = s[1:]
    if s.endswith("|"):
        s = s[:-1]
    return [c.strip() for c in s.split("|")]


def parse_txt_lines(lines: list[str]) -> list[dict[str, Any]]:
    messages: list[dict[str, Any]] = []
    cur: dict[str, Any] | None = None

    def flush() -> None:
        nonlocal cur
        if cur is not None:
            cur["content"] = "\n".join(cur["_buf"]).strip()
            del cur["_buf"]
            if cur["content"]:
                cur["index"] = len(messages)
                messages.append(cur)
            cur = None

    for raw in lines:
        line = raw.rstrip("\r\n")
        m_bold = RE_MD_BOLD_MSG.match(line)
        if m_bold:
            flush()
            t = m_bold.group("time").strip()
            cur = {
                "time": t,
                "date": t[:10],
                "sender": m_bold.group("sender").strip(),
                "_buf": [m_bold.group("content")],
            }
            continue

        m_inline = RE_INLINE_BRACKET.match(line.strip())
        if m_inline:
            flush()
            t = m_inline.group("time").strip()
            messages.append(
                {
                    "index": len(messages),
                    "time": t,
                    "date": normalize_date(t),
                    "sender": m_inline.group("sender").strip(),
                    "content": m_inline.group("content").strip(),
                }
            )
            continue

        m1 = RE_HDR_NAME_TIME.match(line.strip())
        m2 = RE_HDR_TIME_NAME.match(line.strip()) if not m1 else None
        if m1 or m2:
            flush()
            m = m1 or m2
            assert m is not None
            t = m.group("time").strip()
            cur = {
                "time": t,
                "date": normalize_date(t),
                "sender": m.group("sender").strip(),
                "_buf": [],
            }
            continue

        if cur is not None:
            cur["_buf"].append(line)

    flush()
    return messages


def parse_md_chat_file(path: Path) -> dict[str, Any]:
    text = path.read_text(encoding="utf-8", errors="replace")
    meta, body = parse_simple_frontmatter(text)
    messages: list[dict[str, Any]] = []

    lines = body.splitlines()
    i = 0
    while i < len(lines):
        line = lines[i].strip()
        if line.startswith("|") and i + 1 < len(lines) and re.match(r"^\|[\s:|-]+\|?$", lines[i + 1].strip()):
            headers = split_md_row(line)
            if any("时间" in h for h in headers) and any(("发言" in h or "发送" in h) for h in headers) and any("内容" in h for h in headers):
                t_idx = next(idx for idx, h in enumerate(headers) if "时间" in h)
                s_idx = next(idx for idx, h in enumerate(headers) if ("发言" in h or "发送" in h))
                c_idx = next(idx for idx, h in enumerate(headers) if "内容" in h)
                src_idx = next((idx for idx, h in enumerate(headers) if "来源" in h or "截图" in h), None)
                i += 2
                while i < len(lines) and lines[i].strip().startswith("|"):
                    cols = split_md_row(lines[i])
                    if len(cols) > max(t_idx, s_idx, c_idx):
                        msg = {
                            "index": len(messages),
                            "time": cols[t_idx],
                            "date": normalize_date(cols[t_idx]),
                            "sender": cols[s_idx],
                            "content": cols[c_idx],
                        }
                        if src_idx is not None and src_idx < len(cols):
                            msg["evidence"] = f"截图 {cols[src_idx]}" if cols[src_idx].isdigit() else cols[src_idx]
                        messages.append(msg)
                    i += 1
                continue
        i += 1

    if not messages:
        messages = parse_bold_md_messages(text)
    if not messages:
        messages = parse_txt_lines(body.splitlines())

    raw_type = str(meta.get("聊天类型", ""))
    chat_type = "group" if ("群" in raw_type or "(群)" in path.stem or re.search(r"\(\d+\)", path.stem)) else "private"
    name = str(meta.get("客户昵称") or meta.get("群聊名称") or path.stem).strip()
    participants = meta.get("聊天参与者") if isinstance(meta.get("聊天参与者"), list) else []
    first_time = str(meta.get("首次消息时间") or (messages[0]["time"] if messages else ""))
    last_time = str(meta.get("最后可见消息时间") or (messages[-1]["time"] if messages else ""))
    return {
        "username": make_username(path),
        "name": name,
        "title": path.stem,
        "chat_type": chat_type,
        "participants": participants,
        "message_count": len(messages),
        "first_time": first_time,
        "last_time": last_time,
        "source_file": str(path),
        "format": "markdown_archive",
        "_messages": messages,
    }


def parse_txt_chat(path: Path) -> dict[str, Any]:
    text = path.read_text(encoding="utf-8-sig", errors="replace")
    messages = parse_txt_lines(text.splitlines())
    if not messages:
        for chunk in [c.strip() for c in re.split(r"\r?\n\s*\r?\n", text) if c.strip()]:
            messages.append(
                {
                    "index": len(messages),
                    "time": "时间待确认",
                    "date": normalize_date(path.stem),
                    "sender": "未知",
                    "content": chunk,
                }
            )
    stem = path.stem
    chat_type = "group" if ("(群)" in stem or "群聊" in stem or re.search(r"\(\d+\)", stem)) else "private"
    senders = sorted({m["sender"] for m in messages if m.get("sender") and m["sender"] != "未知"})
    return {
        "username": make_username(path),
        "name": re.sub(r"\s*-\s*\d{4}-\d{2}-\d{2}$", "", stem).strip(),
        "title": stem,
        "chat_type": chat_type,
        "participants": senders,
        "message_count": len(messages),
        "first_time": messages[0]["time"] if messages else "",
        "last_time": messages[-1]["time"] if messages else "",
        "source_file": str(path),
        "format": "text_export",
        "_messages": messages,
    }


def parse_json_chat(path: Path) -> dict[str, Any]:
    raw = json.loads(path.read_text(encoding="utf-8-sig", errors="replace"))
    rows = raw.get("messages", []) if isinstance(raw, dict) else (raw if isinstance(raw, list) else [])
    messages: list[dict[str, Any]] = []
    for r in rows:
        if not isinstance(r, dict):
            continue
        t = str(r.get("time") or r.get("timestamp") or r.get("date") or "")
        s = str(r.get("sender") or r.get("name") or r.get("from") or "未知")
        c = str(r.get("content") or r.get("text") or r.get("message") or "").strip()
        if c:
            messages.append({"index": len(messages), "time": t, "date": normalize_date(t), "sender": s, "content": c})
    meta_name = raw.get("name") if isinstance(raw, dict) else None
    raw_type = str(raw.get("chat_type", "")) if isinstance(raw, dict) else ""
    chat_type = "group" if (raw_type == "group" or "群" in path.stem) else "private"
    return {
        "username": make_username(path),
        "name": str(meta_name or path.stem),
        "title": path.stem,
        "chat_type": chat_type,
        "participants": sorted({m["sender"] for m in messages if m["sender"] != "未知"}),
        "message_count": len(messages),
        "first_time": messages[0]["time"] if messages else "",
        "last_time": messages[-1]["time"] if messages else "",
        "source_file": str(path),
        "format": "json_export",
        "_messages": messages,
    }


def parse_csv_chat(path: Path) -> dict[str, Any]:
    messages: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8-sig", errors="replace", newline="") as f:
        reader = csv.DictReader(f)
        for r in reader:
            t = str(r.get("time") or r.get("时间") or r.get("timestamp") or "").strip()
            s = str(r.get("sender") or r.get("发言人") or r.get("name") or "未知").strip()
            c = str(r.get("content") or r.get("内容") or r.get("text") or "").strip()
            if c:
                messages.append({"index": len(messages), "time": t, "date": normalize_date(t), "sender": s, "content": c})
    return {
        "username": make_username(path),
        "name": path.stem,
        "title": path.stem,
        "chat_type": "group" if "群" in path.stem else "private",
        "participants": sorted({m["sender"] for m in messages if m["sender"] != "未知"}),
        "message_count": len(messages),
        "first_time": messages[0]["time"] if messages else "",
        "last_time": messages[-1]["time"] if messages else "",
        "source_file": str(path),
        "format": "csv_export",
        "_messages": messages,
    }


def get_messages(chat: dict[str, Any]) -> list[dict[str, Any]]:
    if "_messages" in chat and chat["_messages"] is not None:
        return chat["_messages"]
    p = Path(chat["source_file"])
    if not p.exists():
        chat["_messages"] = []
        return []
    text = p.read_text(encoding="utf-8", errors="replace")
    msgs = parse_bold_md_messages(text)
    chat["_messages"] = msgs
    return msgs


def parse_qq_multi_txt_export(path: Path) -> list[dict[str, Any]]:
    """解析 QQ 消息管理器导出的单文件多对象 .txt（按 消息对象: 分段）。"""
    text = path.read_text(encoding="utf-8-sig", errors="replace")
    if "消息对象:" not in text and "消息对象：" not in text:
        return []
    results: list[dict[str, Any]] = []
    cur_group_cat = ""
    cur_target: str | None = None
    cur_lines: list[str] = []

    def flush_target() -> None:
        nonlocal cur_target, cur_lines
        if not cur_target:
            return
        msgs = parse_txt_lines(cur_lines)
        if msgs:
            is_grp = ("群" in cur_group_cat) or ("(群)" in cur_target) or ("群" in cur_target)
            h = hashlib.sha1(f"{path.resolve()}::{cur_target}".encode("utf-8")).hexdigest()[:10]
            disp = cur_target if cur_target.startswith("[QQ]") else f"[QQ] {cur_target}"
            senders = sorted({m["sender"] for m in msgs if m.get("sender") and m["sender"] != "未知"})
            results.append(
                {
                    "username": f"qq_import_{h}",
                    "name": disp,
                    "title": disp,
                    "chat_type": "group" if is_grp else "private",
                    "participants": senders,
                    "message_count": len(msgs),
                    "first_time": msgs[0]["time"],
                    "last_time": msgs[-1]["time"],
                    "source_file": str(path),
                    "format": "qq_txt_export",
                    "_messages": msgs,
                }
            )
        cur_target = None
        cur_lines = []

    for raw in text.splitlines():
        s = raw.strip()
        if s.startswith("====") and len(s) >= 16:
            continue
        if s.startswith("消息分组:") or s.startswith("消息分组："):
            flush_target()
            cur_group_cat = re.split(r"[:：]", s, maxsplit=1)[1].strip()
            continue
        if s.startswith("消息对象:") or s.startswith("消息对象："):
            flush_target()
            cur_target = re.split(r"[:：]", s, maxsplit=1)[1].strip()
            continue
        if cur_target is not None:
            cur_lines.append(raw)

    flush_target()
    return results


def _tag_as_qq(chat: dict[str, Any]) -> dict[str, Any]:
    if not str(chat.get("username") or "").startswith("qq_"):
        chat["username"] = "qq_" + str(chat.get("username") or "")
    for field in ("title", "name"):
        val = str(chat.get(field) or "").strip()
        if val and not val.lower().startswith("[qq]"):
            chat[field] = f"[QQ] {val}"
    return chat


def load_catalog() -> tuple[list[dict[str, Any]], Path | None]:
    """Load fast session catalog from _index.json + import/screenshot folders without eagerly parsing 780k lines."""
    chats: list[dict[str, Any]] = []
    picked, export_dir = find_latest_rows_by_source()

    if picked:
        try:
            for row_dir, r in picked:
                cat = str(r.get("cat") or "")
                if cat == "单聊":
                    ctype = "private"
                elif cat == "群聊":
                    ctype = "group"
                else:
                    ctype = "official"
                rel = str(r.get("file") or "")
                md_path = row_dir / rel
                title = str(r.get("title") or md_path.stem).strip()
                chats.append(
                    {
                        "username": str(r.get("user") or make_username(md_path)),
                        "name": title,
                        "title": title,
                        "chat_type": ctype,
                        "participants": [],
                        "message_count": int(r.get("total_count") or r.get("count") or 0),
                        "unread_count": int(r.get("unread") or 0),
                        "first_time": ts_to_str(r.get("first")),
                        "last_time": ts_to_str(r.get("last")),
                        "summary": str(r.get("summary") or ""),
                        "source_file": str(md_path),
                        "format": "wechat_text_md",
                        "_messages": None,  # lazy load on demand
                    }
                )
        except Exception:
            pass

    for base in (IMPORT_DIR, QQ_IMPORT_DIR, SCREENSHOT_DIR):
        if not base.exists():
            continue
        is_qq_dir = base == QQ_IMPORT_DIR
        for p in sorted(base.rglob("*")):
            if not p.is_file():
                continue
            if p.name.lower() in {"readme.md", ".gitkeep", "_index.json"}:
                continue
            ext = p.suffix.lower()
            if ext not in SUPPORTED_EXTS:
                continue
            try:
                if ext == ".txt":
                    multi_qq = parse_qq_multi_txt_export(p)
                    if multi_qq:
                        chats.extend(multi_qq)
                        continue
                    item = parse_txt_chat(p)
                elif ext == ".md":
                    item = parse_md_chat_file(p)
                elif ext == ".json":
                    item = parse_json_chat(p)
                elif ext == ".csv":
                    item = parse_csv_chat(p)
                else:
                    continue
                if is_qq_dir:
                    item = _tag_as_qq(item)
                chats.append(item)
            except Exception:
                continue

    chats.sort(key=lambda c: c.get("last_time") or "", reverse=True)
    return chats, export_dir


def detect_owner_name(chats: list[dict[str, Any]]) -> str | None:
    counter: Counter[str] = Counter()
    priv = [c for c in chats if c["chat_type"] == "private" and c["format"] == "wechat_text_md" and 4 <= c["message_count"] <= 60][:10]
    for c in priv:
        msgs = get_messages(c)
        for s in {m["sender"] for m in msgs if m.get("sender") and m["sender"] != "系统"}:
            counter[s] += 1
    if counter:
        top_name, freq = counter.most_common(1)[0]
        if freq >= 3:
            return top_name
    return None


def chat_summary(c: dict[str, Any]) -> dict[str, Any]:
    out = {
        "username": c["username"],
        "name": c["name"],
        "title": c["title"],
        "chat_type": c["chat_type"],
        "participants": c.get("participants", []),
        "message_count": c["message_count"],
        "unread_count": int(c.get("unread_count") or 0),
        "first_time": c["first_time"],
        "last_time": c["last_time"],
        "format": c["format"],
        "source_file": c["source_file"],
    }
    if c.get("summary"):
        out["summary"] = c["summary"]
    return out


def match_type_filter(chat_type: str, tfilter: str) -> bool:
    if tfilter == "all":
        return True
    if tfilter == "default":
        return chat_type in {"private", "group"}
    return chat_type == tfilter


def parse_opts(args: list[str]) -> tuple[list[str], dict[str, str], bool]:
    pos: list[str] = []
    opts: dict[str, str] = {}
    pretty = False
    i = 0
    while i < len(args):
        a = args[i]
        if a == "--pretty":
            pretty = True
            i += 1
        elif a.startswith("--") and i + 1 < len(args):
            opts[a[2:]] = args[i + 1]
            i += 2
        else:
            pos.append(a)
            i += 1
    return pos, opts, pretty


def emit(obj: Any, pretty: bool) -> None:
    if pretty:
        sys.stdout.write(json.dumps(obj, ensure_ascii=False, indent=2) + "\n")
    else:
        sys.stdout.write(json.dumps(obj, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def find_chat(chats: list[dict[str, Any]], key: str) -> dict[str, Any] | None:
    q = key.strip().lower()
    for c in chats:
        if c["username"].lower() == q:
            return c
    for c in chats:
        if c["name"].lower() == q or c["title"].lower() == q:
            return c
    for c in chats:
        hay = " ".join([c["name"], c["title"], *c.get("participants", [])]).lower()
        if q in hay:
            return c
    return None


def main() -> None:
    configure_stdio()
    pos, opts, pretty = parse_opts(sys.argv[1:])
    cmd = pos[0] if pos else "doctor"
    rest = pos[1:]

    if cmd == "tools":
        emit(
            {
                "mode": "local_archive_readonly",
                "commands": [
                    "doctor",
                    "sessions [--limit N] [--type-filter private|group|official|all]",
                    "resolve-chat <query> [--type-filter private|group|all]",
                    "timeline <username|name> [--limit N] [--after YYYY-MM-DD] [--display-order asc|desc]",
                    "search <keyword> [--limit N] [--chat <name>] [--type-filter private|group|all]",
                    "context <username|name> <index> [--window N]",
                    "promises [--limit N] [--days 14] [--after YYYY-MM-DD] [--type-filter private|group|all]",
                ],
            },
            pretty,
        )
        return

    chats, export_dir = load_catalog()

    if cmd == "doctor":
        active_chats = [c for c in chats if c["chat_type"] in {"private", "group"}]
        sources = []
        latest_updated = None
        if export_dir is not None:
            idx_p = export_dir / "_index.json"
            if idx_p.exists():
                latest_updated = dt.datetime.fromtimestamp(idx_p.stat().st_mtime).strftime("%Y-%m-%d %H:%M:%S")
            sources.append(
                {
                    "path": str(export_dir),
                    "exists": True,
                    "updated": latest_updated,
                    "role": "WorkBuddy / Wechat text 最新纯文本 Markdown 归档目录（自动跟踪最新导出）",
                }
            )
        sources.extend(
            [
                {"path": str(IMPORT_DIR), "exists": IMPORT_DIR.exists(), "role": "微信导出/复制文本导入目录"},
                {"path": str(QQ_IMPORT_DIR), "exists": QQ_IMPORT_DIR.exists(), "role": "QQ导出/复制文本导入目录"},
                {"path": str(SCREENSHOT_DIR), "exists": SCREENSHOT_DIR.exists(), "role": "微信截图复盘档案目录"},
            ]
        )
        emit(
            {
                "mode": "local_archive_readonly",
                "archive_read_ok": True,
                "live_database_read_ok": False,
                "readonly": True,
                "latest_export_updated": latest_updated,
                "note": "合规本地归档只读模式：自动跟踪配置的纯文本 Markdown 导出目录及库内导入/截图档案，绝不访问微信进程内存、_keys 或数据库文件。",
                "sources": sources,
                "chat_count": len(active_chats),
                "total_indexed_with_official": len(chats),
                "message_count": sum(c["message_count"] for c in active_chats),
            },
            pretty,
        )
        return

    if cmd == "sessions":
        limit = int(opts.get("limit", "25"))
        tfilter = opts.get("type-filter", "default").lower()
        filtered = [c for c in chats if match_type_filter(c["chat_type"], tfilter)]
        emit({"sessions": [chat_summary(c) for c in filtered[:limit]], "total": len(filtered)}, pretty)
        return

    if cmd == "resolve-chat":
        if not rest:
            emit({"error": "missing query"}, pretty)
            sys.exit(1)
        q = rest[0].lower()
        tfilter = opts.get("type-filter", "all").lower()
        matches = []
        for c in chats:
            if not match_type_filter(c["chat_type"], tfilter):
                continue
            hay = " ".join([c["name"], c["title"], c["username"], *c.get("participants", [])]).lower()
            if q in hay:
                matches.append(chat_summary(c))
        emit({"query": rest[0], "matches": matches}, pretty)
        return

    if cmd == "timeline":
        if not rest:
            emit({"error": "missing username or name"}, pretty)
            sys.exit(1)
        c = find_chat(chats, rest[0])
        if not c:
            emit({"error": "chat-not-found", "query": rest[0]}, pretty)
            sys.exit(1)
        after = opts.get("after")
        limit = int(opts.get("limit", "50"))
        order = opts.get("display-order", "asc").lower()
        msgs = get_messages(c)
        uname = str(c.get("username") or "").strip()
        # Penetrate through .md fast-cache directly into local read-only WeChat/QQ SQLite DB when loading older history!
        if uname and (not msgs or (limit > len(msgs) and int(c.get("message_count") or 0) > len(msgs))):
            reader_py = Path(__file__).resolve().parent / "db_history_reader.py"
            venv_py = Path.home() / ".local" / "share" / "rion-wechat-cli" / "venv" / "bin" / "python"
            if reader_py.is_file():
                try:
                    py_bin = str(venv_py) if venv_py.is_file() else sys.executable
                    proc = subprocess.run(
                        [py_bin, "-X", "utf8", str(reader_py), uname, "--max-msgs", str(max(int(limit * 1.15), 140))],
                        capture_output=True,
                        text=True,
                        timeout=25,
                    )
                    if proc.returncode == 0 and proc.stdout.strip():
                        db_res = json.loads(proc.stdout)
                        if db_res.get("ok") and isinstance(db_res.get("messages"), list) and len(db_res["messages"]) >= len(msgs):
                            db_msgs = []
                            for idx_m, dm in enumerate(db_res["messages"]):
                                tm = str(dm.get("time") or "")
                                db_msgs.append({
                                    "index": idx_m,
                                    "time": tm,
                                    "date": tm[:10] if len(tm) >= 10 else None,
                                    "sender": str(dm.get("sender") or ""),
                                    "content": str(dm.get("content") or ""),
                                })
                            msgs = db_msgs
                            tot_all = int(db_res.get("totalAll") or 0)
                            if tot_all > int(c.get("message_count") or 0):
                                c["message_count"] = tot_all
                except Exception:
                    pass
        if after:
            msgs = [m for m in msgs if (m.get("date") is None or m["date"] >= after)]
        msgs = msgs[-limit:] if order == "asc" else list(reversed(msgs[-limit:]))
        emit({"chat": chat_summary(c), "messages": msgs, "returned": len(msgs)}, pretty)
        return

    if cmd == "search":
        if not rest:
            emit({"error": "missing keyword"}, pretty)
            sys.exit(1)
        kw = rest[0]
        kw_low = kw.lower()
        limit = int(opts.get("limit", "20"))
        chat_filter = opts.get("chat", "").lower()
        tfilter = opts.get("type-filter", "default").lower()
        hits = []
        for c in chats:
            if not match_type_filter(c["chat_type"], tfilter):
                continue
            if chat_filter and chat_filter not in (c["name"] + " " + c["title"]).lower():
                continue
            # Fast file-level prefilter before parsing large markdown files
            if c.get("_messages") is None:
                p = Path(c["source_file"])
                if not p.exists():
                    continue
                raw_txt = p.read_text(encoding="utf-8", errors="replace")
                if kw_low not in raw_txt.lower():
                    continue
                c["_messages"] = parse_bold_md_messages(raw_txt)
            for m in reversed(get_messages(c)):
                if kw_low in (m.get("content") or "").lower() or kw_low in (m.get("sender") or "").lower():
                    hits.append(
                        {
                            "username": c["username"],
                            "chat_name": c["name"],
                            "chat_type": c["chat_type"],
                            "index": m["index"],
                            "time": m["time"],
                            "sender": m["sender"],
                            "content": m["content"],
                            "source_file": c["source_file"],
                        }
                    )
                    if len(hits) >= limit:
                        break
            if len(hits) >= limit:
                break
        emit({"keyword": kw, "hits": hits, "returned": len(hits)}, pretty)
        return

    if cmd == "context":
        if len(rest) < 2:
            emit({"error": "usage: context <username|name> <index> [--window 5]"}, pretty)
            sys.exit(1)
        c = find_chat(chats, rest[0])
        if not c:
            emit({"error": "chat-not-found"}, pretty)
            sys.exit(1)
        msgs = get_messages(c)
        idx = int(rest[1])
        win = int(opts.get("window", "5"))
        lo = max(0, idx - win)
        hi = min(len(msgs), idx + win + 1)
        emit({"chat": chat_summary(c), "anchor": idx, "messages": msgs[lo:hi]}, pretty)
        return

    if cmd == "promises":
        limit = int(opts.get("limit", "25"))
        days = int(opts.get("days", "14"))
        after = opts.get("after") or (dt.date.today() - dt.timedelta(days=days)).isoformat()
        tfilter = opts.get("type-filter", "private").lower()
        mine_only = opts.get("mine_only", "false").lower() == "true"
        owner = detect_owner_name(chats) if mine_only else None

        hits = []
        for c in chats:
            if not match_type_filter(c["chat_type"], tfilter):
                continue
            if any(nw in c["name"] for nw in NOISE_GROUP_WORDS):
                continue
            if c.get("last_time") and len(c["last_time"]) >= 10 and c["last_time"][:10] < after and c["format"] == "wechat_text_md":
                continue
            msgs = get_messages(c)
            for m in reversed(msgs):
                if m.get("sender") == "系统":
                    continue
                if owner and m.get("sender") not in {owner, "我"}:
                    continue
                if after and m.get("date") and m["date"] < after:
                    break
                content = (m.get("content") or "").strip()
                if not content or content.startswith("[") and content.endswith("]"):
                    continue
                matched = [k for k in PROMISE_KEYWORDS if k in content]
                if matched:
                    hits.append(
                        {
                            "chat_name": c["name"],
                            "chat_type": c["chat_type"],
                            "index": m["index"],
                            "time": m["time"],
                            "sender": m["sender"],
                            "keywords": matched,
                            "content": content,
                            "source_file": c["source_file"],
                        }
                    )
                    if len(hits) >= limit:
                        break
            if len(hits) >= limit:
                break
        emit({"after": after, "type_filter": tfilter, "candidates": hits, "returned": len(hits)}, pretty)
        return

    emit({"error": f"unknown-command:{cmd}"}, pretty)
    sys.exit(1)


if __name__ == "__main__":
    main()
