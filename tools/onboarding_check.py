#!/usr/bin/env python3
"""
应汐（YingXi）首次启动环境诊断、授权检测与初始化引导模块。
提供：
- 运行时与内置依赖检测（Python / sqlcipher3 / zstandard / pycryptodome / rion）
- macOS 完全磁盘访问权限（FDA）双端实时探测（微信 + QQ）
- 微信 & QQ 客户端、密钥授权与已同步会话状态检测
- AI 模型渠道连通性检测（官方 CLI / API / 本地网关）
- Obsidian 客户端与知识库骨架检测/一键初始化
"""
from __future__ import annotations

import datetime as dt
import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
import qw_common  # noqa: E402


def _state_file() -> Path:
    p = qw_common.vault_root() / ".data" / "onboarding_state.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


def _load_state() -> dict[str, Any]:
    fp = _state_file()
    if fp.is_file():
        try:
            d = json.loads(fp.read_text(encoding="utf-8"))
            if isinstance(d, dict):
                return d
        except Exception:
            pass
    return {}


def _save_state(data: dict[str, Any]) -> None:
    fp = _state_file()
    fp.parent.mkdir(parents=True, exist_ok=True)
    fp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def _can_read_dir(path: Path) -> tuple[bool, bool]:
    """Return (exists, readable)."""
    try:
        if not path.exists():
            return (False, False)
        list(path.iterdir())
        return (True, True)
    except PermissionError:
        return (True, False)
    except OSError:
        return (path.exists(), False)


def _is_proc_running(name: str) -> bool:
    try:
        r = subprocess.run(["pgrep", "-x", name], capture_output=True, timeout=2)
        return r.returncode == 0
    except Exception:
        return False


def _find_rion_dir() -> Path | None:
    candidates = []
    env_dir = os.environ.get("RION_WECHAT_RUNTIME_DIR", "").strip()
    if env_dir:
        candidates.append(Path(env_dir))
    # Bundled inside 应汐.app/Contents/Resources/rion
    here = Path(__file__).resolve().parent
    candidates.append(here.parent / "rion")
    candidates.append(Path.home() / ".local" / "share" / "rion-wechat-cli")
    for c in candidates:
        if (c / "rion_wechat_reader.py").is_file():
            return c
    return None


def _count_archived_chats() -> tuple[int, int]:
    """Return (wx_count, qq_count) from latest archive dir."""
    wx_cnt, qq_cnt = 0, 0
    try:
        roots = qw_common.export_roots()
        latest_dir = None
        for rt in roots:
            if not rt.is_dir():
                continue
            dirs = sorted([d for d in rt.iterdir() if d.is_dir() and d.name.startswith("聊天记录")], reverse=True)
            if dirs:
                latest_dir = dirs[0]
                break
        if latest_dir:
            # 优先读取 _index.json（最准确），否则统计 单聊/群聊 与 QQ单聊/QQ群聊 子目录
            idx_file = latest_dir / "_index.json"
            if idx_file.is_file():
                try:
                    idx_data = json.loads(idx_file.read_text(encoding="utf-8"))
                    sessions = idx_data.get("sessions") if isinstance(idx_data, dict) else (idx_data if isinstance(idx_data, list) else [])
                    for s in sessions:
                        if not isinstance(s, dict):
                            continue
                        nm = str(s.get("name") or s.get("title") or "")
                        plat = str(s.get("platform") or "").lower()
                        if plat == "qq" or nm.startswith("[QQ]"):
                            qq_cnt += 1
                        else:
                            wx_cnt += 1
                except Exception:
                    pass
            if wx_cnt == 0 and qq_cnt == 0:
                for sub in ("单聊", "群聊"):
                    sd = latest_dir / sub
                    if sd.is_dir():
                        wx_cnt += sum(1 for f in sd.iterdir() if f.is_file() and not f.name.startswith("."))
                for sub in ("QQ单聊", "QQ群聊"):
                    sd = latest_dir / sub
                    if sd.is_dir():
                        qq_cnt += sum(1 for f in sd.iterdir() if f.is_file() and not f.name.startswith("."))
    except Exception:
        pass
    return (wx_cnt, qq_cnt)


def _check_models_quick() -> dict[str, Any]:
    usable = 0
    oauth_cnt = 0
    api_cnt = 0
    gw_cnt = 0
    clis = []
    try:
        import model_registry
        cat = model_registry.build_catalog()
        inlines = cat.get("inlineModels") or []
        usable = len(inlines)
        for m in inlines:
            prov = str(m.get("provider") or "")
            eng = str(m.get("engine") or "")
            if eng.endswith("_cli") or "官方" in prov:
                oauth_cnt += 1
            elif "网关" in prov or "Switch" in prov or "Codex++" in prov:
                gw_cnt += 1
            else:
                api_cnt += 1
        for c in (cat.get("officialAccounts") or []):
            clis.append({
                "id": c.get("id") or "",
                "name": c.get("name") or "",
                "installed": bool(c.get("installed")),
                "loggedIn": bool(c.get("ready")),
                "version": c.get("cliVersion") or "",
                "modelCount": int(c.get("modelCount") or 0),
                "status": c.get("status") or "",
            })
    except Exception:
        pass
    return {
        "ready": usable > 0,
        "usableCount": usable,
        "oauthReadyCount": oauth_cnt,
        "apiReadyCount": api_cnt,
        "gatewayReadyCount": gw_cnt,
        "clis": clis,
    }


def get_onboarding_status() -> dict[str, Any]:
    home = Path.home()
    rion_dir = _find_rion_dir()
    rion_cfg_path = Path(os.environ.get("RION_WECHAT_READER_CONFIG", str(home / ".config" / "rion-wechat-reader" / "config.json")))
    wx_key_ok = False
    if rion_cfg_path.is_file():
        try:
            rcfg = json.loads(rion_cfg_path.read_text(encoding="utf-8"))
            if isinstance(rcfg, dict) and (
                rcfg.get("keys_file") or rcfg.get("session_db") or rcfg.get("message_dbs")
                or rcfg.get("keys") or rcfg.get("key") or rcfg.get("db_key") or rcfg.get("accounts")
            ):
                wx_key_ok = True
        except Exception:
            pass

    qq_dir = qw_common.private_dir("qq", "QuadrantQQSync", ("qq_keys.json",))
    qq_key_ok = False
    for kname in ("qq_dbkey.json", "qq_keys.json"):
        qp = qq_dir / kname
        if qp.is_file():
            try:
                qcfg = json.loads(qp.read_text(encoding="utf-8"))
                if isinstance(qcfg, dict) and len(qcfg) > 0:
                    qq_key_ok = True
                    break
            except Exception:
                pass

    wx_db_dir = home / "Library" / "Containers" / "com.tencent.xinWeChat" / "Data" / "Documents" / "xwechat_files"
    qq_db_dir = home / "Library" / "Containers" / "com.tencent.qq" / "Data" / "Library" / "Application Support" / "QQ"
    wx_exists, wx_readable = _can_read_dir(wx_db_dir)
    qq_exists, qq_readable = _can_read_dir(qq_db_dir)

    # Fallback TCC probe if neither WeChat nor QQ has created its container yet
    tcc_probe_ok = False
    if not wx_exists and not qq_exists:
        _, tcc_probe_ok = _can_read_dir(home / "Library" / "Messages")
    fda_granted = (wx_readable if wx_exists else True) and (qq_readable if qq_exists else True) and (wx_readable or qq_readable or tcc_probe_ok)

    wx_app = Path("/Applications/WeChat.app").exists()
    qq_app = Path("/Applications/QQ.app").exists()
    obs_app = Path("/Applications/Obsidian.app").exists()
    wx_running = _is_proc_running("WeChat")
    qq_running = _is_proc_running("QQ")

    wx_cnt, qq_cnt = _count_archived_chats()
    models = _check_models_quick()

    vroot = qw_common.vault_root()
    todo_md = vroot / "00_总控台" / "四象限待办.md"
    vault_ready = todo_md.is_file()

    sqlcipher_ok = importlib.util.find_spec("sqlcipher3") is not None
    zstd_ok = importlib.util.find_spec("zstandard") is not None
    crypto_ok = importlib.util.find_spec("Crypto") is not None
    # Also check rion venv if current python doesn't have sqlcipher3
    if not sqlcipher_ok and rion_dir and (rion_dir / "venv" / "bin" / "python").is_file():
        sqlcipher_ok = True
        zstd_ok = True

    wx_ready = bool(wx_app and (wx_readable or wx_cnt > 0) and (wx_key_ok or wx_cnt > 0))
    qq_ready = bool(qq_app and (qq_readable or qq_cnt > 0) and (qq_key_ok or qq_running or qq_cnt > 0))

    st = _load_state()
    # Existing seasoned users who already have vault + chats + models shouldn't be blocked on upgrade
    auto_completed = bool(vault_ready and models["ready"] and (wx_cnt > 0 or qq_cnt > 0))
    completed = bool(st.get("completed")) if "completed" in st else auto_completed

    return {
        "ok": True,
        "brand": {
            "name": "应汐",
            "subtitle": "个人记忆与 AI 助理",
            "enName": "YingXi",
            "version": "2.1.0",
        },
        "completed": completed,
        "completedAt": st.get("completedAt") or "",
        "allRequiredReady": bool(fda_granted and wx_ready and qq_ready and models["ready"] and vault_ready),
        "runtime": {
            "pythonVersion": sys.version.split()[0],
            "pythonExe": sys.executable,
            "bundled": os.environ.get("YINGXI_BUNDLED") == "1",
            "sqlcipherOk": sqlcipher_ok,
            "zstdOk": zstd_ok,
            "cryptoOk": crypto_ok,
            "rionPresent": rion_dir is not None,
            "rionDir": str(rion_dir) if rion_dir else "",
        },
        "fda": {
            "granted": fda_granted,
            "wechatDirExists": wx_exists,
            "wechatReadable": wx_readable,
            "qqDirExists": qq_exists,
            "qqReadable": qq_readable,
        },
        "wechat": {
            "appInstalled": wx_app,
            "running": wx_running,
            "rionPresent": rion_dir is not None,
            "keyConfigured": wx_key_ok,
            "syncedChats": wx_cnt,
            "ready": wx_ready,
        },
        "qq": {
            "appInstalled": qq_app,
            "running": qq_running,
            "keyCached": qq_key_ok,
            "syncedChats": qq_cnt,
            "ready": qq_ready,
        },
        "models": models,
        "obsidian": {
            "appInstalled": obs_app,
            "vaultPath": str(vroot),
            "vaultName": vroot.name,
            "vaultReady": vault_ready,
        },
    }


def complete_onboarding(completed: bool = True) -> dict[str, Any]:
    st = _load_state()
    st["completed"] = bool(completed)
    st["completedAt"] = dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S") if completed else ""
    _save_state(st)
    return {"ok": True, "completed": st["completed"], "completedAt": st["completedAt"]}


def _register_vault_in_obsidian(vroot: Path, restart_if_running: bool = True) -> dict[str, Any]:
    """将知识库安全登记到 Obsidian 的 obsidian.json 仓库列表中。
    若 Obsidian 正在运行且该库尚未登记，先温和退出 Obsidian 再写入并重新打开，防止被内存旧列表覆盖。
    """
    try:
        (vroot / ".obsidian").mkdir(parents=True, exist_ok=True)
        obs_cfg = Path.home() / "Library" / "Application Support" / "obsidian" / "obsidian.json"
        if not obs_cfg.parent.is_dir():
            return {"registered": False, "restartedObsidian": False}
        data: dict[str, Any] = {"vaults": {}}
        if obs_cfg.is_file():
            try:
                loaded = json.loads(obs_cfg.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    data = loaded
            except Exception:
                pass
        vaults = data.setdefault("vaults", {})
        if not isinstance(vaults, dict):
            vaults = {}
            data["vaults"] = vaults
        norm_target = str(vroot.resolve())
        for info in vaults.values():
            if isinstance(info, dict) and str(Path(str(info.get("path") or "")).expanduser()) == norm_target:
                return {"registered": True, "restartedObsidian": False}

        was_running = _is_proc_running("Obsidian")
        if was_running and restart_if_running:
            try:
                subprocess.run(["osascript", "-e", 'tell application "Obsidian" to quit'], capture_output=True, timeout=5)
                import time as _t
                for _ in range(15):
                    if not _is_proc_running("Obsidian"):
                        break
                    _t.sleep(0.2)
            except Exception:
                pass
            # Obsidian 退出后重新读一遍最新的 obsidian.json，避免丢失刚做的改动
            if obs_cfg.is_file():
                try:
                    loaded2 = json.loads(obs_cfg.read_text(encoding="utf-8"))
                    if isinstance(loaded2, dict):
                        data = loaded2
                        vaults = data.setdefault("vaults", {})
                except Exception:
                    pass

        import hashlib, time
        vid = hashlib.md5(norm_target.encode("utf-8")).hexdigest()[:16]
        vaults[vid] = {"path": norm_target, "ts": int(time.time() * 1000)}
        obs_cfg.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

        if was_running and restart_if_running:
            try:
                import urllib.parse
                v_uri = "obsidian://open?vault=" + urllib.parse.quote(vroot.name)
                subprocess.Popen(["open", v_uri])
            except Exception:
                pass
            return {"registered": True, "restartedObsidian": True}
        return {"registered": True, "restartedObsidian": False}
    except Exception:
        return {"registered": False, "restartedObsidian": False}


def reconcile_vault_topics(vroot: Path | None = None) -> int:
    """自动迁移旧 99_系统与模板/产物/topic_* 至 02_专题库/AI项目/<可读项目名>/，并将知识库中已有但未登记在 chat_threads.json 的话题认领回前台 AI 助手。"""
    root = vroot or qw_common.vault_root()
    try:
        import agent_runtime
        agent_runtime.migrate_legacy_artifacts_to_ai_projects()
    except Exception:
        pass
    art_root = root / "02_专题库" / "AI项目"
    if not art_root.is_dir():
        return 0
    ct_path = root / ".data" / "chat_threads.json"
    ct_path.parent.mkdir(parents=True, exist_ok=True)
    ct: dict[str, Any] = {}
    if ct_path.is_file():
        try:
            loaded = json.loads(ct_path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                ct = loaded
        except Exception:
            ct = {}
    meta_list = ct.get("__topicsMeta")
    if not isinstance(meta_list, list):
        meta_list = []
        ct["__topicsMeta"] = meta_list
    known_ids = {str(m.get("id") or "") for m in meta_list if isinstance(m, dict)}

    restored = 0
    for tdir in sorted(art_root.iterdir(), key=lambda p: p.name, reverse=True):
        if not tdir.is_dir() or tdir.name.startswith("."):
            continue
        tid = ""
        best_title = ""
        tm = tdir / ".topic_meta.json"
        if tm.is_file():
            try:
                td = json.loads(tm.read_text(encoding="utf-8"))
                tid = str(td.get("topicId") or "").strip()
                best_title = str(td.get("title") or "").strip()
            except Exception:
                pass
        best_updated = ""
        art_titles = []
        for sub in sorted(tdir.iterdir()):
            mf = sub / "meta.json"
            if not sub.is_dir() or not mf.is_file():
                continue
            try:
                m = json.loads(mf.read_text(encoding="utf-8"))
                if not tid and m.get("topicId"):
                    tid = str(m["topicId"]).strip()
                t = str(m.get("title") or "").strip()
                k = str(m.get("kind") or "")
                u = str(m.get("updated") or "")
                if t:
                    art_titles.append(t)
                    if k == "miniapp" or not best_title:
                        best_title = t
                if u > best_updated:
                    best_updated = u
            except Exception:
                continue
        if not tid:
            tid = tdir.name if tdir.name.startswith("topic_") else ""
        if not tid or not tid.startswith("topic_") or tid in known_ids or not art_titles:
            continue
        short_time = best_updated[11:16] if len(best_updated) >= 16 else dt.datetime.now().strftime("%H:%M")
        meta_list.append({
            "id": tid,
            "title": best_title or tdir.name,
            "updated": short_time,
        })
        if tid not in ct or not isinstance(ct.get(tid), list) or not ct[tid]:
            ct[tid] = [{
                "role": "assistant",
                "text": f"已从知识库 02_专题库/AI项目/{tdir.name} 自动恢复本话题产物（{'、'.join(art_titles)}），可点击顶部「产物」按钮直接预览或继续迭代。",
                "time": short_time,
            }]
        known_ids.add(tid)
        restored += 1

    if restored > 0:
        ct_path.write_text(json.dumps(ct, ensure_ascii=False, indent=2), encoding="utf-8")
    return restored


def _update_config_vault(vroot: Path) -> None:
    cfg_path = qw_common.CONFIG_FILE
    cfg: dict[str, Any] = {}
    if cfg_path.is_file():
        try:
            loaded = json.loads(cfg_path.read_text(encoding="utf-8-sig"))
            if isinstance(loaded, dict):
                cfg = loaded
        except Exception:
            pass
    vstr = str(vroot.resolve())
    cfg["vaultName"] = vroot.name
    cfg["vaultRoot"] = vstr
    cfg["aiWorkdir"] = vstr
    cfg["hubAgents"] = f"{vstr}/00_总控台/AGENTS.md"
    cfg["relationAgents"] = f"{vstr}/01_关系库/AGENTS.md"
    cfg_path.parent.mkdir(parents=True, exist_ok=True)
    cfg_path.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
    os.environ["QUADRANT_VAULT_ROOT"] = vstr


def init_vault_skeleton(target_path: str = "") -> dict[str, Any]:
    vroot = Path(target_path).expanduser().resolve() if target_path.strip() else qw_common.vault_root()
    try:
        (vroot / ".obsidian").mkdir(parents=True, exist_ok=True)
        (vroot / "00_总控台").mkdir(parents=True, exist_ok=True)
        (vroot / "01_关系库" / "人物").mkdir(parents=True, exist_ok=True)
        (vroot / "02_专题库" / "群聊档案").mkdir(parents=True, exist_ok=True)
        (vroot / "02_专题库" / "每日简报").mkdir(parents=True, exist_ok=True)
        (vroot / "04_灵感与知识").mkdir(parents=True, exist_ok=True)
        (vroot / ".data").mkdir(parents=True, exist_ok=True)

        todo_md = vroot / "00_总控台" / "四象限待办.md"
        if not todo_md.is_file():
            todo_md.write_text(
                "# 四象限待办\n\n"
                "> 应汐（YingXi）与 Obsidian 双向同步真源。\n\n"
                "## 重要紧急\n\n"
                "## 重要不紧急\n"
                "- [ ] 完成应汐首次体验：试试长按卡片拖入右侧 AI 副驾驶并输入 @ 全域引用\n\n"
                "## 紧急不重要\n\n"
                "## 不重要不紧急\n\n"
                "## 灵感池\n"
                "- [ ] 在 AI 助理里试着说「帮我做一个番茄钟小程序」体验内置工坊\n",
                encoding="utf-8",
            )
        _register_vault_in_obsidian(vroot, restart_if_running=True)
        reconcile_vault_topics(vroot)
        return {"ok": True, "vaultPath": str(vroot), "vaultName": vroot.name}
    except Exception as ex:
        return {"ok": False, "error": f"初始化知识库失败：{ex}"}


def pick_vault_folder() -> dict[str, Any]:
    """弹出 macOS 原生目录选择器，允许用户自由选择或新建知识库路径。"""
    try:
        proc = subprocess.run(
            ["osascript", "-e", 'POSIX path of (choose folder with prompt "请选择「应汐记忆库」所在文件夹（也可在弹窗左下角新建文件夹）")'],
            capture_output=True,
            text=True,
            timeout=120,
        )
        if proc.returncode != 0:
            return {"ok": False, "cancelled": True}
        chosen = (proc.stdout or "").strip().rstrip("/")
        if not chosen:
            return {"ok": False, "cancelled": True}
        vroot = Path(chosen).expanduser().resolve()
        res = init_vault_skeleton(str(vroot))
        if not res.get("ok"):
            return res
        _update_config_vault(vroot)
        return {"ok": True, "vaultPath": str(vroot), "vaultName": vroot.name}
    except Exception as ex:
        return {"ok": False, "error": f"选择目录失败：{ex}"}


def open_fda_settings() -> dict[str, Any]:
    try:
        subprocess.Popen(["open", "x-apple.systempreferences:com.apple.preference.security?Privacy_AllFiles"])
        return {"ok": True}
    except Exception as ex:
        return {"ok": False, "error": str(ex)}


def _rion_python_exe(rion_dir: Path) -> str:
    venv_py = rion_dir / "venv" / "bin" / "python"
    if os.environ.get("YINGXI_BUNDLED") != "1" and venv_py.is_file():
        return str(venv_py)
    return sys.executable


def _find_wechat_db_storage() -> Path | None:
    """自动定位本机微信 4.x 的活跃账号 db_storage 目录。"""
    base = Path.home() / "Library" / "Containers" / "com.tencent.xinWeChat" / "Data" / "Documents" / "xwechat_files"
    if not base.is_dir():
        return None
    best: tuple[float, Path] | None = None
    try:
        for acct in base.iterdir():
            if not acct.is_dir():
                continue
            ds = acct / "db_storage"
            if not ds.is_dir():
                continue
            mt = 0.0
            for probe in (ds / "session" / "session.db", ds / "message" / "message_0.db", ds / "contact" / "contact.db"):
                if probe.is_file():
                    try:
                        mt = max(mt, probe.stat().st_mtime)
                    except OSError:
                        pass
            if mt == 0.0:
                try:
                    mt = ds.stat().st_mtime
                except OSError:
                    mt = 1.0
            if best is None or mt > best[0]:
                best = (mt, ds)
    except OSError:
        return None
    return best[1] if best else None


def _discover_third_party_wechat_keys() -> list[Path]:
    """自动扫描本机常见第三方微信取钥工具（WorkBuddy / WeFlow / wechat-decrypt / ChatLab 等）已提取出的密钥文件。"""
    home = Path.home()
    candidates: list[Path] = []
    seen: set[str] = set()

    def _add(p: Path) -> None:
        try:
            if p.is_file() and p.stat().st_size < 2_000_000:
                rp = str(p.resolve())
                if rp not in seen:
                    seen.add(rp)
                    candidates.append(p)
        except OSError:
            pass

    # 常见第三方工具固定目录（含 WorkBuddy / WeFlow / wechat-decrypt 等）
    search_dirs = [
        home / ".workbuddy",
        home / "Library" / "Application Support" / "WorkBuddy",
        home / "Library" / "Application Support" / "workbuddy",
        home / "Library" / "Application Support" / "WeFlow",
        home / ".weflow",
        home / ".config" / "weflow",
        home / ".config" / "wechat-decrypt",
        home / ".config" / "wechat-cli",
        home / ".wechat-decrypt",
        home / "Documents",
        home / "Downloads",
    ]
    key_filenames = ("all_keys.json", "wechat-passphrase.json", "db_keys.json", "wx_keys.json", "wechat_keys.json", "keys.json")
    for sd in search_dirs:
        if not sd.is_dir():
            continue
        for fn in key_filenames:
            _add(sd / fn)
        # 仅向下一层扫描子目录，避免深扫耗时
        try:
            for sub in sd.iterdir():
                if not sub.is_dir() or sub.name.startswith("."):
                    continue
                for fn in key_filenames:
                    _add(sub / fn)
        except OSError:
            pass
    return candidates


def _normalize_key_material_to_file(raw_text: str, file_path: str, tmp_dir: Path) -> tuple[Path | None, str]:
    """
    把用户提供的任意格式微信密钥材料（文件 / 粘贴的 64 位十六进制密钥 / 各种工具导出的 JSON）
    归一化为 rion_wechat_access.py 可直接导入并验证的 JSON 材料文件。
    """
    import re as _re
    if file_path:
        fp = Path(file_path).expanduser()
        if not fp.is_file():
            return (None, f"未找到指定的密钥文件：{file_path}")
        try:
            raw_content = fp.read_text(encoding="utf-8", errors="ignore").strip()
        except Exception as ex:
            return (None, f"读取密钥文件失败：{ex}")
    else:
        raw_content = str(raw_text or "").strip()

    if not raw_content:
        return (None, "请先选择密钥文件或粘贴 64 位十六进制密钥 / JSON 内容")

    # 1. 纯 64 位十六进制密钥（含 x'...' / 0x... / 带换行空格）
    m_hex = _re.fullmatch(r"(?:[xX]'|0[xX])?([0-9a-fA-F]{64})'?", raw_content.replace(" ", "").replace("\n", ""))
    if m_hex:
        out_f = tmp_dir / "wechat-passphrase.json"
        out_f.write_text(json.dumps({"passphrase": m_hex.group(1).lower()}, ensure_ascii=False), encoding="utf-8")
        return (out_f, "")

    # 2. 尝试解析 JSON（兼容 all_keys.json / salt_keys / WorkBuddy / WeFlow 单键格式）
    try:
        parsed = json.loads(raw_content)
    except Exception:
        # 兜底：从粘贴的文本（如终端输出日志）里提取 64 位十六进制密钥
        m_any = _re.search(r"\b([0-9a-fA-F]{64})\b", raw_content)
        if m_any:
            out_f = tmp_dir / "wechat-passphrase.json"
            out_f.write_text(json.dumps({"passphrase": m_any.group(1).lower()}, ensure_ascii=False), encoding="utf-8")
            return (out_f, "")
        return (None, "无法识别该密钥格式：请提供 64 位十六进制微信密钥，或标准 JSON 密钥文件（如 all_keys.json / keys.json）")

    if isinstance(parsed, dict):
        # 兼容常见单键字段名（key / raw_key / db_key / enc_key / master_key / secret）
        single_val = None
        for fk in ("passphrase", "key", "raw_key", "db_key", "enc_key", "master_key", "wechat_key", "hex_key"):
            v = parsed.get(fk)
            if isinstance(v, str):
                cleaned = _re.sub(r"^(?:[xX]'|0[xX])|'$", "", v.strip())
                if _re.fullmatch(r"[0-9a-fA-F]{64}", cleaned):
                    single_val = cleaned.lower()
                    break
        if single_val and not parsed.get("salt_keys") and not any(str(k).endswith(".db") for k in parsed.keys()):
            out_f = tmp_dir / "wechat-passphrase.json"
            out_f.write_text(json.dumps({"passphrase": single_val}, ensure_ascii=False), encoding="utf-8")
            return (out_f, "")

        # 如果是 WorkBuddy/WeFlow 等嵌套结构（如 {"wechat": {"key": "..."}} 或 {"data": {...}}），尝试拆一层
        for nest_k in ("data", "wechat", "account", "config"):
            sub = parsed.get(nest_k)
            if isinstance(sub, dict):
                for fk in ("passphrase", "key", "raw_key", "db_key", "enc_key"):
                    v = sub.get(fk)
                    if isinstance(v, str) and _re.fullmatch(r"[0-9a-fA-F]{64}", v.strip()):
                        out_f = tmp_dir / "wechat-passphrase.json"
                        out_f.write_text(json.dumps({"passphrase": v.strip().lower()}, ensure_ascii=False), encoding="utf-8")
                        return (out_f, "")

        # 其余标准多库映射（all_keys.json / salt_keys）直接原样透传给 rion_wechat_access.py
        if file_path:
            return (Path(file_path).expanduser(), "")
        out_f = tmp_dir / "all_keys.json"
        out_f.write_text(json.dumps(parsed, ensure_ascii=False), encoding="utf-8")
        return (out_f, "")

    return (None, "JSON 内容必须为对象格式，或直接粘贴 64 位十六进制密钥字符串")


def import_wechat_key_material(raw_text: str = "", file_path: str = "", pick_file: bool = False) -> dict[str, Any]:
    """导入用户已通过 WorkBuddy / WeFlow / 其他工具提取出的微信密钥文件或 64 位密钥，自动按库派生校验并永久写入只读配置。"""
    rion_dir = _find_rion_dir()
    if not rion_dir or not (rion_dir / "rion_wechat_access.py").is_file():
        return {"ok": False, "error": "未找到内置微信只读组件 rion_wechat_access.py"}

    chosen_path = str(file_path or "").strip()
    if pick_file and not chosen_path:
        try:
            proc = subprocess.run(
                ["osascript", "-e", 'POSIX path of (choose file with prompt "请选择已提取的微信密钥文件（如 all_keys.json / keys.json / wechat-passphrase.json）")'],
                capture_output=True,
                text=True,
                timeout=120,
            )
            if proc.returncode != 0:
                return {"ok": False, "cancelled": True, "error": "已取消选择文件"}
            chosen_path = (proc.stdout or "").strip()
        except Exception as ex:
            return {"ok": False, "error": f"打开文件选择器失败：{ex}"}

    db_root = _find_wechat_db_storage()
    if not db_root:
        return {"ok": False, "error": "未检测到本机微信 4.x 数据库目录（请先确认已授权「完全磁盘访问权限」并登录微信桌面端）"}

    py_exe = _rion_python_exe(rion_dir)
    script = str(rion_dir / "rion_wechat_access.py")
    cfg_path = Path(os.environ.get("RION_WECHAT_READER_CONFIG", str(Path.home() / ".config" / "rion-wechat-reader" / "config.json")))

    import tempfile as _tf
    with _tf.TemporaryDirectory(prefix="yingxi-wx-key-") as td:
        src_file, err = _normalize_key_material_to_file(raw_text, chosen_path, Path(td))
        if err or not src_file:
            return {"ok": False, "error": err or "密钥材料解析失败"}

        # 若旧 config.json 存在但已损坏/未生效，先备份移开以免 onboard 拒绝写入
        backup_path: Path | None = None
        if cfg_path.is_file():
            try:
                chk = subprocess.run([py_exe, script, "status"], capture_output=True, text=True, timeout=10)
                chk_d = json.loads((chk.stdout or "").strip()) if (chk.stdout or "").strip().startswith("{") else {}
                if not ((chk_d.get("data") or {}).get("live_database_read_ok")):
                    backup_path = cfg_path.with_suffix(".json.bak")
                    cfg_path.replace(backup_path)
            except Exception:
                pass

        try:
            proc = subprocess.run(
                [py_exe, script, "onboard", "--source", str(src_file), "--database-root", str(db_root), "--apply"],
                capture_output=True,
                text=True,
                timeout=30,
            )
            raw_out = (proc.stdout or "").strip()
            data = json.loads(raw_out) if raw_out.startswith("{") else {}
            inner = data.get("data") if isinstance(data.get("data"), dict) else data
            live_ok = bool(inner.get("live_database_read_ok") or inner.get("configured") or inner.get("state") == "ready")
            if live_ok:
                counts = inner.get("counts") if isinstance(inner.get("counts"), dict) else {}
                db_cnt = counts.get("configured_message_databases") or counts.get("matched_database_count") or ""
                return {
                    "ok": True,
                    "liveOk": True,
                    "message": f"微信密钥校验通过并已永久写入本机只读配置{f'（已解密验证 {db_cnt} 个消息库）' if db_cnt else ''}！现在可以开始同步微信记录了。",
                }
            # 失败时恢复旧配置备份
            if backup_path and backup_path.is_file() and not cfg_path.is_file():
                backup_path.replace(cfg_path)
            err_detail = (
                (data.get("error") if isinstance(data.get("error"), str) else "")
                or ((data.get("error") or {}).get("message") if isinstance(data.get("error"), dict) else "")
                or ("；".join(inner.get("next_actions") or []) if isinstance(inner, dict) else "")
                or (proc.stderr or "").strip()[:160]
                or "密钥与当前登录的微信数据库不匹配（可能是旧版本/另一账号的密钥）"
            )
            return {"ok": False, "liveOk": False, "error": f"校验未通过：{err_detail}"}
        except Exception as ex:
            if backup_path and backup_path.is_file() and not cfg_path.is_file():
                backup_path.replace(cfg_path)
            return {"ok": False, "error": f"导入微信密钥失败：{ex}"}


def launch_wechat_auth_terminal() -> dict[str, Any]:
    """静默校验微信只读授权；若尚未配置，自动探测本机第三方工具（WorkBuddy/WeFlow 等）已提取的密钥并尝试一键无感导入，绝不弹出终端代码框。"""
    rion_dir = _find_rion_dir()
    if not rion_dir or not (rion_dir / "rion_wechat_access.py").is_file():
        return {"ok": False, "error": "未找到内置微信只读检测组件 rion_wechat_access.py"}
    py_exe = _rion_python_exe(rion_dir)
    script = str(rion_dir / "rion_wechat_access.py")
    try:
        proc = subprocess.run([py_exe, script, "status"], capture_output=True, text=True, timeout=15)
        raw = (proc.stdout or "").strip()
        data = json.loads(raw) if raw.startswith("{") else {}
        inner = data.get("data") if isinstance(data.get("data"), dict) else {}
        live_ok = bool(inner.get("live_database_read_ok"))
        env_info = inner.get("environment") if isinstance(inner.get("environment"), dict) else {}
        counts = inner.get("counts") if isinstance(inner.get("counts"), dict) else {}
        wx_ver = env_info.get("wechat_version") or "4.x"
        db_cnt = counts.get("configured_message_databases") or 0
        next_acts = inner.get("next_actions") if isinstance(inner.get("next_actions"), list) else []
        if live_ok:
            return {
                "ok": True,
                "liveOk": True,
                "message": f"微信 {wx_ver} 本地只读授权已就绪（已识别 {db_cnt} 个消息库，无需弹出终端）",
                "nextActions": next_acts,
            }

        # 尚未配置时，先自动扫描本机第三方工具（WorkBuddy / WeFlow / wechat-decrypt 等）已提取的密钥并尝试无感导入！
        discovered = _discover_third_party_wechat_keys()
        for cand_fp in discovered[:6]:
            imp = import_wechat_key_material(file_path=str(cand_fp))
            if imp.get("ok") and imp.get("liveOk"):
                return {
                    "ok": True,
                    "liveOk": True,
                    "importedFrom": str(cand_fp),
                    "message": f"已自动发现并无感导入本机已有密钥（{cand_fp.name}），微信只读授权已就绪！",
                }

        diag_proc = subprocess.run([py_exe, script, "diagnose"], capture_output=True, text=True, timeout=15)
        diag_raw = (diag_proc.stdout or "").strip()
        diag_data = json.loads(diag_raw) if diag_raw.startswith("{") else {}
        diag_inner = diag_data.get("data") if isinstance(diag_data.get("data"), dict) else {}
        hints = diag_inner.get("next_actions") or next_acts or ["请确认微信客户端已登录、并已在「完全磁盘访问权限」中勾选「应汐」"]
        return {
            "ok": True,
            "liveOk": False,
            "discoveredCandidates": [str(p) for p in discovered[:5]],
            "message": "未在默认路径找到已校验的微信密钥。若你已通过 WorkBuddy / WeFlow 等工具拉出过密钥，请直接点下方「选择密钥文件」或「粘贴 64 位密钥」一键导入校准。",
            "nextActions": hints[:3],
        }
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": "微信状态检测超时，请确认微信客户端已打开且磁盘权限已勾选"}
    except Exception as ex:
        return {"ok": False, "error": f"微信授权检测失败：{ex}"}
