#!/usr/bin/env python3
"""
四象限工作台 · 本地实时流式输出服务（仅监听 127.0.0.1:18791，绝不对外网暴露）
- 为 WKWebView 前端提供真正的逐字 SSE 流式输出（OpenAI Chat/Responses、Anthropic、Codex++、CC Switch、官方 CLI）；
- 在首个 token 输出前立即推送「已溯源原文」事件，报错时立即返回明确错误事件，绝不卡死或静默吞错。
"""
from __future__ import annotations

import json
import os
import sys
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR / "tools"))

import ai_gateway  # noqa: E402
import chat_assistant  # noqa: E402

HOST = "127.0.0.1"
PORT = 18791


class StreamHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt: str, *args: Any) -> None:
        return

    def _cors_headers(self) -> None:
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")

    def do_OPTIONS(self) -> None:
        self.send_response(204)
        self._cors_headers()
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_GET(self) -> None:
        if self.path.startswith("/health"):
            body = json.dumps({"ok": True, "port": PORT}).encode("utf-8")
            self.send_response(200)
            self._cors_headers()
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Connection", "close")
            self.end_headers()
            self.wfile.write(body)
            return
        if self.path.startswith("/avatar_file/"):
            import urllib.parse
            import qw_common
            raw_name = urllib.parse.unquote(self.path[len("/avatar_file/"):].split("?", 1)[0])
            safe_name = Path(raw_name).name
            if not safe_name or safe_name in (".", "..") or "/" in safe_name or "\\" in safe_name:
                self.send_response(400)
                self._cors_headers()
                self.end_headers()
                return
            fpath = qw_common.avatars_dir() / safe_name
            if not fpath.is_file():
                self.send_response(404)
                self._cors_headers()
                self.end_headers()
                return
            try:
                blob = fpath.read_bytes()
                ctype = "image/png" if (safe_name.lower().endswith(".png") or blob.startswith(b"\x89PNG")) else "image/jpeg"
                self.send_response(200)
                self._cors_headers()
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(blob)))
                self.send_header("Cache-Control", "public, max-age=86400")
                self.send_header("Connection", "close")
                self.end_headers()
                self.wfile.write(blob)
            except Exception:
                self.send_response(500)
                self._cors_headers()
                self.end_headers()
            return
        if self.path.startswith("/avatars"):
            import qw_common
            self._send_json(200, {
                "ok": True,
                "avatars": qw_common.load_avatars_map(),
                "owner": qw_common.get_owner_identity(),
            })
            return
        if self.path.startswith("/wx_emojis"):
            import wx_emoji_assets
            self._send_json(200, {"ok": True, "emojis": wx_emoji_assets.ensure_wx_emoji_map()})
            return
        if self.path.startswith("/wx_media_proxy"):
            self._handle_wx_media_proxy()
            return
        if self.path.startswith("/vault/"):
            self._handle_vault_get()
            return
        if self.path.startswith("/todos/"):
            self._handle_todos_get()
            return
        if self.path.startswith("/miniapps/"):
            self._handle_miniapps_get()
            return
        if self.path.startswith("/artifacts/"):
            self._handle_artifacts_get()
            return
        if self.path.startswith("/capabilities/"):
            self._handle_capabilities_get()
            return
        if self.path.startswith("/identities/list"):
            import identity_graph
            self._send_json(200, identity_graph.list_links())
            return
        if self.path.startswith("/onboarding/status"):
            import onboarding_check
            self._send_json(200, onboarding_check.get_onboarding_status())
            return
        if self.path.startswith("/mainlines/list"):
            import mainline_store
            self._send_json(200, {"ok": True, "mainlines": mainline_store.list_mainlines()})
            return
        if self.path.startswith("/mainlines/intel/tree"):
            import urllib.parse
            import mainline_store
            parsed = urllib.parse.urlparse(self.path)
            qs = urllib.parse.parse_qs(parsed.query)
            mid = (qs.get("mainlineId") or [""])[0]
            bid = (qs.get("branchId") or [""])[0]
            skey = (qs.get("sourceKey") or [""])[0]
            inc_arch = ((qs.get("includeArchived") or ["0"])[0] in ("1", "true", "yes"))
            self._send_json(200, mainline_store.get_intel_tree(mid, bid=bid, source_key=skey, include_archived=inc_arch))
            return
        if self.path.startswith("/tasks/onboarding_overview"):
            import task_manager
            self._send_json(200, task_manager.ENGINE.get_onboarding_overview())
            return
        if self.path.startswith("/tasks/state"):
            import urllib.parse
            import task_manager
            parsed = urllib.parse.urlparse(self.path)
            qs = urllib.parse.parse_qs(parsed.query)
            since_seq = int((qs.get("since_seq") or ["0"])[0] or 0)
            self._send_json(200, task_manager.ENGINE.get_state(since_seq=since_seq))
            return
        if self.path.startswith("/sync_policy"):
            import task_manager
            self._send_json(200, {"ok": True, "policy": task_manager.load_sync_policy()})
            return
        if self.path.startswith("/briefing_config"):
            import daily_briefing
            self._send_json(200, {
                "ok": True,
                "config": daily_briefing.load_briefing_config(),
                "presetDomains": list(daily_briefing.PRESET_FOCUS_DOMAINS.keys()),
            })
            return
        if self.path.startswith("/briefing/state"):
            import urllib.parse
            import briefing_digest
            parsed = urllib.parse.urlparse(self.path)
            qs = urllib.parse.parse_qs(parsed.query)
            snap_q = str((qs.get("snap_id") or [""])[0] or "").strip()
            dig = briefing_digest.build_digest()
            lat_id, lat_md = briefing_digest.read_briefing_markdown("")
            t_id, t_md = (briefing_digest.read_briefing_markdown(snap_q) if snap_q else (lat_id, lat_md))
            self._send_json(200, {
                "ok": True,
                "digest": dig,
                "latestId": lat_id,
                "latestMd": lat_md,
                "targetId": t_id,
                "targetMd": t_md,
            })
            return
        if self.path.startswith("/widgets/secrets"):
            import widget_engine
            self._send_json(200, {"ok": True, "secrets": widget_engine.list_secrets_masked()})
            return
        if self.path.startswith("/module_models"):
            import qw_common
            self._send_json(200, {"ok": True, "moduleModels": qw_common.load_module_models()})
            return
        self.send_response(404)
        self._cors_headers()
        self.send_header("Content-Length", "0")
        self.end_headers()

    def _send_json(self, status: int, obj: dict[str, Any]) -> None:
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self._cors_headers()
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(body)

    def _handle_export_doc(self) -> None:
        import datetime as dt
        import re
        import subprocess
        try:
            clen = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(clen).decode("utf-8", errors="replace") if clen > 0 else "{}"
            req = json.loads(raw)
        except Exception as ex:
            self._send_json(400, {"ok": False, "error": f"参数解析失败：{ex}"})
            return

        content = str(req.get("content") or "").strip()
        raw_title = str(req.get("title") or "").strip()
        reveal = bool(req.get("reveal", True))
        if not content:
            self._send_json(400, {"ok": False, "error": "导出内容为空"})
            return

        # Infer clean filename from first Markdown heading or passed title
        if not raw_title:
            for ln in content.splitlines():
                s = ln.strip().lstrip("#").strip()
                if s:
                    raw_title = s
                    break
        safe_title = re.sub(r'[\\/:*?"<>|\r\n]+', "_", raw_title or "AI分析文档").strip("._ ")[:48] or "AI分析文档"
        date_str = dt.datetime.now().strftime("%Y-%m-%d_%H%M")
        filename = f"{date_str}_{safe_title}.md"

        # Pop native macOS Finder folder chooser (pre-seeded with last chosen directory)
        prefs_file = Path.home() / ".quadrant_workbench" / "export_prefs.json"
        last_dir = ""
        if prefs_file.is_file():
            try:
                last_dir = str((json.loads(prefs_file.read_text(encoding="utf-8")) or {}).get("lastDir") or "")
            except Exception:
                last_dir = ""

        default_loc = ""
        if last_dir and Path(last_dir).is_dir():
            esc = last_dir.replace("\\", "\\\\").replace('"', '\\"')
            default_loc = f' default location (POSIX file "{esc}")'
        script = f'POSIX path of (choose folder with prompt "选择要保存文档的文件夹"{default_loc})'
        try:
            proc = subprocess.run(["osascript", "-e", script], capture_output=True, text=True, timeout=120)
            if proc.returncode != 0 or not proc.stdout.strip():
                self._send_json(200, {"ok": False, "cancelled": True, "error": "已取消选择文件夹"})
                return
            chosen_dir = Path(proc.stdout.strip())
            chosen_dir.mkdir(parents=True, exist_ok=True)
            out_path = chosen_dir / filename
            out_path.write_text(content + "\n", encoding="utf-8")
            try:
                prefs_file.parent.mkdir(parents=True, exist_ok=True)
                prefs_file.write_text(json.dumps({"lastDir": str(chosen_dir)}, ensure_ascii=False), encoding="utf-8")
            except Exception:
                pass
            if reveal:
                subprocess.Popen(["open", "-R", str(out_path)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            self._send_json(200, {"ok": True, "path": str(out_path), "filename": filename, "dir": str(chosen_dir)})
        except Exception as ex:
            self._send_json(500, {"ok": False, "error": f"保存失败：{ex}"})

    def _handle_capabilities_get(self) -> None:
        import agent_runtime
        try:
            self._send_json(200, agent_runtime.capabilities_overview())
        except Exception as ex:
            self._send_json(500, {"ok": False, "error": f"capabilities error: {ex}"})

    def _handle_artifacts_get(self) -> None:
        import urllib.parse
        import agent_runtime

        parsed = urllib.parse.urlparse(self.path)
        qs = urllib.parse.parse_qs(parsed.query)
        tid = str((qs.get("topicId") or [""])[0] or "").strip()
        aid = str((qs.get("artifactId") or qs.get("id") or [""])[0] or "").strip()
        try:
            if parsed.path.startswith("/artifacts/list"):
                if not tid:
                    self._send_json(400, {"ok": False, "error": "missing topicId"})
                    return
                items = agent_runtime.list_artifacts(tid)
                self._send_json(200, {"ok": True, "topicId": tid, "items": items})
                return
            if parsed.path.startswith("/artifacts/get"):
                if not tid or not aid:
                    self._send_json(400, {"ok": False, "error": "missing topicId or artifactId"})
                    return
                self._send_json(200, agent_runtime.get_artifact(tid, aid))
                return
            if parsed.path.startswith("/artifacts/history"):
                if not tid or not aid:
                    self._send_json(400, {"ok": False, "error": "missing topicId or artifactId"})
                    return
                self._send_json(200, agent_runtime.list_artifact_history(tid, aid))
                return
            self._send_json(404, {"ok": False, "error": "unknown artifacts route"})
        except Exception as ex:
            self._send_json(500, {"ok": False, "error": f"artifacts error: {ex}"})

    def _handle_artifacts_post(self) -> None:
        import agent_runtime

        try:
            clen = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(clen).decode("utf-8", errors="replace") if clen > 0 else "{}"
            req = json.loads(raw) if raw.strip() else {}
        except Exception as ex:
            self._send_json(400, {"ok": False, "error": f"参数解析失败：{ex}"})
            return
        tid = str(req.get("topicId") or "").strip()
        aid = str(req.get("artifactId") or req.get("id") or "").strip()
        try:
            if self.path.startswith("/artifacts/save"):
                res = agent_runtime.save_artifact(
                    topic_id=tid,
                    artifact_id=aid,
                    kind=str(req.get("kind") or "markdown"),
                    title=str(req.get("title") or ""),
                    icon=str(req.get("icon") or ""),
                    desc=str(req.get("desc") or ""),
                    content=str(req.get("content") or ""),
                    filename=str(req.get("filename") or ""),
                )
                self._send_json(200 if res.get("ok") else 400, res)
                return
            if self.path.startswith("/artifacts/switch"):
                ver = int(req.get("version") or 0)
                res = agent_runtime.switch_artifact_version(tid, aid, ver)
                self._send_json(200 if res.get("ok") else 404, res)
                return
            if self.path.startswith("/artifacts/ingest_local"):
                fp = str(req.get("path") or "").strip()
                lbl = str(req.get("label") or "").strip()
                res = agent_runtime.ingest_local_file_as_artifact(tid, fp, label=lbl)
                self._send_json(200 if res.get("ok") else 400, res)
                return
            if self.path.startswith("/artifacts/delete"):
                self._send_json(200, agent_runtime.delete_artifact(tid, aid))
                return
            self._send_json(404, {"ok": False, "error": "unknown artifacts post route"})
        except Exception as ex:
            self._send_json(500, {"ok": False, "error": f"artifacts post error: {ex}"})

    def _handle_agent_post(self) -> None:
        import agent_runtime

        try:
            clen = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(clen).decode("utf-8", errors="replace") if clen > 0 else "{}"
            req = json.loads(raw) if raw.strip() else {}
        except Exception as ex:
            self._send_json(400, {"ok": False, "error": f"参数解析失败：{ex}"})
            return
        try:
            if self.path.startswith("/agent/confirm_cmd"):
                cid = str(req.get("cmdId") or "").strip()
                res = agent_runtime.execute_confirmed_command(cid)
                self._send_json(200, res)
                return
            self._send_json(404, {"ok": False, "error": "unknown agent route"})
        except Exception as ex:
            self._send_json(500, {"ok": False, "error": f"agent error: {ex}"})

    def _handle_miniapps_get(self) -> None:
        import urllib.parse
        import miniapp_engine

        parsed = urllib.parse.urlparse(self.path)
        qs = urllib.parse.parse_qs(parsed.query)
        try:
            if parsed.path.startswith("/miniapps/list"):
                items = miniapp_engine.list_miniapps()
                self._send_json(200, {"ok": True, "items": items})
                return
            if parsed.path.startswith("/miniapps/get"):
                aid = str((qs.get("appId") or qs.get("id") or [""])[0] or "").strip()
                if not aid:
                    self._send_json(400, {"ok": False, "error": "missing appId"})
                    return
                self._send_json(200, miniapp_engine.get_miniapp(aid))
                return
            if parsed.path.startswith("/miniapps/history"):
                aid = str((qs.get("appId") or qs.get("id") or [""])[0] or "").strip()
                if not aid:
                    self._send_json(400, {"ok": False, "error": "missing appId"})
                    return
                self._send_json(200, miniapp_engine.list_miniapp_history(aid))
                return
            self._send_json(404, {"ok": False, "error": "unknown miniapps route"})
        except Exception as ex:
            self._send_json(500, {"ok": False, "error": f"miniapps error: {ex}"})

    def _handle_miniapps_post(self) -> None:
        import miniapp_engine

        try:
            clen = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(clen).decode("utf-8", errors="replace") if clen > 0 else "{}"
            req = json.loads(raw) if raw.strip() else {}
        except Exception as ex:
            self._send_json(400, {"ok": False, "error": f"参数解析失败：{ex}"})
            return
        try:
            if self.path.startswith("/miniapps/save"):
                aid = str(req.get("appId") or req.get("topicId") or "").strip()
                html = str(req.get("html") or "")
                res = miniapp_engine.save_miniapp(
                    aid,
                    html,
                    title=str(req.get("title") or ""),
                    icon=str(req.get("icon") or ""),
                    desc=str(req.get("desc") or ""),
                )
                self._send_json(200 if res.get("ok") else 400, res)
                return
            if self.path.startswith("/miniapps/delete"):
                aid = str(req.get("appId") or req.get("topicId") or "").strip()
                self._send_json(200, miniapp_engine.delete_miniapp(aid))
                return
            if self.path.startswith("/miniapps/rollback"):
                aid = str(req.get("appId") or req.get("topicId") or "").strip()
                ver = int(req.get("version") or 0)
                if not aid or ver <= 0:
                    self._send_json(400, {"ok": False, "error": "missing appId or version"})
                    return
                res = miniapp_engine.rollback_miniapp(aid, ver)
                self._send_json(200 if res.get("ok") else 404, res)
                return
            if self.path.startswith("/miniapps/kv"):
                aid = str(req.get("appId") or "").strip()
                op = str(req.get("op") or "get_all").strip()
                key = str(req.get("key") or "")
                res = miniapp_engine.kv_op(aid, op, key=key, value=req.get("value"))
                self._send_json(200 if res.get("ok") else 400, res)
                return
            if self.path.startswith("/miniapps/fetch"):
                res = miniapp_engine.http_fetch_proxy(
                    url=str(req.get("url") or ""),
                    method=str(req.get("method") or "GET"),
                    headers=req.get("headers") if isinstance(req.get("headers"), dict) else None,
                    body=req.get("body") if isinstance(req.get("body"), str) else None,
                    timeout=float(req.get("timeout") or 10.0),
                )
                self._send_json(200, res)
                return
            if self.path.startswith("/miniapps/ask_ai"):
                import ai_gateway
                import model_registry

                prompt = str(req.get("prompt") or "").strip()
                system_p = str(req.get("system") or "你是工作台小程序内置的智能助手，请简洁准确地回复。").strip()
                if not prompt:
                    self._send_json(400, {"ok": False, "error": "missing prompt"})
                    return
                cfg = model_registry.get_module_model("assistant") or {}
                engine = str(req.get("engine") or cfg.get("engine") or "auto")
                model = str(req.get("model") or cfg.get("model") or "")
                effort = str(cfg.get("effort") or "")
                full_prompt = f"{system_p}\n\n{prompt}" if system_p else prompt
                out = ai_gateway.call_ai(full_prompt, engine=engine, model=model, effort=effort)
                self._send_json(200, {"ok": True, "reply": str(out or "").strip()})
                return
            self._send_json(404, {"ok": False, "error": "unknown miniapps post route"})
        except Exception as ex:
            self._send_json(500, {"ok": False, "error": f"miniapps action error: {ex}"})

    def _handle_todos_get(self) -> None:
        import urllib.parse
        from vault import todo_md

        parsed = urllib.parse.urlparse(self.path)
        qs = urllib.parse.parse_qs(parsed.query)
        try:
            if parsed.path.startswith("/todos/fetch"):
                days = int((qs.get("days") or ["30"])[0] or 30)
                since_mtime = float((qs.get("since_mtime") or ["0"])[0] or 0.0)
                self._send_json(200, todo_md.fetch_payload(days=days, since_mtime=since_mtime))
                return
            self._send_json(404, {"ok": False, "error": "unknown todos route"})
        except Exception as ex:
            self._send_json(500, {"ok": False, "error": f"todos fetch error: {ex}"})

    def _handle_todos_post(self) -> None:
        from vault import todo_md

        try:
            clen = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(clen).decode("utf-8", errors="replace") if clen > 0 else "{}"
            req = json.loads(raw) if raw.strip() else {}
        except Exception as ex:
            self._send_json(400, {"ok": False, "error": f"参数解析失败：{ex}"})
            return
        try:
            if self.path.startswith("/todos/action"):
                cmd = str(req.get("cmd") or "").strip()
                args = req.get("args") if isinstance(req.get("args"), list) else []
                res = todo_md.execute_action(cmd=cmd, args=args, payload=req)
                self._send_json(200 if res.get("ok") else 400, res)
                return
            self._send_json(404, {"ok": False, "error": "unknown todos post route"})
        except Exception as ex:
            self._send_json(500, {"ok": False, "error": f"todos action error: {ex}"})

    def _handle_vault_get(self) -> None:
        import urllib.parse
        import vault

        parsed = urllib.parse.urlparse(self.path)
        qs = urllib.parse.parse_qs(parsed.query)
        try:
            if parsed.path.startswith("/vault/stats"):
                self._send_json(200, {"ok": True, **vault.ENGINE.stats()})
                return
            if parsed.path.startswith("/vault/search"):
                q = str((qs.get("q") or [""])[0] or "")
                cat = str((qs.get("cat") or [""])[0] or "")
                lim = int((qs.get("limit") or ["60"])[0] or 60)
                items = vault.ENGINE.search_notes(query=q, category=cat, limit=lim)
                self._send_json(200, {"ok": True, "items": items, "count": len(items)})
                return
            if parsed.path.startswith("/vault/note"):
                rel = str((qs.get("path") or [""])[0] or "").strip()
                if not rel:
                    self._send_json(400, {"ok": False, "error": "missing path"})
                    return
                res = vault.ENGINE.get_note(rel)
                self._send_json(200 if res.get("ok") else 404, res)
                return
            self._send_json(404, {"ok": False, "error": "unknown vault route"})
        except ValueError as vex:
            self._send_json(400, {"ok": False, "error": str(vex)})
        except Exception as ex:
            self._send_json(500, {"ok": False, "error": f"vault error: {ex}"})

    def _handle_vault_post(self) -> None:
        import vault

        try:
            clen = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(clen).decode("utf-8", errors="replace") if clen > 0 else "{}"
            req = json.loads(raw) if raw.strip() else {}
        except Exception as ex:
            self._send_json(400, {"ok": False, "error": f"参数解析失败：{ex}"})
            return
        try:
            if self.path.startswith("/vault/sync"):
                res = vault.ENGINE.sync(force=bool(req.get("force")))
                self._send_json(200, res)
                return
            if self.path.startswith("/vault/save"):
                rel = str(req.get("relPath") or req.get("path") or "").strip()
                mode = str(req.get("mode") or "ai_section").strip()
                if not rel:
                    self._send_json(400, {"ok": False, "error": "missing relPath"})
                    return
                if mode == "full":
                    res = vault.ENGINE.save_note(rel, str(req.get("content") or ""))
                else:
                    res = vault.ENGINE.upsert_ai_section(
                        rel,
                        ai_content=str(req.get("aiContent") or req.get("content") or ""),
                        meta_updates=req.get("meta") if isinstance(req.get("meta"), dict) else None,
                        default_title=str(req.get("title") or ""),
                    )
                self._send_json(200, res)
                return
            self._send_json(404, {"ok": False, "error": "unknown vault post route"})
        except ValueError as vex:
            self._send_json(400, {"ok": False, "error": str(vex)})
        except Exception as ex:
            self._send_json(500, {"ok": False, "error": f"vault save error: {ex}"})

    def _handle_wx_media_proxy(self) -> None:
        import hashlib
        import urllib.parse
        import urllib.request
        import qw_common

        parsed = urllib.parse.urlparse(self.path)
        qs = urllib.parse.parse_qs(parsed.query)
        target_url = str((qs.get("u") or [""])[0] or "").strip()
        if not target_url:
            self.send_error(400, "missing url")
            return
        u_parsed = urllib.parse.urlparse(target_url)
        host = (u_parsed.hostname or "").lower()
        allowed_suffixes = (
            ".tc.qq.com",
            ".qpic.cn",
            ".qlogo.cn",
            ".wechat.com",
            "wwfile.work.weixin.qq.com",
        )
        if u_parsed.scheme not in ("http", "https") or not any(
            host == s.lstrip(".") or host.endswith(s) for s in allowed_suffixes
        ):
            self.send_error(403, "host not allowed")
            return

        cache_dir = qw_common.vault_root() / ".data" / "media_cache"
        cache_dir.mkdir(parents=True, exist_ok=True)
        h = hashlib.md5(target_url.encode("utf-8")).hexdigest()[:20]

        def _sniff_mime_ext(buf: bytes) -> tuple[str, str]:
            if buf.startswith(b"GIF87a") or buf.startswith(b"GIF89a"):
                return ("image/gif", ".gif")
            if buf.startswith(b"\x89PNG\r\n\x1a\n"):
                return ("image/png", ".png")
            if buf.startswith(b"\xff\xd8\xff"):
                return ("image/jpeg", ".jpg")
            if len(buf) >= 12 and buf[:4] == b"RIFF" and buf[8:12] == b"WEBP":
                return ("image/webp", ".webp")
            return ("application/octet-stream", ".bin")

        data = b""
        mime = "image/png"
        for ext in (".gif", ".png", ".jpg", ".webp"):
            cand = cache_dir / f"wxcdn_{h}{ext}"
            if cand.is_file() and cand.stat().st_size > 0:
                try:
                    data = cand.read_bytes()
                    mime, _ = _sniff_mime_ext(data)
                    break
                except Exception:
                    data = b""

        if not data:
            try:
                req = urllib.request.Request(
                    target_url,
                    headers={"User-Agent": "MicroMessenger Client"},
                )
                with urllib.request.urlopen(req, timeout=8) as resp:
                    data = resp.read(8 * 1024 * 1024 + 1)
                if not data or len(data) > 8 * 1024 * 1024:
                    self.send_error(502, "invalid media size")
                    return
                mime, ext = _sniff_mime_ext(data)
                if ext != ".bin":
                    dst = cache_dir / f"wxcdn_{h}{ext}"
                    tmp = cache_dir / f".wxcdn_{h}{ext}.tmp"
                    try:
                        tmp.write_bytes(data)
                        tmp.replace(dst)
                    except Exception:
                        pass
                else:
                    self.send_error(415, "unsupported media type")
                    return
            except Exception as ex:
                self.send_error(502, f"fetch failed: {ex}")
                return

        self.send_response(200)
        self._cors_headers()
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "public, max-age=86400")
        self.send_header("Connection", "close")
        self.end_headers()
        try:
            self.wfile.write(data)
        except Exception:
            pass

    def _handle_chat_attachments(self) -> None:
        try:
            clen = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(clen).decode("utf-8", errors="replace") if clen > 0 else "{}"
            req = json.loads(raw)
        except Exception as ex:
            self._send_json(400, {"ok": False, "error": f"参数解析失败：{ex}"})
            return
        chat_name = str(req.get("chatName") or "").strip()
        if not chat_name:
            self._send_json(200, {"ok": True, "items": []})
            return
        try:
            items = chat_assistant.scan_chat_attachments(chat_name, limit=80)
            self._send_json(200, {"ok": True, "items": items})
        except Exception as ex:
            self._send_json(500, {"ok": False, "error": f"扫描附件失败：{ex}"})

    def _handle_pick_files(self) -> None:
        import mimetypes
        import subprocess
        script = (
            'set picked to choose file with prompt "选择要上传给 AI 分析的文件（支持图片、文档、音频、视频）" '
            'with multiple selections allowed\n'
            'set outList to ""\n'
            'repeat with f in picked\n'
            '  set outList to outList & (POSIX path of f) & linefeed\n'
            'end repeat\n'
            'return outList'
        )
        try:
            proc = subprocess.run(["osascript", "-e", script], capture_output=True, text=True, timeout=120)
            if proc.returncode != 0 or not proc.stdout.strip():
                self._send_json(200, {"ok": False, "cancelled": True, "files": []})
                return
            files: list[dict[str, Any]] = []
            for ln in proc.stdout.splitlines():
                ps = ln.strip()
                if not ps:
                    continue
                p = Path(ps)
                if not p.is_file():
                    continue
                sz = p.stat().st_size
                kind = chat_assistant.classify_attachment_kind("", p.name)
                mime = mimetypes.guess_type(str(p))[0] or "application/octet-stream"
                files.append({
                    "path": str(p),
                    "name": p.name,
                    "size": sz,
                    "sizeLabel": chat_assistant._fmt_size(sz),
                    "kind": kind,
                    "mime": mime,
                })
            self._send_json(200, {"ok": True, "files": files})
        except Exception as ex:
            self._send_json(500, {"ok": False, "error": f"选择文件失败：{ex}"})

    def _handle_group_members(self) -> None:
        import person_profile
        try:
            clen = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(clen).decode("utf-8", errors="replace") if clen > 0 else "{}"
            req = json.loads(raw)
        except Exception as ex:
            self._send_json(400, {"ok": False, "error": f"参数解析失败：{ex}"})
            return
        chat_name = str(req.get("chatName") or "").strip()
        if not chat_name:
            self._send_json(200, {"ok": True, "chatName": "", "members": [], "hasGroupCard": False, "totalMsgs": 0})
            return
        try:
            res = person_profile.get_group_members_fast(chat_name, limit=3000)
            self._send_json(200, res)
        except Exception as ex:
            self._send_json(500, {"ok": False, "error": f"读取群成员失败：{ex}"})

    def _read_json_body(self) -> dict[str, Any]:
        clen = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(clen).decode("utf-8", errors="replace") if clen > 0 else "{}"
        obj = json.loads(raw)
        return obj if isinstance(obj, dict) else {}

    def _handle_tasks_candidates(self) -> None:
        import task_manager
        try:
            req = self._read_json_body()
            res = task_manager.list_batch_candidates(
                mode=str(req.get("mode") or "groups"),
                chat_name=str(req.get("chatName") or ""),
                platform_filter=str(req.get("platform") or "all"),
                query=str(req.get("query") or ""),
            )
            self._send_json(200, res)
        except Exception as ex:
            self._send_json(500, {"ok": False, "error": f"获取候选清单失败：{ex}"})

    def _handle_identities_post(self) -> None:
        import identity_graph
        try:
            req = self._read_json_body()
            if self.path.startswith("/identities/accounts"):
                self._send_json(200, identity_graph.list_linkable_accounts(
                    query=str(req.get("query") or ""),
                    platform=str(req.get("platform") or "all"),
                    limit=int(req.get("limit") or 120),
                ))
                return
            if self.path.startswith("/identities/save"):
                self._send_json(200, identity_graph.upsert_link(
                    canonical_name=str(req.get("canonicalName") or ""),
                    members=req.get("members") if isinstance(req.get("members"), list) else [],
                    group_id=str(req.get("id") or ""),
                    note=str(req.get("note") or ""),
                ))
                return
            if self.path.startswith("/identities/delete"):
                self._send_json(200, identity_graph.delete_link(str(req.get("id") or "")))
                return
            if self.path.startswith("/identities/footprint"):
                import person_profile
                fp = identity_graph.get_person_footprint(
                    target_name=str(req.get("targetName") or req.get("name") or ""),
                    platform=str(req.get("platform") or "all"),
                    account_id=str(req.get("accountId") or ""),
                    group_id=str(req.get("groupId") or ""),
                )
                cname_fp = str(fp.get("canonicalName") or "").strip()
                pf_fp = person_profile.find_person_file(cname_fp) if cname_fp else None
                if pf_fp and pf_fp.is_file():
                    _, b_fp = person_profile.parse_frontmatter(pf_fp.read_text(encoding="utf-8", errors="ignore"))
                    fp["crossSynthesis"] = person_profile.parse_cross_synthesis_from_body(b_fp)
                    fp["relPath"] = f"01_关系库/人物/{pf_fp.name}"
                else:
                    fp["crossSynthesis"] = {}
                    fp["relPath"] = ""
                self._send_json(200, fp)
                return
            if self.path.startswith("/identities/cross_people"):
                self._send_json(200, identity_graph.list_cross_scene_people(
                    platform_filter=str(req.get("platform") or "all"),
                    query=str(req.get("query") or ""),
                    min_scenes=int(req.get("minScenes") or 2),
                    min_msgs=int(req.get("minMsgs") or 12),
                    limit=int(req.get("limit") or 120),
                ))
                return
            self._send_json(404, {"ok": False, "error": "未知身份关联接口"})
        except Exception as ex:
            self._send_json(500, {"ok": False, "error": f"跨账号关联操作失败：{ex}"})

    def _handle_onboarding_post(self) -> None:
        import onboarding_check
        try:
            req = self._read_json_body()
            if self.path.startswith("/onboarding/complete"):
                self._send_json(200, onboarding_check.complete_onboarding(bool(req.get("completed", True))))
                return
            if self.path.startswith("/onboarding/init_vault"):
                self._send_json(200, onboarding_check.init_vault_skeleton(str(req.get("vaultPath") or "")))
                return
            if self.path.startswith("/onboarding/pick_vault"):
                self._send_json(200, onboarding_check.pick_vault_folder())
                return
            if self.path.startswith("/onboarding/open_fda"):
                self._send_json(200, onboarding_check.open_fda_settings())
                return
            if self.path.startswith("/onboarding/wechat_auth"):
                self._send_json(200, onboarding_check.launch_wechat_auth_terminal())
                return
            if self.path.startswith("/onboarding/wechat_import_key"):
                self._send_json(200, onboarding_check.import_wechat_key_material(
                    raw_text=str(req.get("rawText") or ""),
                    file_path=str(req.get("filePath") or ""),
                    pick_file=bool(req.get("pickFile", False)),
                ))
                return
            self._send_json(404, {"ok": False, "error": "未知引导接口"})
        except Exception as ex:
            self._send_json(500, {"ok": False, "error": f"引导操作失败：{ex}"})

    def _handle_mainlines_post(self) -> None:
        import goal_radar
        import mainline_store
        try:
            req = self._read_json_body()
            p = self.path
            if p.startswith("/mainlines/save"):
                ml = mainline_store.save_mainline(req)
                self._send_json(200, {"ok": True, "mainline": ml, "mainlines": mainline_store.list_mainlines()})
                return
            if p.startswith("/mainlines/delete"):
                ok = mainline_store.delete_mainline(str(req.get("id") or ""))
                self._send_json(200, {"ok": ok, "mainlines": mainline_store.list_mainlines()})
                return
            if p.startswith("/mainlines/branch/save"):
                ml = mainline_store.upsert_branch(str(req.get("mainlineId") or ""), req.get("branch") if isinstance(req.get("branch"), dict) else req)
                self._send_json(200, {"ok": ml is not None, "mainline": ml, "mainlines": mainline_store.list_mainlines()})
                return
            if p.startswith("/mainlines/branch/delete"):
                ml = mainline_store.delete_branch(str(req.get("mainlineId") or ""), str(req.get("branchId") or ""))
                self._send_json(200, {"ok": ml is not None, "mainline": ml, "mainlines": mainline_store.list_mainlines()})
                return
            if p.startswith("/mainlines/node/add"):
                ml, added = mainline_store.add_node(
                    str(req.get("mainlineId") or ""),
                    str(req.get("branchId") or ""),
                    req.get("node") if isinstance(req.get("node"), dict) else req,
                )
                self._send_json(200, {"ok": ml is not None, "added": added, "mainline": ml, "mainlines": mainline_store.list_mainlines()})
                return
            if p.startswith("/mainlines/node/update"):
                ml = mainline_store.update_node(
                    str(req.get("mainlineId") or ""),
                    str(req.get("branchId") or ""),
                    str(req.get("nodeId") or ""),
                    req.get("patch") if isinstance(req.get("patch"), dict) else req,
                )
                self._send_json(200, {"ok": ml is not None, "mainline": ml, "mainlines": mainline_store.list_mainlines()})
                return
            if p.startswith("/mainlines/node/delete"):
                ml = mainline_store.delete_node(
                    str(req.get("mainlineId") or ""),
                    str(req.get("branchId") or ""),
                    str(req.get("nodeId") or ""),
                )
                self._send_json(200, {"ok": ml is not None, "mainline": ml, "mainlines": mainline_store.list_mainlines()})
                return
            if p.startswith("/mainlines/radar/enqueue"):
                import task_manager
                mid = str(req.get("mainlineId") or "").strip()
                ml_obj = mainline_store.get_mainline(mid) if mid else None
                raw_rm_s = str(req.get("mode") or req.get("radarMode") or "").lower()
                r_mode = raw_rm_s if raw_rm_s in ("full", "bootstrap", "incremental") else "incremental"
                enq = task_manager.ENGINE.enqueue_tasks(
                    [{
                        "kind": "mainline_radar",
                        "mainlineId": mid,
                        "mainlineTitle": str((ml_obj or {}).get("title") or req.get("mainlineTitle") or "全部活跃主线"),
                        "radarMode": r_mode,
                        "lookbackDays": req.get("lookbackDays"),
                        "engine": str(req.get("engine") or ""),
                        "model": str(req.get("model") or ""),
                    }],
                    source="manual",
                )
                enq["message"] = (
                    f"已排入后台任务队列（{ {'full': '两阶段全库历史回溯', 'bootstrap': '直属群反向建档'}.get(r_mode, '水位线增量扫描') }），可在「任务进度」实时查看百分比"
                    if enq.get("addedCount")
                    else "该主线的目标雷达任务已在后台队列中运行，请勿重复提交"
                )
                self._send_json(200, enq)
                return
            if p.startswith("/mainlines/radar/profile"):
                mid = str(req.get("mainlineId") or "").strip()
                if req.get("autoGenerate"):
                    ml_obj = mainline_store.get_mainline(mid)
                    if not ml_obj:
                        self._send_json(404, {"ok": False, "error": "主线不存在"})
                        return
                    rp = goal_radar.ensure_radar_profile(
                        ml_obj,
                        engine=str(req.get("engine") or ""),
                        model=str(req.get("model") or ""),
                        force=True,
                    )
                    ml_new = mainline_store.get_mainline(mid)
                    self._send_json(200, {"ok": True, "radarProfile": rp, "mainline": ml_new, "mainlines": mainline_store.list_mainlines()})
                    return
                ml_new = mainline_store.update_radar_profile(
                    mid,
                    req.get("radarProfile") if isinstance(req.get("radarProfile"), dict) else req,
                    mode=str(req.get("mode") or "replace"),
                )
                self._send_json(200, {"ok": ml_new is not None, "mainline": ml_new, "mainlines": mainline_store.list_mainlines()})
                return
            if p.startswith("/mainlines/apply_actions"):
                mid = str(req.get("mainlineId") or "").strip()
                acts = req.get("actions") if isinstance(req.get("actions"), list) else []
                res = mainline_store.apply_copilot_actions(mid, acts)
                if res.get("ok") and isinstance(res.get("triggerRadar"), dict):
                    import task_manager
                    tr = res["triggerRadar"]
                    ml_t = str((res.get("mainline") or {}).get("title") or "")
                    enq = task_manager.ENGINE.enqueue_tasks(
                        [{
                            "kind": "mainline_radar",
                            "mainlineId": str(tr.get("mainlineId") or mid),
                            "mainlineTitle": ml_t,
                            "radarMode": str(tr.get("mode") or "incremental"),
                            "lookbackDays": tr.get("lookbackDays"),
                            "engine": str(req.get("engine") or ""),
                            "model": str(req.get("model") or ""),
                        }],
                        source="copilot",
                    )
                    res["radarEnqueued"] = enq
                self._send_json(200, res)
                return
            if p.startswith("/mainlines/radar/scan"):
                res = goal_radar.scan_mainline_radar(
                    mid=str(req.get("mainlineId") or ""),
                    days=int(req.get("days") or 2),
                    engine=str(req.get("engine") or ""),
                    model=str(req.get("model") or ""),
                    mode=str(req.get("mode") or "incremental"),
                    lookback_days=req.get("lookbackDays"),
                )
                res["mainlines"] = mainline_store.list_mainlines()
                self._send_json(200, res)
                return
            if p.startswith("/mainlines/ai_plan"):
                res = goal_radar.ai_plan_mainline(
                    title=str(req.get("title") or ""),
                    vision=str(req.get("vision") or ""),
                    deadline=str(req.get("deadline") or ""),
                    engine=str(req.get("engine") or ""),
                    model=str(req.get("model") or ""),
                )
                res["mainlines"] = mainline_store.list_mainlines()
                self._send_json(200, res)
                return
            if p.startswith("/mainlines/intel/add"):
                ml, added, item = mainline_store.add_intel_item(
                    str(req.get("mainlineId") or ""),
                    str(req.get("branchId") or ""),
                    req.get("item") if isinstance(req.get("item"), dict) else req,
                )
                self._send_json(200, {"ok": ml is not None, "added": added, "item": item, "mainline": ml, "mainlines": mainline_store.list_mainlines()})
                return
            if p.startswith("/mainlines/intel/promote"):
                res = mainline_store.promote_intel_to_node(
                    str(req.get("mainlineId") or ""),
                    str(req.get("branchId") or ""),
                    str(req.get("intelId") or ""),
                    add_to_quadrant=bool(req.get("addToQuadrant", False)),
                    quad_list=str(req.get("quadList") or "紧急重要"),
                )
                res["mainlines"] = mainline_store.list_mainlines()
                self._send_json(200, res)
                return
            if p.startswith("/mainlines/intel/mark"):
                ml = mainline_store.update_intel_status(
                    str(req.get("mainlineId") or ""),
                    str(req.get("branchId") or ""),
                    intel_id=str(req.get("intelId") or ""),
                    source_key=str(req.get("sourceKey") or ""),
                    status=str(req.get("status") or "read"),
                )
                self._send_json(200, {"ok": ml is not None, "mainline": ml, "mainlines": mainline_store.list_mainlines()})
                return
            self._send_json(404, {"ok": False, "error": "未知主线接口"})
        except Exception as ex:
            self._send_json(500, {"ok": False, "error": f"主线操作失败：{ex}"})

    def _handle_tasks_onboarding_enqueue(self) -> None:
        import task_manager
        try:
            req = self._read_json_body()
            res = task_manager.ENGINE.enqueue_onboarding_tier(
                tier=str(req.get("tier") or "groups"),
                daily_quota=int(req.get("dailyQuota") or 0),
                engine=str(req.get("engine") or ""),
                model=str(req.get("model") or ""),
                source="onboarding",
            )
            self._send_json(200, res)
        except Exception as ex:
            self._send_json(500, {"ok": False, "error": f"冷启动批量入队失败：{ex}"})

    def _handle_tasks_enqueue(self) -> None:
        import task_manager
        try:
            req = self._read_json_body()
            if req.get("autoSmart"):
                res = task_manager.ENGINE.trigger_smart_auto_enqueue(source=str(req.get("source") or "batch"))
            else:
                tasks = req.get("tasks") if isinstance(req.get("tasks"), list) else []
                res = task_manager.ENGINE.enqueue_tasks(tasks, source=str(req.get("source") or "manual"))
            self._send_json(200, res)
        except Exception as ex:
            self._send_json(500, {"ok": False, "error": f"任务入队失败：{ex}"})

    def _handle_tasks_control(self) -> None:
        import task_manager
        try:
            req = self._read_json_body()
            res = task_manager.ENGINE.control(
                action=str(req.get("action") or ""),
                task_id=str(req.get("taskId") or ""),
            )
            self._send_json(200, res)
        except Exception as ex:
            self._send_json(500, {"ok": False, "error": f"任务调控失败：{ex}"})

    def _handle_save_sync_policy(self) -> None:
        import task_manager
        try:
            req = self._read_json_body()
            pol = task_manager.save_sync_policy(req)
            self._send_json(200, {"ok": True, "policy": pol})
        except Exception as ex:
            self._send_json(500, {"ok": False, "error": f"保存同步策略失败：{ex}"})

    def _handle_save_briefing_config(self) -> None:
        import daily_briefing
        try:
            req = self._read_json_body()
            cfg = daily_briefing.save_briefing_config(req)
            self._send_json(200, {
                "ok": True,
                "config": cfg,
                "presetDomains": list(daily_briefing.PRESET_FOCUS_DOMAINS.keys()),
            })
        except Exception as ex:
            self._send_json(500, {"ok": False, "error": f"保存简报规划失败：{ex}"})

    def _handle_widgets_api(self) -> None:
        import widget_engine
        try:
            req = self._read_json_body()
            topic_id = str(req.get("topicId") or "").strip()
            if self.path.startswith("/widgets/get"):
                self._send_json(200, widget_engine.get_widget(topic_id))
            elif self.path.startswith("/widgets/refresh"):
                self._send_json(200, widget_engine.refresh_widget(topic_id, action_id=str(req.get("actionId") or "")))
            elif self.path.startswith("/widgets/install_template"):
                self._send_json(200, widget_engine.install_template(topic_id, str(req.get("templateId") or "")))
            elif self.path.startswith("/widgets/delete"):
                self._send_json(200, widget_engine.delete_widget(topic_id))
            elif self.path.startswith("/widgets/secrets/save"):
                self._send_json(200, widget_engine.save_secret(req))
            elif self.path.startswith("/widgets/secrets/delete"):
                self._send_json(200, widget_engine.delete_secret(str(req.get("alias") or "")))
            else:
                self._send_json(404, {"ok": False, "error": "未知扩展面板路由"})
        except Exception as ex:
            self._send_json(500, {"ok": False, "error": f"扩展面板服务异常：{ex}"})

    def _handle_module_models(self) -> None:
        import qw_common
        try:
            req = self._read_json_body()
            replace_all = bool(req.get("replaceAll", False))
            patch = req.get("moduleModels") if isinstance(req.get("moduleModels"), dict) else req
            saved = qw_common.save_module_models(patch, replace_all=replace_all)
            self._send_json(200, {"ok": True, "moduleModels": saved})
        except Exception as ex:
            self._send_json(500, {"ok": False, "error": f"保存模块模型配置失败：{ex}"})

    def _handle_cli_upgrade(self) -> None:
        import subprocess
        import model_registry
        import qw_common
        try:
            req = self._read_json_body()
            target = str(req.get("target") or "all").strip().lower()
            env = model_registry._cli_env()
            logs: list[str] = []

            # Clear model caches so latest models are fetched immediately
            try:
                auth_d = qw_common.data_dir() / "auth"
                for cf in ("agy_models_cache.json", "gemini_models_cache.json"):
                    p = auth_d / cf
                    if p.exists():
                        p.unlink()
            except Exception:
                pass

            if target in ("all", "gemini", "agy"):
                agy_p = model_registry.find_cli("agy")
                if agy_p:
                    r = subprocess.run([agy_p, "update"], stdin=subprocess.DEVNULL, env=env, capture_output=True, text=True, timeout=60)
                    v = model_registry.get_cli_version(agy_p)
                    logs.append(f"agy CLI 已检查更新（当前 v{v}）")
                    model_registry.load_agy_real_models(agy_p, force_refresh=True)
                else:
                    logs.append("未检测到 agy CLI")

            if target in ("all", "claude"):
                claude_p = model_registry.find_cli("claude")
                if claude_p:
                    subprocess.run([claude_p, "update"], stdin=subprocess.DEVNULL, env=env, capture_output=True, text=True, timeout=60)
                    v = model_registry.get_cli_version(claude_p)
                    logs.append(f"claude CLI 已检查更新（当前 v{v}）")

            if target in ("all", "codex"):
                codex_p = model_registry.find_cli("codex")
                npm_p = model_registry.find_cli("npm")
                if npm_p and codex_p:
                    subprocess.run([npm_p, "install", "-g", "@openai/codex@latest"], stdin=subprocess.DEVNULL, env=env, capture_output=True, text=True, timeout=90)
                    v = model_registry.get_cli_version(codex_p)
                    logs.append(f"codex CLI 已检查更新（当前 v{v}）")

            cat = model_registry.build_catalog()
            self._send_json(200, {"ok": True, "logs": logs, "summary": " · ".join(logs), "modelCatalog": cat})
        except Exception as ex:
            self._send_json(500, {"ok": False, "error": f"检查/升级官方 CLI 失败：{ex}"})

    def _emit_sse(self, event: str, data: dict[str, Any]) -> None:
        chunk = f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n".encode("utf-8")
        self.wfile.write(chunk)
        self.wfile.flush()

    def do_POST(self) -> None:
        if self.path.startswith("/export_doc"):
            self._handle_export_doc()
            return
        if self.path.startswith("/chat_attachments"):
            self._handle_chat_attachments()
            return
        if self.path.startswith("/pick_files"):
            self._handle_pick_files()
            return
        if self.path.startswith("/group_members"):
            self._handle_group_members()
            return
        if self.path.startswith("/tasks/candidates"):
            self._handle_tasks_candidates()
            return
        if self.path.startswith("/identities/"):
            self._handle_identities_post()
            return
        if self.path.startswith("/onboarding/"):
            self._handle_onboarding_post()
            return
        if self.path.startswith("/mainlines/"):
            self._handle_mainlines_post()
            return
        if self.path.startswith("/tasks/onboarding_enqueue"):
            self._handle_tasks_onboarding_enqueue()
            return
        if self.path.startswith("/tasks/enqueue"):
            self._handle_tasks_enqueue()
            return
        if self.path.startswith("/tasks/control"):
            self._handle_tasks_control()
            return
        if self.path.startswith("/sync_policy"):
            self._handle_save_sync_policy()
            return
        if self.path.startswith("/briefing_config"):
            self._handle_save_briefing_config()
            return
        if self.path.startswith("/widgets/"):
            self._handle_widgets_api()
            return
        if self.path.startswith("/module_models"):
            self._handle_module_models()
            return
        if self.path.startswith("/cli/upgrade"):
            self._handle_cli_upgrade()
            return
        if self.path.startswith("/vault/"):
            self._handle_vault_post()
            return
        if self.path.startswith("/todos/"):
            self._handle_todos_post()
            return
        if self.path.startswith("/miniapps/"):
            self._handle_miniapps_post()
            return
        if self.path.startswith("/artifacts/"):
            self._handle_artifacts_post()
            return
        if self.path.startswith("/agent/"):
            self._handle_agent_post()
            return
        if not self.path.startswith("/stream"):
            self.send_response(404)
            self._cors_headers()
            self.send_header("Content-Length", "0")
            self.end_headers()
            return

        try:
            clen = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(clen).decode("utf-8", errors="replace") if clen > 0 else "{}"
            req = json.loads(raw)
        except Exception as ex:
            err_b = json.dumps({"ok": False, "error": f"请求解析失败：{ex}"}, ensure_ascii=False).encode("utf-8")
            self.send_response(400)
            self._cors_headers()
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(err_b)))
            self.end_headers()
            self.wfile.write(err_b)
            return

        self.send_response(200)
        self._cors_headers()
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "close")
        self.end_headers()

        channel = str(req.get("channel") or "today")
        message = str(req.get("message") or "").strip()
        chat_name = str(req.get("chatName") or "").strip()
        scene = str(req.get("scene") or "").strip()
        engine = str(req.get("engine") or "").strip() or None
        model = str(req.get("model") or "").strip() or None
        effort = str(req.get("effort") or "").strip().lower() or None
        history = req.get("history") if isinstance(req.get("history"), list) else []
        auth_atts = req.get("authorizedAttachments") if isinstance(req.get("authorizedAttachments"), list) else []
        up_files = req.get("uploadedFiles") if isinstance(req.get("uploadedFiles"), list) else []
        combined_atts = list(auth_atts) + list(up_files)
        att_text, media_parts = chat_assistant.prepare_attachments_for_ai(combined_atts)

        try:
            # 1) WeChat/QQ Copilot streaming
            if scene in ("review", "client", "free") and chat_name:
                prompt = chat_assistant.build_copilot_prompt(chat_name, scene, message, history, engine=engine, model=model)
                if att_text:
                    prompt = prompt + att_text

                parts: list[str] = []
                for kind, payload in ai_gateway.stream_complete(prompt, engine=engine, model=model, media_parts=media_parts, effort=effort):
                    if kind == "delta":
                        parts.append(payload)
                        self._emit_sse("delta", {"text": payload})
                    elif kind == "error":
                        self._emit_sse("error", {"ok": False, "error": payload})
                        return
                full_out = "".join(parts).strip()
                if not full_out:
                    self._emit_sse("error", {"ok": False, "error": "模型未返回有效内容，请检查通道或切换模型重试"})
                    return
                self._emit_sse("done", {
                    "ok": True,
                    "reply": full_out,
                    "cards": [],
                    "refreshTodos": False,
                })
                return

            # 2) Local instant command check (no LLM needed)
            drag_q, msg_wo_q = chat_assistant._extract_drag_quotes(message)
            _, _, clean_for_local = chat_assistant._parse_topic_refs(msg_wo_q)
            local_res = chat_assistant.try_local_command(channel, clean_for_local) if (not combined_atts and not drag_q) else None
            if local_res is not None:
                self._emit_sse("done", local_res)
                return

            # 3) Topic / Briefing / Today / Promises collaboration with live source tracing & reviewable execution steps
            exec_steps: list[dict[str, Any]] = []

            def _emit_step(sid: str, icon: str, title: str, detail: str, status: str = "done") -> None:
                item = {"id": sid, "icon": icon, "title": title, "detail": detail, "status": status}
                replaced = False
                for i, s in enumerate(exec_steps):
                    if s.get("id") == sid:
                        exec_steps[i] = item
                        replaced = True
                        break
                if not replaced:
                    exec_steps.append(item)
                self._emit_sse("step", item)

            ctx_scope = req.get("contextScope") if isinstance(req.get("contextScope"), dict) else None
            if ctx_scope is not None:
                en_parts = [lbl for k, lbl in (("todos", "待办"), ("briefing", "简报"), ("chat", "14天聊天"), ("vault", "知识库")) if ctx_scope.get(k)]
                scope_desc = "纯净模式（零无关上下文）" if not any(ctx_scope.get(k) for k in ("todos", "briefing", "chat")) else ("已开放：" + " / ".join(en_parts))
                _emit_step("scope", "⚙️", "装配会话范围", scope_desc, "done")

            _emit_step("context", "🔍", "检索上下文与溯源", "正在检查 @ 引用与附件…", "running")
            prompt, trace_sources = chat_assistant.build_ai_prompt(channel, message, chat_name, history, context_scope=ctx_scope)
            if att_text:
                prompt = prompt + att_text
            if trace_sources:
                self._emit_sse("trace", {"sources": trace_sources})
                _emit_step("context", "🔍", f"命中 {len(trace_sources)} 处上下文来源", " · ".join(trace_sources[:4]), "done")
            elif combined_atts:
                _emit_step("context", "📎", f"已挂载 {len(combined_atts)} 个附件", "随本轮请求发送至模型", "done")
            else:
                _emit_step("context", "🔍", "上下文就绪", "当前话题对话上下文（无额外噪声）", "done")

            model_label = f"{engine or 'auto'}" + (f" · {model}" if model else "") + (f"（思考:{effort}）" if effort else "")
            _emit_step("model", "🧠", "调用模型推理", model_label, "running")

            import agent_runtime
            is_custom = bool(
                channel
                and channel not in ("today", "briefing", "promises", "todos_copilot", "mainline_copilot")
                and not channel.startswith("copilot::")
                and not channel.startswith("mainline::")
            )
            eff_scope = ctx_scope if isinstance(ctx_scope, dict) else {"todos": not is_custom, "briefing": not is_custom, "chat": not is_custom, "vault": True, "network": True, "ai": True}
            all_reasoning_parts: list[str] = []
            tool_records: list[dict[str, Any]] = []
            saved_artifact_cards: list[dict[str, Any]] = []
            pending_cmd_cards: list[dict[str, Any]] = []
            cur_prompt = prompt
            final_clean_out = ""

            max_rounds = 3 if is_custom else 1
            for round_idx in range(max_rounds):
                parts = []
                for kind, payload in ai_gateway.stream_complete(cur_prompt, engine=engine, model=model, media_parts=(media_parts if round_idx == 0 else None), effort=effort):
                    if kind == "delta":
                        parts.append(payload)
                        self._emit_sse("delta", {"text": payload})
                    elif kind == "error":
                        _emit_step("model", "❌", "模型调用失败", str(payload)[:120], "error")
                        self._emit_sse("error", {"ok": False, "error": payload})
                        return

                raw_out = "".join(parts).strip()
                if not raw_out:
                    if round_idx == 0:
                        _emit_step("model", "❌", "模型返回为空", "请检查模型通道配置", "error")
                        self._emit_sse("error", {"ok": False, "error": "模型未返回有效内容，请检查当前模型通道"})
                        return
                    break

                parsed_trk = agent_runtime.extract_reasoning_and_blocks(raw_out)
                if parsed_trk["reasoning"]:
                    all_reasoning_parts.append(parsed_trk["reasoning"])
                    self._emit_sse("reasoning", {"text": "\n\n".join(all_reasoning_parts)})

                # Save any ```artifact / ```miniapp blocks into the session Multi-Artifact Collection
                for art_spec in parsed_trk["artifacts"]:
                    if is_custom:
                        saved = agent_runtime.save_artifact(
                            topic_id=channel,
                            artifact_id=art_spec.get("artifactId") or "",
                            kind=art_spec.get("kind") or "markdown",
                            title=art_spec.get("title") or "",
                            icon=art_spec.get("icon") or "",
                            desc=art_spec.get("desc") or "",
                            content=art_spec.get("content") or "",
                            filename=art_spec.get("filename") or "",
                        )
                        if saved.get("ok"):
                            saved_artifact_cards.append({
                                "type": "artifact_updated",
                                "topicId": channel,
                                "artifactId": saved["artifactId"],
                                "kind": saved["kind"],
                                "title": saved["title"],
                                "icon": saved["icon"],
                                "version": saved["version"],
                                "artifact": saved,
                            })
                            _emit_step(
                                f"art_{saved['artifactId']}",
                                saved.get("icon") or "📦",
                                f"产出并挂载「{saved['title']}」",
                                f"类型:{saved['kind']} · v{saved['version']} · {saved.get('lines', 0)} 行",
                                "done",
                            )

                # Also auto-ingest any real local files written by CLI agents ([file.md](file:///...))
                for lf in (parsed_trk.get("local_files") or [])[:4]:
                    if is_custom:
                        ing = agent_runtime.ingest_local_file_as_artifact(channel, lf["path"], label=lf.get("label") or "")
                        if ing.get("ok"):
                            saved_artifact_cards.append({
                                "type": "artifact_updated",
                                "topicId": channel,
                                "artifactId": ing["artifactId"],
                                "kind": ing["kind"],
                                "title": ing["title"],
                                "icon": ing["icon"],
                                "version": ing["version"],
                                "artifact": ing,
                            })
                            _emit_step(
                                f"art_{ing['artifactId']}",
                                ing.get("icon") or "📄",
                                f"自动收录本地文档「{ing['title']}」",
                                f"类型:{ing['kind']} · v{ing['version']} · {ing.get('lines', 0)} 行",
                                "done",
                            )

                # Execute any ```tool_call blocks in multi-step loop
                if is_custom and parsed_trk["tool_calls"] and round_idx < max_rounds - 1:
                    obs_lines: list[str] = []
                    for tc_idx, tc in enumerate(parsed_trk["tool_calls"][:4]):
                        tname = str(tc.get("tool") or "").strip()
                        targs = tc.get("args") if isinstance(tc.get("args"), dict) else {}
                        sid = f"tool_{round_idx}_{tc_idx}_{tname}"
                        _emit_step(sid, "🛠️", f"调用工具 {tname}", json.dumps(targs, ensure_ascii=False)[:90], "running")
                        obs = agent_runtime.execute_tool(channel, tname, targs, eff_scope)
                        ok_flag = bool(obs.get("ok"))
                        if obs.get("pendingConfirmation"):
                            pending_cmd_cards.append({"type": "pending_command", **obs})
                            _emit_step(sid, "⚠️", f"等待确认执行命令", str(obs.get("command") or "")[:90], "done")
                        else:
                            _emit_step(sid, "🛠️" if ok_flag else "❌", f"工具 {tname} {'完成' if ok_flag else '失败'}", json.dumps(obs, ensure_ascii=False)[:100], "done" if ok_flag else "error")
                        tool_records.append({"tool": tname, "args": targs, "ok": ok_flag, "summary": json.dumps(obs, ensure_ascii=False)[:240]})
                        obs_lines.append(f"工具 `{tname}` 返回：\n```json\n{json.dumps(obs, ensure_ascii=False)[:4000]}\n```")
                    if pending_cmd_cards:
                        final_clean_out = parsed_trk["clean_text"] or "已准备好待执行命令，请点击下方确认按钮后继续。"
                        break
                    cur_prompt = cur_prompt + "\n\n【上一轮工具调用观测结果】\n" + "\n\n".join(obs_lines) + "\n\n请基于以上工具结果继续完成任务，输出最终结论或 ```artifact 产物。"
                    continue

                final_clean_out = parsed_trk["clean_text"]
                break

            _emit_step("model", "🧠", "推理与交付完成", f"{model_label}", "done")

            clean_reply, action_cards = chat_assistant._extract_action_cards(final_clean_out, channel=channel)
            if saved_artifact_cards and not clean_reply.strip():
                names = "、".join(f"{c['icon']} {c['title']}(v{c['version']})" for c in saved_artifact_cards)
                clean_reply = f"已完成并收录至本会话产物集合：{names}，已在左侧主面板打开预览。"
            for cd in action_cards:
                if cd.get("type") == "actions":
                    cnt = len(cd.get("actions") or [])
                    if cnt:
                        _emit_step("actions", "⚡", "生成待确认动作卡片", f"共 {cnt} 项可执行建议（点击才生效）", "done")

            all_cards: list[dict[str, Any]] = []
            if trace_sources:
                all_cards.append({"type": "trace_banner", "sources": trace_sources})
            all_cards.extend(saved_artifact_cards)
            all_cards.extend(pending_cmd_cards)
            all_cards.extend(action_cards)
            self._emit_sse("done", {
                "ok": True,
                "reply": clean_reply,
                "reasoning": "\n\n".join(all_reasoning_parts).strip(),
                "tools": tool_records,
                "cards": all_cards,
                "steps": exec_steps,
                "refreshTodos": False,
            })
        except (BrokenPipeError, ConnectionResetError):
            return
        except Exception as ex:
            try:
                self._emit_sse("error", {"ok": False, "error": f"后台处理异常：{ex}"})
            except Exception:
                pass


def main() -> None:
    import onboarding_check
    import task_manager
    import vault
    try:
        onboarding_check.reconcile_vault_topics()
    except Exception:
        pass
    vault.ENGINE.start_watcher(interval_sec=3.0)
    task_manager.ENGINE.start()
    ThreadingHTTPServer.allow_reuse_address = True
    srv = ThreadingHTTPServer((HOST, PORT), StreamHandler)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()


if __name__ == "__main__":
    main()
