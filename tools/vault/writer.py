#!/usr/bin/env python3
"""
Safe Markdown Parser & Zoned Writer for Obsidian Vault.
Enforces the Human-vs-AI Zoned Contract:
  - AI may only update managed YAML frontmatter keys and the block between
    <!-- AI:AUTO:START --> and <!-- AI:AUTO:END -->.
  - Everything outside that block (human notes, annotations, manual links)
    is strictly preserved and prioritized when assembling AI context.
"""

from __future__ import annotations

import datetime as dt
import os
import re
from pathlib import Path
from typing import Any

AI_START_MARKER = "<!-- AI:AUTO:START -->"
AI_END_MARKER = "<!-- AI:AUTO:END -->"

_FM_RE = re.compile(r"\A---\r?\n(.*?)\r?\n---\r?\n?", re.S)
_WIKILINK_RE = re.compile(r"\[\[([^\]|#]+)(?:#[^\]|]+)?(?:\|[^\]]+)?\]\]")
_TAG_RE = re.compile(r"(?:^|[\s(（])#([\w\u4e00-\u9fff/\-]{1,40})")
_H1_RE = re.compile(r"^#\s+(.+)$", re.M)


def _now_iso() -> str:
    return dt.datetime.now().astimezone().isoformat(timespec="seconds")


def _parse_yaml_scalar(raw: str) -> Any:
    s = raw.strip()
    if not s:
        return ""
    if s.startswith("[") and s.endswith("]"):
        inner = s[1:-1].strip()
        if not inner:
            return []
        items = []
        for part in inner.split(","):
            p = part.strip().strip('"').strip("'")
            if p:
                items.append(p)
        return items
    if (s.startswith('"') and s.endswith('"')) or (s.startswith("'") and s.endswith("'")):
        return s[1:-1]
    if s.lower() in ("true", "false"):
        return s.lower() == "true"
    return s


def _format_yaml_value(val: Any) -> str:
    if isinstance(val, list):
        rendered = []
        for item in val:
            s = str(item).strip()
            if not s:
                continue
            if any(c in s for c in (":", "[", "]", ",", "#", '"')):
                rendered.append('"' + s.replace('"', '\\"') + '"')
            else:
                rendered.append(s)
        return "[" + ", ".join(rendered) + "]"
    if isinstance(val, bool):
        return "true" if val else "false"
    s = str(val or "").strip()
    if any(c in s for c in ("\n", "\r")):
        s = s.replace("\r", " ").replace("\n", " ")
    if not s:
        return '""'
    if s.startswith(("[", "{", "*", "&", "!")) or ": " in s:
        return '"' + s.replace('"', '\\"') + '"'
    return s


def parse_frontmatter(text: str) -> tuple[dict[str, Any], str]:
    """Parse lightweight YAML frontmatter without external PyYAML dependency."""
    m = _FM_RE.match(text or "")
    if not m:
        return {}, text or ""
    raw_fm = m.group(1)
    body = (text or "")[m.end() :]
    meta: dict[str, Any] = {}
    cur_list_key: str | None = None
    for line in raw_fm.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if stripped.startswith("- ") and cur_list_key:
            val = stripped[2:].strip().strip('"').strip("'")
            if isinstance(meta.get(cur_list_key), list) and val:
                meta[cur_list_key].append(val)
            continue
        if ":" in line:
            k, v = line.split(":", 1)
            key = k.strip()
            v_str = v.strip()
            if not key:
                continue
            if not v_str:
                meta[key] = []
                cur_list_key = key
            else:
                meta[key] = _parse_yaml_scalar(v_str)
                cur_list_key = None
    return meta, body


def render_frontmatter(meta: dict[str, Any]) -> str:
    if not meta:
        return ""
    lines = ["---"]
    for k, v in meta.items():
        if not k:
            continue
        lines.append(f"{k}: {_format_yaml_value(v)}")
    lines.append("---")
    return "\n".join(lines) + "\n\n"


def split_ai_and_human_sections(body: str) -> tuple[str, str]:
    """Return (ai_section_text, human_section_text) from markdown body."""
    raw = body or ""
    s_idx = raw.find(AI_START_MARKER)
    e_idx = raw.find(AI_END_MARKER)
    if s_idx != -1 and e_idx != -1 and e_idx > s_idx:
        ai_part = raw[s_idx + len(AI_START_MARKER) : e_idx].strip()
        before = raw[:s_idx].strip()
        after = raw[e_idx + len(AI_END_MARKER) :].strip()
        human_part = "\n\n".join(p for p in (before, after) if p).strip()
        return ai_part, human_part
    return "", raw.strip()


def parse_markdown_note(text: str, fallback_title: str = "") -> dict[str, Any]:
    """Extract structured metadata, title, tags, wikilinks, and AI/Human sections."""
    meta, body = parse_frontmatter(text)
    m_h1 = _H1_RE.search(body)
    title = (
        str(meta.get("title") or "").strip()
        or (m_h1.group(1).strip() if m_h1 else "")
        or fallback_title
    )
    links = sorted({m.group(1).strip() for m in _WIKILINK_RE.finditer(text or "") if m.group(1).strip()})
    fm_tags = meta.get("tags") if isinstance(meta.get("tags"), list) else []
    body_tags = [m.group(1).strip() for m in _TAG_RE.finditer(body)]
    tags = sorted({str(t).strip().lstrip("#") for t in [*fm_tags, *body_tags] if str(t).strip()})
    ai_sec, human_sec = split_ai_and_human_sections(body)
    return {
        "meta": meta,
        "title": title,
        "body": body,
        "ai_section": ai_sec,
        "human_section": human_sec,
        "links": links,
        "tags": tags,
        "note_type": str(meta.get("type") or "").strip(),
        "source": str(meta.get("source") or "").strip(),
    }


def upsert_ai_section_text(
    existing_text: str,
    ai_content: str,
    meta_updates: dict[str, Any] | None = None,
    default_title: str = "",
) -> str:
    """
    Update ONLY the managed frontmatter keys and the <!-- AI:AUTO:START --> ... <!-- AI:AUTO:END --> block.
    NEVER overwrites any human-written content outside the markers.
    """
    meta, body = parse_frontmatter(existing_text or "")
    if meta_updates:
        for k, v in meta_updates.items():
            if k == "tags" and isinstance(v, list):
                old_tags = meta.get("tags") if isinstance(meta.get("tags"), list) else []
                merged = list(dict.fromkeys([*old_tags, *[str(x).strip() for x in v if str(x).strip()]]))
                meta["tags"] = merged
            elif v is not None:
                meta[k] = v
    meta["updated"] = _now_iso()

    ai_block = f"{AI_START_MARKER}\n{(ai_content or '').strip()}\n{AI_END_MARKER}"
    s_idx = body.find(AI_START_MARKER)
    e_idx = body.find(AI_END_MARKER)

    if s_idx != -1 and e_idx != -1 and e_idx > s_idx:
        new_body = body[:s_idx] + ai_block + body[e_idx + len(AI_END_MARKER) :]
    elif body.strip():
        # Preserve existing human document completely; insert AI block right after H1 if present, else at top
        m_h1 = _H1_RE.search(body)
        if m_h1:
            insert_at = m_h1.end()
            before = body[:insert_at].rstrip()
            after = body[insert_at:].lstrip("\r\n")
            new_body = f"{before}\n\n{ai_block}\n\n{after}" if after else f"{before}\n\n{ai_block}\n"
        else:
            new_body = f"{ai_block}\n\n{body.lstrip()}"
    else:
        hdr = f"# {default_title}\n\n" if default_title else ""
        new_body = (
            f"{hdr}{ai_block}\n\n"
            "## 个人备注与人工批注（AI 只读、永不覆盖）\n\n"
        )

    return render_frontmatter(meta) + new_body.lstrip("\r\n").rstrip() + "\n"


def atomic_write_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp.{os.getpid()}")
    with tmp.open("w", encoding="utf-8", newline="\n") as fh:
        fh.write(content)
    os.replace(tmp, path)


def safe_upsert_ai_section(
    path: Path,
    ai_content: str,
    meta_updates: dict[str, Any] | None = None,
    default_title: str = "",
) -> str:
    """Read existing file if present, safely upsert AI zone, and atomically write back."""
    existing = path.read_text(encoding="utf-8", errors="replace") if path.is_file() else ""
    new_text = upsert_ai_section_text(
        existing,
        ai_content=ai_content,
        meta_updates=meta_updates,
        default_title=default_title or path.stem,
    )
    atomic_write_text(path, new_text)
    return new_text
