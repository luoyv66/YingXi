#!/usr/bin/env python3
"""
Mini-App Studio Engine (L1 + L2) for 四象限工作台.
Stores user/AI-built interactive HTML/CSS/JS mini-apps inside Obsidian Vault:
  vaults/四象限工作台/99_系统与模板/小程序/<app_id>/
    ├── index.html   (self-contained runnable mini-app)
    ├── meta.json    (title, icon, desc, version, updated)
    └── data.json    (persistent KV store for WorkbenchSDK.storage)

Also provides:
  - AI reply HTML extractor (```miniapp or full ```html document)
  - Prompt injection (teaches AI WorkbenchSDK + passes current source for iteration)
  - Safe CORS-free public HTTP proxy (blocks loopback/private/link-local IPs)
"""

from __future__ import annotations

import datetime as dt
import ipaddress
import json
import os
import re
import shutil
import socket
import ssl
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

import qw_common

_SAFE_ID_RE = re.compile(r"[^A-Za-z0-9_\-\u4e00-\u9fff]+")
_MINIAPP_FENCE_RE = re.compile(r"```miniapp\s*\r?\n(.*?)```", re.S | re.I)
_HTML_FENCE_RE = re.compile(r"```html\s*\r?\n(.*?)```", re.S | re.I)
_META_COMMENT_RE = re.compile(r"<!--\s*miniapp\s*:\s*(\{.*?\})\s*-->", re.S | re.I)
_TITLE_TAG_RE = re.compile(r"<title[^>]*>(.*?)</title>", re.S | re.I)


def _now_iso() -> str:
    return dt.datetime.now().astimezone().isoformat(timespec="seconds")


def miniapps_root() -> Path:
    d = qw_common.vault_root() / "99_系统与模板" / "小程序"
    d.mkdir(parents=True, exist_ok=True)
    return d


def safe_app_id(raw_id: str) -> str:
    s = _SAFE_ID_RE.sub("_", str(raw_id or "").strip()).strip("_")
    return s[:64] if s else "default_app"


def _app_dir(app_id: str) -> Path:
    return miniapps_root() / safe_app_id(app_id)


def _atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp.{os.getpid()}")
    with tmp.open("w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
    os.replace(tmp, path)


def get_miniapp(app_id: str) -> dict[str, Any]:
    aid = safe_app_id(app_id)
    d = _app_dir(aid)
    html_p = d / "index.html"
    meta_p = d / "meta.json"
    if not html_p.is_file():
        return {"ok": True, "exists": False, "appId": aid}
    meta: dict[str, Any] = {}
    if meta_p.is_file():
        try:
            meta = json.loads(meta_p.read_text(encoding="utf-8"))
        except Exception:
            meta = {}
    html = html_p.read_text(encoding="utf-8", errors="replace")
    return {
        "ok": True,
        "exists": True,
        "appId": aid,
        "title": str(meta.get("title") or "自定义小程序"),
        "icon": str(meta.get("icon") or "🧩"),
        "desc": str(meta.get("desc") or ""),
        "version": int(meta.get("version") or 1),
        "updated": str(meta.get("updated") or ""),
        "path": str(html_p),
        "html": html,
    }


def list_miniapps() -> list[dict[str, Any]]:
    root = miniapps_root()
    out: list[dict[str, Any]] = []
    for sub in sorted(root.iterdir()):
        if not sub.is_dir() or sub.name.startswith("."):
            continue
        html_p = sub / "index.html"
        if not html_p.is_file():
            continue
        meta: dict[str, Any] = {}
        meta_p = sub / "meta.json"
        if meta_p.is_file():
            try:
                meta = json.loads(meta_p.read_text(encoding="utf-8"))
            except Exception:
                meta = {}
        out.append(
            {
                "appId": sub.name,
                "title": str(meta.get("title") or sub.name),
                "icon": str(meta.get("icon") or "🧩"),
                "desc": str(meta.get("desc") or ""),
                "version": int(meta.get("version") or 1),
                "updated": str(meta.get("updated") or ""),
                "size": html_p.stat().st_size,
            }
        )
    out.sort(key=lambda x: x.get("updated") or "", reverse=True)
    return out


def save_miniapp(
    app_id: str,
    html: str,
    title: str = "",
    icon: str = "",
    desc: str = "",
) -> dict[str, Any]:
    aid = safe_app_id(app_id)
    src = str(html or "").strip()
    if not src:
        return {"ok": False, "error": "empty-html"}
    d = _app_dir(aid)
    d.mkdir(parents=True, exist_ok=True)
    meta_p = d / "meta.json"
    prev: dict[str, Any] = {}
    if meta_p.is_file():
        try:
            prev = json.loads(meta_p.read_text(encoding="utf-8"))
        except Exception:
            prev = {}

    # Parse optional <!-- miniapp: {...} --> metadata comment
    m_meta = _META_COMMENT_RE.search(src[:1000])
    parsed_meta: dict[str, Any] = {}
    if m_meta:
        try:
            parsed_meta = json.loads(m_meta.group(1))
        except Exception:
            parsed_meta = {}

    if not title:
        title = str(parsed_meta.get("title") or "").strip()
    if not title:
        m_t = _TITLE_TAG_RE.search(src[:2000])
        if m_t:
            title = re.sub(r"<[^>]+>", "", m_t.group(1)).strip()
    if not title:
        title = str(prev.get("title") or "自定义小程序")

    if not icon:
        icon = str(parsed_meta.get("icon") or prev.get("icon") or "🧩").strip()
    if not desc:
        desc = str(parsed_meta.get("desc") or prev.get("desc") or "").strip()

    hist_dir = d / "history"
    hist_dir.mkdir(parents=True, exist_ok=True)

    # Ensure previous active version is preserved in history/ before creating a new version
    prev_html_p = d / "index.html"
    prev_ver = int(prev.get("version") or 0)
    if prev_html_p.is_file() and prev_ver > 0 and not (hist_dir / f"v{prev_ver}.html").is_file():
        try:
            old_src = prev_html_p.read_text(encoding="utf-8", errors="replace")
            _atomic_write(hist_dir / f"v{prev_ver}.html", old_src)
            hmeta_old = {
                "version": prev_ver,
                "title": str(prev.get("title") or title)[:60],
                "icon": str(prev.get("icon") or icon)[:8],
                "desc": str(prev.get("desc") or "")[:160],
                "updated": str(prev.get("updated") or _now_iso()),
                "size": len(old_src.encode("utf-8")),
                "lines": old_src.count("\n") + 1,
            }
            _atomic_write(hist_dir / f"v{prev_ver}.json", json.dumps(hmeta_old, ensure_ascii=False, indent=2) + "\n")
        except Exception:
            pass

    existing_vers = [int(re.sub(r"\D+", "", p.stem) or 0) for p in hist_dir.glob("v*.json")]
    max_existing = max([int(prev.get("maxVersion") or 0), prev_ver, *existing_vers] or [0])
    ver = max_existing + 1
    now_s = _now_iso()

    meta = {
        "appId": aid,
        "title": title[:60],
        "icon": icon[:8],
        "desc": desc[:160],
        "version": ver,
        "maxVersion": ver,
        "updated": now_s,
    }
    _atomic_write(d / "index.html", src + "\n")
    _atomic_write(meta_p, json.dumps(meta, ensure_ascii=False, indent=2) + "\n")

    # Always store this version snapshot in history/v{ver} (keep latest 20)
    try:
        _atomic_write(hist_dir / f"v{ver}.html", src + "\n")
        hmeta = {
            "version": ver,
            "title": meta["title"],
            "icon": meta["icon"],
            "desc": meta["desc"],
            "updated": now_s,
            "size": len((src + "\n").encode("utf-8")),
            "lines": src.count("\n") + 1,
        }
        _atomic_write(hist_dir / f"v{ver}.json", json.dumps(hmeta, ensure_ascii=False, indent=2) + "\n")
        hfiles = sorted(hist_dir.glob("v*.json"), key=lambda p: int(re.sub(r"\D+", "", p.stem) or 0), reverse=True)
        for stale in hfiles[20:]:
            stale.unlink(missing_ok=True)
            (hist_dir / f"{stale.stem}.html").unlink(missing_ok=True)
    except Exception:
        pass

    return {
        "ok": True,
        "exists": True,
        **meta,
        "path": str(d / "index.html"),
        "html": src,
    }


def list_miniapp_history(app_id: str) -> dict[str, Any]:
    aid = safe_app_id(app_id)
    d = _app_dir(aid)
    cur = get_miniapp(aid)
    if not cur.get("exists"):
        return {"ok": True, "appId": aid, "currentVersion": 0, "versions": []}
    cur_ver = int(cur.get("version") or 1)
    versions_by_num: dict[int, dict[str, Any]] = {}
    hist_dir = d / "history"
    if hist_dir.is_dir():
        for jp in hist_dir.glob("v*.json"):
            try:
                hm = json.loads(jp.read_text(encoding="utf-8"))
                vnum = int(hm.get("version") or 0)
                if vnum > 0 and (hist_dir / f"v{vnum}.html").is_file():
                    hm["isCurrent"] = (vnum == cur_ver)
                    versions_by_num[vnum] = hm
            except Exception:
                continue
    if cur_ver not in versions_by_num:
        cur_html = str(cur.get("html") or "")
        versions_by_num[cur_ver] = {
            "version": cur_ver,
            "title": cur.get("title") or "自定义小程序",
            "icon": cur.get("icon") or "🧩",
            "desc": cur.get("desc") or "",
            "updated": cur.get("updated") or "",
            "size": len(cur_html.encode("utf-8")),
            "lines": cur_html.count("\n") + 1,
            "isCurrent": True,
        }
    versions = sorted(versions_by_num.values(), key=lambda x: int(x.get("version") or 0), reverse=True)
    return {
        "ok": True,
        "appId": aid,
        "currentVersion": cur_ver,
        "versions": versions,
    }


def rollback_miniapp(app_id: str, target_version: int) -> dict[str, Any]:
    """Switch active version pointer directly to target_version without creating a duplicate version."""
    aid = safe_app_id(app_id)
    d = _app_dir(aid)
    hist_dir = d / "history"
    meta_p = d / "meta.json"
    tver = int(target_version)
    hist_html = hist_dir / f"v{tver}.html"
    hist_meta_p = hist_dir / f"v{tver}.json"
    if not hist_html.is_file():
        return {"ok": False, "error": f"未找到历史版本 v{tver}"}

    prev: dict[str, Any] = {}
    if meta_p.is_file():
        try:
            prev = json.loads(meta_p.read_text(encoding="utf-8"))
        except Exception:
            prev = {}

    # Preserve current active version in history/ if not yet snapshotted
    cur_ver = int(prev.get("version") or 0)
    cur_html_p = d / "index.html"
    if cur_ver > 0 and cur_html_p.is_file() and not (hist_dir / f"v{cur_ver}.html").is_file():
        try:
            cur_src = cur_html_p.read_text(encoding="utf-8", errors="replace")
            _atomic_write(hist_dir / f"v{cur_ver}.html", cur_src)
            _atomic_write(
                hist_dir / f"v{cur_ver}.json",
                json.dumps(
                    {
                        "version": cur_ver,
                        "title": str(prev.get("title") or "自定义小程序")[:60],
                        "icon": str(prev.get("icon") or "🧩")[:8],
                        "desc": str(prev.get("desc") or "")[:160],
                        "updated": str(prev.get("updated") or _now_iso()),
                        "size": len(cur_src.encode("utf-8")),
                        "lines": cur_src.count("\n") + 1,
                    },
                    ensure_ascii=False,
                    indent=2,
                ) + "\n",
            )
        except Exception:
            pass

    target_src = hist_html.read_text(encoding="utf-8", errors="replace").strip()
    hm: dict[str, Any] = {}
    if hist_meta_p.is_file():
        try:
            hm = json.loads(hist_meta_p.read_text(encoding="utf-8"))
        except Exception:
            hm = {}

    existing_vers = [int(re.sub(r"\D+", "", p.stem) or 0) for p in hist_dir.glob("v*.json")]
    max_v = max([int(prev.get("maxVersion") or 0), cur_ver, tver, *existing_vers] or [tver])
    meta = {
        "appId": aid,
        "title": str(hm.get("title") or prev.get("title") or "自定义小程序")[:60],
        "icon": str(hm.get("icon") or prev.get("icon") or "🧩")[:8],
        "desc": str(hm.get("desc") or prev.get("desc") or "")[:160],
        "version": tver,
        "maxVersion": max_v,
        "updated": str(hm.get("updated") or _now_iso()),
    }
    _atomic_write(d / "index.html", target_src + "\n")
    _atomic_write(meta_p, json.dumps(meta, ensure_ascii=False, indent=2) + "\n")
    return {
        "ok": True,
        "exists": True,
        **meta,
        "path": str(d / "index.html"),
        "html": target_src,
        "switchedTo": tver,
    }


def delete_miniapp(app_id: str) -> dict[str, Any]:
    aid = safe_app_id(app_id)
    d = _app_dir(aid)
    if d.is_dir():
        shutil.rmtree(d, ignore_errors=True)
    return {"ok": True, "appId": aid, "deleted": True}


def kv_op(app_id: str, op: str, key: str = "", value: Any = None) -> dict[str, Any]:
    aid = safe_app_id(app_id)
    d = _app_dir(aid)
    d.mkdir(parents=True, exist_ok=True)
    dp = d / "data.json"
    store: dict[str, Any] = {}
    if dp.is_file():
        try:
            loaded = json.loads(dp.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                store = loaded
        except Exception:
            store = {}

    op_l = str(op or "get_all").strip().lower()
    if op_l == "get":
        return {"ok": True, "key": key, "value": store.get(key), "exists": key in store}
    if op_l == "set":
        if not key:
            return {"ok": False, "error": "missing-key"}
        store[str(key)] = value
        _atomic_write(dp, json.dumps(store, ensure_ascii=False, indent=2) + "\n")
        return {"ok": True, "key": key}
    if op_l == "delete":
        store.pop(str(key), None)
        _atomic_write(dp, json.dumps(store, ensure_ascii=False, indent=2) + "\n")
        return {"ok": True, "key": key}
    return {"ok": True, "data": store}


_TUN_FAKE_IP_NET = ipaddress.ip_network("198.18.0.0/15")


def _is_blocked_ip(ip_str: str) -> bool:
    try:
        ip = ipaddress.ip_address(ip_str)
        # Allow macOS Clash/Mihomo/Surge TUN Fake-IP range (198.18.0.0/15) for public domains
        if isinstance(ip, ipaddress.IPv4Address) and ip in _TUN_FAKE_IP_NET:
            return False
        return (
            ip.is_private
            or ip.is_loopback
            or ip.is_link_local
            or ip.is_multicast
            or ip.is_reserved
            or ip.is_unspecified
        )
    except ValueError:
        return True


def http_fetch_proxy(
    url: str,
    method: str = "GET",
    headers: dict[str, str] | None = None,
    body: str | None = None,
    timeout: float = 10.0,
) -> dict[str, Any]:
    """Safe CORS-free public HTTP fetch proxy for mini-apps (blocks private/loopback/metadata IPs)."""
    target = str(url or "").strip()
    parsed = urllib.parse.urlparse(target)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        return {"ok": False, "status": 400, "error": "仅允许 http/https 公网地址"}

    host = parsed.hostname.lower()
    if host in ("localhost", "localhost.localdomain") or host.endswith(".local"):
        return {"ok": False, "status": 403, "error": "禁止访问本机或内网地址"}

    try:
        infos = socket.getaddrinfo(host, parsed.port or (443 if parsed.scheme == "https" else 80), type=socket.SOCK_STREAM)
        if not infos:
            return {"ok": False, "status": 502, "error": "域名解析失败"}
        for info in infos:
            ip_s = info[4][0]
            if _is_blocked_ip(ip_s):
                return {"ok": False, "status": 403, "error": f"出于安全限制，禁止小程序访问内网/环回地址 ({host})"}
    except Exception as ex:
        return {"ok": False, "status": 502, "error": f"域名解析失败：{ex}"}

    m = str(method or "GET").upper()
    if m not in ("GET", "POST", "PUT", "DELETE", "PATCH", "HEAD"):
        m = "GET"

    req_headers = {"User-Agent": "QuadrantWorkbench-MiniApp/1.0"}
    if isinstance(headers, dict):
        for k, v in headers.items():
            kl = str(k).strip().lower()
            if kl in ("host", "cookie", "authorization"):
                continue
            req_headers[str(k).strip()] = str(v)

    data_bytes = body.encode("utf-8") if (body is not None and m not in ("GET", "HEAD")) else None
    req = urllib.request.Request(target, data=data_bytes, headers=req_headers, method=m)
    try:
        with urllib.request.urlopen(req, timeout=min(max(2.0, float(timeout)), 15.0)) as resp:
            raw = resp.read(2 * 1024 * 1024 + 1)
            if len(raw) > 2 * 1024 * 1024:
                return {"ok": False, "status": 413, "error": "响应体超过 2MB 上限"}
            ct = str(resp.headers.get("Content-Type") or "")
            text = raw.decode("utf-8", errors="replace")
            return {"ok": True, "status": resp.status, "contentType": ct, "text": text}
    except urllib.error.HTTPError as he:
        err_body = ""
        try:
            err_body = he.read(65536).decode("utf-8", errors="replace")
        except Exception:
            pass
        return {"ok": False, "status": he.code, "error": f"HTTP {he.code}", "text": err_body}
    except ssl.SSLError as se:
        return {"ok": False, "status": 502, "error": f"SSL 错误：{se}"}
    except Exception as ex:
        return {"ok": False, "status": 502, "error": f"请求失败：{ex}"}


def extract_miniapp_from_reply(reply_text: str) -> tuple[str | None, str]:
    """
    Detect a runnable ```miniapp (or full ```html document) block in an AI reply.
    Returns (extracted_html_or_None, cleaned_reply_text).
    """
    txt = str(reply_text or "")
    m = _MINIAPP_FENCE_RE.search(txt)
    matched_html = None
    if m:
        cand = m.group(1).strip()
        if len(cand) >= 40 and ("<" in cand and ">" in cand):
            matched_html = cand
            cleaned = txt[: m.start()].rstrip() + "\n\n" + txt[m.end() :].lstrip()
            return matched_html, cleaned.strip()

    # Fallback: full standalone ```html document (must look like an interactive page)
    m2 = _HTML_FENCE_RE.search(txt)
    if m2:
        cand = m2.group(1).strip()
        low = cand[:600].lower()
        if len(cand) >= 120 and ("<!doctype html" in low or "<html" in low) and ("<script" in cand.lower() or "<canvas" in cand.lower() or "<style" in cand.lower()):
            matched_html = cand
            cleaned = txt[: m2.start()].rstrip() + "\n\n" + txt[m2.end() :].lstrip()
            return matched_html, cleaned.strip()

    return None, txt


def build_miniapp_prompt_injection(topic_id: str) -> str:
    """Inject Mini-App Studio capability instructions + existing mini-app source for conversational iteration."""
    existing = get_miniapp(topic_id)
    sdk_doc = (
        "\n【小程序工坊能力（Mini-App Studio L1+L2）】\n"
        "当用户想创建一个可交互的小程序、网页工具、画板、本地天气、番茄钟、记账本、计算器、图表、小游戏，或修改当前已挂载的小程序时：\n"
        "1. 请直接输出**一个**完整可独立运行的单文件 HTML5/CSS/JS，并用 ```miniapp ... ``` 代码块包裹（首行可加 `<!-- miniapp: {\"title\":\"标题\",\"icon\":\"🎨\",\"desc\":\"简介\"} -->`）。\n"
        "2. 系统会自动将其安全挂载到左侧主面板的隔离沙箱中立即运行，无需用户手动复制代码！\n"
        "3. 设计要求：现代 Apple/macOS 精致质感，自适应 100% 宽高（`box-sizing:border-box; margin:0`），纯原生 HTML/CSS/Canvas/JS 实现（不依赖外网 CDN 脚本），交互完整流畅。\n"
        "4. 内置 `window.WorkbenchSDK`（全部返回 Promise，可直接使用）：\n"
        "   - `await WorkbenchSDK.storage.get(key, defaultVal)` / `await WorkbenchSDK.storage.set(key, val)` / `await WorkbenchSDK.storage.getAll()`：数据持久化到 Obsidian Vault，重启不丢。\n"
        "   - `await WorkbenchSDK.httpFetch(url, { method, headers, body })`：免跨域(CORS)公网请求代理，返回 `{ ok, status, text, json }`（例如天气可用 Open-Meteo `https://geocoding-api.open-meteo.com/v1/search?name=北京&count=1&language=zh` 与 `https://api.open-meteo.com/v1/forecast?latitude=...&longitude=...&current_weather=true&daily=...&timezone=auto`）。\n"
        "   - `await WorkbenchSDK.askAI(prompt, { system })`：直接调用用户工作台已配置的大模型并返回文本。\n"
        "   - `await WorkbenchSDK.searchVault(query)`：检索用户 Obsidian 知识库笔记。\n"
        "   - `WorkbenchSDK.toast(msg)`：弹出工作台提示。\n"
        "5. 如果用户只是普通聊天、讨论问题或明确要求“服务器 SSH 状态监控面板”，则正常回复即可，不必输出 ```miniapp 代码块。\n"
    )
    if existing.get("exists") and existing.get("html"):
        cur_src = str(existing["html"])[:16000]
        sdk_doc += (
            f"\n【当前话题已挂载小程序：「{existing.get('title')}」（v{existing.get('version')}）】\n"
            "如果用户要求修改/升级/修复该小程序，请基于下方当前完整源码直接输出更新后的完整 ```miniapp 代码块：\n"
            f"```html\n{cur_src}\n```\n"
        )
    return sdk_doc
