#!/usr/bin/env python3
"""
零终端无感浏览器 OAuth 官方登录器（OpenAI / Google / Anthropic）。
- 绝不弹出 Terminal 窗口、绝不让用户输入任何命令；
- 在后台静默启动官方 CLI 的 OAuth 回调服务，由官方 CLI 自动拉起唯一一个系统浏览器授权页（不重复开两个标签页）；
- Gemini 使用静默伪终端（pty.openpty）绕过非交互拦截，自动拉起 Google 浏览器 OAuth 授权；
- OpenAI 使用独立隔离的 ~/.quadrant_workbench/auth/codex 目录，彻底避免被 Codex++ 的本地 57321 网关配置干扰。
"""
from __future__ import annotations

import json
import os
import pty
import re
import select
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

QUADRANT_CODEX_HOME = Path.home() / ".quadrant_workbench" / "auth" / "codex"


def _enriched_env(extra: dict[str, str] | None = None) -> dict[str, str]:
    home = str(Path.home())
    path_parts = [
        f"{home}/.local/node-current/bin",
        f"{home}/.local/bin",
        f"{home}/.bun/bin",
        "/opt/homebrew/bin",
        "/usr/local/bin",
        "/usr/bin",
        os.environ.get("PATH", ""),
    ]
    env = os.environ.copy()
    env["PATH"] = os.pathsep.join(path_parts)
    try:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import qw_common
        qw_common.inject_macos_proxy(env)
    except Exception:
        pass
    if extra:
        env.update(extra)
    return env


def _which(name: str) -> str:
    return shutil.which(name, path=_enriched_env()["PATH"]) or ""


def _run_silent_oauth(cmd: list[str], env: dict[str, str], check_done_fn=None, timeout_sec: int = 120) -> tuple[bool, str]:
    """后台静默运行自带拉起浏览器能力的官方 OAuth 进程（不重复调用 open，避免一次弹出两个网页）。"""
    proc = subprocess.Popen(
        cmd,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
    )
    out_lines: list[str] = []
    deadline = time.time() + timeout_sec

    assert proc.stdout is not None
    fd = proc.stdout.fileno()
    os.set_blocking(fd, False)

    try:
        while time.time() < deadline:
            if check_done_fn and check_done_fn():
                time.sleep(1.0)
                if proc.poll() is None:
                    proc.terminate()
                return True, "官方浏览器授权登录成功"

            ready_r, _, _ = select.select([fd], [], [], 0.4)
            if ready_r:
                try:
                    chunk = proc.stdout.read(4096) or ""
                except Exception:
                    chunk = ""
                if chunk:
                    out_lines.append(chunk)

            rc = proc.poll()
            if rc is not None:
                try:
                    rem = proc.stdout.read() or ""
                    if rem:
                        out_lines.append(rem)
                except Exception:
                    pass
                if rc == 0 or (check_done_fn and check_done_fn()):
                    return True, "官方浏览器授权登录成功"
                err_txt = "".join(out_lines).strip()
                return False, err_txt[-260:] if err_txt else f"登录进程退出 (code={rc})"

        proc.terminate()
        return False, "等待浏览器授权超时（120秒），请重试并在弹出的浏览器页面完成确认"
    finally:
        if proc.poll() is None:
            try:
                proc.kill()
            except Exception:
                pass


def _gemini_is_logged_in(creds_f: Path, accounts_f: Path, before_mtime: float) -> bool:
    if creds_f.is_file() and creds_f.stat().st_size > 20 and creds_f.stat().st_mtime > before_mtime:
        return True
    if accounts_f.is_file():
        try:
            d = json.loads(accounts_f.read_text(encoding="utf-8"))
            if isinstance(d, dict) and str(d.get("active") or "").strip():
                return True
        except Exception:
            pass
    return False


def _run_pty_gemini_oauth(cli: str, env: dict[str, str], creds_f: Path, accounts_f: Path, before_mtime: float, timeout_sec: int = 75) -> tuple[bool, str]:
    """在带标准窗口尺寸（40x120）的不可见后台伪终端中启动 gemini，自动回车触发 localhost 回调浏览器授权。"""
    import fcntl
    import struct
    import termios

    master, slave = pty.openpty()
    try:
        fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 40, 120, 0, 0))
    except Exception:
        pass
    env = dict(env)
    env["TERM"] = "xterm-256color"
    env.pop("NO_BROWSER", None)
    env.pop("SSH_CONNECTION", None)
    env.pop("SSH_CLIENT", None)
    env.pop("SSH_TTY", None)
    proc = subprocess.Popen(
        [cli],
        stdin=slave,
        stdout=slave,
        stderr=slave,
        env=env,
        close_fds=True,
    )
    os.close(slave)
    buf = ""
    sent_auth_enter = False
    sent_confirm_enter = False
    deadline = time.time() + timeout_sec
    t0 = time.time()

    try:
        while time.time() < deadline:
            if _gemini_is_logged_in(creds_f, accounts_f, before_mtime):
                time.sleep(1.0)
                if proc.poll() is None:
                    proc.terminate()
                return True, "Google / Gemini 官方浏览器授权登录成功"

            ready_r, _, _ = select.select([master], [], [], 0.3)
            if ready_r:
                try:
                    chunk = os.read(master, 8192).decode("utf-8", errors="ignore")
                    buf += chunk
                except OSError:
                    break

            clean_buf = re.sub(r"\x1b\[[0-9;?]*[a-zA-Z]|\x1b\][^\x07]*\x07", "", buf)
            # 第 1 步确认：选择 Login with Google
            if not sent_auth_enter and ("Use Enter to select" in clean_buf or "Login with Google" in clean_buf or (time.time() - t0 > 5.0)):
                time.sleep(0.3)
                try:
                    os.write(master, b"\r")
                    sent_auth_enter = True
                    buf = ""
                except OSError:
                    pass
            # 第 2 步确认：确认 "Opening authentication page in your browser. Do you want to continue? -> 1. Yes"
            elif sent_auth_enter and not sent_confirm_enter and ("Do you want to continue" in clean_buf or "Opening authentication page" in clean_buf):
                time.sleep(0.3)
                try:
                    os.write(master, b"\r")
                    sent_confirm_enter = True
                    buf = ""
                except OSError:
                    pass

            if proc.poll() is not None:
                if _gemini_is_logged_in(creds_f, accounts_f, before_mtime):
                    return True, "Google / Gemini 官方浏览器授权登录成功"
                clean = clean_buf.strip()
                return False, clean[-240:] if clean else "Gemini 登录进程已退出"

        proc.terminate()
        return False, "等待 Google 浏览器授权超时（75秒），请重试"
    finally:
        if proc.poll() is None:
            try:
                proc.kill()
            except Exception:
                pass
        try:
            os.close(master)
        except OSError:
            pass


def _bring_workbench_to_front() -> None:
    """浏览器 OAuth 授权完成后，自动把「四象限桌面看板.app」切回前台，避免用户停在英文回调页不知所措。"""
    app_bundle = Path(__file__).resolve().parent.parent / "quadrant-app" / "四象限桌面看板.app"
    if app_bundle.exists():
        try:
            subprocess.Popen(["open", str(app_bundle)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except Exception:
            pass


def login_provider(provider: str) -> dict[str, Any]:
    p = provider.strip().lower()
    if p in ("codex", "openai", "gpt"):
        cli = _which("codex")
        if not cli:
            return {"ok": False, "provider": "codex", "message": "未检测到官方 codex CLI"}
        QUADRANT_CODEX_HOME.mkdir(parents=True, exist_ok=True)
        auth_file = QUADRANT_CODEX_HOME / "auth.json"
        before_mtime = auth_file.stat().st_mtime if auth_file.is_file() else 0.0
        env = _enriched_env({"CODEX_HOME": str(QUADRANT_CODEX_HOME)})
        env.pop("OPENAI_BASE_URL", None)
        env.pop("OPENAI_API_KEY", None)

        def _done() -> bool:
            return auth_file.is_file() and auth_file.stat().st_size > 20 and auth_file.stat().st_mtime > before_mtime

        ok, msg = _run_silent_oauth([cli, "login"], env=env, check_done_fn=_done, timeout_sec=75)
        if ok:
            _bring_workbench_to_front()
            # 仅在尚无 models_cache.json 时于后台非阻塞预热拉取模型目录，绝不阻塞登录完成反馈！
            if not (QUADRANT_CODEX_HOME / "models_cache.json").is_file():
                try:
                    subprocess.Popen(
                        [cli, "exec", "--skip-git-repo-check", "--ephemeral", "-s", "read-only", "-C", "/tmp", "ok"],
                        stdin=subprocess.DEVNULL,
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                        env=env,
                        start_new_session=True,
                    )
                except Exception:
                    pass
        return {"ok": ok, "provider": "codex", "message": msg}

    if p in ("gemini", "google", "agy", "antigravity"):
        agy_cli = _which("agy")
        if agy_cli:
            env = _enriched_env()
            env.pop("GEMINI_API_KEY", None)
            def _agy_done() -> bool:
                try:
                    st = subprocess.run([agy_cli, "login", "--status"], stdin=subprocess.DEVNULL, env=env, capture_output=True, text=True, timeout=4)
                    return st.returncode == 0
                except Exception:
                    return False
            ok, msg = _run_silent_oauth([agy_cli, "login"], env=env, check_done_fn=_agy_done, timeout_sec=90)
            if ok:
                _bring_workbench_to_front()
                # Clear model cache so next catalog build immediately fetches live Gemini 4 / Claude 5.5 models
                cache_f = Path.home() / ".quadrant_workbench" / "auth" / "agy_models_cache.json"
                if cache_f.exists():
                    try:
                        cache_f.unlink()
                    except OSError:
                        pass
            return {"ok": ok, "provider": "gemini", "message": "Google / Antigravity 官方浏览器授权登录成功" if ok else msg}

        cli = _which("gemini")
        if not cli:
            return {"ok": False, "provider": "gemini", "message": "未检测到官方 agy / gemini CLI"}
        gem_dir = Path.home() / ".gemini"
        gem_dir.mkdir(parents=True, exist_ok=True)
        settings_f = gem_dir / "settings.json"
        try:
            sd = json.loads(settings_f.read_text(encoding="utf-8")) if settings_f.is_file() else {}
            if not isinstance(sd, dict):
                sd = {}
            sec = sd.setdefault("security", {})
            auth = sec.setdefault("auth", {})
            auth["selectedType"] = "oauth-personal"
            settings_f.write_text(json.dumps(sd, ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception:
            pass
        creds_f = gem_dir / "oauth_creds.json"
        accounts_f = gem_dir / "google_accounts.json"
        before_mtime = creds_f.stat().st_mtime if creds_f.is_file() else 0.0
        env = _enriched_env()
        env.pop("GEMINI_API_KEY", None)
        ok, msg = _run_pty_gemini_oauth(cli, env, creds_f, accounts_f, before_mtime, timeout_sec=75)
        if ok:
            _bring_workbench_to_front()
        return {"ok": ok, "provider": "gemini", "message": msg}

    if p in ("claude", "anthropic"):
        cli = _which("claude")
        if not cli:
            return {"ok": False, "provider": "claude", "message": "未检测到官方 claude CLI"}
        env = _enriched_env()
        env.pop("ANTHROPIC_BASE_URL", None)
        env.pop("ANTHROPIC_API_KEY", None)
        env.pop("ANTHROPIC_AUTH_TOKEN", None)
        ok, msg = _run_silent_oauth([cli, "auth", "login"], env=env, check_done_fn=None, timeout_sec=75)
        if ok:
            _bring_workbench_to_front()
        return {"ok": ok, "provider": "claude", "message": msg}

    return {"ok": False, "provider": p, "message": f"不支持的登录渠道: {provider}"}


def main() -> None:
    if len(sys.argv) < 2:
        print(json.dumps({"ok": False, "message": "缺少 provider 参数"}, ensure_ascii=False))
        return
    res = login_provider(sys.argv[1])
    print(json.dumps(res, ensure_ascii=False))


if __name__ == "__main__":
    main()
