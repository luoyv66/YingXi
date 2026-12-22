#!/usr/bin/env python3
"""
四象限工作台 · Cherry Studio 风格自定义 OpenAI 兼容模型服务商管理
- 密钥与配置仅保存在本机 ~/.quadrant_workbench/secrets/providers.json（权限 0600）；
- 支持任意 OpenAI 兼容服务商（DeepSeek 官方、Kimi、OpenAI、SiliconFlow、OpenRouter、NewAPI、本地中转等）；
- 支持一键调用 GET <baseUrl>/models 实时拉取该接口真实支持的模型列表，并自动按快/慢思考分档。
"""
from __future__ import annotations

import json
import os
import re
import sys
import urllib.error
import urllib.request
import uuid
from pathlib import Path
from typing import Any

SECRETS_DIR = Path.home() / ".quadrant_workbench" / "secrets"
PROVIDERS_FILE = SECRETS_DIR / "providers.json"


def _load_raw() -> list[dict[str, Any]]:
    if not PROVIDERS_FILE.is_file():
        return []
    try:
        data = json.loads(PROVIDERS_FILE.read_text(encoding="utf-8"))
        if isinstance(data, list):
            return [p for p in data if isinstance(p, dict)]
    except Exception:
        pass
    return []


def _save_raw(items: list[dict[str, Any]]) -> None:
    SECRETS_DIR.mkdir(parents=True, exist_ok=True)
    with PROVIDERS_FILE.open("w", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(items, ensure_ascii=False, indent=2) + "\n")
    try:
        os.chmod(PROVIDERS_FILE, 0o600)
    except OSError:
        pass


def mask_key(k: str) -> str:
    s = (k or "").strip()
    if len(s) <= 8:
        return "***" if s else ""
    return f"{s[:4]}***{s[-4:]}"


def infer_tier(model_id: str) -> tuple[str, str]:
    ml = model_id.lower()
    if any(k in ml for k in ("reasoner", "r1", "opus", "o1", "o3", "o4", "pro", "6.3", "6.2", "max", "thinking", "sonnet")):
        return "deep", "🧠 深度思考"
    return "fast", "⚡ 快速省钱"


def infer_icon(provider_name: str, base_url: str, model_id: str) -> str:
    blob = f"{provider_name} {base_url} {model_id}".lower()
    if "deepseek" in blob:
        return "deepseek"
    if "claude" in blob or "anthropic" in blob:
        return "claude"
    if "gemini" in blob or "google" in blob:
        return "gemini"
    return "openai"


def normalize_local_gateway_models(raw_ids: list[str], base_url: str) -> list[str]:
    """针对本地网关（如 Codex++ :57321）去重并统一模型名格式，消除 '渠道前缀/模型名' 与 '模型名' 混排重复。"""
    b = (base_url or "").lower()
    is_local = ("127.0.0.1" in b) or ("localhost" in b)
    if not is_local:
        out, seen = [], set()
        for m in raw_ids:
            s = str(m or "").strip()
            if s and s not in seen:
                seen.add(s)
                out.append(s)
        return out

    # 若为 Codex++ 本地网关，合并其官方 catalog 中的干净短名（避免 /v1/models 缺失或重复）
    merged = list(raw_ids)
    if ":57321" in b:
        cat_f = Path.home() / ".codex" / "model-catalogs" / "codex-plus-gateway.json"
        if cat_f.is_file():
            try:
                d = json.loads(cat_f.read_text(encoding="utf-8"))
                rows = d.get("models") if isinstance(d, dict) else (d if isinstance(d, list) else [])
                for r in rows:
                    if isinstance(r, dict):
                        slug = str(r.get("slug") or r.get("id") or "").strip()
                        if slug:
                            merged.append(slug)
            except Exception:
                pass

    # 按基础模型名（去掉 '渠道前缀/'）去重，统一输出干净短名
    by_canon: dict[str, str] = {}
    order: list[str] = []
    for m in merged:
        s = str(m or "").strip()
        if not s:
            continue
        base_name = s.split("/")[-1].strip() if "/" in s else s
        if not base_name:
            continue
        ck = base_name.lower()
        if ck not in by_canon:
            by_canon[ck] = base_name
            order.append(ck)
    return [by_canon[ck] for ck in order]


def infer_protocol(base_url: str, name: str = "") -> str:
    blob = f"{base_url} {name}".lower()
    if "generativelanguage.googleapis.com" in blob or "googleapis.com" in blob or "gemini原生" in blob or "gemini 原生" in blob:
        return "gemini"
    if "api.anthropic.com" in blob or "anthropic" in blob or "claude原生" in blob or "claude 原生" in blob:
        return "anthropic"
    return "openai"


def fetch_remote_models(base_url: str, api_key: str, timeout_sec: int = 12, protocol: str = "") -> tuple[bool, list[str], str]:
    base = base_url.strip().rstrip("/")
    if not base:
        return False, [], "Base URL 不能为空"
    proto = (protocol or "").strip().lower() or infer_protocol(base)
    is_local = ("127.0.0.1" in base.lower()) or ("localhost" in base.lower())
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({})) if is_local else urllib.request.build_opener()
    last_err = ""

    if proto == "gemini":
        # Google Gemini Native Protocol: GET /v1beta/models (x-goog-api-key or ?key=)
        candidates = []
        if base.endswith("/v1beta") or base.endswith("/v1"):
            candidates.append(f"{base}/models")
        else:
            candidates.extend([f"{base}/v1beta/models", f"{base}/models"])
        headers = {"User-Agent": "QuadrantWorkbench/2.0", "Accept": "application/json"}
        if api_key.strip():
            headers["x-goog-api-key"] = api_key.strip()
        for url in candidates:
            req_url = url
            if api_key.strip() and "key=" not in req_url:
                sep = "&" if "?" in req_url else "?"
                req_url = f"{req_url}{sep}key={api_key.strip()}"
            try:
                req = urllib.request.Request(req_url, headers=headers, method="GET")
                with opener.open(req, timeout=timeout_sec) as resp:
                    obj = json.loads(resp.read().decode("utf-8", errors="replace"))
                rows = obj.get("models") if isinstance(obj, dict) else (obj if isinstance(obj, list) else [])
                ids: list[str] = []
                seen: set[str] = set()
                for r in rows:
                    if not isinstance(r, dict):
                        continue
                    methods = r.get("supportedGenerationMethods") or []
                    if methods and "generateContent" not in methods:
                        continue
                    raw_id = str(r.get("name") or r.get("id") or "").strip()
                    mid = raw_id[7:] if raw_id.startswith("models/") else raw_id
                    if mid and mid not in seen:
                        seen.add(mid)
                        ids.append(mid)
                if ids:
                    return True, ids[:80], ""
                last_err = "Gemini 接口返回成功但模型列表为空"
            except urllib.error.HTTPError as e:
                body = ""
                try:
                    body = e.read().decode("utf-8", errors="replace")[:180]
                except Exception:
                    pass
                last_err = f"HTTP {e.code}: {body}"
            except Exception as ex:
                last_err = str(ex)
        return False, [], last_err

    # OpenAI or Anthropic Native Protocol
    candidates = [f"{base}/models"]
    if not base.endswith("/v1") and "/v1/" not in base:
        candidates.insert(0, f"{base}/v1/models") if proto == "anthropic" else candidates.append(f"{base}/v1/models")

    headers = {"User-Agent": "QuadrantWorkbench/2.0", "Accept": "application/json"}
    if api_key.strip():
        if proto == "anthropic":
            headers["x-api-key"] = api_key.strip()
            headers["anthropic-version"] = "2023-06-01"
            headers["Authorization"] = f"Bearer {api_key.strip()}"
        else:
            headers["Authorization"] = f"Bearer {api_key.strip()}"

    for url in candidates:
        req = urllib.request.Request(url, headers=headers, method="GET")
        try:
            with opener.open(req, timeout=timeout_sec) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
            obj = json.loads(raw)
            rows = obj.get("data") if isinstance(obj, dict) else (obj if isinstance(obj, list) else [])
            ids = []
            seen = set()
            for r in rows:
                mid = str(r.get("id") or r.get("name") or "").strip() if isinstance(r, dict) else str(r).strip()
                if mid and mid not in seen:
                    seen.add(mid)
                    ids.append(mid)
            if ids:
                ids = normalize_local_gateway_models(ids, base)
                return True, ids[:80], ""
            last_err = "接口返回成功但模型列表为空"
        except urllib.error.HTTPError as e:
            body = ""
            try:
                body = e.read().decode("utf-8", errors="replace")[:180]
            except Exception:
                pass
            last_err = f"HTTP {e.code}: {body}"
        except Exception as ex:
            last_err = str(ex)

    return False, [], last_err


def list_public_providers() -> list[dict[str, Any]]:
    out = []
    for p in _load_raw():
        burl = p.get("baseUrl", "")
        raw_models = p.get("models") or []
        norm_models = normalize_local_gateway_models(raw_models, burl)
        proto = str(p.get("protocol") or "").strip().lower() or infer_protocol(burl, str(p.get("name") or ""))
        out.append({
            "id": p.get("id", ""),
            "name": p.get("name", ""),
            "baseUrl": burl,
            "protocol": proto,
            "maskedKey": mask_key(str(p.get("apiKey") or "")),
            "models": norm_models,
        })
    return out


def get_provider_secret(provider_id: str) -> dict[str, Any] | None:
    for p in _load_raw():
        if p.get("id") == provider_id:
            return p
    return None


def main() -> None:
    cmd = sys.argv[1] if len(sys.argv) > 1 else "list"

    if cmd == "list":
        print(json.dumps({"ok": True, "providers": list_public_providers()}, ensure_ascii=False))
        return

    if cmd == "save":
        raw = sys.stdin.read().strip()
        payload = json.loads(raw) if raw else {}
        pid = str(payload.get("id") or "").strip() or ("p_" + uuid.uuid4().hex[:8])
        name = str(payload.get("name") or "").strip() or "自定义服务商"
        base_url = str(payload.get("baseUrl") or "").strip().rstrip("/")
        api_key = str(payload.get("apiKey") or "").strip()
        raw_manual = str(payload.get("manualModels") or "")
        proto = str(payload.get("protocol") or "").strip().lower()
        m_proto = re.search(r"\[\[PROTO:(openai|anthropic|gemini)\]\]", raw_manual, flags=re.I)
        if m_proto:
            proto = m_proto.group(1).lower()
            raw_manual = re.sub(r"\[\[PROTO:(openai|anthropic|gemini)\]\]\s*", "", raw_manual, flags=re.I)
        manual_models = [
            m.strip()
            for m in re.split(r"[,，\s]+", raw_manual)
            if m.strip()
        ]

        items = _load_raw()
        existing = next((x for x in items if x.get("id") == pid), None)
        if existing and not api_key:
            api_key = str(existing.get("apiKey") or "")
        if not proto:
            proto = str((existing or {}).get("protocol") or "").strip().lower() or infer_protocol(base_url, name)

        ok_fetch, fetched, fetch_err = fetch_remote_models(base_url, api_key, protocol=proto)
        models = fetched if ok_fetch else (manual_models or (existing.get("models") if existing else []) or [])

        entry = {
            "id": pid,
            "name": name,
            "baseUrl": base_url,
            "protocol": proto,
            "apiKey": api_key,
            "models": models,
        }
        items = [x for x in items if x.get("id") != pid]
        items.insert(0, entry)
        _save_raw(items)

        print(json.dumps({
            "ok": True,
            "fetchedOk": ok_fetch,
            "modelsCount": len(models),
            "fetchError": fetch_err,
            "providers": list_public_providers(),
        }, ensure_ascii=False))
        return

    if cmd == "fetch" and len(sys.argv) >= 3:
        pid = sys.argv[2].strip()
        items = _load_raw()
        target = next((x for x in items if x.get("id") == pid), None)
        if not target:
            print(json.dumps({"ok": False, "error": "服务商不存在"}, ensure_ascii=False))
            return
        t_proto = str(target.get("protocol") or "").strip().lower() or infer_protocol(str(target.get("baseUrl") or ""), str(target.get("name") or ""))
        ok_fetch, fetched, fetch_err = fetch_remote_models(str(target.get("baseUrl") or ""), str(target.get("apiKey") or ""), protocol=t_proto)
        if ok_fetch:
            target["models"] = fetched
            _save_raw(items)
        print(json.dumps({
            "ok": ok_fetch,
            "modelsCount": len(target.get("models") or []),
            "error": fetch_err,
            "providers": list_public_providers(),
        }, ensure_ascii=False))
        return

    if cmd == "delete" and len(sys.argv) >= 3:
        pid = sys.argv[2].strip()
        items = [x for x in _load_raw() if x.get("id") != pid]
        _save_raw(items)
        print(json.dumps({"ok": True, "providers": list_public_providers()}, ensure_ascii=False))
        return

    print(json.dumps({"ok": False, "error": f"unknown-cmd:{cmd}"}, ensure_ascii=False))


if __name__ == "__main__":
    main()
