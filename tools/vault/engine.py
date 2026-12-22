#!/usr/bin/env python3
"""
VaultEngine: Unified L2 Knowledge Engine Facade for Obsidian Vault.
Manages 7-folder skeleton, incremental FTS5 + Wikilink indexing,
safe Human-vs-AI zoned writing, and a lightweight background polling watcher
so edits made inside Obsidian are reflected within ~3 seconds.
"""

from __future__ import annotations

import threading
import time
from pathlib import Path
from typing import Any

import qw_common

from .index_fts import VaultFTSIndex
from .writer import (
    atomic_write_text,
    parse_markdown_note,
    safe_upsert_ai_section,
)

VAULT_SKELETON_DIRS = (
    "00_总控台",
    "01_关系库",
    "02_专题库",
    "03_生活与领域",
    "04_灵感与知识",
    "09_归档",
    "99_系统与模板",
)


class VaultEngine:
    def __init__(self, vault_dir: Path | None = None) -> None:
        self._explicit_dir = Path(vault_dir) if vault_dir else None
        self._lock = threading.RLock()
        self._index: VaultFTSIndex | None = None
        self._watcher_started = False
        self._last_sync_at = 0.0
        self._last_sync_summary: dict[str, Any] = {}

    @property
    def vault_dir(self) -> Path:
        return self._explicit_dir if self._explicit_dir is not None else qw_common.vault_root()

    @property
    def index(self) -> VaultFTSIndex:
        with self._lock:
            if self._index is None:
                self._index = VaultFTSIndex(self.vault_dir)
            return self._index

    def ensure_skeleton(self) -> list[str]:
        created = []
        vdir = self.vault_dir
        for sub in VAULT_SKELETON_DIRS:
            d = vdir / sub
            if not d.exists():
                d.mkdir(parents=True, exist_ok=True)
                created.append(sub)
        return created

    def resolve_safe_path(self, rel_path: str) -> Path:
        """Resolve a vault-relative path safely, preventing directory traversal."""
        clean = str(rel_path or "").strip().lstrip("/")
        if not clean or ".." in Path(clean).parts:
            raise ValueError("invalid vault relative path")
        target = (self.vault_dir / clean).resolve()
        root = self.vault_dir.resolve()
        if target != root and root not in target.parents:
            raise ValueError("path escapes vault root")
        return target

    def sync(self, force: bool = False) -> dict[str, Any]:
        with self._lock:
            res = self.index.sync(force=force)
            self._last_sync_at = time.time()
            self._last_sync_summary = res
            return res

    def start_watcher(self, interval_sec: float = 3.0) -> None:
        with self._lock:
            if self._watcher_started:
                return
            self._watcher_started = True
        try:
            self.ensure_skeleton()
            self.sync(force=False)
        except Exception:
            pass

        def _loop() -> None:
            while True:
                time.sleep(max(1.5, float(interval_sec)))
                try:
                    self.sync(force=False)
                except Exception:
                    pass

        th = threading.Thread(target=_loop, name="vault-watcher", daemon=True)
        th.start()

    def stats(self) -> dict[str, Any]:
        if time.time() - self._last_sync_at > 5.0:
            self.sync(force=False)
        st = self.index.stats()
        st["vaultDir"] = str(self.vault_dir)
        st["lastSyncAt"] = self._last_sync_at
        return st

    def search_notes(self, query: str = "", category: str = "", limit: int = 30) -> list[dict[str, Any]]:
        if time.time() - self._last_sync_at > 5.0:
            self.sync(force=False)
        return self.index.search(query=query, category=category, limit=limit)

    def get_note(self, rel_path: str) -> dict[str, Any]:
        p = self.resolve_safe_path(rel_path)
        if not p.is_file():
            return {"ok": False, "error": "note not found", "relPath": rel_path}
        raw = p.read_text(encoding="utf-8", errors="replace")
        parsed = parse_markdown_note(raw, fallback_title=p.stem)
        backlinks = self.index.get_backlinks(p.stem)
        if parsed["title"] and parsed["title"] != p.stem:
            seen = {b["relPath"] for b in backlinks}
            for b in self.index.get_backlinks(parsed["title"]):
                if b["relPath"] not in seen:
                    backlinks.append(b)
        return {
            "ok": True,
            "relPath": p.relative_to(self.vault_dir.resolve()).as_posix(),
            "absPath": str(p),
            "title": parsed["title"],
            "noteType": parsed["note_type"],
            "source": parsed["source"],
            "tags": parsed["tags"],
            "links": parsed["links"],
            "backlinks": backlinks,
            "meta": parsed["meta"],
            "humanSection": parsed["human_section"],
            "aiSection": parsed["ai_section"],
            "content": raw,
            "mtime": float(p.stat().st_mtime),
        }

    def upsert_ai_section(
        self,
        rel_path: str,
        ai_content: str,
        meta_updates: dict[str, Any] | None = None,
        default_title: str = "",
    ) -> dict[str, Any]:
        p = self.resolve_safe_path(rel_path)
        new_text = safe_upsert_ai_section(
            p,
            ai_content=ai_content,
            meta_updates=meta_updates,
            default_title=default_title or p.stem,
        )
        self.sync(force=False)
        return {
            "ok": True,
            "relPath": p.relative_to(self.vault_dir.resolve()).as_posix(),
            "bytes": len(new_text.encode("utf-8")),
        }

    def save_note(self, rel_path: str, content: str) -> dict[str, Any]:
        p = self.resolve_safe_path(rel_path)
        atomic_write_text(p, content)
        self.sync(force=False)
        return {
            "ok": True,
            "relPath": p.relative_to(self.vault_dir.resolve()).as_posix(),
            "bytes": len(content.encode("utf-8")),
        }

    def build_ai_context_for_note(self, rel_path: str, max_chars: int = 8000) -> str:
        """Assemble high-priority context for an Obsidian note (human annotations first!)."""
        note = self.get_note(rel_path)
        if not note.get("ok"):
            return ""
        parts = [f"### Obsidian 知识库笔记：{note['title']}（{note['relPath']}）"]
        if note.get("tags"):
            parts.append("标签：" + ", ".join(f"#{t}" for t in note["tags"]))
        human = (note.get("humanSection") or "").strip()
        ai_sec = (note.get("aiSection") or "").strip()
        if human:
            parts.append("【人工撰写与批注（最高优先级）】：\n" + human[: int(max_chars * 0.65)])
        if ai_sec:
            parts.append("【AI 自动维护区】：\n" + ai_sec[: int(max_chars * 0.35)])
        if not human and not ai_sec:
            parts.append((note.get("content") or "")[:max_chars])
        if note.get("backlinks"):
            bl = "、".join(f"[[{b['title']}]]" for b in note["backlinks"][:8])
            parts.append(f"反向引用该笔记的文档：{bl}")
        return "\n".join(parts)[:max_chars]


ENGINE = VaultEngine()
