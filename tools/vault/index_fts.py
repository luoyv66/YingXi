#!/usr/bin/env python3
"""
SQLite FTS5 + Metadata + Wikilink Indexer for Obsidian Vault.
Stored strictly as a rebuildable cache at vaults/四象限工作台/.data/vault_index.sqlite.
Excludes raw chat dump archives (微信导入/, QQ导入/) and hidden folders so search
stays millisecond-fast and high-signal on curated knowledge notes.
"""

from __future__ import annotations

import json
import os
import re
import sqlite3
import time
from pathlib import Path
from typing import Any

from .writer import parse_markdown_note

EXCLUDED_DIRS = {
    ".data",
    ".obsidian",
    ".git",
    ".trash",
    "微信导入",
    "QQ导入",
    "__pycache__",
}

EXCLUDED_FILES = {
    "AGENTS.md",
    "CLAUDE.md",
    "GEMINI.md",
}

CATEGORY_LABELS = {
    "00_总控台": "总控台",
    "01_关系库": "关系库",
    "02_专题库": "专题库",
    "03_生活与领域": "生活与领域",
    "04_灵感与知识": "灵感与知识",
    "09_归档": "归档",
    "99_系统与模板": "模板与系统",
}


def _infer_category(rel_path: str) -> str:
    top = rel_path.split("/", 1)[0] if "/" in rel_path else ""
    return CATEGORY_LABELS.get(top, top or "根目录")


def _extract_snippet(body: str, query: str = "", max_len: int = 160) -> str:
    clean = re.sub(r"<!--\s*AI:AUTO:(?:START|END)\s*-->", "", body or "")
    clean = re.sub(r"[#*`>]+", " ", clean)
    clean = re.sub(r"\s+", " ", clean).strip()
    if not clean:
        return ""
    if query:
        pos = clean.lower().find(query.lower())
        if pos != -1:
            start = max(0, pos - 35)
            end = min(len(clean), start + max_len)
            prefix = "…" if start > 0 else ""
            suffix = "…" if end < len(clean) else ""
            return prefix + clean[start:end].strip() + suffix
    return clean[:max_len] + ("…" if len(clean) > max_len else "")


class VaultFTSIndex:
    def __init__(self, vault_dir: Path, db_path: Path | None = None) -> None:
        self.vault_dir = Path(vault_dir)
        self.db_path = Path(db_path) if db_path else (self.vault_dir / ".data" / "vault_index.sqlite")
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        con = sqlite3.connect(str(self.db_path), timeout=10.0)
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA journal_mode=WAL")
        con.execute("PRAGMA synchronous=NORMAL")
        return con

    def _init_schema(self) -> None:
        with self._connect() as con:
            con.executescript(
                """
                CREATE TABLE IF NOT EXISTS notes (
                    rel_path TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    category TEXT NOT NULL,
                    note_type TEXT NOT NULL DEFAULT '',
                    source TEXT NOT NULL DEFAULT '',
                    tags_json TEXT NOT NULL DEFAULT '[]',
                    links_json TEXT NOT NULL DEFAULT '[]',
                    human_len INTEGER NOT NULL DEFAULT 0,
                    ai_len INTEGER NOT NULL DEFAULT 0,
                    mtime REAL NOT NULL,
                    size INTEGER NOT NULL,
                    snippet TEXT NOT NULL DEFAULT '',
                    body_plain TEXT NOT NULL DEFAULT ''
                );
                CREATE TABLE IF NOT EXISTS links (
                    src_path TEXT NOT NULL,
                    target_name TEXT NOT NULL,
                    PRIMARY KEY (src_path, target_name)
                );
                CREATE INDEX IF NOT EXISTS idx_links_target ON links(target_name);
                CREATE INDEX IF NOT EXISTS idx_notes_cat ON notes(category);
                CREATE INDEX IF NOT EXISTS idx_notes_mtime ON notes(mtime DESC);
                CREATE VIRTUAL TABLE IF NOT EXISTS notes_fts USING fts5(
                    rel_path UNINDEXED,
                    title,
                    tags,
                    body_plain,
                    tokenize='unicode61'
                );
                """
            )

    def _iter_vault_markdown(self) -> dict[str, tuple[Path, float, int]]:
        found: dict[str, tuple[Path, float, int]] = {}
        if not self.vault_dir.is_dir():
            return found
        for root, dirs, files in os.walk(self.vault_dir):
            dirs[:] = [d for d in dirs if d not in EXCLUDED_DIRS and not d.startswith(".")]
            for fn in files:
                if not fn.endswith(".md") or fn.startswith(".") or fn in EXCLUDED_FILES:
                    continue
                p = Path(root) / fn
                try:
                    st = p.stat()
                except OSError:
                    continue
                rel = p.relative_to(self.vault_dir).as_posix()
                found[rel] = (p, float(st.st_mtime), int(st.st_size))
        return found

    def sync(self, force: bool = False) -> dict[str, Any]:
        """Incremental mtime-based sync of all curated Vault markdown files."""
        t0 = time.time()
        disk_files = self._iter_vault_markdown()
        added = updated = deleted = 0
        with self._connect() as con:
            existing = {
                row["rel_path"]: (float(row["mtime"]), int(row["size"]))
                for row in con.execute("SELECT rel_path, mtime, size FROM notes").fetchall()
            }
            for rel in list(existing.keys()):
                if rel not in disk_files:
                    con.execute("DELETE FROM notes WHERE rel_path = ?", (rel,))
                    con.execute("DELETE FROM links WHERE src_path = ?", (rel,))
                    con.execute("DELETE FROM notes_fts WHERE rel_path = ?", (rel,))
                    deleted += 1

            for rel, (p, mtime, size) in disk_files.items():
                prev = existing.get(rel)
                if not force and prev and abs(prev[0] - mtime) < 0.001 and prev[1] == size:
                    continue
                try:
                    raw = p.read_text(encoding="utf-8", errors="replace")
                except OSError:
                    continue
                parsed = parse_markdown_note(raw, fallback_title=p.stem)
                cat = _infer_category(rel)
                tags = parsed["tags"]
                links = parsed["links"]
                body = parsed["body"]
                snippet = _extract_snippet(parsed["human_section"] or body, "", 160)
                con.execute(
                    """
                    INSERT OR REPLACE INTO notes
                    (rel_path, title, category, note_type, source, tags_json, links_json,
                     human_len, ai_len, mtime, size, snippet, body_plain)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        rel,
                        parsed["title"],
                        cat,
                        parsed["note_type"],
                        parsed["source"],
                        json.dumps(tags, ensure_ascii=False),
                        json.dumps(links, ensure_ascii=False),
                        len(parsed["human_section"]),
                        len(parsed["ai_section"]),
                        mtime,
                        size,
                        snippet,
                        body,
                    ),
                )
                con.execute("DELETE FROM links WHERE src_path = ?", (rel,))
                for tgt in links:
                    con.execute(
                        "INSERT OR IGNORE INTO links (src_path, target_name) VALUES (?, ?)",
                        (rel, tgt),
                    )
                con.execute("DELETE FROM notes_fts WHERE rel_path = ?", (rel,))
                con.execute(
                    "INSERT INTO notes_fts (rel_path, title, tags, body_plain) VALUES (?, ?, ?, ?)",
                    (rel, parsed["title"], " ".join(tags), body),
                )
                if prev is None:
                    added += 1
                else:
                    updated += 1
            total = int(con.execute("SELECT COUNT(*) FROM notes").fetchone()[0] or 0)
        return {
            "ok": True,
            "total": total,
            "added": added,
            "updated": updated,
            "deleted": deleted,
            "elapsedMs": int((time.time() - t0) * 1000),
        }

    def stats(self) -> dict[str, Any]:
        with self._connect() as con:
            total = int(con.execute("SELECT COUNT(*) FROM notes").fetchone()[0] or 0)
            by_cat = {
                row["category"]: int(row["c"])
                for row in con.execute(
                    "SELECT category, COUNT(*) AS c FROM notes GROUP BY category ORDER BY c DESC"
                ).fetchall()
            }
            link_cnt = int(con.execute("SELECT COUNT(*) FROM links").fetchone()[0] or 0)
        return {"total": total, "byCategory": by_cat, "links": link_cnt}

    def search(self, query: str = "", category: str = "", limit: int = 30) -> list[dict[str, Any]]:
        q = (query or "").strip()
        cat = (category or "").strip()
        lim = max(1, min(int(limit or 30), 200))
        with self._connect() as con:
            if not q:
                if cat:
                    rows = con.execute(
                        "SELECT * FROM notes WHERE category = ? ORDER BY mtime DESC LIMIT ?",
                        (cat, lim),
                    ).fetchall()
                else:
                    rows = con.execute(
                        "SELECT * FROM notes ORDER BY mtime DESC LIMIT ?",
                        (lim,),
                    ).fetchall()
            else:
                # 1. Substring LIKE search works reliably for 1-2 char CJK terms too
                like_pat = f"%{q}%"
                params: list[Any] = [like_pat, like_pat, like_pat, like_pat]
                cat_sql = ""
                if cat:
                    cat_sql = " AND category = ?"
                    params.append(cat)
                params.extend([like_pat, like_pat, lim])
                rows = con.execute(
                    f"""
                    SELECT * FROM notes
                    WHERE (title LIKE ? OR tags_json LIKE ? OR rel_path LIKE ? OR body_plain LIKE ?){cat_sql}
                    ORDER BY
                        CASE WHEN title LIKE ? THEN 0 WHEN tags_json LIKE ? THEN 1 ELSE 2 END,
                        mtime DESC
                    LIMIT ?
                    """,
                    params,
                ).fetchall()

                # 2. Supplement with FTS5 tokenized matches for multi-word queries
                if len(rows) < lim and " " in q:
                    seen = {r["rel_path"] for r in rows}
                    fts_terms = " ".join(
                        '"' + t.replace('"', "") + '"' for t in q.split() if t.strip()
                    )
                    if fts_terms:
                        try:
                            fts_rows = con.execute(
                                """
                                SELECT n.* FROM notes_fts f
                                JOIN notes n ON n.rel_path = f.rel_path
                                WHERE notes_fts MATCH ?
                                ORDER BY bm25(notes_fts)
                                LIMIT ?
                                """,
                                (fts_terms, lim),
                            ).fetchall()
                            for fr in fts_rows:
                                if fr["rel_path"] not in seen and (not cat or fr["category"] == cat):
                                    rows.append(fr)
                                    seen.add(fr["rel_path"])
                                    if len(rows) >= lim:
                                        break
                        except Exception:
                            pass

        out = []
        for r in rows:
            out.append(
                {
                    "relPath": r["rel_path"],
                    "title": r["title"],
                    "category": r["category"],
                    "noteType": r["note_type"],
                    "source": r["source"],
                    "tags": json.loads(r["tags_json"] or "[]"),
                    "links": json.loads(r["links_json"] or "[]"),
                    "humanLen": int(r["human_len"] or 0),
                    "aiLen": int(r["ai_len"] or 0),
                    "mtime": float(r["mtime"] or 0),
                    "snippet": _extract_snippet(r["body_plain"], q, 150) if q else r["snippet"],
                }
            )
        return out

    def get_backlinks(self, title_or_stem: str) -> list[dict[str, str]]:
        key = (title_or_stem or "").strip()
        if not key:
            return []
        with self._connect() as con:
            rows = con.execute(
                """
                SELECT n.rel_path, n.title, n.category
                FROM links l JOIN notes n ON n.rel_path = l.src_path
                WHERE l.target_name = ?
                ORDER BY n.mtime DESC
                LIMIT 30
                """,
                (key,),
            ).fetchall()
        return [{"relPath": r["rel_path"], "title": r["title"], "category": r["category"]} for r in rows]
