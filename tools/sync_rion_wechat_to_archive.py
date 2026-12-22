#!/usr/bin/env python3
"""
macOS 微信 4.x 只读同步桥（基于已安装的 rion-wechat-cli / rion_wechat_reader）
- 绝不触碰微信进程内存、绝不重签名或重启微信、绝不修改原数据库文件；
- 仅在用户本人已完成 rion-wechat-cli 授权配置（live_database_read_ok=True）时，
  通过 rion_wechat_reader 的临时快照只读读取最近活跃群聊（含 99+ 免打扰群）与私聊，
  导出为四象限桌面看板与 AI 简报统一使用的纯文本 Markdown 归档（含 _index.json）。
- 退出码：
    0 = 同步成功
    3 = 尚未安装或尚未完成一次性密钥授权（属于正常跳过，不算失败）
    1 = 运行异常
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

EXIT_SKIP = 3

_BUNDLED_RION_DIR = Path(__file__).resolve().parent.parent / "rion"
_DEFAULT_RION_DIR = (
    str(_BUNDLED_RION_DIR)
    if (_BUNDLED_RION_DIR / "rion_wechat_reader.py").is_file()
    else str(Path.home() / ".local" / "share" / "rion-wechat-cli")
)
RION_RUNTIME_DIR = Path(
    os.environ.get("RION_WECHAT_RUNTIME_DIR", _DEFAULT_RION_DIR)
).expanduser()
RION_VENV_PY = RION_RUNTIME_DIR / "venv" / "bin" / "python"
RION_READER_PY = RION_RUNTIME_DIR / "rion_wechat_reader.py"
RION_CONFIG_JSON = Path(
    os.environ.get("RION_WECHAT_READER_CONFIG", str(Path.home() / ".config" / "rion-wechat-reader" / "config.json"))
).expanduser()

# 若当前 Python 未带 sqlcipher3，且 rion-wechat-cli 隔离虚拟环境存在，则自动切到该解释器执行
if os.environ.get("_QW_RION_REEXEC") != "1" and RION_VENV_PY.is_file() and os.access(RION_VENV_PY, os.X_OK):
    if Path(sys.prefix) != (RION_RUNTIME_DIR / "venv"):
        try:
            import sqlcipher3  # type: ignore  # noqa: F401
        except ImportError:
            env = os.environ.copy()
            env["_QW_RION_REEXEC"] = "1"
            os.execve(str(RION_VENV_PY), [str(RION_VENV_PY), *sys.argv], env)

sys.path.insert(0, str(Path(__file__).resolve().parent))
import qw_common  # noqa: E402


_CDN_BLOB_HOSTS = (
    "wwfile.work.weixin.qq.com",
    "wxapp.tc.qq.com",
    "mmbiz.qpic.cn",
    "wx.qlogo.cn",
    "shmmsns.qpic.cn",
    "vweixinthumb.tc.qq.com",
)


def _clean_tag_val(v: str) -> str:
    return str(v or "").replace("|", "｜").replace("]", "］").replace("\n", " ").replace("\r", " ").strip()


def _summarize_wx_media(text: str) -> str:
    s = re.sub(r"\[\[IMG\|[^\]]*sticker=1[^\]]*\]\]", "[表情]", text)
    s = re.sub(r"\[\[IMG\|[^\]]*\]\]", "[图片]", s)
    s = re.sub(r"\[\[FILE\|name=([^|\]]+)[^\]]*\]\]", r"[文件: \1]", s)
    s = re.sub(r"\[\[VIDEO\|[^\]]*\]\]", "[视频]", s)
    return s.replace("\n", " ").strip()[:120]


def build_wx_media_ctx() -> dict[str, Any]:
    """扫描微信 msg/file、msg/video 与 cache/*/Message/*/Thumb 下的本地明文文件与缩略图索引（纯只读）。"""
    file_idx: dict[str, Path] = {}
    vid_idx: dict[str, Path] = {}
    thumb_idx: dict[str, Path] = {}
    cache_dir = qw_common.vault_root() / ".data" / "media_cache"
    cache_dir.mkdir(parents=True, exist_ok=True)
    ctx: dict[str, Any] = {"file": file_idx, "vid": vid_idx, "thumb": thumb_idx, "cache_dir": cache_dir}
    wx_root = Path.home() / "Library" / "Containers" / "com.tencent.xinWeChat" / "Data" / "Documents" / "xwechat_files"
    if not wx_root.is_dir():
        return ctx
    for acc in wx_root.iterdir():
        if not acc.is_dir() or not acc.name.startswith("wxid_"):
            continue
        fdir = acc / "msg" / "file"
        if fdir.is_dir():
            for p in fdir.rglob("*"):
                if p.is_file() and not p.name.startswith("."):
                    file_idx[p.name.lower()] = p
        vdir = acc / "msg" / "video"
        if vdir.is_dir():
            for p in vdir.rglob("*"):
                if p.is_file() and not p.name.startswith("."):
                    vid_idx[p.name.lower()] = p
                    vid_idx[p.stem.lower()] = p
        cdir = acc / "cache"
        if cdir.is_dir():
            for p in cdir.glob("*/Message/*/Thumb/*"):
                if not p.is_file() or p.name.startswith("."):
                    continue
                if p.suffix.lower() not in (".jpg", ".jpeg", ".png", ".gif", ".webp"):
                    continue
                chat_hash = p.parent.parent.name.lower()
                stem = p.stem
                parts = stem.split("_")
                if len(parts) >= 2 and parts[0].isdigit() and parts[1].isdigit():
                    lid, ts_s = parts[0], parts[1]
                    thumb_idx[f"{chat_hash}:{lid}:{ts_s}"] = p
                    thumb_idx.setdefault(f"{chat_hash}:id:{lid}", p)
                    thumb_idx.setdefault(f"{chat_hash}:ts:{ts_s}", p)
        break
    return ctx


def _cache_wx_thumb(src: Path, cache_dir: Path) -> str:
    try:
        if not src.is_file():
            return ""
        sz = src.stat().st_size
        if sz <= 0 or sz > 4 * 1024 * 1024:
            return ""
        ext = src.suffix.lower() or ".jpg"
        if ext not in (".jpg", ".jpeg", ".png", ".gif", ".webp"):
            ext = ".jpg"
        h = hashlib.md5(f"{src.name}:{sz}".encode("utf-8")).hexdigest()[:16]
        dst = cache_dir / f"wx_{h}{ext}"
        if not dst.is_file():
            shutil.copy2(src, dst)
        return dst.as_uri()
    except Exception:
        return ""


def clean_wechat_text(
    raw: str,
    wx_media: dict[str, Any] | None = None,
    chat_username: str = "",
    local_id: int = 0,
    create_time: int = 0,
) -> str:
    """将微信 4.x 原始 XML 消息（图片/表情/语音/视频/文件/分享卡片）清洗为高可读文本或结构化媒体标签。"""
    s = (raw or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    if not s:
        return ""
    xml_pos = -1
    for marker in ("<?xml", "<msg>", "<msg ", "<appmsg", "<sysmsg"):
        idx = s.find(marker)
        if idx != -1 and (idx == 0 or idx < 80):
            xml_pos = idx
            break
    if xml_pos == -1:
        return s

    xml_part = s[xml_pos:]
    low = xml_part[:240].lower()
    file_idx = (wx_media or {}).get("file", {})
    vid_idx = (wx_media or {}).get("vid", {})
    thumb_idx = (wx_media or {}).get("thumb", {})
    cache_dir = (wx_media or {}).get("cache_dir")

    if "<img " in low or "<img\t" in low or "<img\n" in low:
        if chat_username and thumb_idx and cache_dir:
            chat_hash = hashlib.md5(chat_username.encode("utf-8")).hexdigest().lower()
            t_cand = None
            if local_id > 0 and create_time > 0:
                t_cand = thumb_idx.get(f"{chat_hash}:{local_id}:{create_time}")
            if t_cand is None and local_id > 0:
                t_cand = thumb_idx.get(f"{chat_hash}:id:{local_id}")
            if t_cand is None and create_time > 0:
                t_cand = thumb_idx.get(f"{chat_hash}:ts:{create_time}")
            if t_cand is not None:
                uri = _cache_wx_thumb(t_cand, cache_dir)
                if uri:
                    return f"[[IMG|src={_clean_tag_val(uri)}|name=微信图片]]"
        return "[图片]"
    if "<emoji " in low:
        cdn = ""
        for attr in ("cdnurl", "externurl", "thumburl"):
            m_cdn = re.search(rf'{attr}\s*=\s*"([^"]+)"', xml_part, flags=re.I)
            if m_cdn:
                cand = m_cdn.group(1).replace("&amp;", "&").strip()
                if cand.startswith("http"):
                    cdn = cand
                    break
        if cdn:
            return f"[[IMG|src={_clean_tag_val(cdn)}|name=微信表情|sticker=1]]"
        return "[表情]"
    if "<voicemsg " in low:
        return "[语音]"
    if "<videomsg " in low:
        m_md5 = re.search(r'md5="([^"]+)"', xml_part)
        m_len = re.search(r'length="(\d+)"', xml_part)
        m_dur = re.search(r'playlength="(\d+)"', xml_part)
        v_md5 = (m_md5.group(1).lower() if m_md5 else "").strip()
        v_size = int(m_len.group(1)) if m_len else 0
        v_dur = int(m_dur.group(1)) if m_dur else 0
        t_uri = ""
        v_path = ""
        if v_md5:
            t_cand = vid_idx.get(f"{v_md5}_thumb") or vid_idx.get(f"{v_md5}.jpg") or vid_idx.get(v_md5)
            if t_cand and t_cand.suffix.lower() in (".jpg", ".jpeg", ".png") and cache_dir:
                t_uri = _cache_wx_thumb(t_cand, cache_dir)
            v_cand = vid_idx.get(f"{v_md5}.mp4")
            if v_cand and v_cand.is_file():
                v_path = str(v_cand)
        if t_uri or v_path or v_size > 0:
            return f"[[VIDEO|name=微信视频.mp4|size={v_size}|dur={v_dur}|thumb={t_uri}|path={_clean_tag_val(v_path)}]]"
        return "[视频]"
    if "<location " in low:
        m_lbl = re.search(r'label="([^"]+)"', xml_part)
        return f"[位置: {m_lbl.group(1)}]" if m_lbl else "[位置]"

    title = ""
    url = ""
    app_type = ""
    totallen = 0
    try:
        clean_xml = re.sub(r"^<\?xml[^>]*\?>\s*", "", xml_part).strip()
        root = ET.fromstring(clean_xml)
        title = (root.findtext(".//appmsg/title") or root.findtext(".//title") or "").strip()
        url = (root.findtext(".//appmsg/url") or root.findtext(".//url") or "").strip()
        app_type = (root.findtext(".//appmsg/type") or "").strip()
        tl_str = (root.findtext(".//appmsg/appattach/totallen") or "").strip()
        if tl_str.isdigit():
            totallen = int(tl_str)
    except Exception:
        mt = re.search(r"<title><!\[CDATA\[(.*?)\]\]></title>|<title>(.*?)</title>", xml_part, flags=re.S)
        if mt:
            title = (mt.group(1) or mt.group(2) or "").strip()
        mu = re.search(r"<url><!\[CDATA\[(.*?)\]\]></url>|<url>(.*?)</url>", xml_part, flags=re.S)
        if mu:
            url = (mu.group(1) or mu.group(2) or "").strip()
        mty = re.search(r"<type>(\d+)</type>", xml_part)
        if mty:
            app_type = mty.group(1)
        mtl = re.search(r"<totallen>(\d+)</totallen>", xml_part)
        if mtl:
            totallen = int(mtl.group(1))

    if app_type == "6" and title:
        f_cand = file_idx.get(title.lower())
        f_path = str(f_cand) if (f_cand and f_cand.is_file()) else ""
        if f_cand and f_cand.is_file() and totallen <= 0:
            try:
                totallen = f_cand.stat().st_size
            except Exception:
                pass
        return f"[[FILE|name={_clean_tag_val(title)}|size={totallen}|path={_clean_tag_val(f_path)}]]"

    url = url.replace("&amp;", "&")
    if url and any(h in url.lower() for h in _CDN_BLOB_HOSTS):
        url = ""

    if title and url:
        return f"{title} {url}"
    if title:
        return title
    if "<sysmsg" in low:
        plain = re.sub(r"<[^>]+>", "", xml_part).strip()
        return plain[:120] if plain else "[系统消息]"
    return "[卡片/媒体消息]"


def sanitize_filename(name: str, fallback: str) -> str:
    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "_", (name or "").strip())
    cleaned = cleaned.strip(". ")
    return (cleaned or fallback)[:60]


def load_rion_module() -> Any:
    if not RION_READER_PY.is_file():
        return None
    spec = importlib.util.spec_from_file_location("rion_wechat_reader", str(RION_READER_PY))
    if spec is None or spec.loader is None:
        return None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def export_wechat_avatars(db: Any, avatars_dir: Path, rwr: Any = None) -> int:
    """只读提取 head_image.db 本地头像缓存、contact.db 头像链接及群聊成员群昵称映射，原子合并至统一头像表（绝不覆盖 QQ 头像）。"""
    avatars_dir.mkdir(parents=True, exist_ok=True)
    user_to_uri: dict[str, str] = {}
    written = 0
    try:
        contact_db = getattr(db, "contact_db", None)
        if not contact_db or not Path(contact_db).exists():
            return 0
        db_root = Path(contact_db).parent.parent
        head_db = db_root / "head_image" / "head_image.db"
        if head_db.exists():
            with db.connect(head_db) as conn:
                rows = conn.execute(
                    "SELECT username, image_buffer FROM head_image WHERE image_buffer IS NOT NULL AND length(image_buffer) > 64"
                ).fetchall()
                for row in rows:
                    uname = str(row[0] or "").strip()
                    buf = row[1]
                    if not uname or not buf:
                        continue
                    data = bytes(buf)
                    ext = ".png" if data.startswith(b"\x89PNG") else ".jpg"
                    fname = hashlib.md5(uname.encode("utf-8")).hexdigest()[:16] + ext
                    fpath = avatars_dir / fname
                    if not fpath.exists() or fpath.stat().st_size != len(data):
                        fpath.write_bytes(data)
                        written += 1
                    user_to_uri[uname] = f"local:{fname}"

        name_map: dict[str, str] = dict(user_to_uri)
        chatroom_ids: list[str] = []
        self_uname = str(getattr(db, "self_username", "") or "").strip()
        self_nick = ""
        with db.connect(Path(contact_db)) as conn:
            cols = {r[1] for r in conn.execute("PRAGMA table_info(contact)").fetchall()}
            sel_remark = "remark" if "remark" in cols else "''"
            sel_nick = "nick_name" if "nick_name" in cols else "''"
            sel_surl = "small_head_url" if "small_head_url" in cols else "''"
            sel_burl = "big_head_url" if "big_head_url" in cols else "''"
            q = f"SELECT username, {sel_remark}, {sel_nick}, {sel_surl}, {sel_burl} FROM contact"
            for row in conn.execute(q).fetchall():
                uname = str(row[0] or "").strip()
                if uname.endswith("@chatroom"):
                    chatroom_ids.append(uname)
                remark = str(row[1] or "").strip()
                nick = str(row[2] or "").strip()
                if self_uname and uname == self_uname and (nick or remark):
                    self_nick = nick or remark
                surl = str(row[3] or "").strip()
                burl = str(row[4] or "").strip()
                raw_remote = surl if surl.startswith("http") else (burl if burl.startswith("http") else "")
                remote_url = qw_common.normalize_avatar_url(raw_remote) if raw_remote else ""
                uri = user_to_uri.get(uname) or remote_url
                if not uri:
                    continue
                for k in (uname, remark, nick):
                    if not k:
                        continue
                    old_v = name_map.get(k, "")
                    if not old_v or (qw_common._is_local_avatar_url(uri) and not qw_common._is_local_avatar_url(old_v)):
                        name_map[k] = uri

        # 自动探测并登记当前微信登录用户的真实昵称，本人头像统一映射至「我」与真实昵称
        if self_nick:
            qw_common.register_owner_identity(wechat_nick=self_nick)
        if self_uname and name_map.get(self_uname):
            self_uri = name_map[self_uname]
            name_map["我"] = self_uri
            if self_nick:
                name_map[self_nick] = self_uri

        # 补充提取所有微信群聊内成员的「群专属昵称（display_name）」-> 该成员 wxid 的真实头像
        if rwr is None:
            rwr = load_rion_module()
        if rwr is not None and chatroom_ids:
            skip_disp = qw_common.owner_skip_names()
            for cr_id in chatroom_ids:
                try:
                    gm = rwr.group_members(db, cr_id, 5000, 0)
                    for m in (gm.get("members") or []):
                        wxid = str(m.get("username") or "").strip()
                        if not wxid:
                            continue
                        uri = name_map.get(wxid) or ""
                        if not uri:
                            continue
                        for cand_k in (
                            str(m.get("display_name") or "").strip(),
                            str(m.get("remark") or "").strip(),
                            str(m.get("nick_name") or "").strip(),
                        ):
                            if not cand_k or cand_k in skip_disp:
                                continue
                            old_v = name_map.get(cand_k, "")
                            if not old_v or (qw_common._is_local_avatar_url(uri) and not qw_common._is_local_avatar_url(old_v)):
                                name_map[cand_k] = uri
                except Exception:
                    continue

        qw_common.merge_avatars_map(name_map, prefer_new=False)
    except Exception:
        pass
    return written


def _count_wechat_chat_total(db: Any, rwr: Any, username: str) -> int:
    tbl = rwr.message_table(username)
    tot = 0
    for mdb in getattr(db, "message_dbs", []) or []:
        try:
            with db.connect(Path(mdb)) as conn:
                if conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (tbl,)).fetchone():
                    tot += int(conn.execute(f'SELECT COUNT(*) FROM "{tbl}"').fetchone()[0] or 0)
        except Exception:
            continue
    return tot


def sync_from_rion(
    export_root: Path,
    days: int = 60,
    max_sessions: int = 150,
    max_msgs_per_chat: int = 1500,
    quick: bool = False,
) -> tuple[int, dict[str, Any]]:
    rwr = load_rion_module()
    if rwr is None:
        return EXIT_SKIP, {
            "ok": False,
            "skipped": "rion-not-installed",
            "reason": f"未检测到 rion_wechat_reader.py ({RION_READER_PY})",
        }

    if not RION_CONFIG_JSON.is_file():
        return EXIT_SKIP, {
            "ok": False,
            "skipped": "wx-needs-auth",
            "reason": "rion-wechat-cli 尚未配置数据库密钥（详见主库 01_关系库/微信授权一键指引.md）",
        }

    try:
        db = rwr.DatabaseSet(RION_CONFIG_JSON)
        st_payload = rwr.status(db)
        st = st_payload.get("status") if isinstance(st_payload, dict) else {}
        if not isinstance(st, dict) or not st.get("live_database_read_ok"):
            err_s = str((st or {}).get("error") or "")
            if "Operation not permitted" in err_s or "Permission" in err_s or "filesystem" in err_s.lower() or not os.access(str(Path.home() / "Library/Containers/com.tencent.xinWeChat/Data"), os.R_OK):
                return EXIT_SKIP, {
                    "ok": False,
                    "skipped": "wx-needs-fda",
                    "reason": "需要给「四象限桌面看板.app」开启完全磁盘访问权限（系统设置 → 隐私与安全性 → 完全磁盘访问权限）",
                }
            return EXIT_SKIP, {
                "ok": False,
                "skipped": "wx-needs-auth",
                "reason": err_s or "微信加密数据库尚未完成密钥授权",
            }
    except PermissionError as pex:
        return EXIT_SKIP, {
            "ok": False,
            "skipped": "wx-needs-fda",
            "reason": f"需要给「四象限桌面看板.app」开启完全磁盘访问权限: {pex}",
        }
    except Exception as ex:
        ex_s = str(ex)
        if "Operation not permitted" in ex_s or "Permission denied" in ex_s:
            return EXIT_SKIP, {
                "ok": False,
                "skipped": "wx-needs-fda",
                "reason": "需要给「四象限桌面看板.app」开启完全磁盘访问权限（系统设置 → 隐私与安全性 → 完全磁盘访问权限）",
            }
        return EXIT_SKIP, {
            "ok": False,
            "skipped": "wx-needs-auth",
            "reason": f"rion-wechat-cli 状态检查未就绪: {ex}",
        }

    now_dt = dt.datetime.now()
    today_tag = now_dt.strftime("%Y%m%d")
    out_dir = export_root / f"聊天记录{today_tag}"
    (out_dir / "单聊").mkdir(parents=True, exist_ok=True)
    (out_dir / "群聊").mkdir(parents=True, exist_ok=True)
    qw_common.seed_today_archive_from_previous(export_root, out_dir)

    cutoff_dt = now_dt - dt.timedelta(days=days) if days > 0 else None
    cutoff_ts = int(cutoff_dt.timestamp()) if cutoff_dt else 0
    since_str = cutoff_dt.strftime("%Y-%m-%d") if cutoff_dt else None

    # 若今天是新日期目录（尚无 _index.json），自动执行一次完整同步，防止新日期把历史会话缩水为 25 个
    if quick and not (out_dir / "_index.json").is_file():
        quick = False

    if quick:
        # 取消会话数量硬截断：0 = 无上限，全覆盖时间窗内所有活跃会话，未变更会话由脏检查直接跳过（0 写盘）
        max_msgs_per_chat = min(max_msgs_per_chat, 400)

    fetch_limit = (max_sessions * 2) if max_sessions > 0 else 20000
    raw_sessions = rwr.sessions(db, fetch_limit, None, None)
    index_rows: list[dict[str, Any]] = []
    used_files: set[str] = set()
    exported_msgs = 0

    skip_prefixes = (
        "gh_",
        "notifymessage",
        "weixin",
        "fmessage",
        "filehelper",
        "newsapp",
        "qmessage",
        "floatbottle",
        "shakeapp",
        "medianote",
        "qqmail",
        "tmessage",
        "brandsessionholder",
        "brandservicesessionholder",
        "message_fold",
        "mphelper",
    )

    ex_keys: set[str] = set()
    ex_titles: set[str] = set()
    try:
        import task_manager
        ex_keys, ex_titles = task_manager.get_sync_excluded_sets()
    except Exception:
        pass

    wx_media = build_wx_media_ctx()
    idx_path_pre = out_dir / "_index.json"
    prev_wx_by_user: dict[str, dict[str, Any]] = {}
    if idx_path_pre.is_file():
        try:
            for r in json.loads(idx_path_pre.read_text(encoding="utf-8")):
                u = str(r.get("user") or "")
                if u and not u.startswith("qq_"):
                    prev_wx_by_user[u] = r
        except Exception:
            prev_wx_by_user = {}
    skipped_unchanged = 0

    total_raw = max(1, len(raw_sessions))
    for s_idx, sess in enumerate(raw_sessions, 1):
        if max_sessions > 0 and len(index_rows) >= max_sessions:
            break
        if s_idx == 1 or s_idx % 10 == 0 or s_idx == total_raw:
            pct_wx = min(98, max(5, int(s_idx * 95 / total_raw)))
            print(f"SYNC_PROGRESS: {pct_wx} 正在增量扫描微信会话 {s_idx}/{total_raw}（已跳过未变更 {skipped_unchanged}）", file=sys.stderr, flush=True)
        username = str(sess.get("username") or "").strip()
        if not username or username.startswith(skip_prefixes) or username in ex_keys:
            continue
        disp_pre = str(sess.get("display_name") or "").strip()
        if disp_pre and disp_pre in ex_titles:
            continue
        ctype = str(sess.get("chat_type") or "")
        is_group = ctype == "group" or username.endswith("@chatroom")
        if ctype not in {"private", "group"} and not is_group:
            continue

        ts_val = int(sess.get("last_timestamp") or sess.get("sort_timestamp") or 0)
        if ts_val > 10_000_000_000:
            ts_val //= 1000
        if cutoff_ts and ts_val and ts_val < cutoff_ts:
            continue

        prev_wx = prev_wx_by_user.get(username)
        prev_wx_target = min(int(prev_wx.get("total_count") or prev_wx.get("count") or 0), max_msgs_per_chat) if prev_wx else 0
        prev_wx_cov = int(prev_wx.get("fetch_cap") or 0) if prev_wx else 0
        prev_wx_exp = int(prev_wx.get("exported_count") or 0) if prev_wx else 0
        wx_cap_ok = bool(
            quick
            or (prev_wx_cov >= max_msgs_per_chat)
            or (prev_wx_target > 0 and prev_wx_exp >= max(1, int(prev_wx_target * 0.65)))
        )
        if (
            prev_wx
            and prev_wx.get("file")
            and (out_dir / str(prev_wx["file"])).is_file()
            and ts_val > 0
            and int(prev_wx.get("last") or 0) >= ts_val
            and prev_wx_exp > 0
            and wx_cap_ok
        ):
            reused = dict(prev_wx)
            reused["unread"] = int(sess.get("unread_count") or 0)
            if disp_pre:
                reused["title"] = disp_pre
            used_files.add(str(reused["file"]).lower())
            index_rows.append(reused)
            skipped_unchanged += 1
            continue

        try:
            rows = rwr.timeline(db, username, max_msgs_per_chat, 0, since_str, None)
        except Exception:
            continue
        if not rows:
            continue

        rows.sort(key=lambda r: (int(r.get("create_time") or 0), int(r.get("local_id") or 0)))

        title = str(sess.get("display_name") or rows[0].get("chat") or username).strip()
        cat = "群聊" if is_group else "单聊"
        md5_hex = hashlib.md5(username.encode("utf-8")).hexdigest()[:8]
        safe_name = sanitize_filename(title, md5_hex)
        rel_file = f"{cat}/{safe_name}.md"
        if rel_file.lower() in used_files:
            rel_file = f"{cat}/{safe_name}_{md5_hex[:6]}.md"
        used_files.add(rel_file.lower())

        lines = [f"# {title}", "", "---", ""]
        first_ts = 0
        last_ts = 0
        msg_count = 0
        last_summary = ""

        for r in rows:
            ct = int(r.get("create_time") or 0)
            if ct > 10_000_000_000:
                ct //= 1000
            lid = int(r.get("local_id") or 0)
            text = clean_wechat_text(str(r.get("text") or ""), wx_media, chat_username=username, local_id=lid, create_time=ct)
            if not text:
                continue
            if ct > 0:
                t_str = dt.datetime.fromtimestamp(ct).strftime("%Y-%m-%d %H:%M:%S")
            else:
                raw_t = str(r.get("time") or "").strip().replace("T", " ")
                t_str = raw_t[:19] if len(raw_t) >= 19 else "1970-01-01 00:00:00"
            if r.get("from_me"):
                sender = str(r.get("sender") or "我").strip() or "我"
            else:
                sender = str(r.get("sender") or (title if not is_group else "群成员")).strip()
            lines.append(f"**[{t_str}] {sender}**: {text}")
            if not first_ts and ct > 0:
                first_ts = ct
            if ct > 0:
                last_ts = ct
            last_summary = _summarize_wx_media(text)
            msg_count += 1

        if msg_count == 0:
            continue

        with (out_dir / rel_file).open("w", encoding="utf-8", newline="\n") as fh:
            fh.write("\n".join(lines) + "\n")
        # 群/联系人改名后清理当天目录里的旧文件名孤儿文件
        if prev_wx and prev_wx.get("file") and str(prev_wx["file"]) != rel_file:
            old_p = out_dir / str(prev_wx["file"])
            try:
                if old_p.is_file() and str(prev_wx["file"]).lower() not in used_files:
                    old_p.unlink()
            except Exception:
                pass
        exported_msgs += msg_count

        real_total = max(_count_wechat_chat_total(db, rwr, username), msg_count)
        index_rows.append(
            {
                "user": username,
                "cat": cat,
                "title": title,
                "file": rel_file,
                "count": real_total,
                "total_count": real_total,
                "exported_count": msg_count,
                "fetch_cap": max_msgs_per_chat,
                "unread": int(sess.get("unread_count") or 0),
                "first": first_ts,
                "last": last_ts or ts_val,
                "summary": last_summary or str(sess.get("summary") or "").strip()[:120],
            }
        )

    # 导出真实微信头像到本地缓存与映射表（原子合并，绝不清空 QQ 头像）
    avatars_dir = qw_common.avatars_dir()
    avatars_written = 0
    if not quick or not (avatars_dir / "_avatars.json").is_file():
        avatars_written = export_wechat_avatars(db, avatars_dir, rwr=rwr)

    # 与已有归档合并写入同一个 _index.json（quick 模式保留其余未重刷的历史微信会话与 QQ 条目）
    idx_path = out_dir / "_index.json"
    keep_rows: list[dict[str, Any]] = []
    new_users = {str(r.get("user") or "") for r in index_rows}
    if idx_path.is_file():
        try:
            old_rows = json.loads(idx_path.read_text(encoding="utf-8"))
            for r in old_rows:
                u = str(r.get("user") or "")
                if u.startswith("qq_"):
                    keep_rows.append(r)
                elif quick and u and u not in new_users:
                    keep_rows.append(r)
        except Exception:
            keep_rows = []

    merged = index_rows + keep_rows
    merged.sort(key=lambda r: int(r.get("last") or 0), reverse=True)
    tmp_idx = out_dir / f"._index.wx.{os.getpid()}.tmp"
    tmp_idx.write_text(json.dumps(merged, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp_idx, idx_path)

    return 0, {
        "ok": True,
        "quick": quick,
        "output_dir": str(out_dir),
        "chat_count": len(merged),
        "updated_chats": len(index_rows),
        "written_chats": len(index_rows) - skipped_unchanged,
        "skipped_unchanged": skipped_unchanged,
        "message_count": exported_msgs,
        "avatars_written": avatars_written,
        "days": days,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="通过 rion-wechat-cli 只读导出 macOS 微信 4.x 归档")
    parser.add_argument("--export-root", default=str(qw_common.default_export_root()))
    parser.add_argument("--days", type=int, default=60, help="同步最近多少天活跃会话（默认 60 天）")
    parser.add_argument("--max-sessions", type=int, default=0, help="最多同步多少个会话（0=无上限，全覆盖时间窗内所有活跃群聊与私聊）")
    parser.add_argument("--max-msgs", type=int, default=1500, help="每个会话最多读取多少条消息（默认 1500）")
    parser.add_argument("--quick", action="store_true", help="全覆盖脏检查增量快刷模式（扫描全部活跃会话，未变更 0 写盘）")
    parser.add_argument("--no-qq", action="store_true", help="仅同步微信，不自动联动调用 sync_qq_to_archive.py（避免上层编排重复跑两遍 QQ）")
    args = parser.parse_args()

    code, payload = sync_from_rion(
        Path(args.export_root),
        days=args.days,
        max_sessions=args.max_sessions,
        max_msgs_per_chat=args.max_msgs,
        quick=args.quick,
    )
    # 若本机已配置 QQ 只读密钥且未指定 --no-qq，自动联动静默快刷 QQ 最新消息与未读数（不影响微信主流程）
    if code == 0 and not args.no_qq:
        qq_sync_py = Path(__file__).resolve().parent / "sync_qq_to_archive.py"
        qq_key_file = Path.home() / ".quadrant_workbench" / "qq" / "qq_dbkey.json"
        if qq_sync_py.is_file() and qq_key_file.is_file():
            try:
                qq_cmd = [sys.executable, "-X", "utf8", str(qq_sync_py), "--export-root", str(args.export_root)]
                if args.quick:
                    qq_cmd.append("--quick")
                qq_proc = subprocess.run(qq_cmd, capture_output=True, text=True, timeout=120)
                if qq_proc.returncode == 0:
                    qq_data = json.loads(qq_proc.stdout.strip() or "{}")
                    payload["qq_synced"] = bool(qq_data.get("ok"))
                    payload["qq_chat_count"] = qq_data.get("qq_chat_count", 0)
            except Exception:
                payload["qq_synced"] = False
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    sys.exit(code)


if __name__ == "__main__":
    main()
