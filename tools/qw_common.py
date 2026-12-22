#!/usr/bin/env python3
"""
四象限工作台（macOS 版）· tools 公共路径与配置

- 配置：<工作区>/quadrant-app/config.json
- 主库：环境变量 QUADRANT_VAULT_ROOT > config.vaultRoot > <工作区>/vaults/四象限工作台
- 聊天导出根目录：环境变量 WX_EXPORT_MD_ROOTS（: 或 ; 分隔）> config.wxExportRoots > <工作区>/Wechat text
- 本机私有数据（QQ 密钥缓存、解密库、API 密钥）：环境变量 QUADRANT_DATA_DIR > ~/.quadrant_workbench
"""
from __future__ import annotations

import json
import os
import re
import shutil
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parent.parent
_ENV_CFG = os.environ.get("QUADRANT_CONFIG_FILE", "").strip()
CONFIG_FILE = Path(_ENV_CFG).expanduser() if _ENV_CFG else (ROOT_DIR / "quadrant-app" / "config.json")


def load_config() -> dict[str, Any]:
    if CONFIG_FILE.is_file():
        try:
            data = json.loads(CONFIG_FILE.read_text(encoding="utf-8-sig"))
            if isinstance(data, dict):
                return data
        except Exception:
            pass
    return {}


def vault_root() -> Path:
    env = os.environ.get("QUADRANT_VAULT_ROOT", "").strip()
    if env:
        return Path(env).expanduser()
    cfg_v = str(load_config().get("vaultRoot") or "").strip()
    if cfg_v:
        return Path(cfg_v).expanduser()
    return ROOT_DIR / "vaults" / "应汐记忆库"


def export_roots() -> list[Path]:
    env = os.environ.get("WX_EXPORT_MD_ROOTS", "").strip()
    if env:
        sep_pattern = r";" if os.name == "nt" else r"[;:]"
        parts = [Path(p.strip()).expanduser() for p in re.split(sep_pattern, env) if p.strip()]
        if parts:
            return parts
    roots = load_config().get("wxExportRoots")
    if isinstance(roots, list):
        out = [Path(str(p).strip()).expanduser() for p in roots if str(p).strip()]
        if out:
            return out
    return [ROOT_DIR / "Wechat text"]


def default_export_root() -> Path:
    """同步脚本写入的位置 = 看板读取的第一个位置，两边始终一致。"""
    return export_roots()[0]


def data_dir() -> Path:
    env = os.environ.get("QUADRANT_DATA_DIR", "").strip()
    d = Path(env).expanduser() if env else Path.home() / ".quadrant_workbench"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _legacy_dirs(name: str) -> list[Path]:
    out: list[Path] = []
    app_sup = Path.home() / "Library" / "Application Support" / name
    if app_sup.is_dir():
        out.append(app_sup)
    lad = os.environ.get("LOCALAPPDATA", "").strip()
    if lad:
        out.append(Path(lad) / name)
    return out


def private_dir(sub: str, legacy_name: str, migrate_files: tuple[str, ...]) -> Path:
    """返回 ~/.quadrant_workbench/sub（必要时迁移旧目录小配置文件）。"""
    target = data_dir() / sub
    target.mkdir(parents=True, exist_ok=True)
    for fname in migrate_files:
        if (target / fname).is_file():
            continue
        for old in _legacy_dirs(legacy_name):
            try:
                src = old / fname
                if src.is_file():
                    shutil.copy2(src, target / fname)
                    break
            except OSError:
                continue
    return target


def avatars_dir() -> Path:
    d = vault_root() / ".data" / "wx_avatars"
    d.mkdir(parents=True, exist_ok=True)
    return d


def avatars_file() -> Path:
    return avatars_dir() / "_avatars.json"


_HTTPS_AVATAR_RE = re.compile(r"^http://([a-z0-9.-]+\.(?:qlogo\.cn|qpic\.cn|wechat\.com))/", re.I)
_FILE_AVATAR_RE = re.compile(r"^file://.*/wx_avatars/([^/?#]+)$", re.I)
_LOCAL_AVATAR_HTTP_PREFIX = "http://127.0.0.1:18791/avatar_file/"


def _is_local_avatar_url(v: str) -> bool:
    return v.startswith((_LOCAL_AVATAR_HTTP_PREFIX, "local:", "file://"))


def normalize_avatar_url(url: str) -> str:
    """
    统一归一化头像链接：
    1. 本地缓存头像（local:<fname> 或任意新/旧知识库路径下的 file://.../wx_avatars/<fname>）
       一律重写为本地 HTTP 托管地址 http://127.0.0.1:18791/avatar_file/<fname>，
       彻底免疫知识库迁移、改名与 WKWebView 跨目录 file:// 沙盒拦截；
    2. 微信/腾讯 CDN 明文 http:// 自动升级为 https://，避免 ATS 拦截。
    """
    from urllib.parse import unquote
    v = str(url or "").strip()
    if not v:
        return ""
    if v.startswith("local:"):
        fname = Path(v[6:].strip()).name
        return f"{_LOCAL_AVATAR_HTTP_PREFIX}{fname}" if fname else ""
    m_file = _FILE_AVATAR_RE.match(v)
    if m_file:
        fname = Path(unquote(m_file.group(1))).name
        return f"{_LOCAL_AVATAR_HTTP_PREFIX}{fname}" if fname else ""
    if _HTTPS_AVATAR_RE.match(v):
        return "https://" + v[7:]
    return v


def load_avatars_map() -> dict[str, str]:
    p = avatars_file()
    if not p.is_file():
        return {}
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return {str(k): normalize_avatar_url(str(v)) for k, v in data.items() if k and v}
    except Exception:
        pass
    return {}


def merge_avatars_map(updates: dict[str, str], prefer_new: bool = False) -> int:
    """
    原子合并更新 _avatars.json：
    1. 绝不覆盖清空另一端（微信/QQ）已写入的头像映射；
    2. 本地托管头像优先级高于远程 https://，https:// 高于明文 http://；
    3. 使用同目录临时文件 + os.replace 原子替换，彻底消除后台同步时 Swift 读到半截空文件的竞态。
    """
    if not updates:
        return 0
    av_dir = avatars_dir()
    av_path = av_dir / "_avatars.json"
    existing = load_avatars_map()
    changed = 0
    for raw_k, raw_v in updates.items():
        k = str(raw_k or "").strip()
        v = normalize_avatar_url(str(raw_v or "").strip())
        if not k or not v:
            continue
        if not v.startswith(("file://", "http://", "https://")):
            continue
        old = existing.get(k, "")
        if not old:
            existing[k] = v
            changed += 1
        elif old != v:
            v_loc = _is_local_avatar_url(v)
            o_loc = _is_local_avatar_url(old)
            if v_loc and not o_loc:
                existing[k] = v
                changed += 1
            elif v.startswith("https://") and old.startswith("http://") and not o_loc:
                existing[k] = v
                changed += 1
            elif prefer_new and not (o_loc and not v_loc):
                existing[k] = v
                changed += 1

    if changed > 0 or not av_path.is_file():
        tmp_path = av_dir / f"._avatars.{os.getpid()}.tmp"
        try:
            tmp_path.write_text(json.dumps(existing, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp_path, av_path)
        except Exception:
            try:
                if tmp_path.exists():
                    tmp_path.unlink()
            except OSError:
                pass
    return changed


# ==================== 动态主体用户身份探测（严禁硬编码任何个人昵称） ====================
_BASE_OWNER_ALIASES = ("我", "自己", "me", "Me", "ME")


def owner_profile_file() -> Path:
    return data_dir() / "owner_profile.json"


def get_owner_identity() -> dict[str, Any]:
    """读取当前登录本机用户的动态身份档案（来自本地微信/QQ同步自动探测与配置，默认兜底为「我」）。"""
    prof: dict[str, Any] = {}
    pf = owner_profile_file()
    if pf.is_file():
        try:
            raw = json.loads(pf.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                prof = raw
        except Exception:
            prof = {}
    cfg = load_config()
    cfg_name = str(cfg.get("ownerName") or "").strip()
    wx_nick = str(prof.get("wechatNick") or "").strip()
    qq_nick = str(prof.get("qqNick") or "").strip()
    qq_uin = str(prof.get("qqUin") or "").strip()
    disp = cfg_name or str(prof.get("displayName") or "").strip() or wx_nick or qq_nick or "我"

    aliases: list[str] = []
    seen: set[str] = set()
    for cand in (
        list(_BASE_OWNER_ALIASES)
        + [disp, wx_nick, qq_nick, qq_uin]
        + [str(x).strip() for x in (prof.get("aliases") or []) if str(x).strip()]
        + [str(x).strip() for x in (cfg.get("ownerAliases") or []) if str(x).strip()]
    ):
        c = str(cand or "").strip()
        if c and c not in seen:
            seen.add(c)
            aliases.append(c)

    return {
        "displayName": disp,
        "wechatNick": wx_nick,
        "qqNick": qq_nick,
        "qqUin": qq_uin,
        "aliases": aliases,
    }


def owner_display_name() -> str:
    return str(get_owner_identity().get("displayName") or "我")


def owner_names_set() -> set[str]:
    return set(get_owner_identity().get("aliases") or _BASE_OWNER_ALIASES)


def owner_skip_names() -> set[str]:
    return {"", "群成员", "系统消息", "未知"} | owner_names_set()


def is_owner_sender(name: str) -> bool:
    s = str(name or "").strip()
    if not s:
        return False
    return s in owner_names_set()


def register_owner_identity(
    wechat_nick: str = "",
    qq_nick: str = "",
    qq_uin: str = "",
    display_name: str = "",
    extra_aliases: list[str] | None = None,
) -> dict[str, Any]:
    """在本地微信/QQ同步时自动记录当前登录用户的真实昵称与账号标识（仅存于本机用户目录，不污染源码）。"""
    pf = owner_profile_file()
    cur: dict[str, Any] = {}
    if pf.is_file():
        try:
            raw = json.loads(pf.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                cur = raw
        except Exception:
            cur = {}

    changed = False
    for k, val in (("wechatNick", wechat_nick), ("qqNick", qq_nick), ("qqUin", qq_uin), ("displayName", display_name)):
        v = str(val or "").strip()
        if v and cur.get(k) != v:
            cur[k] = v
            changed = True

    aliases = [str(x).strip() for x in (cur.get("aliases") or []) if str(x).strip()]
    for cand in [wechat_nick, qq_nick, qq_uin, display_name] + list(extra_aliases or []):
        c = str(cand or "").strip()
        if c and c not in _BASE_OWNER_ALIASES and c not in aliases:
            aliases.append(c)
            changed = True
    cur["aliases"] = aliases

    if not cur.get("displayName"):
        auto_disp = str(cur.get("wechatNick") or cur.get("qqNick") or "").strip()
        if auto_disp:
            cur["displayName"] = auto_disp
            changed = True

    if changed or not pf.is_file():
        try:
            pf.parent.mkdir(parents=True, exist_ok=True)
            pf.write_text(json.dumps(cur, ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception:
            pass
    return get_owner_identity()


def detect_macos_system_proxy() -> str:
    """自动探测 macOS 系统 HTTP/HTTPS 代理（供 GUI 启动的子进程继承，解决 GUI 进程无终端环境变量导致官方 CLI 断网）。"""
    import subprocess
    try:
        out = subprocess.check_output(["scutil", "--proxy"], text=True, timeout=1.5)
        en = re.search(r"HTTPEnable\s*:\s*1", out)
        host = re.search(r"HTTPProxy\s*:\s*(\S+)", out)
        port = re.search(r"HTTPPort\s*:\s*(\d+)", out)
        if en and host and port:
            return f"http://{host.group(1)}:{port.group(1)}"
        sen = re.search(r"HTTPSEnable\s*:\s*1", out)
        shost = re.search(r"HTTPSProxy\s*:\s*(\S+)", out)
        sport = re.search(r"HTTPSPort\s*:\s*(\d+)", out)
        if sen and shost and sport:
            return f"http://{shost.group(1)}:{sport.group(1)}"
    except Exception:
        pass
    return ""


def inject_macos_proxy(env: dict[str, str]) -> dict[str, str]:
    """当进程未显式设置 HTTP_PROXY / HTTPS_PROXY 时，自动注入 macOS 系统代理并绕过 127.0.0.1/localhost。"""
    if not env.get("HTTPS_PROXY") and not env.get("https_proxy") and not env.get("HTTP_PROXY") and not env.get("http_proxy"):
        px = detect_macos_system_proxy()
        if px:
            env["HTTP_PROXY"] = px
            env["HTTPS_PROXY"] = px
            env["http_proxy"] = px
            env["https_proxy"] = px
            if not env.get("ALL_PROXY") and not env.get("all_proxy"):
                env["ALL_PROXY"] = px
                env["all_proxy"] = px
            if not env.get("NO_PROXY") and not env.get("no_proxy"):
                env["NO_PROXY"] = "127.0.0.1,localhost"
                env["no_proxy"] = "127.0.0.1,localhost"
    return env


MODULE_MODEL_SLOTS: tuple[str, ...] = (
    "assistant",
    "todos",
    "briefing",
    "wechat",
    "qq",
    "profile",
    "tasks",
    "__global__",
)


def _safe_module_models_file() -> Path:
    try:
        return data_dir() / "module_models.json"
    except PermissionError:
        import tempfile
        fb = Path(tempfile.gettempdir()) / "quadrant_workbench_sandbox"
        fb.mkdir(parents=True, exist_ok=True)
        return fb / "module_models.json"


def load_module_models() -> dict[str, dict[str, str]]:
    """
    读取按业务模块分层记忆的模型调度表：
    {
      "assistant": {"id": "...", "engine": "...", "model": "...", "name": "..."},
      "todos": {...},
      "briefing": {...},
      "wechat": {...},
      "qq": {...},
      "profile": {...},
      "tasks": {...}
    }
    """
    p = _safe_module_models_file()
    if not p.is_file():
        return {}
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            return {}
        out: dict[str, dict[str, str]] = {}
        for k, v in data.items():
            if k not in MODULE_MODEL_SLOTS:
                continue
            if isinstance(v, dict) and (v.get("id") or v.get("engine")):
                out[k] = {
                    "id": str(v.get("id") or "").strip(),
                    "engine": str(v.get("engine") or "").strip(),
                    "model": str(v.get("model") or "").strip(),
                    "name": str(v.get("name") or "").strip(),
                    "effort": str(v.get("effort") or "").strip().lower(),
                }
            elif isinstance(v, str) and v.strip():
                out[k] = {"id": v.strip(), "engine": "", "model": "", "name": "", "effort": ""}
        return out
    except Exception:
        return {}


def save_module_models(patch: dict[str, Any], replace_all: bool = False) -> dict[str, dict[str, str]]:
    p = _safe_module_models_file()
    cur = {} if replace_all else load_module_models()
    for k, v in (patch or {}).items():
        if k not in MODULE_MODEL_SLOTS:
            continue
        if v is None or v == "" or (isinstance(v, dict) and not v.get("id") and not v.get("engine")):
            cur.pop(k, None)
        elif isinstance(v, dict):
            cur[k] = {
                "id": str(v.get("id") or "").strip(),
                "engine": str(v.get("engine") or "").strip(),
                "model": str(v.get("model") or "").strip(),
                "name": str(v.get("name") or "").strip(),
                "effort": str(v.get("effort") or "").strip().lower(),
            }
        elif isinstance(v, str) and v.strip():
            cur[k] = {"id": v.strip(), "engine": "", "model": "", "name": "", "effort": ""}
    tmp = p.parent / f".module_models.{os.getpid()}.tmp"
    tmp.write_text(json.dumps(cur, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, p)
    return cur


def resolve_module_engine_model(slot: str) -> tuple[str | None, str | None]:
    """供 daily_briefing.py / task_manager.py 等后台任务自动读取该业务模块配置的专属模型。"""
    mm = load_module_models()
    entry = mm.get(slot) or mm.get("__global__") or {}
    eng = str(entry.get("engine") or "").strip() or None
    mod = str(entry.get("model") or "").strip() or None
    eff = str(entry.get("effort") or "").strip().lower()
    if not eng and entry.get("id"):
        raw_id = str(entry["id"])
        parts = raw_id.split("::")
        if len(parts) >= 3 and parts[0] in ("provider", "ccswitch"):
            eng = f"{parts[0]}::{parts[1]}"
            mod = "::".join(parts[2:]) or None
        elif len(parts) == 2:
            eng = parts[0]
            mod = parts[1] or None
    if eff and mod and "@effort=" not in mod and eng != "agy_cli":
        mod = f"{mod}@effort={eff}"
    return eng, mod


def seed_today_archive_from_previous(export_root: Path, out_dir: Path) -> int:
    """
    跨日零开销继承昨日归档（硬链接 .md + 合并缺失的 _index.json 条目）：
    - 避免每天 00:00 新建空目录导致 QQ/微信条目归零、被迫全量重导出超时与无谓写盘；
    - 仅在今日目录尚无 _index.json 或缺失某端（如 QQ 条目为 0）时触发，纯硬链接耗时 <5ms、0 额外磁盘写入。
    """
    if not export_root.is_dir():
        return 0
    idx_today = out_dir / "_index.json"
    cur_rows: list[dict[str, Any]] = []
    if idx_today.is_file():
        try:
            cur_rows = json.loads(idx_today.read_text(encoding="utf-8"))
        except Exception:
            cur_rows = []
    has_wx = any(not str(r.get("user") or "").startswith("qq_") for r in cur_rows)
    has_qq = any(str(r.get("user") or "").startswith("qq_") for r in cur_rows)
    if cur_rows and has_wx and has_qq:
        return 0

    prev_dirs = sorted(
        [d for d in export_root.iterdir() if d.is_dir() and d.name.startswith("聊天记录") and d.name < out_dir.name and (d / "_index.json").is_file()],
        key=lambda d: d.name,
        reverse=True,
    )
    if not prev_dirs:
        return 0
    cur_users = {str(r.get("user") or "") for r in cur_rows if r.get("user")}
    added = 0
    for prev_dir in prev_dirs[:7]:
        has_wx_now = any(not u.startswith("qq_") for u in cur_users)
        has_qq_now = any(u.startswith("qq_") for u in cur_users)
        if has_wx_now and has_qq_now:
            break
        try:
            prev_rows = json.loads((prev_dir / "_index.json").read_text(encoding="utf-8"))
        except Exception:
            continue
        for r in prev_rows:
            u = str(r.get("user") or "")
            if not u or u in cur_users:
                continue
            rel = str(r.get("file") or "").strip()
            if rel:
                src_f = prev_dir / rel
                dst_f = out_dir / rel
                if src_f.is_file() and not dst_f.exists():
                    dst_f.parent.mkdir(parents=True, exist_ok=True)
                    try:
                        os.link(src_f, dst_f)
                    except OSError:
                        try:
                            import shutil
                            shutil.copy2(src_f, dst_f)
                        except OSError:
                            pass
            cur_rows.append(r)
            cur_users.add(u)
            added += 1

    if added > 0:
        cur_rows.sort(key=lambda x: int(x.get("last") or 0), reverse=True)
        out_dir.mkdir(parents=True, exist_ok=True)
        tmp = out_dir / f"._index.seed.{os.getpid()}.tmp"
        tmp.write_text(json.dumps(cur_rows, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        os.replace(tmp, idx_today)
    return added
