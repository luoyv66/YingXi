#!/usr/bin/env python3
"""
四象限工作台 · 本机官方 CLI / 自定义 OpenAI 服务商 / 桌面客户端 模型目录自动探测与分档器
- 自动加载自定义 OpenAI 兼容服务商（providers_store.py）通过 /v1/models 实时拉取的真实模型；
- 自动探测本机已装官方 CLI（codex / gemini / claude / agy）并同步其本地真实模型目录；
- 明确区分「软件内直接思考回复」与「外部官方客户端接力」，绝不默认跳出本软件。
"""
from __future__ import annotations

import json
import os
import re
import shutil
import socket
import sys
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR / "tools"))
import ai_gateway  # noqa: E402
import providers_store  # noqa: E402
import qw_common  # noqa: E402


def _cli_env() -> dict[str, str]:
    env = os.environ.copy()
    home = str(Path.home())
    env["PATH"] = os.pathsep.join([
        f"{home}/.local/node-current/bin",
        f"{home}/.local/bin",
        f"{home}/.bun/bin",
        "/opt/homebrew/bin",
        "/usr/local/bin",
        "/usr/bin",
        env.get("PATH", ""),
    ])
    return qw_common.inject_macos_proxy(env)


def get_cli_version(cli_path: str) -> str:
    if not cli_path:
        return ""
    import subprocess
    try:
        r = subprocess.run([cli_path, "--version"], stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=3.0)
        raw = ((r.stdout or "") + " " + (r.stderr or "")).strip()
        m = re.search(r"(\d+\.\d+\.\d+(?:-[A-Za-z0-9.]+)?)", raw)
        return m.group(1) if m else raw[:24]
    except Exception:
        return ""


def find_cli(name: str) -> str:
    home = str(Path.home())
    extra = [
        f"{home}/.local/node-current/bin",
        f"{home}/.local/bin",
        f"{home}/.bun/bin",
        "/opt/homebrew/bin",
        "/usr/local/bin",
        "/usr/bin",
    ]
    path_env = os.pathsep.join(extra + [os.environ.get("PATH", "")])
    return shutil.which(name, path=path_env) or ""


def _port_open(host: str, port: int) -> bool:
    try:
        with socket.create_connection((host, port), timeout=0.4):
            return True
    except OSError:
        return False


def _app_process_running(pattern: str) -> bool:
    import subprocess
    try:
        r = subprocess.run(["pgrep", "-f", pattern], capture_output=True, timeout=1.5)
        return r.returncode == 0
    except Exception:
        return False


def check_claude_cli_status(cli_path: str) -> tuple[bool, str, str]:
    """严格检测 Anthropic 官方 OAuth 登录态（~/.claude.json oauthAccount），绝不把第三方中转/CC Switch 网关伪装成官方已登录。"""
    if not cli_path:
        return False, "未安装", ""
    has_official_oauth = False
    claude_json = Path.home() / ".claude.json"
    if claude_json.is_file():
        try:
            cj = json.loads(claude_json.read_text(encoding="utf-8", errors="replace"))
            if isinstance(cj, dict) and isinstance(cj.get("oauthAccount"), dict) and cj["oauthAccount"]:
                has_official_oauth = True
        except Exception:
            pass
    if not has_official_oauth:
        return True, "未登录（点右侧用 Anthropic 官方浏览器登录）", ""
    return True, "已就绪", ""


def _fetch_openai_compat_models(base_url: str, api_key: str = "") -> list[str]:
    """实时请求 /v1/models 拉取真实可用模型清单（超时 2 秒，不编造任何假模型）。"""
    import urllib.request
    if not base_url:
        return []
    url = base_url.rstrip("/")
    if not url.endswith("/models"):
        url = url + "/models" if url.endswith("/v1") else url + "/v1/models"
    req = urllib.request.Request(url, method="GET")
    if api_key:
        req.add_header("Authorization", f"Bearer {api_key}")
    try:
        is_local = ("127.0.0.1" in url.lower()) or ("localhost" in url.lower())
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({})) if is_local else urllib.request.build_opener()
        with opener.open(req, timeout=2.0) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="ignore"))
            rows = data.get("data") if isinstance(data, dict) else (data if isinstance(data, list) else [])
            out = []
            for r in rows:
                mid = str(r.get("id") if isinstance(r, dict) else r).strip()
                if mid and mid not in out:
                    out.append(mid)
            return out[:25]
    except Exception:
        return []


def _trigger_codex_models_refresh_async(codex_home: Path) -> None:
    """当官方 Codex OAuth 的 models_cache.json 缺失或超过 30 分钟未刷新时，后台异步拉取一次最新官方模型缓存。"""
    codex_bin = find_cli("codex")
    if not codex_bin or not (codex_home / "auth.json").is_file():
        return
    import subprocess
    import tempfile
    env = _cli_env()
    env["CODEX_HOME"] = str(codex_home)
    env.pop("OPENAI_BASE_URL", None)
    try:
        subprocess.Popen(
            [
                codex_bin,
                "exec",
                "--json",
                "--ignore-user-config",
                "--skip-git-repo-check",
                "--ephemeral",
                "-s",
                "read-only",
                "-C",
                tempfile.gettempdir(),
                "ping",
            ],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            env=env,
            start_new_session=True,
        )
    except Exception:
        pass


EFFORT_ORDER: tuple[str, ...] = ("low", "medium", "high", "xhigh", "max")
_EFFORT_SUFFIX_RE = re.compile(r"^(.+?)-(low|medium|high|xhigh|max)$", re.I)
_EFFORT_DISP_RE = re.compile(r"\s*\((?:low|medium|high|xhigh|extra\s*high|max)\)\s*$", re.I)


def _infer_param_efforts(mid: str, icon: str = "") -> tuple[list[str], str]:
    """对通过参数控制推理强度的模型（非后缀拆分型），推断其原生支持的思考强度档位。"""
    low = (mid or "").strip().lower()
    if not low or "auto-review" in low or "embed" in low or "whisper" in low or "tts" in low:
        return [], ""
    if any(low.startswith(p) for p in ("gpt-5", "gpt-6", "o1", "o3", "o4", "codex")):
        return ["low", "medium", "high", "xhigh"], "medium"
    if "claude" in low or icon == "claude":
        if any(k in low for k in ("opus", "sonnet", "3-7", "4-", "5-", "5.")):
            return ["low", "medium", "high"], "medium"
    if "gemini" in low or icon == "gemini":
        if any(k in low for k in ("2.5", "3", "4")):
            return ["low", "medium", "high"], "medium"
    return [], ""


def _merge_effort_suffix_models(raw_items: list[tuple[str, str]]) -> list[dict[str, Any]]:
    """
    将同一基础模型的不同思考强度变体（如 gemini-4-neon-low/medium/high/xhigh、claude-opus-5-5-low/medium/high）
    动态合并为单一模型条目，并生成真实的 effortModelMap，杜绝模型列表被不同档位重复刷屏。
    """
    groups: dict[str, dict[str, Any]] = {}
    order: list[str] = []
    for raw_id, raw_disp in raw_items:
        mid = (raw_id or "").strip()
        disp = (raw_disp or mid).strip()
        if not mid:
            continue
        m = _EFFORT_SUFFIX_RE.match(mid)
        if m:
            base_id = m.group(1)
            eff = m.group(2).lower()
            clean_disp = _EFFORT_DISP_RE.sub("", disp).strip() or base_id
            gkey = f"grp::{base_id.lower()}"
            if gkey not in groups:
                groups[gkey] = {
                    "base_id": base_id,
                    "disp": clean_disp,
                    "effort_map": {},
                    "single_id": "",
                }
                order.append(gkey)
            groups[gkey]["effort_map"][eff] = mid
        else:
            gkey = f"single::{mid}"
            if gkey not in groups:
                groups[gkey] = {
                    "base_id": mid,
                    "disp": disp,
                    "effort_map": {},
                    "single_id": mid,
                }
                order.append(gkey)

    merged: list[dict[str, Any]] = []
    for gkey in order:
        g = groups[gkey]
        emap: dict[str, str] = g["effort_map"]
        if len(emap) >= 2:
            effs = [e for e in EFFORT_ORDER if e in emap]
            def_eff = "medium" if "medium" in emap else ("high" if "high" in emap else effs[0])
            merged.append({
                "base_id": g["base_id"],
                "default_model": emap[def_eff],
                "disp": g["disp"],
                "efforts": effs,
                "default_effort": def_eff,
                "effort_map": emap,
            })
        elif len(emap) == 1:
            only_eff, only_mid = next(iter(emap.items()))
            merged.append({
                "base_id": only_mid,
                "default_model": only_mid,
                "disp": g["disp"],
                "efforts": [],
                "default_effort": "",
                "effort_map": {},
            })
        else:
            merged.append({
                "base_id": g["single_id"],
                "default_model": g["single_id"],
                "disp": g["disp"],
                "efforts": [],
                "default_effort": "",
                "effort_map": {},
            })
    return merged


def _extract_official_codex_models_from_cache(mc: Path) -> list[dict[str, Any]]:
    """严格解析官方 Codex CLI 写入的 models_cache.json，按官方 visibility 过滤内部隐藏项并提取原生 supported_reasoning_levels。"""
    models: list[dict[str, Any]] = []
    seen: set[str] = set()
    if not mc.is_file():
        return models
    try:
        d = json.loads(mc.read_text(encoding="utf-8"))
        rows = d.get("models") if isinstance(d, dict) else (d if isinstance(d, list) else [])
        for r in rows:
            if not isinstance(r, dict):
                continue
            vis = str(r.get("visibility") or "list").strip().lower()
            if vis == "hide":
                continue
            slug = str(r.get("slug") or r.get("id") or "").strip()
            disp = str(r.get("display_name") or slug).strip()
            if not slug or slug in seen or "auto-review" in slug:
                continue
            seen.add(slug)
            levels = [
                str(lv.get("effort") or "").strip().lower()
                for lv in (r.get("supported_reasoning_levels") or [])
                if isinstance(lv, dict) and str(lv.get("effort") or "").strip()
            ]
            if not levels:
                levels = ["low", "medium", "high", "xhigh"]
            def_lv = str(r.get("default_reasoning_level") or "medium").strip().lower()
            if def_lv not in levels:
                def_lv = "medium" if "medium" in levels else levels[0]
            tier, tlabel = providers_store.infer_tier(slug)
            models.append({
                "slug": slug,
                "name": f"{disp} (OpenAI 官方)",
                "tier": tier,
                "tierLabel": tlabel,
                "efforts": levels,
                "defaultEffort": def_lv,
            })
    except Exception:
        pass
    return models


def load_codex_local_models() -> tuple[list[dict[str, Any]], str, bool]:
    """严格读取 OpenAI 官方 OAuth 真实拉取的 models_cache.json（绝不混入第三方网关目录或写死假模型）。"""
    import time
    quad_dir = Path.home() / ".quadrant_workbench" / "auth" / "codex"
    quad_auth = quad_dir / "auth.json"
    fallback_default = [{
        "slug": "",
        "name": "ChatGPT 官方默认模型",
        "tier": "deep",
        "tierLabel": "官方默认",
        "efforts": ["low", "medium", "high", "xhigh"],
        "defaultEffort": "medium",
    }]
    if quad_auth.is_file() and quad_auth.stat().st_size > 20:
        mc = quad_dir / "models_cache.json"
        if (not mc.is_file()) or (time.time() - mc.stat().st_mtime > 1800):
            _trigger_codex_models_refresh_async(quad_dir)
        models = _extract_official_codex_models_from_cache(mc) or fallback_default
        return models[:16], "已通过官方浏览器登录", True

    codex_dir = Path.home() / ".codex"
    home_auth = codex_dir / "auth.json"
    if not home_auth.is_file() or home_auth.stat().st_size <= 20:
        return [], "未登录（点右侧用浏览器直接登录 OpenAI 官方账号）", False

    cfg_toml = codex_dir / "config.toml"
    if cfg_toml.is_file():
        txt = cfg_toml.read_text(encoding="utf-8", errors="ignore")
        if re.search(r'^\s*model_provider\s*=\s*"(?!openai")[^"]+"', txt, flags=re.M) or re.search(r'openai_base_url\s*=\s*"([^"]+)"', txt):
            return [], "未登录（检测到 ~/.codex 绑定了第三方中转，点右侧登录 OpenAI 官方账号）", False

    models = _extract_official_codex_models_from_cache(codex_dir / "models_cache.json") or fallback_default
    return models[:16], "已就绪", True


def _is_gemini_logged_in(agy_path: str = "") -> bool:
    if agy_path:
        import subprocess
        try:
            r = subprocess.run([agy_path, "login", "--status"], stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=3.0, env=_cli_env())
            if r.returncode == 0:
                return True
        except Exception:
            pass
    gem_dir = Path.home() / ".gemini"
    if (gem_dir / "oauth_creds.json").is_file() or bool(os.environ.get("GEMINI_API_KEY")):
        return True
    acc_f = gem_dir / "google_accounts.json"
    if acc_f.is_file():
        try:
            d = json.loads(acc_f.read_text(encoding="utf-8"))
            if isinstance(d, dict) and str(d.get("active") or "").strip():
                return True
        except Exception:
            pass
    return False


def load_agy_real_models(agy_path: str, force_refresh: bool = False) -> list[tuple[str, str, str, str, str]]:
    """调用官方 `agy models` 实时拉取 Google Antigravity 最新模型列表（Gemini 4 全系 / Claude 5.5 等）并缓存 15 分钟。"""
    import subprocess
    import time

    if not agy_path:
        return []
    try:
        cache_f = qw_common.data_dir() / "auth" / "agy_models_cache.json"
    except PermissionError:
        import tempfile
        cache_f = Path(tempfile.gettempdir()) / "quadrant_agy_models_cache.json"

    rows: list[dict[str, str]] = []
    if not force_refresh and cache_f.is_file() and (time.time() - cache_f.stat().st_mtime) < 900:
        try:
            parsed = json.loads(cache_f.read_text(encoding="utf-8"))
            if isinstance(parsed, list) and parsed:
                rows = parsed
        except Exception:
            rows = []

    if not rows:
        try:
            proc = subprocess.run(
                [agy_path, "models"],
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                timeout=18,
                env=_cli_env(),
            )
            parsed_rows: list[dict[str, str]] = []
            for raw_ln in (proc.stdout or "").splitlines():
                ln = raw_ln.strip()
                if not ln or ln.startswith("Fetching "):
                    continue
                parts = ln.split("\t", 1) if "\t" in ln else re.split(r"\s{2,}", ln, maxsplit=1)
                mid = parts[0].strip()
                disp = parts[1].strip() if len(parts) > 1 else mid
                if mid and re.match(r"^[a-zA-Z0-9._-]+$", mid):
                    parsed_rows.append({"id": mid, "name": disp or mid})
            if parsed_rows:
                rows = parsed_rows
                try:
                    cache_f.parent.mkdir(parents=True, exist_ok=True)
                    cache_f.write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")
                except OSError:
                    pass
        except Exception:
            if cache_f.is_file():
                try:
                    parsed = json.loads(cache_f.read_text(encoding="utf-8"))
                    if isinstance(parsed, list):
                        rows = parsed
                except Exception:
                    rows = []

    raw_pairs: list[tuple[str, str]] = []
    seen: set[str] = set()
    for r in rows:
        if not isinstance(r, dict):
            continue
        mid = str(r.get("id") or "").strip()
        disp = str(r.get("name") or mid).strip()
        if not mid or mid in seen:
            continue
        seen.add(mid)
        raw_pairs.append((mid, disp))

    merged_items = _merge_effort_suffix_models(raw_pairs)
    out: list[dict[str, Any]] = []
    for item in merged_items:
        base_id = item["base_id"]
        def_mod = item["default_model"]
        disp = item["disp"]
        effs = item["efforts"]
        is_claude = "claude" in base_id.lower() or "claude" in disp.lower()
        tier, tlabel = providers_store.infer_tier(base_id)
        eff_hint = f" · 支持 {len(effs)} 档思考强度" if effs else ""
        label_suffix = "(Antigravity)" if is_claude else "(官方直连)"
        out.append({
            "base_id": base_id,
            "model": def_mod,
            "name": f"{disp} {label_suffix}",
            "icon": "claude" if is_claude else "gemini",
            "tier": tier,
            "tierLabel": tlabel,
            "efforts": effs,
            "defaultEffort": item["default_effort"],
            "effortModelMap": item["effort_map"],
            "desc": f"Antigravity 官方 CLI ({base_id}){eff_hint}",
        })
    return out


def load_gemini_real_models(gemini_path: str) -> list[tuple[str, str, str, str, str]]:
    """调用官方 `gemini models list -o json` 实时拉取账号真实可用模型并缓存 10 分钟，绝不写死假列表。"""
    import subprocess
    import time

    cache_f = Path.home() / ".quadrant_workbench" / "auth" / "gemini_models_cache.json"
    rows: list[dict[str, Any]] = []
    if cache_f.is_file() and (time.time() - cache_f.stat().st_mtime) < 600:
        try:
            rows = json.loads(cache_f.read_text(encoding="utf-8"))
        except Exception:
            rows = []

    if not rows and gemini_path:
        try:
            proc = subprocess.run([gemini_path, "models", "list", "-o", "json"], capture_output=True, text=True, timeout=8, env=_cli_env())
            raw = proc.stdout or ""
            pos = raw.find("[")
            if pos != -1:
                parsed = json.loads(raw[pos:])
                if isinstance(parsed, list) and parsed:
                    rows = parsed
                    cache_f.parent.mkdir(parents=True, exist_ok=True)
                    cache_f.write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception:
            rows = []

    out: list[tuple[str, str, str, str, str]] = []
    seen: set[str] = set()
    for r in rows:
        if not isinstance(r, dict):
            continue
        mid = str(r.get("modelId") or r.get("id") or "").strip()
        if not mid or mid in seen:
            continue
        seen.add(mid)
        disp = str(r.get("displayName") or r.get("name") or mid).strip()
        if mid == "auto":
            disp = "Gemini Auto (官方智能路由)"
        ctx_in = int(((r.get("contextLimits") or {}).get("inputTokens")) or 0)
        ctx_s = f"{ctx_in // 1024}K 上下文" if ctx_in >= 1024 else "Google OAuth 已授权"
        tier, tlabel = providers_store.infer_tier(mid)
        out.append((mid, disp, tier, tlabel, f"Gemini CLI · {ctx_s}"))
    return out


def detect_local_gateways() -> list[dict[str, Any]]:
    """自动探测本机已安装/运行中的本地应用模型网关（Codex++ / Claude 本地代理 / Ollama / LM Studio），支持一键复用。"""
    gateways: list[dict[str, Any]] = []

    # 1) Codex++ 本地网关（读取 ~/.codex/config.toml 与 model-catalogs）
    codex_dir = Path.home() / ".codex"
    cfg_toml = codex_dir / "config.toml"
    codexpp_app = Path("/Applications/Codex++.app")
    if cfg_toml.is_file() or codexpp_app.exists():
        burl = "http://127.0.0.1:57321/v1"
        port = 57321
        if cfg_toml.is_file():
            m_u = re.search(r'openai_base_url\s*=\s*"([^"]+)"', cfg_toml.read_text(encoding="utf-8", errors="ignore"))
            if m_u:
                burl = m_u.group(1).strip()
                u = urlparse(burl)
                if u.port:
                    port = u.port
        running = _port_open("127.0.0.1", port)
        models: list[str] = []
        if running:
            raw_m = _fetch_openai_compat_models(burl)
            models = providers_store.normalize_local_gateway_models(raw_m, burl)
        gateways.append({
            "id": "codexpp_gw",
            "name": "Codex++ 本地网关复用",
            "icon": "openai",
            "baseUrl": burl,
            "port": port,
            "running": running,
            "status": f"运行中 · 已发现 {len(models)} 个模型" if running else f"未启动（端口 :{port}）",
            "appPath": str(codexpp_app) if codexpp_app.exists() else "",
            "models": models[:32],
            "desc": "复用本机 Codex++ 已接入的账号与模型（已自动去重并统一格式）",
        })

    # 2) CC Switch 智能路由（自动识别每个通道是「直连模式」还是「跨协议网关路由 :15721」，实时同步激活供应商与模型）
    try:
        import cc_switch_bridge
        ccs_routes = cc_switch_bridge.get_public_routes()
        gateways.extend(ccs_routes)
    except Exception:
        pass

    # 3) Claude Code 本地代理（读取 ~/.claude/settings.json）
    cs_path = Path.home() / ".claude" / "settings.json"
    if cs_path.is_file():
        try:
            env_d = (json.loads(cs_path.read_text(encoding="utf-8")).get("env") or {})
            burl = str(env_d.get("ANTHROPIC_BASE_URL") or "").strip()
            akey = str(env_d.get("ANTHROPIC_AUTH_TOKEN") or env_d.get("ANTHROPIC_API_KEY") or "").strip()
            u = urlparse(burl) if burl else None
            if u and u.hostname in ("localhost", "127.0.0.1"):
                port = u.port or 3000
                running = _port_open(u.hostname, port)
                models = providers_store.normalize_local_gateway_models(_fetch_openai_compat_models(burl, akey), burl) if running else []
                gateways.append({
                    "id": "claude_proxy",
                    "name": "Claude Code 本地代理",
                    "icon": "claude",
                    "baseUrl": burl,
                    "port": port,
                    "running": running,
                    "status": f"运行中 · {len(models)} 个模型" if running else f"未启动（端口 :{port}）",
                    "appPath": "",
                    "models": models[:32],
                    "desc": f"复用 ~/.claude/settings.json 配置的本地中转 ({burl})",
                })
        except Exception:
            pass

    # 3) Ollama 本地离线服务 (:11434)
    ollama_on = _port_open("127.0.0.1", 11434)
    ollama_models = _fetch_openai_compat_models("http://127.0.0.1:11434/v1") if ollama_on else []
    if ollama_on or Path("/Applications/Ollama.app").exists() or find_cli("ollama"):
        gateways.append({
            "id": "ollama_local",
            "name": "Ollama 本机模型",
            "icon": "openai",
            "baseUrl": "http://127.0.0.1:11434/v1",
            "port": 11434,
            "running": ollama_on,
            "status": f"运行中 · {len(ollama_models)} 个模型" if ollama_on else "未启动（端口 :11434）",
            "appPath": "/Applications/Ollama.app" if Path("/Applications/Ollama.app").exists() else "",
            "models": ollama_models[:16],
            "desc": "复用本机 Ollama 免费离线模型（零网络、零费用）",
        })

    # 4) LM Studio 本地服务 (:1234)
    lms_on = _port_open("127.0.0.1", 1234)
    if lms_on or Path("/Applications/LM Studio.app").exists():
        lms_models = _fetch_openai_compat_models("http://127.0.0.1:1234/v1") if lms_on else []
        gateways.append({
            "id": "lmstudio_local",
            "name": "LM Studio 本机模型",
            "icon": "openai",
            "baseUrl": "http://127.0.0.1:1234/v1",
            "port": 1234,
            "running": lms_on,
            "status": f"运行中 · {len(lms_models)} 个模型" if lms_on else "未启动（端口 :1234）",
            "appPath": "/Applications/LM Studio.app" if Path("/Applications/LM Studio.app").exists() else "",
            "models": lms_models[:16],
            "desc": "复用本机 LM Studio 开放的 OpenAI 兼容服务",
        })

    return gateways


def _ensure_stream_server() -> None:
    """Ensure loopback-only SSE streaming daemon (127.0.0.1:18791) is running."""
    if _port_open("127.0.0.1", 18791):
        return
    try:
        import subprocess
        srv_py = ROOT_DIR / "tools" / "chat_stream_server.py"
        if not srv_py.is_file():
            return
        subprocess.Popen(
            [sys.executable, "-X", "utf8", str(srv_py)],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
    except Exception:
        pass


def build_catalog() -> dict[str, Any]:
    _ensure_stream_server()
    channels: list[dict[str, Any]] = []

    # 1) Custom OpenAI-compatible Providers (real /v1/models fetched!)
    custom_providers = providers_store.list_public_providers()
    for p in custom_providers:
        pid = p["id"]
        pname = p["name"]
        burl = p["baseUrl"]
        is_local_gw = ("127.0.0.1" in burl.lower()) or ("localhost" in burl.lower())
        gw_group = ""
        gw_branch = pname
        gw_sub = ""
        if is_local_gw:
            u_gw = urlparse(burl)
            port_s = f":{u_gw.port}" if u_gw.port else ""
            if "codex++" in pname.lower() or u_gw.port == 57321:
                gw_group = "Codex++"
                gw_branch = f"统一网关 {port_s}".strip()
                gw_sub = "本地网关"
            elif "ollama" in pname.lower() or u_gw.port == 11434:
                gw_group = "Ollama"
                gw_branch = f"离线推理 {port_s}".strip()
                gw_sub = "本机服务"
            elif "lm studio" in pname.lower() or u_gw.port == 1234:
                gw_group = "LM Studio"
                gw_branch = f"离线推理 {port_s}".strip()
                gw_sub = "本机服务"
            else:
                gw_group = "自定义网关"
                gw_branch = pname
                gw_sub = port_s or "本地"
        elif "yingxi.org" in burl.lower() or "应汐云" in pname:
            gw_group = "应汐云中转"
            short_b = re.sub(r"^应汐云(?:中转)?[\s·\-_/|]*", "", pname).strip()
            gw_branch = short_b or "默认分组"
            gw_sub = "yingxi.org"
        merged_p_models = _merge_effort_suffix_models([(str(m), str(m)) for m in (p.get("models") or [])])
        for item in merged_p_models:
            base_mid = item["base_id"]
            def_mid = item["default_model"]
            tier, tlabel = providers_store.infer_tier(base_mid)
            icon = providers_store.infer_icon(pname, burl, base_mid)
            effs = item["efforts"]
            def_eff = item["default_effort"]
            if not effs:
                effs, def_eff = _infer_param_efforts(base_mid, icon)
            channels.append({
                "id": f"provider::{pid}::{base_mid}",
                "mode": "gateway" if is_local_gw else "provider",
                "category": "gateway" if is_local_gw else "api",
                "engine": f"provider::{pid}",
                "model": def_mid,
                "name": item["disp"],
                "provider": pname,
                "providerGroup": gw_group,
                "providerBranch": gw_branch,
                "providerSub": gw_sub,
                "icon": icon,
                "tier": tier,
                "tierLabel": tlabel,
                "efforts": effs,
                "defaultEffort": def_eff,
                "effortModelMap": item["effort_map"],
                "status": "已就绪",
                "ready": True,
                "desc": f"{pname} · {'本地网关' if is_local_gw else 'API 渠道'}",
            })

    # 2) Codex CLI (OpenAI Official — synced with real ~/.quadrant_workbench/auth/codex/models_cache.json)
    codex_path = find_cli("codex")
    if codex_path:
        codex_models, codex_status, codex_ready = load_codex_local_models()
        for cm in codex_models:
            mid = cm["slug"]
            channels.append({
                "id": f"codex_cli::{mid}",
                "mode": "cli",
                "category": "oauth",
                "engine": "codex_cli",
                "model": mid,
                "name": cm["name"],
                "provider": "Codex CLI",
                "icon": "openai",
                "tier": cm["tier"],
                "tierLabel": cm["tierLabel"],
                "efforts": cm["efforts"],
                "defaultEffort": cm["defaultEffort"],
                "effortModelMap": {},
                "status": codex_status,
                "ready": codex_ready,
                "desc": f"官方 Codex CLI ({mid or '默认'}) · 支持 {len(cm['efforts'])} 档思考强度",
            })

    # 3) Google Antigravity CLI (`agy`) / Gemini CLI — 拉取 Gemini 4 与 Antigravity 内置 Claude 5.5 真实模型，并合并同模型思考强度变体
    agy_path = find_cli("agy")
    gemini_path = find_cli("gemini")
    gem_ready = False
    if agy_path or gemini_path:
        gem_ready = _is_gemini_logged_in(agy_path)
        if gem_ready:
            real_agy = load_agy_real_models(agy_path) if agy_path else []
            if real_agy:
                for am in real_agy:
                    channels.append({
                        "id": f"agy_cli::{am['base_id']}",
                        "mode": "cli",
                        "category": "oauth",
                        "engine": "agy_cli",
                        "model": am["model"],
                        "name": am["name"],
                        "provider": "Google Antigravity CLI",
                        "icon": am["icon"],
                        "tier": am["tier"],
                        "tierLabel": am["tierLabel"],
                        "efforts": am["efforts"],
                        "defaultEffort": am["defaultEffort"],
                        "effortModelMap": am["effortModelMap"],
                        "status": "已登录",
                        "ready": True,
                        "desc": am["desc"],
                    })
            elif gemini_path:
                for mid, disp, tier, tlabel, gdesc in load_gemini_real_models(gemini_path):
                    effs, def_eff = _infer_param_efforts(mid, "gemini")
                    channels.append({
                        "id": f"gemini_cli::{mid}",
                        "mode": "cli",
                        "category": "oauth",
                        "engine": "gemini_cli",
                        "model": "" if mid == "auto" else mid,
                        "name": disp,
                        "provider": "Gemini CLI",
                        "icon": "gemini",
                        "tier": tier,
                        "tierLabel": tlabel,
                        "efforts": effs,
                        "defaultEffort": def_eff,
                        "effortModelMap": {},
                        "status": "已登录",
                        "ready": True,
                        "desc": gdesc,
                    })

    # 4) Claude CLI — 仅在真实完成 Anthropic 官方 OAuth 登录后才列出官方最新模型别名
    claude_path = find_cli("claude")
    c_inst, c_status, c_cfg_model = check_claude_cli_status(claude_path)
    if c_inst and c_status == "已就绪":
        c_aliases = [
            ("default", "Claude 官方默认推荐 (Default)"),
            ("sonnet", "Claude Sonnet 最新版 (官方 CLI)"),
            ("opus", "Claude Opus 最新旗舰 (官方 CLI)"),
            ("haiku", "Claude Haiku 极速版 (官方 CLI)"),
        ]
        if c_cfg_model and all(c_cfg_model != x[0] for x in c_aliases):
            c_aliases.insert(0, (c_cfg_model, f"{c_cfg_model} (官方 CLI)"))
        for mid, disp in c_aliases:
            tier, tlabel = providers_store.infer_tier(mid)
            c_effs = ["low", "medium", "high"] if mid == "haiku" else ["low", "medium", "high", "max"]
            channels.append({
                "id": f"claude_cli::{mid}",
                "mode": "cli",
                "category": "oauth",
                "engine": "claude_cli",
                "model": "" if mid == "default" else mid,
                "name": disp,
                "provider": "Claude CLI",
                "icon": "claude",
                "tier": tier,
                "tierLabel": tlabel,
                "efforts": c_effs,
                "defaultEffort": "medium",
                "effortModelMap": {},
                "status": "已登录",
                "ready": True,
                "desc": f"Anthropic 官方 CLI ({mid}) · 支持 {len(c_effs)} 档思考强度",
            })

    # 5) Built-in DeepSeek API — 仅在真实配置了 Key 时才拉取并列出真实模型，绝不空置假选项
    ds_key = ai_gateway.get_deepseek_key()
    ds_ready = bool(ds_key)
    if ds_ready:
        ds_models = _fetch_openai_compat_models("https://api.deepseek.com/v1", ds_key) or ["deepseek-chat", "deepseek-reasoner"]
        for mid in ds_models:
            tier, tlabel = providers_store.infer_tier(mid)
            channels.append({
                "id": f"deepseek_api::{mid}",
                "mode": "api",
                "engine": "deepseek_api",
                "model": mid,
                "name": mid,
                "provider": "DeepSeek 官方",
                "icon": "deepseek",
                "tier": tier,
                "tierLabel": tlabel,
                "status": "已就绪",
                "ready": True,
                "desc": "DeepSeek 官方 API 真实模型",
            })

    # 6) Official Desktop Apps (Explicitly separated as External Handoff — NEVER default!)
    desktop_specs = [
        ("app:antigravity", "外部接力 · Antigravity", "/Applications/Antigravity.app", "gemini", "复制上下文并跳到 Antigravity 窗口"),
        ("app:chatgpt", "外部接力 · ChatGPT", "/Applications/ChatGPT.app", "openai", "复制上下文并跳到 ChatGPT 窗口"),
        ("app:claude", "外部接力 · Claude", "/Applications/Claude.app", "claude", "复制上下文并跳到 Claude 窗口"),
        ("app:gemini", "外部接力 · Gemini", "/Applications/Gemini.app", "gemini", "复制上下文并跳到 Gemini 窗口"),
        ("app:codexpp", "外部接力 · Codex++", "/Applications/Codex++.app", "openai", "复制上下文并跳到 Codex++ 窗口"),
    ]
    installed_apps = []
    for cid, label, app_path, icon, desc in desktop_specs:
        if Path(app_path).exists():
            installed_apps.append({
                "id": cid,
                "mode": "desktop_app",
                "engine": cid,
                "model": cid,
                "appPath": app_path,
                "name": label,
                "provider": "外部客户端接力（会切出本软件）",
                "icon": icon,
                "tier": "app",
                "tierLabel": "↗ 外部接力",
                "status": "切出窗口",
                "ready": True,
                "desc": desc,
            })

    # Official OAuth / Subscription Account summary for Settings -> 官方账号直连
    codex_ver = get_cli_version(codex_path)
    agy_ver = get_cli_version(agy_path)
    gem_ver = get_cli_version(gemini_path)
    claude_ver = get_cli_version(claude_path)
    codex_models_cnt = sum(1 for c in channels if c.get("engine") == "codex_cli")
    gem_models_cnt = sum(1 for c in channels if c.get("engine") in ("gemini_cli", "agy_cli"))
    claude_models_cnt = sum(1 for c in channels if c.get("engine") == "claude_cli")
    _, codex_st_txt, codex_rdy = load_codex_local_models() if codex_path else ([], "未安装 codex CLI", False)
    gem_rdy = bool(agy_path or gemini_path) and _is_gemini_logged_in(agy_path)
    gem_cli_badge = f"agy v{agy_ver}" if agy_path else (f"gemini-cli v{gem_ver}" if gemini_path else "未安装")
    gem_st_txt = f"已登录就绪（{gem_cli_badge}）" if gem_rdy else ("未安装官方 agy CLI" if not (agy_path or gemini_path) else "未登录（点右侧用 Google 浏览器授权）")
    official_accounts = [
        {
            "id": "codex",
            "name": "OpenAI / ChatGPT 官方账号",
            "icon": "openai",
            "cliName": "codex",
            "cliVersion": codex_ver,
            "installed": bool(codex_path),
            "ready": bool(codex_path and codex_rdy),
            "status": f"已登录就绪（codex v{codex_ver}）" if (codex_path and codex_rdy and codex_ver) else ("已登录就绪" if (codex_path and codex_rdy) else codex_st_txt),
            "modelCount": codex_models_cnt,
            "authType": "OAuth 官方浏览器登录（复用 ChatGPT Plus/Pro 订阅，支持 GPT-6 / GPT-5.6 最新模型）",
        },
        {
            "id": "gemini",
            "name": "Google / Antigravity & Gemini 官方账号",
            "icon": "gemini",
            "cliName": "agy" if agy_path else "gemini",
            "cliVersion": agy_ver or gem_ver,
            "installed": bool(agy_path or gemini_path),
            "ready": gem_rdy,
            "status": gem_st_txt,
            "modelCount": gem_models_cnt,
            "authType": "Google OAuth 官方直连（官方 agy CLI，已支持 Gemini 4 全系与 Claude 5.5 最新模型）",
        },
        {
            "id": "claude",
            "name": "Anthropic / Claude 官方账号",
            "icon": "claude",
            "cliName": "claude",
            "cliVersion": claude_ver,
            "installed": bool(c_inst),
            "ready": bool(c_inst and c_status == "已就绪"),
            "status": f"已登录就绪（claude v{claude_ver}）" if (c_inst and c_status == "已就绪" and claude_ver) else (f"{c_status}（claude v{claude_ver}）" if claude_ver else c_status),
            "modelCount": claude_models_cnt,
            "authType": "Anthropic OAuth 官方登录（复用 Claude Pro/Max 官方会员）",
        },
    ]

    local_gateways = detect_local_gateways()

    # Auto-register managed live routes (e.g. CC Switch direct / proxy active routes) into inlineModels
    for gw in local_gateways:
        meng = str(gw.get("managedEngine") or "").strip()
        if not meng or not gw.get("running"):
            continue
        pname = str(gw.get("name") or meng)
        mode_lbl = str(gw.get("modeLabel") or "")
        merged_gw_models = _merge_effort_suffix_models([(str(m), str(m)) for m in (gw.get("models") or [])])
        for item in merged_gw_models:
            base_mid = item["base_id"]
            def_mid = item["default_model"]
            tier, tlabel = providers_store.infer_tier(base_mid)
            icon = providers_store.infer_icon(pname, str(gw.get("baseUrl") or ""), base_mid)
            effs = item["efforts"]
            def_eff = item["default_effort"]
            if not effs:
                effs, def_eff = _infer_param_efforts(base_mid, icon)
            channels.append({
                "id": f"{meng}::{base_mid}",
                "mode": "gateway",
                "category": "gateway",
                "engine": meng,
                "model": def_mid,
                "name": item["disp"],
                "provider": f"{pname} · {mode_lbl}" if mode_lbl else pname,
                "providerGroup": str(gw.get("groupName") or "CC Switch"),
                "providerBranch": str(gw.get("branchLabel") or pname),
                "providerSub": mode_lbl,
                "icon": icon,
                "tier": tier,
                "tierLabel": tlabel,
                "efforts": effs,
                "defaultEffort": def_eff,
                "effortModelMap": item["effort_map"],
                "status": "已就绪",
                "ready": True,
                "desc": f"{gw.get('desc') or pname}",
            })

    # ONLY recommend a truly READY in-app model — NEVER auto-select an external jump-out app!
    ready_inline = [c for c in channels if c["ready"]]
    recommended_id = ready_inline[0]["id"] if ready_inline else ""

    return {
        "inlineModels": channels,
        "desktopApps": [],
        "customProviders": custom_providers,
        "officialAccounts": official_accounts,
        "localGateways": local_gateways,
        "recommendedId": recommended_id,
        "hasReadyInline": bool(ready_inline),
        "detectedClis": {
            "codex": bool(codex_path),
            "gemini": bool(gemini_path),
            "claude": bool(claude_path),
            "agy": bool(agy_path),
        },
        "deepseekConfigured": ds_ready,
    }


if __name__ == "__main__":
    print(json.dumps(build_catalog(), ensure_ascii=False, indent=2))
