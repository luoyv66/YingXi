#!/usr/bin/env python3
"""
General-Purpose Local Agent Runtime & Multi-Artifact Store (M6).
Inspired by open-astravia & Antigravity:
  1. Multi-Artifact Collection per session:
     vaults/四象限工作台/99_系统与模板/产物/<topic_id>/<artifact_id>/
       ├── content.<ext>  (active version content)
       ├── meta.json      (id, kind, title, icon, desc, filename, version, maxVersion, updated)
       └── history/v{N}.{ext,json}  (pointer-based version switching, zero duplicates)
     Also seamlessly includes any legacy mini-app stored under 99_系统与模板/小程序/<topic_id>/.
  2. Three-Track Separation:
     - Reasoning (<think>...</think>) -> separate collapsible drawer
     - Tool calls & code generation   -> structured collapsible tool cards
     - Final answer + Artifact cards  -> clean user-facing prose
  3. Scope-Gated Tool Registry + Confirmed Command Execution:
     - search_vault / read_vault_note / write_vault_note
     - list_artifacts / read_artifact / save_artifact
     - manage_todo (when scope.todos is enabled)
     - propose_command -> requires explicit user confirmation via /agent/confirm_cmd
"""

from __future__ import annotations

import datetime as dt
import json
import os
import re
import shutil
import subprocess
import time
import uuid
from pathlib import Path
from typing import Any

import qw_common
import miniapp_engine

_SAFE_ID_RE = re.compile(r"[^A-Za-z0-9_\-\u4e00-\u9fff]+")
_THINK_RE = re.compile(r"<(?:think|thinking|reasoning)>([\s\S]*?)</(?:think|thinking|reasoning)>", re.I)
_TOOL_CALL_RE = re.compile(r"```tool_call\s*\r?\n(.*?)```", re.S | re.I)
_ARTIFACT_FENCE_RE = re.compile(r"```artifact\s*\r?\n(.*?)```", re.S | re.I)
_ARTIFACT_META_RE = re.compile(r"<!--\s*artifact\s*:\s*(\{.*?\})\s*-->", re.S | re.I)

_EXT_BY_KIND = {
    "miniapp": ".html",
    "html_doc": ".html",
    "slides": ".html",
    "markdown": ".md",
    "code": ".txt",
    "file": ".bin",
}

# Pending commands awaiting explicit user approval: { cmd_id: { topicId, command, reason, cwd, createdAt } }
_PENDING_CMDS: dict[str, dict[str, Any]] = {}


def _now_iso() -> str:
    return dt.datetime.now().astimezone().isoformat(timespec="seconds")


def _safe_id(raw: str, fallback: str = "item") -> str:
    s = _SAFE_ID_RE.sub("_", str(raw or "").strip()).strip("_")
    return s[:64] if s else fallback


def _atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp.{os.getpid()}")
    with tmp.open("w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
    os.replace(tmp, path)


def _legacy_artifacts_root() -> Path:
    return qw_common.vault_root() / "99_系统与模板" / "产物"


def artifacts_root() -> Path:
    d = qw_common.vault_root() / "02_专题库" / "AI项目"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _safe_project_folder_name(title: str, fallback: str = "未命名项目") -> str:
    s = re.sub(r'[\\/:*?"<>|\r\n]+', "_", str(title or "").strip()).strip(". ")
    return (s[:48] or fallback)


def _lookup_topic_title_from_threads(topic_id: str) -> str:
    try:
        ct_path = qw_common.vault_root() / ".data" / "chat_threads.json"
        if ct_path.is_file():
            ct = json.loads(ct_path.read_text(encoding="utf-8"))
            for m in (ct.get("__topicsMeta") or []):
                if isinstance(m, dict) and str(m.get("id") or "") == topic_id and m.get("title"):
                    return str(m["title"]).strip()
    except Exception:
        pass
    return ""


def _write_project_index_md(pdir: Path, topic_id: str, title: str) -> None:
    try:
        meta_p = pdir / ".topic_meta.json"
        meta_p.write_text(json.dumps({"topicId": topic_id, "title": title}, ensure_ascii=False, indent=2), encoding="utf-8")
        # 收集当前目录下所有产物用于生成 Obsidian 可读索引
        items = []
        for sub in sorted(pdir.iterdir()):
            mf = sub / "meta.json"
            if not sub.is_dir() or not mf.is_file():
                continue
            try:
                m = json.loads(mf.read_text(encoding="utf-8"))
                items.append(m)
            except Exception:
                continue
        lines = [
            "---",
            f"title: {title}",
            "type: ai_project",
            f"topicId: {topic_id}",
            f"updated: {dt.datetime.now().strftime('%Y-%m-%d %H:%M')}",
            "---",
            "",
            f"# {title}",
            "",
            "> 由「应汐 · AI 助理」自定义话题自动沉淀至 `02_专题库/AI项目/`。",
            "",
            "## 收录产物",
            "",
        ]
        if not items:
            lines.append("_暂无产物_")
        else:
            for it in items:
                aid = str(it.get("artifactId") or "")
                fname = str(it.get("filename") or "")
                kind = str(it.get("kind") or "doc")
                it_title = str(it.get("title") or aid)
                ver = it.get("version") or 1
                lines.append(f"- **{it_title}**（`{kind}` · v{ver}）→ `{aid}/{fname}`")
        _atomic_write(pdir / "项目总览.md", "\n".join(lines) + "\n")
    except Exception:
        pass


def _find_topic_dir_in_ai_projects(tid: str) -> Path | None:
    root = artifacts_root()
    # 1. 精确匹配目录名或 .topic_meta.json / 子产物 meta.json 中的 topicId
    direct = root / tid
    if direct.is_dir():
        return direct
    for d in root.iterdir():
        if not d.is_dir() or d.name.startswith("."):
            continue
        tm = d / ".topic_meta.json"
        if tm.is_file():
            try:
                if str(json.loads(tm.read_text(encoding="utf-8")).get("topicId") or "") == tid:
                    return d
            except Exception:
                pass
        for sub in d.iterdir():
            mf = sub / "meta.json"
            if sub.is_dir() and mf.is_file():
                try:
                    if str(json.loads(mf.read_text(encoding="utf-8")).get("topicId") or "") == tid:
                        return d
                except Exception:
                    pass
    return None


def migrate_legacy_artifacts_to_ai_projects() -> int:
    """将旧 99_系统与模板/产物/topic_* 无损迁移至 02_专题库/AI项目/<可读项目名>/。"""
    legacy_root = _legacy_artifacts_root()
    if not legacy_root.is_dir():
        return 0
    new_root = artifacts_root()
    migrated = 0
    for tdir in sorted(legacy_root.iterdir()):
        if not tdir.is_dir() or tdir.name.startswith("."):
            continue
        tid = tdir.name
        # 跳过纯测试垃圾目录
        if not tid.startswith("topic_"):
            continue
        if _find_topic_dir_in_ai_projects(tid) is not None:
            continue
        # 推断可读项目名称（优先 miniapp 标题，其次 chat_threads 标题）
        best_title = ""
        for sub in sorted(tdir.iterdir()):
            mf = sub / "meta.json"
            if not sub.is_dir() or not mf.is_file():
                continue
            try:
                m = json.loads(mf.read_text(encoding="utf-8"))
                t = str(m.get("title") or "").strip()
                if t and (m.get("kind") == "miniapp" or not best_title):
                    best_title = t
            except Exception:
                continue
        if not best_title:
            best_title = _lookup_topic_title_from_threads(tid) or tid
        folder_name = _safe_project_folder_name(best_title, fallback=tid)
        target_dir = new_root / folder_name
        if target_dir.exists():
            target_dir = new_root / f"{folder_name}_{tid[-4:]}"
        try:
            shutil.copytree(tdir, target_dir)
            _write_project_index_md(target_dir, tid, best_title)
            shutil.rmtree(tdir, ignore_errors=True)
            migrated += 1
        except Exception:
            continue
    return migrated


def _topic_artifacts_dir(topic_id: str, preferred_title: str = "") -> Path:
    tid = _safe_id(topic_id, "default_topic")
    hit = _find_topic_dir_in_ai_projects(tid)
    if hit is not None:
        return hit
    # 检查旧目录是否存在，存在则先迁移
    legacy_dir = _legacy_artifacts_root() / tid
    if legacy_dir.is_dir():
        migrate_legacy_artifacts_to_ai_projects()
        hit2 = _find_topic_dir_in_ai_projects(tid)
        if hit2 is not None:
            return hit2
    title = str(preferred_title or "").strip() or _lookup_topic_title_from_threads(tid) or tid
    folder_name = _safe_project_folder_name(title, fallback=tid)
    cand = artifacts_root() / folder_name
    if cand.exists() and (cand / ".topic_meta.json").is_file():
        cand = artifacts_root() / f"{folder_name}_{tid[-4:]}"
    cand.mkdir(parents=True, exist_ok=True)
    _write_project_index_md(cand, tid, title)
    return cand


def _ensure_legacy_miniapp_migrated(topic_id: str) -> None:
    """If a topic has a legacy mini-app in 99_系统与模板/小程序/<topic_id>/, surface it inside 产物/<topic_id>/main_miniapp/."""
    legacy = miniapp_engine.get_miniapp(topic_id)
    if not legacy.get("exists"):
        return
    tdir = _topic_artifacts_dir(topic_id)
    adir = tdir / "main_miniapp"
    if (adir / "meta.json").is_file():
        return
    # Mirror legacy mini-app into the multi-artifact store cleanly (keeping legacy intact)
    save_artifact(
        topic_id=topic_id,
        artifact_id="main_miniapp",
        kind="miniapp",
        title=str(legacy.get("title") or "自定义小程序"),
        icon=str(legacy.get("icon") or "🧩"),
        desc=str(legacy.get("desc") or ""),
        content=str(legacy.get("html") or ""),
        filename="index.html",
    )


def save_artifact(
    topic_id: str,
    artifact_id: str = "",
    kind: str = "markdown",
    title: str = "",
    icon: str = "",
    desc: str = "",
    content: str = "",
    filename: str = "",
) -> dict[str, Any]:
    tid = _safe_id(topic_id, "default_topic")
    k = str(kind or "markdown").strip().lower()
    if k not in _EXT_BY_KIND:
        k = "markdown"
    src = str(content or "").strip()
    if not src:
        return {"ok": False, "error": "empty-content"}

    aid = _safe_id(artifact_id or title or f"{k}_{int(time.time())}", f"{k}_{int(time.time())}")
    t_dir = _topic_artifacts_dir(tid, preferred_title=str(title or ""))
    adir = t_dir / aid
    hist_dir = adir / "history"
    hist_dir.mkdir(parents=True, exist_ok=True)
    meta_p = adir / "meta.json"

    prev: dict[str, Any] = {}
    if meta_p.is_file():
        try:
            prev = json.loads(meta_p.read_text(encoding="utf-8"))
        except Exception:
            prev = {}

    default_ext = _EXT_BY_KIND.get(k, ".txt")
    fname = str(filename or prev.get("filename") or f"content{default_ext}").strip()
    if "/" in fname or "\\" in fname or ".." in fname:
        fname = Path(fname).name
    if not fname:
        fname = f"content{default_ext}"

    default_icon = {"miniapp": "🧩", "html_doc": "🎨", "slides": "📊", "markdown": "📄", "code": "💻", "file": "📎"}.get(k, "📄")
    eff_title = str(title or prev.get("title") or aid)[:80]
    eff_icon = str(icon or prev.get("icon") or default_icon)[:8]
    eff_desc = str(desc or prev.get("desc") or "")[:180]

    existing_vers = [int(re.sub(r"\D+", "", p.stem) or 0) for p in hist_dir.glob("v*.json")]
    prev_ver = int(prev.get("version") or 0)
    max_v = max([int(prev.get("maxVersion") or 0), prev_ver, *existing_vers] or [0])
    ver = max_v + 1
    now_s = _now_iso()

    content_p = adir / fname
    _atomic_write(content_p, src + "\n")
    meta = {
        "topicId": tid,
        "artifactId": aid,
        "kind": k,
        "title": eff_title,
        "icon": eff_icon,
        "desc": eff_desc,
        "filename": fname,
        "version": ver,
        "maxVersion": ver,
        "updated": now_s,
        "size": len((src + "\n").encode("utf-8")),
        "lines": src.count("\n") + 1,
    }
    _atomic_write(meta_p, json.dumps(meta, ensure_ascii=False, indent=2) + "\n")

    # Save version snapshot (keep latest 20)
    ext = Path(fname).suffix or default_ext
    _atomic_write(hist_dir / f"v{ver}{ext}", src + "\n")
    _atomic_write(
        hist_dir / f"v{ver}.json",
        json.dumps(
            {
                "version": ver,
                "title": eff_title,
                "icon": eff_icon,
                "desc": eff_desc,
                "filename": fname,
                "ext": ext,
                "updated": now_s,
                "size": meta["size"],
                "lines": meta["lines"],
            },
            ensure_ascii=False,
            indent=2,
        ) + "\n",
    )
    hfiles = sorted(hist_dir.glob("v*.json"), key=lambda p: int(re.sub(r"\D+", "", p.stem) or 0), reverse=True)
    for stale in hfiles[20:]:
        try:
            hm = json.loads(stale.read_text(encoding="utf-8"))
            sext = hm.get("ext") or ext
            (hist_dir / f"{stale.stem}{sext}").unlink(missing_ok=True)
        except Exception:
            pass
        stale.unlink(missing_ok=True)

    # Keep legacy miniapp_engine synced when artifact is main_miniapp
    if aid == "main_miniapp" and k == "miniapp":
        try:
            miniapp_engine.save_miniapp(topic_id, src, title=eff_title, icon=eff_icon, desc=eff_desc)
        except Exception:
            pass

    # Refresh Obsidian readable 项目总览.md inside 02_专题库/AI项目/<项目名>/
    _write_project_index_md(t_dir, tid, _lookup_topic_title_from_threads(tid) or eff_title)

    return {"ok": True, "exists": True, **meta, "path": str(content_p), "content": src}


def list_artifacts(topic_id: str) -> list[dict[str, Any]]:
    _ensure_legacy_miniapp_migrated(topic_id)
    tdir = _topic_artifacts_dir(topic_id)
    if not tdir.is_dir():
        return []
    out: list[dict[str, Any]] = []
    for sub in sorted(tdir.iterdir()):
        if not sub.is_dir() or sub.name.startswith("."):
            continue
        mp = sub / "meta.json"
        if not mp.is_file():
            continue
        try:
            meta = json.loads(mp.read_text(encoding="utf-8"))
            out.append(meta)
        except Exception:
            continue
    out.sort(key=lambda x: str(x.get("updated") or ""), reverse=True)
    return out


def get_artifact(topic_id: str, artifact_id: str) -> dict[str, Any]:
    _ensure_legacy_miniapp_migrated(topic_id)
    tid = _safe_id(topic_id, "default_topic")
    aid = _safe_id(artifact_id, "item")
    adir = _topic_artifacts_dir(tid) / aid
    mp = adir / "meta.json"
    if not mp.is_file():
        return {"ok": True, "exists": False, "topicId": tid, "artifactId": aid}
    meta = json.loads(mp.read_text(encoding="utf-8"))
    fname = str(meta.get("filename") or "content.txt")
    cp = adir / fname
    content = cp.read_text(encoding="utf-8", errors="replace") if cp.is_file() else ""
    return {"ok": True, "exists": True, **meta, "path": str(cp), "content": content}


def list_artifact_history(topic_id: str, artifact_id: str) -> dict[str, Any]:
    cur = get_artifact(topic_id, artifact_id)
    if not cur.get("exists"):
        return {"ok": True, "currentVersion": 0, "versions": []}
    cur_ver = int(cur.get("version") or 1)
    adir = _topic_artifacts_dir(topic_id) / _safe_id(artifact_id, "item")
    hist_dir = adir / "history"
    vers: list[dict[str, Any]] = []
    if hist_dir.is_dir():
        for jp in hist_dir.glob("v*.json"):
            try:
                hm = json.loads(jp.read_text(encoding="utf-8"))
                hm["isCurrent"] = (int(hm.get("version") or 0) == cur_ver)
                vers.append(hm)
            except Exception:
                continue
    vers.sort(key=lambda x: int(x.get("version") or 0), reverse=True)
    return {"ok": True, "currentVersion": cur_ver, "versions": vers}


def switch_artifact_version(topic_id: str, artifact_id: str, target_version: int) -> dict[str, Any]:
    """Pointer-based version switch without creating duplicate versions."""
    tid = _safe_id(topic_id, "default_topic")
    aid = _safe_id(artifact_id, "item")
    adir = _topic_artifacts_dir(tid) / aid
    hist_dir = adir / "history"
    mp = adir / "meta.json"
    tver = int(target_version)
    hmeta_p = hist_dir / f"v{tver}.json"
    if not hmeta_p.is_file() or not mp.is_file():
        return {"ok": False, "error": f"未找到版本 v{tver}"}
    hm = json.loads(hmeta_p.read_text(encoding="utf-8"))
    ext = str(hm.get("ext") or Path(str(hm.get("filename") or "content.txt")).suffix or ".txt")
    hcontent_p = hist_dir / f"v{tver}{ext}"
    if not hcontent_p.is_file():
        return {"ok": False, "error": f"版本 v{tver} 内容文件缺失"}
    src = hcontent_p.read_text(encoding="utf-8", errors="replace").strip()
    meta = json.loads(mp.read_text(encoding="utf-8"))
    fname = str(hm.get("filename") or meta.get("filename") or f"content{ext}")
    meta["version"] = tver
    meta["title"] = str(hm.get("title") or meta.get("title") or aid)
    meta["icon"] = str(hm.get("icon") or meta.get("icon") or "📄")
    meta["desc"] = str(hm.get("desc") or meta.get("desc") or "")
    meta["filename"] = fname
    meta["updated"] = str(hm.get("updated") or meta.get("updated") or _now_iso())
    meta["size"] = len((src + "\n").encode("utf-8"))
    meta["lines"] = src.count("\n") + 1
    _atomic_write(adir / fname, src + "\n")
    _atomic_write(mp, json.dumps(meta, ensure_ascii=False, indent=2) + "\n")
    return {"ok": True, "exists": True, **meta, "path": str(adir / fname), "content": src, "switchedTo": tver}


def delete_artifact(topic_id: str, artifact_id: str) -> dict[str, Any]:
    tid = _safe_id(topic_id, "default_topic")
    aid = _safe_id(artifact_id, "item")
    adir = _topic_artifacts_dir(tid) / aid
    if adir.is_dir():
        shutil.rmtree(adir, ignore_errors=True)
    if aid == "main_miniapp":
        try:
            miniapp_engine.delete_miniapp(topic_id)
        except Exception:
            pass
    return {"ok": True, "topicId": tid, "artifactId": aid, "deleted": True}


_FILE_LINK_RE = re.compile(r"\[([^\]]{1,120})\]\(file://(/[^)\s]+)\)")
_SENSITIVE_PATH_PARTS = {".ssh", ".aws", ".gnupg", "Keychains", "Cookies", ".env", "qq_keys.json", "qq_dbkey.json", "keys.json"}


def _is_safe_local_artifact_path(p: Path) -> bool:
    try:
        rp = p.resolve()
        home = Path.home().resolve()
        if rp != home and home not in rp.parents:
            return False
        if any(part in _SENSITIVE_PATH_PARTS for part in rp.parts):
            return False
        return rp.is_file() and rp.stat().st_size <= 2 * 1024 * 1024
    except Exception:
        return False


def ingest_local_file_as_artifact(topic_id: str, file_path: str, label: str = "") -> dict[str, Any]:
    """Read a real local file generated by CLI agents (agy/codex/claude) and mount it into the session Artifact Collection."""
    import urllib.parse
    raw_p = urllib.parse.unquote(str(file_path or "").strip())
    if raw_p.startswith("file://"):
        raw_p = raw_p[7:]
    if "#" in raw_p:
        raw_p = raw_p.split("#", 1)[0]
    p = Path(raw_p)
    if not _is_safe_local_artifact_path(p):
        return {"ok": False, "error": f"文件不存在或不在允许读取的目录内：{p.name}"}

    ext = p.suffix.lower()
    if ext in (".md", ".markdown"):
        kind, icon = "markdown", "📄"
    elif ext in (".html", ".htm"):
        kind, icon = "miniapp", "🌐"
    elif ext in (".py", ".js", ".ts", ".jsx", ".tsx", ".css", ".json", ".yaml", ".yml", ".sh", ".sql", ".csv", ".txt", ".xml", ".svg"):
        kind, icon = "code", "💻"
    else:
        return {"ok": False, "error": f"暂不支持预览该二进制格式 ({ext})，请用系统应用打开", "absPath": str(p)}

    text = p.read_text(encoding="utf-8", errors="replace")
    title = str(label or p.name).strip() or p.name
    aid = _safe_id(p.stem, "local_doc")
    return save_artifact(
        topic_id=topic_id,
        artifact_id=aid,
        kind=kind,
        title=title,
        icon=icon,
        desc=f"本地文件：{p}",
        content=text,
        filename=p.name,
    )


def extract_reasoning_and_blocks(raw_text: str) -> dict[str, Any]:
    """
    Separate a raw LLM response into three clean tracks:
      - reasoning: extracted <think>...</think> text (never shown in answer prose)
      - tool_calls: list of parsed ```tool_call JSON dicts
      - artifacts: list of parsed ```artifact / ```miniapp / full ```html dicts
      - clean_text: user-facing prose with reasoning/tool/artifact code blocks removed
    """
    txt = str(raw_text or "")
    reasoning_parts: list[str] = []

    def _cap_think(m: re.Match[str]) -> str:
        inner = m.group(1).strip()
        if inner:
            reasoning_parts.append(inner)
        return ""

    txt = _THINK_RE.sub(_cap_think, txt)

    tool_calls: list[dict[str, Any]] = []

    def _cap_tool(m: re.Match[str]) -> str:
        raw_j = m.group(1).strip()
        try:
            obj = json.loads(raw_j)
            if isinstance(obj, dict) and obj.get("tool"):
                tool_calls.append(obj)
            elif isinstance(obj, list):
                for it in obj:
                    if isinstance(it, dict) and it.get("tool"):
                        tool_calls.append(it)
        except Exception:
            pass
        return ""

    txt = _TOOL_CALL_RE.sub(_cap_tool, txt)

    artifacts: list[dict[str, Any]] = []

    def _cap_art(m: re.Match[str]) -> str:
        body = m.group(1).strip()
        meta: dict[str, Any] = {}
        mm = _ARTIFACT_META_RE.search(body[:1200])
        if mm:
            try:
                meta = json.loads(mm.group(1))
            except Exception:
                meta = {}
            body = (body[: mm.start()] + body[mm.end() :]).strip()
        if len(body) >= 5:
            artifacts.append(
                {
                    "artifactId": str(meta.get("id") or meta.get("artifactId") or "").strip(),
                    "kind": str(meta.get("kind") or "markdown").strip().lower(),
                    "title": str(meta.get("title") or "").strip(),
                    "icon": str(meta.get("icon") or "").strip(),
                    "desc": str(meta.get("desc") or "").strip(),
                    "filename": str(meta.get("filename") or "").strip(),
                    "content": body,
                }
            )
        return ""

    txt = _ARTIFACT_FENCE_RE.sub(_cap_art, txt)

    # Also capture legacy ```miniapp or standalone ```html documents
    if not artifacts:
        m_html, txt_after = miniapp_engine.extract_miniapp_from_reply(txt)
        if m_html:
            txt = txt_after
            artifacts.append(
                {
                    "artifactId": "main_miniapp",
                    "kind": "miniapp",
                    "title": "",
                    "icon": "",
                    "desc": "",
                    "filename": "index.html",
                    "content": m_html,
                }
            )

    local_files: list[dict[str, str]] = []
    seen_fp: set[str] = set()
    for m_fl in _FILE_LINK_RE.finditer(txt):
        lbl = m_fl.group(1).strip()
        fp = m_fl.group(2).strip()
        if fp and fp not in seen_fp:
            seen_fp.add(fp)
            local_files.append({"label": lbl, "path": fp})

    clean_text = re.sub(r"\n{3,}", "\n\n", txt).strip()
    return {
        "reasoning": "\n\n".join(reasoning_parts).strip(),
        "tool_calls": tool_calls,
        "artifacts": artifacts,
        "local_files": local_files,
        "clean_text": clean_text,
    }


def execute_tool(
    topic_id: str,
    tool_name: str,
    args: dict[str, Any],
    scope: dict[str, Any],
) -> dict[str, Any]:
    """Execute one scope-gated Agent tool and return structured observation."""
    t = str(tool_name or "").strip().lower()
    a = args if isinstance(args, dict) else {}

    if t == "search_vault":
        if not scope.get("vault", True):
            return {"ok": False, "error": "当前会话未开放 Obsidian 知识库权限"}
        import vault
        items = vault.ENGINE.search_notes(str(a.get("query") or ""), limit=int(a.get("limit") or 10))
        return {"ok": True, "count": len(items), "items": [{"title": x["title"], "relPath": x["relPath"], "snippet": x["snippet"]} for x in items]}

    if t == "read_vault_note":
        if not scope.get("vault", True):
            return {"ok": False, "error": "当前会话未开放 Obsidian 知识库权限"}
        import vault
        res = vault.ENGINE.get_note(str(a.get("relPath") or a.get("path") or ""))
        if not res.get("ok"):
            return res
        return {"ok": True, "title": res["title"], "relPath": res["relPath"], "content": str(res["content"])[:8000]}

    if t == "write_vault_note":
        if not scope.get("vault", True):
            return {"ok": False, "error": "当前会话未开放 Obsidian 知识库权限"}
        import vault
        rel = str(a.get("relPath") or a.get("path") or "").strip()
        if not rel:
            return {"ok": False, "error": "missing relPath"}
        res = vault.ENGINE.upsert_ai_section(rel, str(a.get("content") or ""), default_title=str(a.get("title") or ""))
        return res

    if t == "list_artifacts":
        arts = list_artifacts(topic_id)
        return {"ok": True, "count": len(arts), "artifacts": [{"artifactId": x["artifactId"], "kind": x["kind"], "title": x["title"], "version": x["version"]} for x in arts]}

    if t == "read_artifact":
        res = get_artifact(topic_id, str(a.get("artifactId") or a.get("id") or ""))
        if not res.get("exists"):
            return {"ok": False, "error": "artifact not found"}
        return {"ok": True, "artifactId": res["artifactId"], "title": res["title"], "kind": res["kind"], "content": str(res["content"])[:14000]}

    if t == "save_artifact":
        res = save_artifact(
            topic_id=topic_id,
            artifact_id=str(a.get("artifactId") or a.get("id") or ""),
            kind=str(a.get("kind") or "markdown"),
            title=str(a.get("title") or ""),
            icon=str(a.get("icon") or ""),
            desc=str(a.get("desc") or ""),
            content=str(a.get("content") or ""),
            filename=str(a.get("filename") or ""),
        )
        return res

    if t == "manage_todo":
        if not scope.get("todos", False):
            return {"ok": False, "error": "当前会话处于纯净模式，未开放四象限待办权限"}
        from vault import todo_md
        cmd = str(a.get("cmd") or "fetch").strip().lower()
        if cmd == "fetch":
            return todo_md.fetch_payload()
        return todo_md.execute_action(cmd=cmd, payload=a)

    if t == "propose_command":
        cmd_str = str(a.get("command") or "").strip()
        if not cmd_str:
            return {"ok": False, "error": "missing command"}
        cid = "cmd_" + uuid.uuid4().hex[:10]
        _PENDING_CMDS[cid] = {
            "cmdId": cid,
            "topicId": topic_id,
            "command": cmd_str,
            "reason": str(a.get("reason") or "执行本机工具任务").strip(),
            "cwd": str(a.get("cwd") or str(qw_common.vault_root())),
            "createdAt": _now_iso(),
        }
        return {"ok": True, "pendingConfirmation": True, **_PENDING_CMDS[cid]}

    return {"ok": False, "error": f"unknown tool: {t}"}


def execute_confirmed_command(cmd_id: str) -> dict[str, Any]:
    """Execute a command ONLY after the user explicitly clicked Approve in the UI."""
    item = _PENDING_CMDS.pop(str(cmd_id or "").strip(), None)
    if not item:
        return {"ok": False, "error": "该命令已执行或已过期"}
    try:
        proc = subprocess.run(
            ["/bin/zsh", "-lc", item["command"]],
            cwd=item.get("cwd") or str(qw_common.vault_root()),
            capture_output=True,
            text=True,
            timeout=30,
        )
        return {
            "ok": proc.returncode == 0,
            "cmdId": item["cmdId"],
            "command": item["command"],
            "returncode": proc.returncode,
            "stdout": (proc.stdout or "")[-6000:],
            "stderr": (proc.stderr or "")[-3000:],
        }
    except subprocess.TimeoutExpired:
        return {"ok": False, "cmdId": item["cmdId"], "command": item["command"], "error": "命令执行超时（30s）"}
    except Exception as ex:
        return {"ok": False, "cmdId": item["cmdId"], "command": item["command"], "error": str(ex)}


def build_agent_prompt_injection(topic_id: str, scope: dict[str, Any]) -> str:
    """Build universal Agent Artifact + Tool instructions (replaces task-specific hacks)."""
    arts = list_artifacts(topic_id)
    art_summary = ""
    if arts:
        lines = [f"- `{a['artifactId']}` [{a['kind']}] {a.get('icon','📄')} {a['title']} (v{a['version']})" for a in arts[:12]]
        art_summary = "\n【当前会话已产出的产物集合（主面板可随时切换预览）】\n" + "\n".join(lines) + "\n"

    enabled_tools = ["`list_artifacts`", "`read_artifact`", "`save_artifact`", "`propose_command`（需用户点击确认）"]
    if scope.get("vault", True):
        enabled_tools.extend(["`search_vault`", "`read_vault_note`", "`write_vault_note`"])
    if scope.get("todos", False):
        enabled_tools.append("`manage_todo`")

    return (
        "\n【通用本地 Agent 与多产物工作台协议】\n"
        "1. **产物交付规范（任何文档/PPT/简历/报告/代码/小程序都适用）**：\n"
        "   - 当需要产出任何可预览或可保存的成果（交互小程序、HTML 幻灯片/PPT、可打印简历、分析报告 Markdown、脚本代码等），请用 ```artifact ... ``` 包裹，首行附带元信息注释：\n"
        "     `<!-- artifact: {\"id\":\"英文或中文标识\",\"kind\":\"miniapp|html_doc|slides|markdown|code\",\"title\":\"标题\",\"icon\":\"📄\",\"filename\":\"文件名\"} -->`\n"
        "   - 系统会自动折叠过程代码并将产物收录进本会话的「📦 产物集合」挂载到左侧主面板预览；**对话正文里只写简洁清晰的结论与说明，不要在正文里贴大段源码**。\n"
        "   - 如需在交互网页/小程序中使用工作台能力，可直接调用 `window.WorkbenchSDK`（`storage.get/set`, `httpFetch`, `askAI`, `searchVault`, `toast`）。\n"
        f"2. **可用原子工具（当前会话开放：{', '.join(enabled_tools)}）**：\n"
        "   - 如需先查知识库、读已有产物或提议执行本机命令（如用 Python 生成 `.pptx`/`.docx`/`.pdf`），可输出 ```tool_call\n{\"tool\":\"工具名\",\"args\":{...}}\n```，系统执行后会把结果返回给你继续下一步。\n"
        + art_summary
    )


def capabilities_overview() -> dict[str, Any]:
    """Return unified Capabilities Hub overview (installed mini-apps, session artifacts, tools)."""
    apps = miniapp_engine.list_miniapps()
    all_artifacts: list[dict[str, Any]] = []
    root = artifacts_root()
    if root.is_dir():
        for tdir in sorted(root.iterdir()):
            if not tdir.is_dir() or tdir.name.startswith("."):
                continue
            for sub in sorted(tdir.iterdir()):
                mp = sub / "meta.json"
                if mp.is_file():
                    try:
                        all_artifacts.append(json.loads(mp.read_text(encoding="utf-8")))
                    except Exception:
                        pass
    all_artifacts.sort(key=lambda x: str(x.get("updated") or ""), reverse=True)
    tools_list = [
        {"id": "search_vault", "icon": "📚", "name": "Obsidian 知识库检索与读写", "scope": "vault", "desc": "按需检索与安全分区写入 Vault 笔记"},
        {"id": "save_artifact", "icon": "📦", "name": "多类型产物画布引擎", "scope": "always", "desc": "支持小程序、HTML PPT/简历、Markdown 报告、代码文件预览与版本切换"},
        {"id": "http_fetch", "icon": "🌐", "name": "公网免跨域代理（httpFetch）", "scope": "network", "desc": "供小程序安全访问公网接口，自动屏蔽真实内网"},
        {"id": "ask_ai", "icon": "🤖", "name": "小程序内置 AI 调用（askAI）", "scope": "ai", "desc": "小程序内部复用工作台已配置的大模型"},
        {"id": "propose_command", "icon": "⚡", "name": "受控本机命令执行（需确认）", "scope": "confirm", "desc": "可调用本机 Python/工具生成 Office/PDF 等文件，执行前必须人工点击允许"},
        {"id": "manage_todo", "icon": "🗂️", "name": "四象限待办联动", "scope": "todos", "desc": "仅在开放范围勾选「待办」时启用"},
    ]
    return {
        "ok": True,
        "miniapps": apps,
        "artifacts": all_artifacts[:60],
        "tools": tools_list,
    }
