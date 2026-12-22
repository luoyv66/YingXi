#!/usr/bin/env python3
r"""
四象限工作台（macOS 版）· 统一 AI 适配层（Unified AI Gateway）
所有后台脚本（如 daily_briefing.py）统一调用本模块，无需各自硬编码 CLI 或 API。

支持引擎：
  - claude_cli   : 调用本机 claude -p
  - deepseek     : 装了 DeepSeek Harness 就走它自带的 dsh headless，没装就直接 HTTP 调 DeepSeek 接口
  - codex_cli    : 调用本机 codex exec
  - auto         : 按 config.json 的 fallbackOrder 自动降级

密钥安全存储：
  - 优先读取环境变量 DEEPSEEK_API_KEY / QUADRANT_DEEPSEEK_API_KEY
  - 其次读取 ~/.quadrant_workbench/secrets/secrets.json（绝不写入工作区或仓库）
  - 保存密钥：看板顶部 🔑，或 `python3 tools/ai_gateway.py set-key`
"""
from __future__ import annotations

import argparse
import getpass
import json
import os
import shutil
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
import providers_store  # noqa: E402
import qw_common  # noqa: E402

ROOT_DIR = qw_common.ROOT_DIR
CONFIG_FILE = qw_common.CONFIG_FILE

DEFAULT_GATEWAY_CFG: dict[str, Any] = {
    "backgroundEngine": "claude_cli",
    "fallbackOrder": ["claude_cli", "deepseek"],
    "deepseekBaseUrl": "https://api.deepseek.com/v1",
    "deepseekModel": "deepseek-chat",
    "timeoutSec": 180,
}

ENGINE_ALIASES = {"dsh": "deepseek", "deepseek_api": "deepseek"}


def _enriched_path() -> str:
    home = str(Path.home())
    extra = [
        f"{home}/.local/node-current/bin",
        f"{home}/.local/bin",
        f"{home}/.bun/bin",
        "/opt/homebrew/bin",
        "/usr/local/bin",
        f"{home}/.npm-global/bin",
        "/usr/bin",
        "/bin",
        "/usr/sbin",
        "/sbin",
    ]
    cur = os.environ.get("PATH", "")
    for seg in cur.split(os.pathsep):
        if seg and seg not in extra:
            extra.append(seg)
    return os.pathsep.join(extra)


def _which(cmd: str) -> str:
    return shutil.which(cmd, path=_enriched_path()) or ""


def load_config() -> dict[str, Any]:
    return qw_common.load_config()


def save_config(cfg: dict[str, Any]) -> None:
    CONFIG_FILE.parent.mkdir(parents=True, exist_ok=True)
    CONFIG_FILE.write_text(json.dumps(cfg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def normalize_engine(name: str) -> str:
    name = (name or "").strip().lower()
    return ENGINE_ALIASES.get(name, name)


def get_gateway_cfg() -> dict[str, Any]:
    cfg = load_config()
    gw = dict(DEFAULT_GATEWAY_CFG)
    if isinstance(cfg.get("aiGateway"), dict):
        gw.update(cfg["aiGateway"])
    return gw


def secrets_file() -> Path:
    return qw_common.private_dir("secrets", "QuadrantWorkbench", ("secrets.json",)) / "secrets.json"


def load_secrets() -> dict[str, str]:
    sf = secrets_file()
    if sf.is_file():
        try:
            data = json.loads(sf.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return {str(k): str(v) for k, v in data.items() if v}
        except Exception:
            pass
    return {}


def save_secret(key_name: str, value: str) -> Path:
    sf = secrets_file()
    sec = load_secrets()
    sec[key_name] = value.strip()
    sf.write_text(json.dumps(sec, ensure_ascii=False, indent=2), encoding="utf-8")
    try:
        os.chmod(sf, 0o600)
    except OSError:
        pass
    return sf


def get_deepseek_key() -> str:
    for env_name in ("DEEPSEEK_API_KEY", "QUADRANT_DEEPSEEK_API_KEY"):
        v = os.environ.get(env_name, "").strip()
        if v:
            return v
    sec = load_secrets()
    return sec.get("deepseek_api_key", "").strip()


def find_claude_cli() -> str:
    cfg_path = str(load_config().get("claudeCli") or "").strip()
    if cfg_path and Path(cfg_path).is_file() and os.access(cfg_path, os.X_OK):
        return cfg_path
    return _which("claude")


def _subproc_env() -> dict[str, str]:
    env = os.environ.copy()
    env["PATH"] = _enriched_path()
    return qw_common.inject_macos_proxy(env)


VALID_EFFORTS: set[str] = {"low", "medium", "high", "xhigh", "max"}


def _split_model_effort(model: str | None, effort: str | None = None) -> tuple[str | None, str]:
    """解析模型名与可选的思考强度（兼容显式 effort 参数与 Swift 桥接透传的 `@effort=<level>` 编码）。"""
    raw_m = (model or "").strip()
    inline_eff = ""
    if "@effort=" in raw_m:
        raw_m, inline_eff = raw_m.split("@effort=", 1)
        raw_m = raw_m.strip()
        inline_eff = inline_eff.strip().lower()
    eff = (effort or inline_eff or "").strip().lower()
    if eff not in VALID_EFFORTS:
        eff = ""
    return (raw_m or None), eff


def _call_claude_cli(prompt: str, timeout_sec: int, model: str | None = None, effort: str = "") -> tuple[bool, str]:
    claude_bin = find_claude_cli()
    if not claude_bin:
        return False, "未检测到 claude CLI"
    # Fast-fail if ~/.claude/settings.json points ANTHROPIC_BASE_URL at an offline localhost port
    try:
        import socket
        import urllib.parse

        cs = Path.home() / ".claude" / "settings.json"
        if cs.is_file():
            cenv = (json.loads(cs.read_text(encoding="utf-8")).get("env") or {})
            burl = str(cenv.get("ANTHROPIC_BASE_URL") or "").strip()
            if burl:
                parsed = urllib.parse.urlparse(burl)
                if parsed.hostname in {"localhost", "127.0.0.1"} and parsed.port:
                    with socket.create_connection((parsed.hostname, parsed.port), timeout=0.6):
                        pass
    except ConnectionRefusedError:
        return False, f"Claude CLI 配置的本地代理 ({burl}) 当前未启动；请启动该本地代理，或点看板顶部 🔑 配置 DeepSeek API Key 自动降级"
    except OSError as sock_err:
        if "Connection refused" in str(sock_err) or getattr(sock_err, "errno", 0) == 61:
            return False, f"Claude CLI 配置的本地代理 ({burl}) 当前未启动；请启动该本地代理，或点看板顶部 🔑 配置 DeepSeek API Key 自动降级"
    except Exception:
        pass
    try:
        cmd = [claude_bin, "-p", "--tools", "", "--no-session-persistence", "--output-format", "text"]
        if model:
            cmd.extend(["--model", model])
        if effort in ("low", "medium", "high", "max"):
            cmd.extend(["--effort", effort])
        proc = subprocess.run(
            cmd,
            input=prompt,
            env=_subproc_env(),
            text=True,
            encoding="utf-8",
            errors="replace",
            capture_output=True,
            timeout=timeout_sec,
            cwd=tempfile.gettempdir(),
        )
        out = (proc.stdout or "").strip()
        if proc.returncode == 0 and out:
            return True, out
        err = (proc.stderr or proc.stdout or f"exit={proc.returncode}").strip()
        return False, err[-400:]
    except Exception as ex:
        return False, str(ex)


def find_dsh_cli() -> str:
    cfg = load_config()
    cand = str(cfg.get("dshCli") or "").strip()
    if cand and Path(cand).is_file() and os.access(cand, os.X_OK):
        return cand
    ds_exe = str(cfg.get("dsExe") or "").strip()
    app_bundles = [
        Path(ds_exe) if ds_exe else None,
        Path("/Applications/DeepSeek Harness.app"),
        Path.home() / "Applications" / "DeepSeek Harness.app",
    ]
    for app in app_bundles:
        if app is None:
            continue
        for rel in (
            "Contents/Resources/runtime/cli/bin/dsh",
            "Contents/Resources/app/cli/bin/dsh",
            "resources/runtime/cli/bin/dsh",
        ):
            p = app / rel
            if p.is_file() and os.access(p, os.X_OK):
                return str(p)
    return _which("dsh")


def _call_dsh(prompt: str, timeout_sec: int) -> tuple[bool, str]:
    dsh_bin = find_dsh_cli()
    if not dsh_bin:
        return False, "未检测到 DeepSeek Harness 的 dsh 命令行"
    try:
        env = _subproc_env()
        key = get_deepseek_key()
        if key and not env.get("DEEPSEEK_API_KEY"):
            env["DEEPSEEK_API_KEY"] = key
        proc = subprocess.run(
            [dsh_bin, "headless", "--approval-policy", "never", "-"],
            input=prompt,
            env=env,
            text=True,
            encoding="utf-8",
            errors="replace",
            capture_output=True,
            timeout=timeout_sec,
            cwd=str(ROOT_DIR),
        )
        out = (proc.stdout or "").strip()
        if proc.returncode == 0 and out:
            return True, out
        err = (proc.stderr or proc.stdout or f"exit={proc.returncode}").strip()
        return False, err[-400:]
    except Exception as ex:
        return False, str(ex)


def _call_deepseek_api(prompt: str, gw: dict[str, Any], timeout_sec: int, model: str | None = None) -> tuple[bool, str]:
    api_key = get_deepseek_key()
    if not api_key:
        return False, "未配置 DeepSeek API Key（可在左下角「⚙️ 同步与设置」填入，或切到本机官方客户端免费使用会员）"

    base_url = str(gw.get("deepseekBaseUrl") or "https://api.deepseek.com/v1").rstrip("/")
    use_model = str(model or gw.get("deepseekModel") or "deepseek-chat")
    url = f"{base_url}/chat/completions"

    payload = json.dumps(
        {
            "model": use_model,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": 0.3,
        }
    ).encode("utf-8")

    req = urllib.request.Request(
        url,
        data=payload,
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
        obj = json.loads(raw)
        choices = obj.get("choices") or []
        if choices:
            content = (choices[0].get("message") or {}).get("content") or ""
            if content.strip():
                return True, content.strip()
        return False, f"API 返回空内容: {raw[:300]}"
    except urllib.error.HTTPError as e:
        body = ""
        try:
            body = e.read().decode("utf-8", errors="replace")[:300]
        except Exception:
            pass
        return False, f"HTTP {e.code}: {body}"
    except Exception as ex:
        return False, str(ex)


def _call_deepseek(prompt: str, gw: dict[str, Any], timeout_sec: int, model: str | None = None) -> tuple[bool, str]:
    if not model and find_dsh_cli():
        return _call_dsh(prompt, timeout_sec)
    return _call_deepseek_api(prompt, gw, timeout_sec, model=model)


def stream_codex_cli(prompt: str, timeout_sec: int, model: str | None = None, fast: bool = False, effort: str = ""):
    """调用官方 Codex CLI (`codex exec --json --ignore-user-config`) 原样透传用户所选真实模型名与思考强度（绝不静默偷换映射），收到 turn.completed 时立即返回与回收子进程。"""
    codex_bin = _which("codex")
    if not codex_bin:
        yield ("error", "未检测到官方 codex CLI")
        return
    use_model, parsed_eff = _split_model_effort(model, effort)
    eff_to_use = parsed_eff or ("low" if fast else "")
    env = _subproc_env()
    quad_codex_home = Path.home() / ".quadrant_workbench" / "auth" / "codex"
    if (quad_codex_home / "auth.json").is_file():
        env["CODEX_HOME"] = str(quad_codex_home)
        env.pop("OPENAI_BASE_URL", None)
        mc = quad_codex_home / "models_cache.json"
        if use_model and mc.is_file():
            try:
                d = json.loads(mc.read_text(encoding="utf-8"))
                rows = d.get("models") if isinstance(d, dict) else []
                valid_slugs = {str(r.get("slug") or r.get("id") or "").strip() for r in rows if isinstance(r, dict)}
                if valid_slugs and use_model not in valid_slugs:
                    avail = "、".join(
                        str(r.get("slug"))
                        for r in rows
                        if isinstance(r, dict) and str(r.get("visibility") or "list").lower() != "hide" and r.get("slug")
                    )
                    yield ("error", f"当前 OpenAI 官方账号不支持模型「{use_model}」（当前账号真实可用模型：{avail or '请刷新模型列表'}），请在模型选择器中重新选择。")
                    return
            except Exception:
                pass

    cmd = [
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
    ]
    if eff_to_use:
        cmd.extend(["-c", f'model_reasoning_effort="{eff_to_use}"'])
    if use_model:
        cmd.extend(["-m", use_model])
    cmd.append("-")

    proc = None
    got_any = False
    last_err = ""
    try:
        proc = subprocess.Popen(
            cmd,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=env,
            cwd=tempfile.gettempdir(),
            bufsize=1,
        )
        if proc.stdin is not None:
            try:
                proc.stdin.write(prompt)
                proc.stdin.close()
            except Exception:
                pass
        assert proc.stdout is not None
        for raw_line in proc.stdout:
            line = raw_line.strip()
            if not line or not line.startswith("{"):
                continue
            try:
                ev = json.loads(line)
            except Exception:
                continue
            et = ev.get("type")
            if et == "item.completed":
                item = ev.get("item") or {}
                if item.get("type") == "agent_message":
                    txt = str(item.get("text") or "")
                    if txt:
                        got_any = True
                        yield ("delta", txt)
            elif et in ("error", "turn.failed"):
                err_obj = ev.get("error") or ev.get("message") or ev
                if isinstance(err_obj, dict):
                    last_err = str(err_obj.get("message") or err_obj)
                else:
                    last_err = str(err_obj)
                if et == "turn.failed":
                    break
            elif et == "turn.completed":
                break

        # 立即终止子进程，避免 codex exec 在 turn.completed 后阻塞等待后台插件/遥测关闭 14s+
        if proc.poll() is None:
            try:
                proc.terminate()
                proc.wait(timeout=1.5)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass

        if not got_any:
            err_txt = last_err.strip()
            if not err_txt and proc.stderr is not None:
                try:
                    err_txt = (proc.stderr.read() or "").strip()
                except Exception:
                    err_txt = ""
            yield ("error", err_txt[-360:] if err_txt else "Codex 官方 CLI 未返回有效文本")
    except Exception as ex:
        yield ("error", str(ex))
    finally:
        if proc is not None and proc.poll() is None:
            try:
                proc.kill()
            except Exception:
                pass


def _call_codex_cli(prompt: str, timeout_sec: int, model: str | None = None, fast: bool = False, effort: str = "") -> tuple[bool, str]:
    chunks: list[str] = []
    for kind, payload in stream_codex_cli(prompt, timeout_sec=timeout_sec, model=model, fast=fast, effort=effort):
        if kind == "delta":
            chunks.append(payload)
        elif kind == "error" and not chunks:
            return False, payload
    out = "".join(chunks).strip()
    return (True, out) if out else (False, "Codex 官方 CLI 返回内容为空")


def _cleanup_gemini_ephemeral_sessions(ephemeral_cwd: Path) -> None:
    """Remove only session/history artifacts generated for our isolated ephemeral cwd."""
    try:
        gemini_dir = Path.home() / ".gemini"
        slugs = set()
        proj_file = gemini_dir / "projects.json"
        if proj_file.is_file():
            try:
                data = json.loads(proj_file.read_text(encoding="utf-8", errors="replace"))
                projs = data.get("projects") if isinstance(data, dict) else None
                if isinstance(projs, dict):
                    resolved = str(ephemeral_cwd.resolve())
                    raw_str = str(ephemeral_cwd)
                    for k, v in projs.items():
                        if k in (resolved, raw_str) and isinstance(v, str) and v.strip():
                            slugs.add(v.strip())
            except Exception:
                pass
        slugs.add(ephemeral_cwd.name)
        for slug in slugs:
            if not slug or "/" in slug or ".." in slug:
                continue
            for base in (gemini_dir / "tmp" / slug / "chats", gemini_dir / "history" / slug):
                if base.is_dir():
                    for item in base.iterdir():
                        try:
                            if item.is_file() or item.is_symlink():
                                item.unlink()
                            elif item.is_dir():
                                import shutil
                                shutil.rmtree(item, ignore_errors=True)
                        except OSError:
                            pass
    except Exception:
        pass


def _cleanup_agy_ephemeral_conversation(agy_bin: str, conv_id: str, env: dict[str, str]) -> None:
    """后台异步无痕清理本次调用产生的临时会话记录，绝不在本地 Antigravity 客户端堆积一堆会话。"""
    cid = (conv_id or "").strip()
    if not cid or "/" in cid or ".." in cid:
        return
    try:
        subprocess.Popen(
            [agy_bin, "conversations", "clean", "--yes", cid],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            env=env,
            start_new_session=True,
        )
    except Exception:
        pass


def _resolve_agy_effort_variant(base_or_full_model: str, effort: str) -> str:
    """当传入合并后的 Antigravity 基础模型名（如 gemini-4-neon / claude-opus-5-5）+ effort 时，精确匹配官方 agy_models_cache.json 中的真实子模型 ID。"""
    m = (base_or_full_model or "").strip()
    if not m or m == "auto":
        return ""
    try:
        cache_f = qw_common.data_dir() / "auth" / "agy_models_cache.json"
        if cache_f.is_file():
            rows = json.loads(cache_f.read_text(encoding="utf-8"))
            known = {str(r.get("id") or "").strip() for r in rows if isinstance(r, dict)}
            if m in known:
                return m
            if effort and f"{m}-{effort}" in known:
                return f"{m}-{effort}"
            for fb_eff in ("medium", "high", "low", "xhigh"):
                if f"{m}-{fb_eff}" in known:
                    return f"{m}-{fb_eff}"
    except Exception:
        pass
    return f"{m}-{effort}" if (effort and not m.endswith(f"-{effort}")) else m


def stream_agy_cli(prompt: str, timeout_sec: int, model: str | None = None, effort: str = ""):
    """调用官方 Antigravity CLI (`agy`) 通过 stdin 管道安全传输任意超长上下文并原样透传所选真实模型名逐字流式输出 (`--output-format stream-json`)，结束后自动清理临时会话。"""
    agy_bin = _which("agy")
    if not agy_bin:
        yield ("error", "未检测到官方 agy CLI")
        return
    ephemeral_cwd = Path(tempfile.gettempdir())
    raw_mod, parsed_eff = _split_model_effort(model, effort)
    use_model = _resolve_agy_effort_variant(raw_mod or "", parsed_eff)
    cmd = [
        agy_bin,
        "--output-format",
        "stream-json",
        "--mode",
        "plan",
    ]
    if use_model and use_model != "auto":
        cmd.extend(["--model", use_model])
    safe_prompt = prompt if not prompt.lstrip().startswith("/") else ("\n" + prompt.lstrip())
    env = _subproc_env()
    conv_id = ""
    got_any = False
    proc = None
    try:
        proc = subprocess.Popen(
            cmd,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=env,
            cwd=str(ephemeral_cwd),
            bufsize=1,
        )
        if proc.stdin is not None:
            try:
                proc.stdin.write(safe_prompt)
                proc.stdin.close()
            except Exception:
                pass
        assert proc.stdout is not None
        for raw_line in proc.stdout:
            line = raw_line.strip()
            if not line or not line.startswith("{"):
                continue
            try:
                ev = json.loads(line)
            except Exception:
                continue
            if ev.get("conversation_id"):
                conv_id = str(ev["conversation_id"])
            et = ev.get("event")
            if et == "step_update":
                su = ev.get("step_update") or {}
                if su.get("conversation_id") and not conv_id:
                    conv_id = str(su["conversation_id"])
                if su.get("step_type") == "agent_response":
                    td = su.get("text_delta")
                    if isinstance(td, str) and td:
                        got_any = True
                        yield ("delta", td)
            elif et == "result":
                res = ev.get("result") or {}
                if res.get("conversation_id") and not conv_id:
                    conv_id = str(res["conversation_id"])
                if res.get("status") not in (None, "SUCCESS") and not got_any:
                    err_m = str(res.get("error") or res.get("message") or res)
                    yield ("error", err_m[:320])
                    return
                if not got_any and isinstance(res.get("response"), str) and res["response"].strip():
                    got_any = True
                    yield ("delta", res["response"])
        rc = proc.wait(timeout=max(5, timeout_sec))
        if not got_any:
            err_txt = ""
            if proc.stderr is not None:
                try:
                    err_txt = (proc.stderr.read() or "").strip()
                except Exception:
                    err_txt = ""
            yield ("error", err_txt[-360:] if err_txt else f"agy CLI 未返回文本 (exit={rc})")
    except Exception as ex:
        yield ("error", str(ex))
    finally:
        if proc is not None and proc.poll() is None:
            try:
                proc.kill()
            except Exception:
                pass
        if conv_id:
            _cleanup_agy_ephemeral_conversation(agy_bin, conv_id, env)


def _call_gemini_cli(prompt: str, timeout_sec: int, model: str | None = None, bin_name: str = "gemini", effort: str = "") -> tuple[bool, str]:
    if bin_name == "agy":
        chunks: list[str] = []
        for kind, payload in stream_agy_cli(prompt, timeout_sec=timeout_sec, model=model, effort=effort):
            if kind == "delta":
                chunks.append(payload)
            elif kind == "error" and not chunks:
                return False, payload
        txt = "".join(chunks).strip()
        return (True, txt) if txt else (False, "agy CLI 返回内容为空")

    cli_bin = _which(bin_name)
    if not cli_bin:
        return False, f"未检测到 {bin_name} CLI"
    ephemeral_cwd = Path.home() / ".quadrant_workbench" / "ephemeral_gemini_cwd"
    try:
        ephemeral_cwd.mkdir(parents=True, exist_ok=True)
        os.chmod(ephemeral_cwd, 0o700)
    except OSError:
        ephemeral_cwd = Path(tempfile.gettempdir())
    try:
        cmd = [cli_bin]
        if bin_name == "gemini":
            cmd.extend(["--approval-mode", "plan", "-o", "text"])
            if model:
                cmd.extend(["-m", model])
        cmd.extend(["-p", prompt])
        proc = subprocess.run(
            cmd,
            env=_subproc_env(),
            text=True,
            encoding="utf-8",
            errors="replace",
            capture_output=True,
            timeout=timeout_sec,
            cwd=str(ephemeral_cwd),
        )
        out = (proc.stdout or "").strip()
        if proc.returncode == 0 and out:
            return True, out
        err = (proc.stderr or proc.stdout or f"exit={proc.returncode}").strip()
        return False, err[-400:]
    except Exception as ex:
        return False, str(ex)
    finally:
        if bin_name == "gemini" and ephemeral_cwd.name == "ephemeral_gemini_cwd":
            _cleanup_gemini_ephemeral_sessions(ephemeral_cwd)


def _extract_responses_sse_or_json(raw: str) -> str:
    """Parse OpenAI /v1/responses output from either plain JSON or SSE text/event-stream."""
    s = (raw or "").strip()
    if not s:
        return ""
    if s.startswith("{"):
        try:
            obj = json.loads(s)
            txt = str(obj.get("output_text") or "").strip()
            if txt:
                return txt
            parts = []
            for item in (obj.get("output") or []):
                for c in (item.get("content") or []) if isinstance(item, dict) else []:
                    if isinstance(c, dict) and c.get("text"):
                        parts.append(str(c["text"]))
            return "\n".join(parts).strip()
        except Exception:
            pass
    deltas = []
    for line in s.splitlines():
        line = line.strip()
        if not line.startswith("data:"):
            continue
        data_s = line[5:].strip()
        if not data_s or data_s == "[DONE]":
            continue
        try:
            ev = json.loads(data_s)
            et = ev.get("type")
            if et == "response.output_text.delta" and isinstance(ev.get("delta"), str):
                deltas.append(ev["delta"])
        except Exception:
            continue
    return "".join(deltas).strip()


def _call_anthropic_native(prompt: str, base_url: str, api_key: str, use_model: str, timeout_sec: int) -> tuple[bool, str]:
    base = base_url.strip().rstrip("/")
    url = f"{base}/messages" if base.endswith("/v1") else f"{base}/v1/messages"
    is_local = ("127.0.0.1" in base.lower()) or ("localhost" in base.lower())
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({})) if is_local else urllib.request.build_opener()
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
    if api_key:
        headers["x-api-key"] = api_key
        headers["Authorization"] = f"Bearer {api_key}"
    try:
        req = urllib.request.Request(url, data=payload, headers=headers, method="POST")
        with opener.open(req, timeout=timeout_sec) as resp:
            obj = json.loads(resp.read().decode("utf-8", errors="replace"))
        blocks = obj.get("content") or []
        txt = "\n".join(b.get("text", "") for b in blocks if isinstance(b, dict) and b.get("type") == "text").strip()
        return (True, txt) if txt else (False, f"Anthropic 接口返回空内容: {str(obj)[:200]}")
    except urllib.error.HTTPError as e:
        body = ""
        try:
            body = e.read().decode("utf-8", errors="replace")[:260]
        except Exception:
            pass
        return False, f"HTTP {e.code}: {body}"
    except Exception as ex:
        return False, str(ex)


def _build_anthropic_content(prompt: str, media_parts: list[dict[str, Any]] | None = None):
    imgs = [p for p in (media_parts or []) if p.get("kind") == "image" and p.get("b64")]
    if not imgs:
        return prompt
    blocks: list[dict[str, Any]] = []
    for p in imgs:
        blocks.append({
            "type": "image",
            "source": {"type": "base64", "media_type": p.get("mime") or "image/png", "data": p["b64"]},
        })
    blocks.append({"type": "text", "text": prompt})
    return blocks


def _build_gemini_parts(prompt: str, media_parts: list[dict[str, Any]] | None = None) -> list[dict[str, Any]]:
    parts: list[dict[str, Any]] = [{"text": prompt}]
    for p in (media_parts or []):
        if p.get("b64") and p.get("mime"):
            parts.append({"inline_data": {"mime_type": p["mime"], "data": p["b64"]}})
    return parts


def _build_openai_chat_content(prompt: str, media_parts: list[dict[str, Any]] | None = None):
    imgs = [p for p in (media_parts or []) if p.get("kind") == "image" and p.get("b64")]
    if not imgs:
        return prompt
    blocks: list[dict[str, Any]] = [{"type": "text", "text": prompt}]
    for p in imgs:
        mime = p.get("mime") or "image/png"
        blocks.append({"type": "image_url", "image_url": {"url": f"data:{mime};base64,{p['b64']}"}})
    return blocks


def _build_openai_responses_input(prompt: str, media_parts: list[dict[str, Any]] | None = None):
    imgs = [p for p in (media_parts or []) if p.get("kind") == "image" and p.get("b64")]
    if not imgs:
        return prompt
    blocks: list[dict[str, Any]] = [{"type": "input_text", "text": prompt}]
    for p in imgs:
        mime = p.get("mime") or "image/png"
        blocks.append({"type": "input_image", "image_url": f"data:{mime};base64,{p['b64']}"})
    return [{"role": "user", "content": blocks}]


def _stream_anthropic_native(prompt: str, base_url: str, api_key: str, use_model: str, timeout_sec: int = 180, media_parts: list[dict[str, Any]] | None = None):
    base = base_url.strip().rstrip("/")
    url = f"{base}/messages" if base.endswith("/v1") else f"{base}/v1/messages"
    is_local = ("127.0.0.1" in base.lower()) or ("localhost" in base.lower())
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({})) if is_local else urllib.request.build_opener()
    payload = json.dumps({
        "model": use_model,
        "max_tokens": 4096,
        "stream": True,
        "messages": [{"role": "user", "content": _build_anthropic_content(prompt, media_parts)}],
    }).encode("utf-8")
    headers = {
        "Content-Type": "application/json",
        "Accept": "text/event-stream",
        "User-Agent": "QuadrantWorkbench/2.0",
        "anthropic-version": "2023-06-01",
    }
    if api_key:
        headers["x-api-key"] = api_key
        headers["Authorization"] = f"Bearer {api_key}"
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
                yield ("error", "Anthropic 原生接口返回空内容")
    except urllib.error.HTTPError as e:
        body = ""
        try:
            body = e.read().decode("utf-8", errors="replace")[:260]
        except Exception:
            pass
        yield ("error", f"HTTP {e.code}: {body}")
    except Exception as ex:
        yield ("error", str(ex))


def _call_gemini_native(prompt: str, base_url: str, api_key: str, use_model: str, timeout_sec: int) -> tuple[bool, str]:
    base = base_url.strip().rstrip("/")
    clean_m = use_model[7:] if use_model.startswith("models/") else use_model
    prefix = base if (base.endswith("/v1beta") or base.endswith("/v1")) else f"{base}/v1beta"
    url = f"{prefix}/models/{clean_m}:generateContent"
    if api_key and "key=" not in url:
        url = f"{url}?key={api_key}"
    is_local = ("127.0.0.1" in base.lower()) or ("localhost" in base.lower())
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({})) if is_local else urllib.request.build_opener()
    payload = json.dumps({
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 0.4},
    }).encode("utf-8")
    headers = {"Content-Type": "application/json", "User-Agent": "QuadrantWorkbench/2.0"}
    if api_key:
        headers["x-goog-api-key"] = api_key
    try:
        req = urllib.request.Request(url, data=payload, headers=headers, method="POST")
        with opener.open(req, timeout=timeout_sec) as resp:
            obj = json.loads(resp.read().decode("utf-8", errors="replace"))
        cands = obj.get("candidates") or []
        parts = ((cands[0].get("content") or {}).get("parts") or []) if cands else []
        txt = "".join(str(p.get("text") or "") for p in parts if isinstance(p, dict)).strip()
        return (True, txt) if txt else (False, f"Gemini 原生接口返回空内容: {str(obj)[:200]}")
    except urllib.error.HTTPError as e:
        body = ""
        try:
            body = e.read().decode("utf-8", errors="replace")[:260]
        except Exception:
            pass
        return False, f"HTTP {e.code}: {body}"
    except Exception as ex:
        return False, str(ex)


def _stream_gemini_native(prompt: str, base_url: str, api_key: str, use_model: str, timeout_sec: int = 180, media_parts: list[dict[str, Any]] | None = None):
    base = base_url.strip().rstrip("/")
    clean_m = use_model[7:] if use_model.startswith("models/") else use_model
    prefix = base if (base.endswith("/v1beta") or base.endswith("/v1")) else f"{base}/v1beta"
    url = f"{prefix}/models/{clean_m}:streamGenerateContent?alt=sse"
    if api_key:
        url = f"{url}&key={api_key}"
    is_local = ("127.0.0.1" in base.lower()) or ("localhost" in base.lower())
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({})) if is_local else urllib.request.build_opener()
    payload = json.dumps({
        "contents": [{"role": "user", "parts": _build_gemini_parts(prompt, media_parts)}],
        "generationConfig": {"temperature": 0.4},
    }).encode("utf-8")
    headers = {"Content-Type": "application/json", "Accept": "text/event-stream", "User-Agent": "QuadrantWorkbench/2.0"}
    if api_key:
        headers["x-goog-api-key"] = api_key
    try:
        req = urllib.request.Request(url, data=payload, headers=headers, method="POST")
        with opener.open(req, timeout=timeout_sec) as resp:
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
                    if isinstance(ev, dict) and ev.get("error"):
                        yield ("error", str((ev["error"].get("message") if isinstance(ev["error"], dict) else ev["error"])))
                        return
                    cands = ev.get("candidates") or []
                    if cands:
                        parts = (cands[0].get("content") or {}).get("parts") or []
                        for p in parts:
                            if isinstance(p, dict) and p.get("text"):
                                got_any = True
                                yield ("delta", str(p["text"]))
                except Exception:
                    continue
            if not got_any:
                yield ("error", "Gemini 原生接口返回空内容")
    except urllib.error.HTTPError as e:
        body = ""
        try:
            body = e.read().decode("utf-8", errors="replace")[:260]
        except Exception:
            pass
        yield ("error", f"HTTP {e.code}: {body}")
    except Exception as ex:
        yield ("error", str(ex))


def _call_custom_provider(prompt: str, provider_id: str, model: str | None, timeout_sec: int, effort: str = "") -> tuple[bool, str]:
    prov = providers_store.get_provider_secret(provider_id)
    if not prov:
        return False, f"未找到自定义服务商：{provider_id}"
    base_url = str(prov.get("baseUrl") or "").strip().rstrip("/")
    api_key = str(prov.get("apiKey") or "").strip()
    clean_mod, eff = _split_model_effort(model, effort)
    use_model = str(clean_mod or ((prov.get("models") or [""])[0])).strip()
    if not base_url or not use_model:
        return False, "服务商 Base URL 或模型名为空"

    proto = str(prov.get("protocol") or "").strip().lower() or providers_store.infer_protocol(base_url, str(prov.get("name") or ""))
    if proto == "anthropic":
        return _call_anthropic_native(prompt, base_url, api_key, use_model, timeout_sec)
    if proto == "gemini":
        return _call_gemini_native(prompt, base_url, api_key, use_model, timeout_sec)

    is_local = ("127.0.0.1" in base_url.lower()) or ("localhost" in base_url.lower())
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({})) if is_local else urllib.request.build_opener()
    headers = {"Content-Type": "application/json", "User-Agent": "QuadrantWorkbench/2.0"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"

    prefer_responses = ":57321" in base_url
    chat_err = ""
    if not prefer_responses:
        url = f"{base_url}/chat/completions" if base_url.endswith("/v1") or "/v1/" in base_url else f"{base_url}/v1/chat/completions"
        payload = json.dumps({
            "model": use_model,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": 0.4,
        }).encode("utf-8")
        req = urllib.request.Request(url, data=payload, headers=headers, method="POST")
        try:
            with opener.open(req, timeout=timeout_sec) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
            obj = json.loads(raw)
            choices = obj.get("choices") or []
            if choices:
                msg_obj = choices[0].get("message") or {}
                content = (msg_obj.get("content") or "").strip()
                if content:
                    return True, content
            chat_err = f"接口返回空内容: {raw[:200]}"
        except urllib.error.HTTPError as e:
            body = ""
            try:
                body = e.read().decode("utf-8", errors="replace")[:260]
            except Exception:
                pass
            if e.code not in (400, 404, 405, 422, 501, 502):
                return False, f"HTTP {e.code}: {body}"
            chat_err = f"HTTP {e.code}: {body}"
        except Exception as ex:
            return False, str(ex)

    # OpenAI Responses API (/v1/responses — used by Codex++ :57321 and Responses-only relays)
    resp_url = f"{base_url}/responses" if base_url.endswith("/v1") or "/v1/" in base_url else f"{base_url}/v1/responses"
    req_bodies = []
    if eff:
        req_bodies.append({"model": use_model, "input": prompt, "reasoning": {"effort": eff}, "stream": True})
    req_bodies.append({"model": use_model, "input": prompt, "stream": True})
    last_http_err = ""
    for idx_b, body_dict in enumerate(req_bodies):
        req2 = urllib.request.Request(resp_url, data=json.dumps(body_dict).encode("utf-8"), headers=headers, method="POST")
        try:
            with opener.open(req2, timeout=timeout_sec) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
            out_txt = _extract_responses_sse_or_json(raw)
            if out_txt:
                return True, out_txt
            return False, chat_err or f"Responses 接口返回空内容: {raw[:200]}"
        except urllib.error.HTTPError as e:
            body = ""
            try:
                body = e.read().decode("utf-8", errors="replace")[:260]
            except Exception:
                pass
            if idx_b == 0 and len(req_bodies) > 1 and e.code in (400, 422):
                last_http_err = f"HTTP {e.code}: {body}"
                continue
            return False, f"HTTP {e.code}: {body}"
        except Exception as ex:
            return False, str(ex)
    return False, last_http_err or chat_err or "请求失败"


def stream_custom_provider(prompt: str, provider_id: str, model: str | None, timeout_sec: int = 180, media_parts: list[dict[str, Any]] | None = None, effort: str = ""):
    """Yield ('delta', text) chunks in real time from OpenAI /v1/chat/completions or /v1/responses."""
    prov = providers_store.get_provider_secret(provider_id)
    if not prov:
        yield ("error", f"未找到自定义服务商：{provider_id}")
        return
    base_url = str(prov.get("baseUrl") or "").strip().rstrip("/")
    api_key = str(prov.get("apiKey") or "").strip()
    clean_mod, eff = _split_model_effort(model, effort)
    use_model = str(clean_mod or ((prov.get("models") or [""])[0])).strip()
    if not base_url or not use_model:
        yield ("error", "服务商 Base URL 或模型名为空")
        return

    proto = str(prov.get("protocol") or "").strip().lower() or providers_store.infer_protocol(base_url, str(prov.get("name") or ""))
    if proto == "anthropic":
        yield from _stream_anthropic_native(prompt, base_url, api_key, use_model, timeout_sec, media_parts=media_parts)
        return
    if proto == "gemini":
        yield from _stream_gemini_native(prompt, base_url, api_key, use_model, timeout_sec, media_parts=media_parts)
        return

    is_local = ("127.0.0.1" in base_url.lower()) or ("localhost" in base_url.lower())
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({})) if is_local else urllib.request.build_opener()
    headers = {"Content-Type": "application/json", "Accept": "text/event-stream", "User-Agent": "QuadrantWorkbench/2.0"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"

    prefer_responses = ":57321" in base_url
    if not prefer_responses:
        chat_url = f"{base_url}/chat/completions" if base_url.endswith("/v1") or "/v1/" in base_url else f"{base_url}/v1/chat/completions"
        payload = json.dumps({
            "model": use_model,
            "messages": [{"role": "user", "content": _build_openai_chat_content(prompt, media_parts)}],
            "temperature": 0.4,
            "stream": True,
        }).encode("utf-8")
        try:
            req = urllib.request.Request(chat_url, data=payload, headers=headers, method="POST")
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
            body = ""
            try:
                body = e.read().decode("utf-8", errors="replace")[:260]
            except Exception:
                pass
            if e.code not in (400, 404, 405, 422, 501, 502):
                yield ("error", f"HTTP {e.code}: {body}")
                return
        except Exception as ex:
            yield ("error", str(ex))
            return

    # Stream OpenAI /v1/responses (Codex++ :57321 & Responses-only relays)
    resp_url = f"{base_url}/responses" if base_url.endswith("/v1") or "/v1/" in base_url else f"{base_url}/v1/responses"
    resp_input = _build_openai_responses_input(prompt, media_parts)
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
                    yield ("error", "模型返回内容为空，请检查该模型在当前网关中是否可用")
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


def stream_complete(
    prompt: str,
    engine: str | None = None,
    timeout_sec: int | None = None,
    model: str | None = None,
    fast: bool = False,
    media_parts: list[dict[str, Any]] | None = None,
    effort: str | None = None,
):
    """Unified streaming generator. Yields ('delta', chunk) or ('error', msg)."""
    gw = get_gateway_cfg()
    raw_eng = str(engine or gw.get("backgroundEngine") or "claude_cli").strip()
    tout = int(timeout_sec or gw.get("timeoutSec") or 180)
    clean_model, clean_eff = _split_model_effort(model, effort)

    if raw_eng.startswith("provider::"):
        pid = raw_eng.split("::", 1)[1]
        yield from stream_custom_provider(prompt, pid, clean_model, tout, media_parts=media_parts, effort=clean_eff)
        return

    if raw_eng.startswith("ccswitch::"):
        import cc_switch_bridge
        app_type = raw_eng.split("::", 1)[1]
        yield from cc_switch_bridge.stream_route(prompt, app_type, clean_model, tout, media_parts=media_parts, effort=clean_eff)
        return

    if raw_eng.lower() in ("agy_cli", "gemini_cli") and _which("agy"):
        yield from stream_agy_cli(prompt, tout, model=clean_model, effort=clean_eff)
        return

    if raw_eng.lower() == "codex_cli":
        yield from stream_codex_cli(prompt, tout, model=clean_model, fast=fast, effort=clean_eff)
        return

    # CLI engines (codex_cli / gemini_cli / claude_cli) & deepseek fallback
    ok, out, _ = complete(prompt, engine=raw_eng, timeout_sec=tout, model=clean_model, fast=fast, effort=clean_eff)
    if ok:
        yield ("delta", out)
    else:
        yield ("error", out)


def complete(
    prompt: str,
    engine: str | None = None,
    timeout_sec: int | None = None,
    model: str | None = None,
    fast: bool = False,
    effort: str | None = None,
) -> tuple[bool, str, str]:
    """Unified text completion entry. Returns (ok, text_or_error, used_engine)."""
    gw = get_gateway_cfg()
    raw_eng = str(engine or gw.get("backgroundEngine") or "claude_cli").strip()
    tout = int(timeout_sec or gw.get("timeoutSec") or 180)
    clean_model, clean_eff = _split_model_effort(model, effort)

    if raw_eng.startswith("provider::"):
        pid = raw_eng.split("::", 1)[1]
        ok, out = _call_custom_provider(prompt, pid, clean_model, tout, effort=clean_eff)
        return ok, out, f"{raw_eng}:{clean_model or ''}"

    if raw_eng.startswith("ccswitch::"):
        import cc_switch_bridge
        app_type = raw_eng.split("::", 1)[1]
        ok, out = cc_switch_bridge.call_route(prompt, app_type, clean_model, tout, effort=clean_eff)
        return ok, out, f"CC Switch ({app_type}):{clean_model or ''}"

    raw_lower = raw_eng.lower()
    want = raw_lower if raw_lower in ("gemini_cli", "agy_cli") else normalize_engine(raw_lower)

    if want == "auto":
        order = gw.get("fallbackOrder") or ["claude_cli", "deepseek"]
        order = list(dict.fromkeys(normalize_engine(e) for e in order))
    else:
        order = [want]

    errors = []
    for eng in order:
        if eng == "claude_cli":
            ok, out = _call_claude_cli(prompt, tout, model=clean_model, effort=clean_eff)
        elif eng == "deepseek":
            ok, out = _call_deepseek(prompt, gw, tout, model=clean_model)
        elif eng == "codex_cli":
            ok, out = _call_codex_cli(prompt, tout, model=clean_model, fast=fast, effort=clean_eff)
        elif eng == "gemini_cli":
            if _which("agy"):
                ok, out = _call_gemini_cli(prompt, tout, model=clean_model, bin_name="agy", effort=clean_eff)
            else:
                ok, out = _call_gemini_cli(prompt, tout, model=clean_model, bin_name="gemini", effort=clean_eff)
        elif eng == "agy_cli":
            ok, out = _call_gemini_cli(prompt, tout, model=clean_model, bin_name="agy", effort=clean_eff)
        else:
            ok, out = False, f"未知引擎: {eng}"
        if ok:
            return True, out, f"{eng}:{model}" if model else eng
        errors.append(f"[{eng}] {out}")

    return False, " ; ".join(errors), want


def _app_exists(cfg_val: Any, fallback_apps: tuple[str, ...]) -> bool:
    s = str(cfg_val or "").strip()
    if s and Path(s).exists():
        return True
    for name in fallback_apps:
        if (Path("/Applications") / name).exists() or (Path.home() / "Applications" / name).exists():
            return True
    return False


def status_report() -> dict[str, Any]:
    cfg = load_config()
    gw = get_gateway_cfg()
    return {
        "defaultInteractiveAi": cfg.get("defaultAi", "antigravity"),
        "backgroundEngine": gw.get("backgroundEngine"),
        "fallbackOrder": gw.get("fallbackOrder"),
        "engines": {
            "claude_cli": {"available": bool(find_claude_cli()), "path": find_claude_cli()},
            "deepseek": {
                "via": "dsh" if find_dsh_cli() else "api",
                "dshPath": find_dsh_cli(),
                "keySaved": bool(get_deepseek_key()),
                "baseUrl": gw.get("deepseekBaseUrl"),
                "model": gw.get("deepseekModel"),
            },
            "antigravity": {"available": _app_exists(cfg.get("antigravityExe"), ("Antigravity.app", "Antigravity IDE.app"))},
            "deepseek_harness": {"available": _app_exists(cfg.get("dsExe"), ("DeepSeek Harness.app",))},
            "codex_cli": {"available": bool(_which("codex"))},
        },
        "secretsFile": str(secrets_file()),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="四象限工作台统一 AI 适配层管理工具")
    sub = parser.add_subparsers(dest="cmd")

    sub.add_parser("status", help="查看所有 AI 引擎状态")

    p_set = sub.add_parser("set-bg", help="设置后台默认 AI 引擎")
    p_set.add_argument("engine", choices=["claude_cli", "deepseek", "codex_cli", "auto", "dsh", "deepseek_api"])

    p_key = sub.add_parser("set-key", help="保存 DeepSeek/OpenAI 兼容 API Key 到本机 secrets.json")
    p_key.add_argument("--base-url", default="")
    p_key.add_argument("--model", default="")

    p_test = sub.add_parser("test", help="测试指定引擎连通性")
    p_test.add_argument("--engine", default=None)

    args = parser.parse_args()
    if args.cmd == "status" or not args.cmd:
        print(json.dumps(status_report(), ensure_ascii=False, indent=2))
    elif args.cmd == "set-bg":
        cfg = load_config()
        gw = get_gateway_cfg()
        gw["backgroundEngine"] = normalize_engine(args.engine)
        cfg["aiGateway"] = gw
        save_config(cfg)
        print(json.dumps({"ok": True, "backgroundEngine": gw["backgroundEngine"]}, ensure_ascii=False))
    elif args.cmd == "set-key":
        try:
            if sys.stdin is not None and sys.stdin.isatty():
                api_key = getpass.getpass("请粘贴 API Key（输入不显示），回车确认：").strip()
            else:
                api_key = (sys.stdin.readline() if sys.stdin is not None else "").strip()
        except (EOFError, KeyboardInterrupt):
            api_key = ""
        if not api_key:
            print(json.dumps({"ok": False, "error": "未输入 API Key，未保存"}, ensure_ascii=False))
            sys.exit(1)
        path = save_secret("deepseek_api_key", api_key)
        if args.base_url or args.model:
            cfg = load_config()
            gw = get_gateway_cfg()
            if args.base_url:
                gw["deepseekBaseUrl"] = args.base_url.strip()
            if args.model:
                gw["deepseekModel"] = args.model.strip()
            cfg["aiGateway"] = gw
            save_config(cfg)
        print(json.dumps({"ok": True, "saved_to": str(path)}, ensure_ascii=False))
    elif args.cmd == "test":
        ok, out, used = complete("只回复OK两个字", engine=args.engine, timeout_sec=30)
        print(json.dumps({"ok": ok, "engine": used, "reply": out[:120]}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
