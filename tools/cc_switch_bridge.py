#!/usr/bin/env python3
"""
四象限工作台 · CC Switch 实时路由与模型桥接器（纯只读，绝不复制或外泄密钥）
- 实时读取 ~/.cc-switch/live-state.json 与 ~/.cc-switch/cc-switch.db；
- 准确区分每个通道（claude / codex / gemini）的路由状态：
    1) direct（直连模式）：直接按 CC Switch 当前激活供应商的真实地址与协议调用；
    2) proxy（网关路由模式）：跨协议/模型映射时走 CC Switch 本地代理端口（默认 :15721）；
- 兼容 Anthropic (/v1/messages) 与 OpenAI (/v1/chat/completions + /v1/responses) 双协议。
"""
from __future__ import annotations

import json
import re
import socket
import sqlite3
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

CCS_DIR = Path.home() / ".cc-switch"
CCS_DB = CCS_DIR / "cc-switch.db"
CCS_LIVE = CCS_DIR / "live-state.json"
CACHE_FILE = Path.home() / ".quadrant_workbench" / "auth" / "cc_switch_models_cache.json"


def _port_open(host: str, port: int) -> bool:
    try:
        with socket.create_connection((host, port), timeout=0.35):
            return True
    except OSError:
        return False


class _SslFallbackOpener:
    """当系统 HTTP 代理对部分直连中转站产生 TLS 握手 EOF (_ssl.c) 时，自动降级无代理直连重试一次。"""
    def __init__(self, primary, direct):
        self._primary = primary
        self._direct = direct

    def open(self, fullurl, data=None, timeout=60):
        try:
            return self._primary.open(fullurl, data=data, timeout=timeout)
        except Exception as ex:
            msg = str(ex)
            if self._direct is not None and ("EOF occurred in violation of protocol" in msg or "SSL" in msg or "_ssl.c" in msg):
                return self._direct.open(fullurl, data=data, timeout=timeout)
            raise


def _opener_for(url: str):
    low = (url or "").lower()
    direct = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    if "127.0.0.1" in low or "localhost" in low:
        return direct
    return _SslFallbackOpener(urllib.request.build_opener(), direct)


def _parse_provider_cfg(app_type: str, cfg_str: str) -> tuple[str, str, str]:
    """Return (base_url, api_key, default_model) from CC Switch settings_config JSON."""
    base_url, api_key, default_model = "", "", ""
    try:
        j = json.loads(cfg_str or "{}")
    except Exception:
        return "", "", ""
    if not isinstance(j, dict):
        return "", "", ""

    env = j.get("env") if isinstance(j.get("env"), dict) else {}
    if env:
        base_url = str(
            env.get("ANTHROPIC_BASE_URL")
            or env.get("OPENAI_BASE_URL")
            or env.get("GOOGLE_GEMINI_BASE_URL")
            or ""
        ).strip()
        api_key = str(
            env.get("ANTHROPIC_AUTH_TOKEN")
            or env.get("ANTHROPIC_API_KEY")
            or env.get("OPENAI_API_KEY")
            or env.get("GEMINI_API_KEY")
            or ""
        ).strip()
        default_model = str(
            env.get("ANTHROPIC_MODEL")
            or env.get("ANTHROPIC_DEFAULT_SONNET_MODEL")
            or env.get("OPENAI_MODEL")
            or env.get("GEMINI_MODEL")
            or ""
        ).strip()

    cfg_toml = j.get("config")
    if isinstance(cfg_toml, str) and cfg_toml:
        if not base_url:
            m_u = re.search(r'base_url\s*=\s*"([^"]+)"', cfg_toml)
            if m_u:
                base_url = m_u.group(1).strip()
        if not default_model:
            m_m = re.search(r'^\s*model\s*=\s*"([^"]+)"', cfg_toml, flags=re.M)
            if m_m:
                default_model = m_m.group(1).strip()

    auth = j.get("auth")
    if not api_key and isinstance(auth, dict):
        api_key = str(auth.get("OPENAI_API_KEY") or auth.get("api_key") or "").strip()

    return base_url, api_key, default_model


def _load_cache() -> dict[str, Any]:
    if not CACHE_FILE.is_file():
        return {}
    try:
        d = json.loads(CACHE_FILE.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def _save_cache(d: dict[str, Any]) -> None:
    try:
        CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
        CACHE_FILE.write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:
        pass


def _fetch_models_live(base_url: str, api_key: str, protocol: str, timeout_sec: float = 4.5) -> list[str]:
    import providers_store
    ok, ids, _ = providers_store.fetch_remote_models(base_url, api_key, timeout_sec=int(timeout_sec), protocol=protocol)
    return ids[:40] if ok else []


def _read_raw_routes() -> list[dict[str, Any]]:
    if not CCS_DB.is_file():
        return []
    live_apps: dict[str, Any] = {}
    if CCS_LIVE.is_file():
        try:
            live_apps = (json.loads(CCS_LIVE.read_text(encoding="utf-8")).get("apps") or {})
        except Exception:
            live_apps = {}

    proxy_cfg: dict[str, tuple[bool, str, int]] = {}
    current_rows: list[tuple[str, str, str, str]] = []
    try:
        con = sqlite3.connect(f"file:{CCS_DB}?mode=ro", uri=True)
        for app_type, proxy_en, host, port, enabled in con.execute(
            "SELECT app_type, proxy_enabled, listen_address, listen_port, enabled FROM proxy_config"
        ).fetchall():
            proxy_cfg[str(app_type)] = (bool(proxy_en or enabled), str(host or "127.0.0.1"), int(port or 15721))
        current_rows = con.execute(
            "SELECT id, app_type, name, settings_config FROM providers WHERE is_current=1 AND app_type IN ('claude', 'codex', 'gemini') ORDER BY app_type"
        ).fetchall()
        con.close()
    except Exception:
        return []

    routes: list[dict[str, Any]] = []
    for pid, app_type, name, cfg_str in current_rows:
        app_type = str(app_type)
        name = str(name or app_type).strip()
        base_url, api_key, def_model = _parse_provider_cfg(app_type, cfg_str or "")
        lst = live_apps.get(app_type) if isinstance(live_apps.get(app_type), dict) else {}
        pc_en, pc_host, pc_port = proxy_cfg.get(app_type, (False, "127.0.0.1", 15721))
        live_mode = str(lst.get("mode") or ("proxy" if pc_en else "direct")).lower()
        is_proxy = (live_mode == "proxy") or pc_en

        # Skip pure official OAuth entries without base_url & without proxy (already handled by 官方 CLI 登录)
        if not base_url and not is_proxy:
            continue

        protocol = "anthropic" if app_type == "claude" else ("gemini" if app_type == "gemini" else "openai")
        if is_proxy:
            eff_url = f"http://{pc_host}:{pc_port}" if protocol in ("anthropic", "gemini") else f"http://{pc_host}:{pc_port}/v1"
            ready = _port_open(pc_host, pc_port)
            mode_label = f"网关路由 :{pc_port}"
        else:
            eff_url = base_url
            ready = bool(base_url and api_key)
            mode_label = "直连模式"

        routes.append({
            "providerId": str(pid),
            "appType": app_type,
            "providerName": name,
            "protocol": protocol,
            "routeMode": "proxy" if is_proxy else "direct",
            "modeLabel": mode_label,
            "baseUrl": eff_url,
            "apiKey": api_key,
            "defaultModel": def_model,
            "ready": ready,
            "port": pc_port if is_proxy else 0,
        })
    return routes


def get_public_routes(force_refresh: bool = False) -> list[dict[str, Any]]:
    """Return sanitized CC Switch routes (NO apiKey!) with real fetched model lists."""
    raw = _read_raw_routes()
    cache = _load_cache()
    now = time.time()
    cache_dirty = False
    out: list[dict[str, Any]] = []

    for r in raw:
        ckey = f"{r['appType']}::{r['providerId']}::{r['routeMode']}::{r['baseUrl']}"
        models: list[str] = []
        if r["ready"]:
            hit = cache.get(ckey) if not force_refresh else None
            if isinstance(hit, dict) and (now - float(hit.get("ts") or 0)) < 300 and isinstance(hit.get("models"), list):
                models = hit["models"]
            else:
                models = _fetch_models_live(r["baseUrl"], r["apiKey"], r["protocol"])
                if not models and r["defaultModel"]:
                    models = [r["defaultModel"]]
                cache[ckey] = {"ts": now, "models": models}
                cache_dirty = True
        elif r["defaultModel"]:
            models = [r["defaultModel"]]

        icon = "claude" if r["appType"] == "claude" else ("gemini" if r["appType"] == "gemini" else "openai")
        label_app = {"claude": "Claude 通道", "codex": "Codex 通道", "gemini": "Gemini 通道"}.get(r["appType"], r["appType"])
        if r["ready"]:
            status_txt = f"{r['modeLabel']} · 已发现 {len(models)} 个模型"
        elif r["routeMode"] == "proxy":
            status_txt = f"网关路由未监听（端口 :{r['port']}）"
        else:
            status_txt = "直连配置不完整（缺少地址或密钥）"

        out.append({
            "id": f"ccswitch_{r['appType']}",
            "managedEngine": f"ccswitch::{r['appType']}",
            "appType": r["appType"],
            "groupName": "CC Switch",
            "branchLabel": f"{'Claude' if r['appType'] == 'claude' else ('Gemini' if r['appType'] == 'gemini' else 'Codex')} · {r['providerName']}",
            "name": f"CC Switch · {label_app} ({r['providerName']})",
            "providerName": r["providerName"],
            "icon": icon,
            "protocol": r["protocol"],
            "routeMode": r["routeMode"],
            "modeLabel": r["modeLabel"],
            "baseUrl": r["baseUrl"],
            "port": r["port"],
            "running": bool(r["ready"]),
            "status": status_txt,
            "appPath": "/Applications/CC Switch.app" if Path("/Applications/CC Switch.app").exists() else "",
            "models": models,
            "desc": f"{'直连激活供应商' if r['routeMode'] == 'direct' else '跨协议网关路由'} · {r['protocol'].upper()} 协议 ({r['baseUrl']})",
        })

    if cache_dirty:
        _save_cache(cache)
    return out


def resolve_route_secret(app_type: str) -> dict[str, Any] | None:
    """Resolve live route credentials in memory for ai_gateway execution (never log/return to UI)."""
    for r in _read_raw_routes():
        if r["appType"] == app_type:
            return r
    return None


def call_route(prompt: str, app_type: str, model: str | None, timeout_sec: int = 120, effort: str = "") -> tuple[bool, str]:
    """Execute text completion via CC Switch's active direct or proxy route."""
    route = resolve_route_secret(app_type)
    if not route:
        return False, f"未在 CC Switch 中找到激活的 {app_type} 通道"
    if not route["ready"]:
        return False, f"CC Switch {app_type} 通道（{route['modeLabel']}）当前未就绪"

    import ai_gateway
    clean_mod, eff = ai_gateway._split_model_effort(model, effort)
    use_model = str(clean_mod or route.get("defaultModel") or "").strip()
    if not use_model:
        return False, f"CC Switch {app_type} 未指定模型"

    base = route["baseUrl"].rstrip("/")
    key = route["apiKey"]
    opener = _opener_for(base)

    if route["protocol"] == "gemini":
        import ai_gateway
        return ai_gateway._call_gemini_native(prompt, base, key, use_model, timeout_sec)

    if route["protocol"] == "anthropic":
        url = f"{base}/messages" if base.endswith("/v1") else f"{base}/v1/messages"
        payload = json.dumps({
            "model": use_model,
            "max_tokens": 4096,
            "messages": [{"role": "user", "content": prompt}],
        }).encode("utf-8")
        headers = {
            "Content-Type": "application/json",
            "User-Agent": "QuadrantWorkbench/2.0",
            "anthropic-version": "2023-06-01",
        }
        if key:
            headers["x-api-key"] = key
            headers["Authorization"] = f"Bearer {key}"
        try:
            req = urllib.request.Request(url, data=payload, headers=headers, method="POST")
            with opener.open(req, timeout=timeout_sec) as resp:
                obj = json.loads(resp.read().decode("utf-8", errors="replace"))
            blocks = obj.get("content") or []
            texts = [b.get("text", "") for b in blocks if isinstance(b, dict) and b.get("type") == "text"]
            out = "\n".join(t for t in texts if t).strip()
            if out:
                return True, out
            return False, f"Anthropic 接口返回空内容: {str(obj)[:200]}"
        except urllib.error.HTTPError as e:
            body = ""
            try:
                body = e.read().decode("utf-8", errors="replace")[:260]
            except Exception:
                pass
            return False, f"HTTP {e.code}: {body}"
        except Exception as ex:
            return False, str(ex)

    # OpenAI-compatible route (/v1/chat/completions with /v1/responses fallback)
    headers = {"Content-Type": "application/json", "User-Agent": "QuadrantWorkbench/2.0"}
    if key:
        headers["Authorization"] = f"Bearer {key}"

    chat_url = f"{base}/chat/completions" if base.endswith("/v1") or "/v1/" in base else f"{base}/v1/chat/completions"
    chat_payload = json.dumps({
        "model": use_model,
        "messages": [{"role": "user", "content": prompt}],
        "temperature": 0.4,
    }).encode("utf-8")
    try:
        req = urllib.request.Request(chat_url, data=chat_payload, headers=headers, method="POST")
        with opener.open(req, timeout=timeout_sec) as resp:
            obj = json.loads(resp.read().decode("utf-8", errors="replace"))
        choices = obj.get("choices") or []
        if choices:
            content = ((choices[0].get("message") or {}).get("content") or "").strip()
            if content:
                return True, content
    except urllib.error.HTTPError as e:
        if e.code not in (400, 404, 405, 422):
            body = ""
            try:
                body = e.read().decode("utf-8", errors="replace")[:260]
            except Exception:
                pass
            return False, f"HTTP {e.code}: {body}"
    except Exception as ex:
        return False, str(ex)

    # Fallback: OpenAI Responses API (/v1/responses)
    resp_url = f"{base}/responses" if base.endswith("/v1") or "/v1/" in base else f"{base}/v1/responses"
    resp_payload = json.dumps({"model": use_model, "input": prompt}).encode("utf-8")
    try:
        req = urllib.request.Request(resp_url, data=resp_payload, headers=headers, method="POST")
        with opener.open(req, timeout=timeout_sec) as resp:
            obj = json.loads(resp.read().decode("utf-8", errors="replace"))
        out_txt = str(obj.get("output_text") or "").strip()
        if not out_txt and isinstance(obj.get("output"), list):
            parts = []
            for item in obj["output"]:
                for c in (item.get("content") or []) if isinstance(item, dict) else []:
                    if isinstance(c, dict) and c.get("text"):
                        parts.append(str(c["text"]))
            out_txt = "\n".join(parts).strip()
        if out_txt:
            return True, out_txt
        return False, f"接口返回空内容: {str(obj)[:200]}"
    except urllib.error.HTTPError as e:
        body = ""
        try:
            body = e.read().decode("utf-8", errors="replace")[:260]
        except Exception:
            pass
        return False, f"HTTP {e.code}: {body}"
    except Exception as ex:
        return False, str(ex)


if __name__ == "__main__":
    print(json.dumps(get_public_routes(force_refresh=True), ensure_ascii=False, indent=2))


def stream_route(prompt: str, app_type: str, model: str | None, timeout_sec: int = 180, media_parts: list[dict[str, Any]] | None = None, effort: str = ""):
    """Yield ('delta', chunk) or ('error', msg) in real time via CC Switch active direct/proxy route."""
    route = resolve_route_secret(app_type)
    if not route:
        yield ("error", f"未在 CC Switch 中找到激活的 {app_type} 通道")
        return
    if not route["ready"]:
        yield ("error", f"CC Switch {app_type} 通道（{route['modeLabel']}）当前未就绪")
        return
    import ai_gateway
    clean_mod, eff = ai_gateway._split_model_effort(model, effort)
    use_model = str(clean_mod or route.get("defaultModel") or "").strip()
    if not use_model:
        yield ("error", f"CC Switch {app_type} 未指定模型")
        return

    base = route["baseUrl"].rstrip("/")
    key = route["apiKey"]
    opener = _opener_for(base)

    if route["protocol"] == "gemini":
        import ai_gateway
        yield from ai_gateway._stream_gemini_native(prompt, base, key, use_model, timeout_sec, media_parts=media_parts)
        return

    if route["protocol"] == "anthropic":
        import ai_gateway
        url = f"{base}/messages" if base.endswith("/v1") else f"{base}/v1/messages"
        payload = json.dumps({
            "model": use_model,
            "max_tokens": 4096,
            "stream": True,
            "messages": [{"role": "user", "content": ai_gateway._build_anthropic_content(prompt, media_parts)}],
        }).encode("utf-8")
        headers = {
            "Content-Type": "application/json",
            "Accept": "text/event-stream",
            "User-Agent": "QuadrantWorkbench/2.0",
            "anthropic-version": "2023-06-01",
        }
        if key:
            headers["x-api-key"] = key
            headers["Authorization"] = f"Bearer {key}"
        try:
            req = urllib.request.Request(url, data=payload, headers=headers, method="POST")
            with opener.open(req, timeout=timeout_sec) as resp:
                got_any = False
                for raw_line in resp:
                    line = raw_line.decode("utf-8", errors="replace").strip()
                    if not line:
                        continue
                    if line.startswith("data:"):
                        ds = line[5:].strip()
                        if not ds or ds == "[DONE]":
                            continue
                        try:
                            ev = json.loads(ds)
                            if ev.get("type") == "content_block_delta":
                                d = ev.get("delta") or {}
                                if d.get("type") == "text_delta" and d.get("text"):
                                    got_any = True
                                    yield ("delta", d["text"])
                            elif ev.get("type") == "error":
                                err_o = ev.get("error") or ev
                                yield ("error", str(err_o.get("message") if isinstance(err_o, dict) else err_o))
                                return
                        except Exception:
                            continue
                    elif line.startswith("{"):
                        try:
                            obj = json.loads(line)
                            blocks = obj.get("content") or []
                            txt = "\n".join(b.get("text", "") for b in blocks if isinstance(b, dict) and b.get("type") == "text").strip()
                            if txt:
                                got_any = True
                                yield ("delta", txt)
                        except Exception:
                            pass
                if not got_any:
                    yield ("error", "Anthropic 接口返回空内容")
        except urllib.error.HTTPError as e:
            body = ""
            try:
                body = e.read().decode("utf-8", errors="replace")[:260]
            except Exception:
                pass
            yield ("error", f"HTTP {e.code}: {body}")
        except Exception as ex:
            yield ("error", str(ex))
        return

    # OpenAI-compatible SSE (/v1/chat/completions with /v1/responses fallback)
    headers = {"Content-Type": "application/json", "Accept": "text/event-stream", "User-Agent": "QuadrantWorkbench/2.0"}
    if key:
        headers["Authorization"] = f"Bearer {key}"

    import ai_gateway
    chat_url = f"{base}/chat/completions" if base.endswith("/v1") or "/v1/" in base else f"{base}/v1/chat/completions"
    chat_payload = json.dumps({
        "model": use_model,
        "messages": [{"role": "user", "content": ai_gateway._build_openai_chat_content(prompt, media_parts)}],
        "temperature": 0.4,
        "stream": True,
    }).encode("utf-8")
    try:
        req = urllib.request.Request(chat_url, data=chat_payload, headers=headers, method="POST")
        with opener.open(req, timeout=timeout_sec) as resp:
            got_any = False
            for raw_line in resp:
                line = raw_line.decode("utf-8", errors="replace").strip()
                if not line:
                    continue
                if line.startswith("data:"):
                    ds = line[5:].strip()
                    if ds == "[DONE]":
                        break
                    try:
                        ev = json.loads(ds)
                        ch = (ev.get("choices") or [{}])[0]
                        delta = (ch.get("delta") or {}).get("content") or (ch.get("message") or {}).get("content") or ""
                        if delta:
                            got_any = True
                            yield ("delta", delta)
                    except Exception:
                        continue
                elif line.startswith("{"):
                    try:
                        obj = json.loads(line)
                        c = (((obj.get("choices") or [{}])[0]).get("message") or {}).get("content") or ""
                        if c:
                            got_any = True
                            yield ("delta", c)
                    except Exception:
                        pass
            if got_any:
                return
    except urllib.error.HTTPError as e:
        if e.code not in (400, 404, 405, 422, 501, 502):
            body = ""
            try:
                body = e.read().decode("utf-8", errors="replace")[:260]
            except Exception:
                pass
            yield ("error", f"HTTP {e.code}: {body}")
            return
    except Exception as ex:
        yield ("error", str(ex))
        return

    # Fallback: OpenAI Responses API SSE
    resp_url = f"{base}/responses" if base.endswith("/v1") or "/v1/" in base else f"{base}/responses"
    if not resp_url.endswith("/v1/responses") and "/v1/" not in base and not base.endswith("/v1"):
        resp_url = f"{base}/v1/responses"
    resp_input = ai_gateway._build_openai_responses_input(prompt, media_parts)
    resp_bodies = []
    if eff:
        resp_bodies.append({"model": use_model, "input": resp_input, "reasoning": {"effort": eff}, "stream": True})
    resp_bodies.append({"model": use_model, "input": resp_input, "stream": True})
    for idx_b, body_d in enumerate(resp_bodies):
        try:
            req2 = urllib.request.Request(resp_url, data=json.dumps(body_d).encode("utf-8"), headers=headers, method="POST")
            with opener.open(req2, timeout=timeout_sec) as resp:
                got_any = False
                for raw_line in resp:
                    line = raw_line.decode("utf-8", errors="replace").strip()
                    if not line or not line.startswith("data:"):
                        continue
                    ds = line[5:].strip()
                    if not ds or ds == "[DONE]":
                        continue
                    try:
                        ev = json.loads(ds)
                        if ev.get("type") == "response.output_text.delta" and isinstance(ev.get("delta"), str) and ev["delta"]:
                            got_any = True
                            yield ("delta", ev["delta"])
                        elif ev.get("type") == "error":
                            yield ("error", str(ev.get("message") or ev))
                            return
                    except Exception:
                        continue
                if not got_any:
                    yield ("error", "模型返回内容为空，请检查该模型在当前通道中是否可用")
                return
        except urllib.error.HTTPError as e:
            body = ""
            try:
                body = e.read().decode("utf-8", errors="replace")[:260]
            except Exception:
                pass
            if idx_b == 0 and len(resp_bodies) > 1 and e.code in (400, 422):
                continue
            yield ("error", f"HTTP {e.code}: {body}")
            return
        except Exception as ex:
            yield ("error", str(ex))
            return
