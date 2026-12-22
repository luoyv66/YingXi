#!/usr/bin/env python3
"""
单会话直读全量/零缺口增量消息读取器（100% 本地只读，复用 rion-wechat-cli venv）。
- 解决定时快刷（--quick 仅导出最近 200~300 条）导致的“全盘剖析不全”和“新增超过 300 条出现缺口”问题；
- QQ：直连临时剥头 nt_msg.db 快照 + WAL/SHM，按 gid / peer_uid 读取全部或 after_ts 之后的全部消息；
- 微信：通过 rion_wechat_reader 只读读取指定 username 的全部或 after_ts 之后的全部消息。
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import shutil
import sqlite3
import sys
import tempfile
from pathlib import Path
from typing import Any

_RION_VENV_PY = Path.home() / ".local" / "share" / "rion-wechat-cli" / "venv" / "bin" / "python"
if _RION_VENV_PY.is_file() and Path(sys.executable).resolve() != _RION_VENV_PY.resolve():
    os.execv(str(_RION_VENV_PY), [str(_RION_VENV_PY), "-X", "utf8", *sys.argv])

TOOLS_DIR = Path(__file__).resolve().parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import qw_common
import sync_qq_to_archive as sqq
import sync_rion_wechat_to_archive as swx


def _open_qq_live_msg_db(_td: Path | None = None) -> tuple[Any, dict[str, str], dict[int, str], int, str]:
    cache = qw_common.private_dir("qq", "QuadrantQQSync", ("qq_keys.json",))
    mac_dbkey = sqq.load_mac_dbkey(cache)
    nt_dir = sqq.find_qq_nt_db_dir()
    src_msg = nt_dir / "nt_msg.db"
    if not src_msg.is_file():
        raise FileNotFoundError("未找到 QQ nt_msg.db")

    uid_names, qq_names = sqq.load_qq_profiles(cache / "decrypted" / "profile_info.db")
    stripped_msg = sqq.prepare_qq_msg_snapshot(src_msg)

    con = sqq.open_qq_db(stripped_msg, mac_dbkey)
    my_uin = 0
    my_uid = ""
    try:
        kf = cache / "qq_dbkey.json"
        if kf.is_file():
            my_uin = int(json.loads(kf.read_text(encoding="utf-8")).get("uin") or 0)
        if my_uin:
            r_me = con.execute('SELECT "40020" FROM c2c_msg_table WHERE "40033" = ? AND "40020" != "" LIMIT 1', (my_uin,)).fetchone()
            if not r_me:
                r_me = con.execute('SELECT "40020" FROM group_msg_table WHERE "40033" = ? AND "40020" != "" LIMIT 1', (my_uin,)).fetchone()
            if r_me:
                my_uid = str(r_me[0] or "").strip()
    except Exception:
        pass
    return con, uid_names, qq_names, my_uin, my_uid


def _build_qq_uid_to_uin_fast(con: Any) -> dict[str, int]:
    cache = qw_common.private_dir("qq", "QuadrantQQSync", ("qq_keys.json",))
    prof_db = cache / "decrypted" / "profile_info.db"
    uid_to_uin: dict[str, int] = {}
    if prof_db.is_file():
        try:
            pcon = sqlite3.connect(f"file:{prof_db}?mode=ro", uri=True)
            try:
                for uid, qq_num in pcon.execute('SELECT "1000", "1002" FROM profile_info_v6'):
                    if uid and qq_num:
                        try:
                            iv = int(qq_num)
                            if iv > 10000:
                                uid_to_uin[str(uid).strip()] = iv
                        except Exception:
                            pass
            finally:
                pcon.close()
        except Exception:
            pass
    try:
        for s_uid, max_uin in con.execute(
            'SELECT "40020", MAX("40033") FROM group_msg_table WHERE "40020" != "" AND "40033" > 10000 GROUP BY "40020"'
        ).fetchall():
            su = str(s_uid or "").strip()
            if su and max_uin and int(max_uin) > 10000:
                uid_to_uin[su] = int(max_uin)
    except Exception:
        pass
    return uid_to_uin


def fetch_qq_history(username: str, after_ts: int = 0, max_msgs: int = 60000) -> dict[str, Any]:
    is_grp = username.startswith("qq_grp_")
    is_c2c = username.startswith("qq_c2c_")
    if not (is_grp or is_c2c):
        return {"ok": False, "reason": f"非 QQ 会话标识: {username}"}
    peer_id = username.replace("qq_grp_", "", 1) if is_grp else username.replace("qq_c2c_", "", 1)

    with tempfile.TemporaryDirectory() as td_str:
        con, uid_names, qq_names, my_uin, my_uid = _open_qq_live_msg_db(Path(td_str))
        try:
            if is_grp:
                total_all = int(
                    con.execute(
                        'SELECT COUNT(*) FROM group_msg_table WHERE COALESCE(NULLIF("40021", ""), CAST("40027" AS TEXT), CAST("40030" AS TEXT)) = ?',
                        (peer_id,),
                    ).fetchone()[0]
                    or 0
                )
                rows = con.execute(
                    """
                    SELECT "40020", "40033", "40050", "40090", "40093", "40800"
                    FROM group_msg_table
                    WHERE COALESCE(NULLIF("40021", ''), CAST("40027" AS TEXT), CAST("40030" AS TEXT)) = ?
                      AND "40050" > ?
                    ORDER BY "40050" DESC, "40001" DESC
                    LIMIT ?
                    """,
                    (peer_id, after_ts, max_msgs),
                ).fetchall()
                rows.reverse()
                uid_to_uin = _build_qq_uid_to_uin_fast(con)
                new_avs: dict[str, str] = {}
                msgs = []
                for s_uid, s_num, ts, card, nick_self, body in rows:
                    content = sqq.decode_qq_message_body(body, media_ctx=None)
                    if not content:
                        continue
                    is_me = (my_uin and s_num and int(s_num) == my_uin) or (my_uid and str(s_uid or "") == my_uid)
                    su = str(s_uid or "").strip()
                    uin_v = int(s_num) if (s_num and int(s_num) > 10000) else uid_to_uin.get(su, 0)
                    sender = (
                        "我"
                        if is_me
                        else (
                            (card or "").strip()
                            or uid_names.get(su)
                            or (qq_names.get(uin_v) if uin_v else None)
                            or (nick_self or "").strip()
                            or str(s_num or s_uid or "群成员")
                        )
                    )
                    av_url = ""
                    if is_me and my_uin and int(my_uin) > 10000:
                        av_url = f"https://q1.qlogo.cn/g?b=qq&nk={int(my_uin)}&s=100"
                    elif uin_v > 10000:
                        av_url = f"https://q1.qlogo.cn/g?b=qq&nk={uin_v}&s=100"
                        if sender and sender not in ("群成员", "系统消息", "未知"):
                            new_avs[sender] = av_url
                    ct = int(ts or 0)
                    t_str = dt.datetime.fromtimestamp(ct).strftime("%Y-%m-%d %H:%M:%S") if ct > 0 else "1970-01-01 00:00:00"
                    msgs.append({"time": t_str, "ts": ct, "sender": sender, "content": content, "avatar": av_url})
                if new_avs:
                    qw_common.merge_avatars_map(new_avs, prefer_new=False)
            else:
                # peer_id 可能是 peer_uid 或 peer_num
                total_all = int(
                    con.execute(
                        'SELECT COUNT(*) FROM c2c_msg_table WHERE "40021" = ? OR CAST("40030" AS TEXT) = ?',
                        (peer_id, peer_id),
                    ).fetchone()[0]
                    or 0
                )
                rows = con.execute(
                    """
                    SELECT "40020", "40033", "40050", "40093", "40800"
                    FROM c2c_msg_table
                    WHERE ("40021" = ? OR CAST("40030" AS TEXT) = ?) AND "40050" > ?
                    ORDER BY "40050" DESC, "40001" DESC
                    LIMIT ?
                    """,
                    (peer_id, peer_id, after_ts, max_msgs),
                ).fetchall()
                rows.reverse()
                msgs = []
                for s_uid, s_num, ts, nick_self, body in rows:
                    content = sqq.decode_qq_message_body(body, media_ctx=None)
                    if not content:
                        continue
                    is_me = (my_uin and s_num and int(s_num) == my_uin) or (my_uid and str(s_uid or "") == my_uid)
                    sender = (
                        "我"
                        if is_me
                        else (
                            uid_names.get(str(s_uid))
                            or (qq_names.get(int(s_num)) if s_num else None)
                            or (nick_self or "").strip()
                            or str(s_num or s_uid or "未知")
                        )
                    )
                    ct = int(ts or 0)
                    t_str = dt.datetime.fromtimestamp(ct).strftime("%Y-%m-%d %H:%M:%S") if ct > 0 else "1970-01-01 00:00:00"
                    msgs.append({"time": t_str, "ts": ct, "sender": sender, "content": content})

            return {
                "ok": True,
                "source": "qq_db",
                "username": username,
                "totalAll": total_all,
                "returned": len(msgs),
                "messages": msgs,
            }
        finally:
            con.close()


def _count_wechat_total_msgs(db: Any, rwr: Any, username: str) -> int:
    tbl = rwr.message_table(username)
    total = 0
    for mdb in getattr(db, "message_dbs", []) or []:
        try:
            with db.connect(Path(mdb)) as conn:
                hit = conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (tbl,)).fetchone()
                if hit:
                    c = conn.execute(f'SELECT COUNT(*) FROM "{tbl}"').fetchone()[0]
                    total += int(c or 0)
        except Exception:
            continue
    return total


def fetch_wechat_history(username: str, after_ts: int = 0, max_msgs: int = 40000) -> dict[str, Any]:
    rwr = swx.load_rion_module()
    if rwr is None:
        return {"ok": False, "reason": "rion-wechat-cli 未安装"}
    if not swx.RION_CONFIG_JSON.is_file():
        return {"ok": False, "reason": "rion-wechat-cli 尚未配置密钥"}
    try:
        db = rwr.DatabaseSet(swx.RION_CONFIG_JSON)
    except Exception as exc:
        return {"ok": False, "reason": f"打开微信只读库失败: {exc}"}
    try:
        total_all = _count_wechat_total_msgs(db, rwr, username)
        since_str = dt.datetime.fromtimestamp(after_ts).strftime("%Y-%m-%d") if after_ts > 0 else None
        wx_media = swx.build_wx_media_ctx()
        rows = rwr.timeline(db, username, max_msgs, 0, since_str, None)
        rows.sort(key=lambda r: (int(r.get("create_time") or 0), int(r.get("local_id") or 0)))
        av_existing = qw_common.load_avatars_map()
        msgs = []
        for r in rows:
            ct = int(r.get("create_time") or 0)
            if ct > 10_000_000_000:
                ct //= 1000
            if after_ts > 0 and ct <= after_ts:
                continue
            lid = int(r.get("local_id") or 0)
            text = swx.clean_wechat_text(str(r.get("text") or ""), wx_media, chat_username=username, local_id=lid, create_time=ct)
            if not text:
                continue
            t_str = dt.datetime.fromtimestamp(ct).strftime("%Y-%m-%d %H:%M:%S") if ct > 0 else str(r.get("time") or "")[:19]
            if r.get("from_me"):
                sender = str(r.get("sender") or "我").strip() or "我"
            else:
                sender = str(r.get("sender") or "对方").strip() or "对方"
            s_wxid = str(r.get("sender_username") or r.get("real_sender") or "").strip()
            av_url = qw_common.normalize_avatar_url(
                av_existing.get(s_wxid) or av_existing.get(sender) or (av_existing.get(username) if not username.endswith("@chatroom") and not r.get("from_me") else "") or ""
            )
            msgs.append({"time": t_str, "ts": ct, "sender": sender, "content": text, "avatar": av_url})
        return {
            "ok": True,
            "source": "wechat_db",
            "username": username,
            "totalAll": max(total_all, len(msgs)),
            "returned": len(msgs),
            "messages": msgs,
        }
    except Exception as exc:
        return {"ok": False, "reason": f"读取微信历史失败: {exc}"}


def _fast_clean_wechat_plaintext(raw: str) -> str:
    """雷达专用极速纯文本清洗：零文件系统/媒体目录查盘，仅保留有语义价值的纯文字内容。"""
    s = str(raw or "").strip()
    if not s:
        return ""
    if s.startswith("<msg>") or s.startswith("<?xml"):
        # 仅提取常见引用/文章标题，跳过整段 XML 噪声
        m_title = re.search(r"<title>(?:<!\[CDATA\[)?(.*?)(?:\]\]>)?</title>", s, re.S)
        m_des = re.search(r"<des>(?:<!\[CDATA\[)?(.*?)(?:\]\]>)?</des>", s, re.S)
        m_url = re.search(r"<url>(?:<!\[CDATA\[)?(https?://[^<\]]+)(?:\]\]>)?</url>", s, re.S)
        parts = []
        if m_title and m_title.group(1).strip():
            parts.append(m_title.group(1).strip()[:120])
        if m_des and m_des.group(1).strip():
            parts.append(m_des.group(1).strip()[:120])
        if m_url and m_url.group(1).strip():
            parts.append(m_url.group(1).strip()[:200])
        return " | ".join(parts)
    # 剥离内联媒体占位符
    s = re.sub(r"\[\[(?:IMG|FACE|VIDEO|FILE)\|[^\]]+\]\]", "", s).strip()
    return s


class RadarDbPool:
    """
    目标雷达专用「单连接复用 + 纯文本极速通道」上下文管理器：
    - 整个全库扫描期间仅打开 1 次 QQ SQLCipher 连接与 1 次微信 DatabaseSet；
    - 彻底跳过 build_wx_media_ctx() 全盘扫媒体、跳过 _avatars.json 读写、跳过全表 COUNT(*)/GROUP BY；
    - 将 100+ 群全史读取从十余分钟压缩至数秒，且保持零拷贝零磁盘擦写。
    """

    def __init__(self) -> None:
        self._qq_inited = False
        self._qq_con: Any = None
        self._qq_uid_names: dict[str, str] = {}
        self._qq_names: dict[int, str] = {}
        self._qq_my_uin: int = 0
        self._qq_my_uid: str = ""

        self._wx_inited = False
        self._wx_rwr: Any = None
        self._wx_db: Any = None

    def __enter__(self) -> "RadarDbPool":
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self.close()

    def close(self) -> None:
        if self._qq_con is not None:
            try:
                self._qq_con.close()
            except Exception:
                pass
            self._qq_con = None

    def _ensure_qq(self) -> bool:
        if self._qq_inited:
            return self._qq_con is not None
        self._qq_inited = True
        try:
            con, uid_names, qq_names, my_uin, my_uid = _open_qq_live_msg_db(None)
            self._qq_con = con
            self._qq_uid_names = uid_names
            self._qq_names = qq_names
            self._qq_my_uin = my_uin
            self._qq_my_uid = my_uid
            return True
        except Exception:
            self._qq_con = None
            return False

    def _ensure_wx(self) -> bool:
        if self._wx_inited:
            return self._wx_db is not None and self._wx_rwr is not None
        self._wx_inited = True
        try:
            rwr = swx.load_rion_module()
            if rwr is None or not swx.RION_CONFIG_JSON.is_file():
                return False
            self._wx_rwr = rwr
            self._wx_db = rwr.DatabaseSet(swx.RION_CONFIG_JSON)
            return True
        except Exception:
            self._wx_db = None
            return False

    def fetch_plaintext_messages(
        self,
        platform: str,
        username: str,
        after_ts: int = 0,
        max_msgs: int = 18000,
    ) -> dict[str, Any]:
        uname = str(username or "").strip()
        if not uname:
            return {"ok": False, "messages": []}

        if platform == "qq" and uname.startswith(("qq_grp_", "qq_c2c_")):
            if not self._ensure_qq() or self._qq_con is None:
                return {"ok": False, "messages": []}
            is_grp = uname.startswith("qq_grp_")
            peer_id = uname.replace("qq_grp_", "", 1) if is_grp else uname.replace("qq_c2c_", "", 1)
            con = self._qq_con
            uid_names = self._qq_uid_names
            qq_names = self._qq_names
            my_uin = self._qq_my_uin
            my_uid = self._qq_my_uid
            try:
                if is_grp:
                    rows = con.execute(
                        """
                        SELECT "40020", "40033", "40050", "40090", "40093", "40800"
                        FROM group_msg_table
                        WHERE COALESCE(NULLIF("40021", ''), CAST("40027" AS TEXT), CAST("40030" AS TEXT)) = ?
                          AND "40050" > ?
                        ORDER BY "40050" DESC, "40001" DESC
                        LIMIT ?
                        """,
                        (peer_id, after_ts, max_msgs),
                    ).fetchall()
                    rows.reverse()
                    msgs: list[dict[str, Any]] = []
                    for s_uid, s_num, ts, card, nick_self, body in rows:
                        content = sqq.decode_qq_message_body(body, media_ctx=None)
                        if not content or len(content) < 4:
                            continue
                        is_me = (my_uin and s_num and int(s_num) == my_uin) or (my_uid and str(s_uid or "") == my_uid)
                        su = str(s_uid or "").strip()
                        uin_v = int(s_num) if (s_num and int(s_num) > 10000) else 0
                        sender = (
                            "我" if is_me else (
                                (card or "").strip()
                                or uid_names.get(su)
                                or (qq_names.get(uin_v) if uin_v else None)
                                or (nick_self or "").strip()
                                or str(s_num or s_uid or "群成员")
                            )
                        )
                        ct = int(ts or 0)
                        t_str = dt.datetime.fromtimestamp(ct).strftime("%Y-%m-%d %H:%M:%S") if ct > 0 else "1970-01-01 00:00:00"
                        msgs.append({"time": t_str, "ts": ct, "sender": sender, "content": content})
                else:
                    rows = con.execute(
                        """
                        SELECT "40020", "40033", "40050", "40093", "40800"
                        FROM c2c_msg_table
                        WHERE ("40021" = ? OR CAST("40030" AS TEXT) = ?) AND "40050" > ?
                        ORDER BY "40050" DESC, "40001" DESC
                        LIMIT ?
                        """,
                        (peer_id, peer_id, after_ts, max_msgs),
                    ).fetchall()
                    rows.reverse()
                    msgs = []
                    for s_uid, s_num, ts, nick_self, body in rows:
                        content = sqq.decode_qq_message_body(body, media_ctx=None)
                        if not content or len(content) < 4:
                            continue
                        is_me = (my_uin and s_num and int(s_num) == my_uin) or (my_uid and str(s_uid or "") == my_uid)
                        sender = (
                            "我" if is_me else (
                                uid_names.get(str(s_uid))
                                or (qq_names.get(int(s_num)) if s_num else None)
                                or (nick_self or "").strip()
                                or str(s_num or s_uid or "未知")
                            )
                        )
                        ct = int(ts or 0)
                        t_str = dt.datetime.fromtimestamp(ct).strftime("%Y-%m-%d %H:%M:%S") if ct > 0 else "1970-01-01 00:00:00"
                        msgs.append({"time": t_str, "ts": ct, "sender": sender, "content": content})
                return {"ok": True, "source": "qq_pool", "messages": msgs}
            except Exception as exc:
                return {"ok": False, "reason": str(exc), "messages": []}

        if platform == "wechat":
            if not self._ensure_wx():
                return {"ok": False, "messages": []}
            try:
                since_str = dt.datetime.fromtimestamp(after_ts).strftime("%Y-%m-%d") if after_ts > 0 else None
                rows = self._wx_rwr.timeline(self._wx_db, uname, max_msgs, 0, since_str, None)
                rows.sort(key=lambda r: (int(r.get("create_time") or 0), int(r.get("local_id") or 0)))
                msgs = []
                for r in rows:
                    ct = int(r.get("create_time") or 0)
                    if ct > 10_000_000_000:
                        ct //= 1000
                    if after_ts > 0 and ct <= after_ts:
                        continue
                    text = _fast_clean_wechat_plaintext(str(r.get("text") or ""))
                    if not text or len(text) < 4:
                        continue
                    t_str = dt.datetime.fromtimestamp(ct).strftime("%Y-%m-%d %H:%M:%S") if ct > 0 else str(r.get("time") or "")[:19]
                    sender = str(r.get("sender") or ("我" if r.get("from_me") else "对方")).strip() or ("我" if r.get("from_me") else "对方")
                    msgs.append({"time": t_str, "ts": ct, "sender": sender, "content": text})
                return {"ok": True, "source": "wx_pool", "messages": msgs}
            except Exception as exc:
                return {"ok": False, "reason": str(exc), "messages": []}

        return {"ok": False, "messages": []}


def fetch_qq_group_members(username: str) -> dict[str, Any]:
    if not username.startswith("qq_grp_"):
        return {"ok": False, "reason": f"非 QQ 群会话: {username}"}
    peer_id = username.replace("qq_grp_", "", 1)
    skip_names = qw_common.owner_skip_names()
    with tempfile.TemporaryDirectory() as td_str:
        con, uid_names, qq_names, my_uin, my_uid = _open_qq_live_msg_db(Path(td_str))
        try:
            total_all = int(
                con.execute(
                    'SELECT COUNT(*) FROM group_msg_table WHERE COALESCE(NULLIF("40021", ""), CAST("40027" AS TEXT), CAST("40030" AS TEXT)) = ?',
                    (peer_id,),
                ).fetchone()[0]
                or 0
            )
            rows = con.execute(
                """
                SELECT "40020", "40033", MAX("40090"), MAX("40093"), COUNT(*) AS cnt, MAX("40050") AS last_ts
                FROM group_msg_table
                WHERE COALESCE(NULLIF("40021", ''), CAST("40027" AS TEXT), CAST("40030" AS TEXT)) = ?
                GROUP BY "40020", "40033"
                ORDER BY cnt DESC
                """,
                (peer_id,),
            ).fetchall()
            uid_to_uin = _build_qq_uid_to_uin_fast(con)
            new_avs: dict[str, str] = {}
            by_name: dict[str, dict[str, Any]] = {}
            latest_all_ts = 0
            for s_uid, s_num, card, nick_self, cnt, lts in rows:
                ct = int(lts or 0)
                if ct > latest_all_ts:
                    latest_all_ts = ct
                is_me = (my_uin and s_num and int(s_num) == my_uin) or (my_uid and str(s_uid or "") == my_uid)
                if is_me:
                    continue
                su = str(s_uid or "").strip()
                uin_v = int(s_num) if (s_num and int(s_num) > 10000) else uid_to_uin.get(su, 0)
                sender = (
                    (card or "").strip()
                    or uid_names.get(su)
                    or (qq_names.get(uin_v) if uin_v else None)
                    or (nick_self or "").strip()
                    or str(s_num or s_uid or "")
                ).strip()
                if not sender or sender in skip_names:
                    continue
                av_url = f"https://q1.qlogo.cn/g?b=qq&nk={uin_v}&s=100" if uin_v > 10000 else ""
                if av_url:
                    new_avs[sender] = av_url
                d_str = dt.datetime.fromtimestamp(ct).strftime("%Y-%m-%d") if ct > 0 else ""
                rec = by_name.get(sender)
                if not rec:
                    by_name[sender] = {"count": int(cnt or 0), "lastDate": d_str, "lastTs": ct, "avatar": av_url}
                else:
                    rec["count"] += int(cnt or 0)
                    if av_url and not rec.get("avatar"):
                        rec["avatar"] = av_url
                    if ct >= rec["lastTs"]:
                        rec["lastTs"] = ct
                        if d_str:
                            rec["lastDate"] = d_str
                        if av_url:
                            rec["avatar"] = av_url
            if new_avs:
                qw_common.merge_avatars_map(new_avs, prefer_new=False)
            ranked = sorted(by_name.items(), key=lambda kv: (-kv[1]["count"], kv[0]))
            members = [
                {"name": nm, "count": info["count"], "lastDate": info["lastDate"], "avatar": info.get("avatar") or ""}
                for nm, info in ranked
            ]
            return {
                "ok": True,
                "source": "qq_db",
                "username": username,
                "totalAll": total_all,
                "latestTs": latest_all_ts,
                "members": members,
            }
        finally:
            con.close()


def fetch_wechat_group_members(username: str) -> dict[str, Any]:
    rwr = swx.load_rion_module()
    if rwr is None or not swx.RION_CONFIG_JSON.is_file():
        return {"ok": False, "reason": "rion-wechat-cli 未就绪"}
    try:
        db = rwr.DatabaseSet(swx.RION_CONFIG_JSON)
    except Exception as exc:
        return {"ok": False, "reason": f"打开微信只读库失败: {exc}"}

    self_uname = str(getattr(db, "self_username", "") or "").strip()
    skip_names = qw_common.owner_skip_names()

    # 1. Load complete chatroom member roster from contact.db (includes silent/lurking members!)
    roster_by_wxid: dict[str, str] = {}
    try:
        gm = rwr.group_members(db, username, 5000, 0)
        for m in (gm.get("members") or []):
            wxid = str(m.get("username") or "").strip()
            if not wxid or (self_uname and wxid == self_uname):
                continue
            disp = str(m.get("display_name") or m.get("remark") or m.get("nick_name") or wxid).strip()
            if disp and disp not in skip_names:
                roster_by_wxid[wxid] = disp
    except Exception:
        pass

    # Also build fallback wxid -> remark/nick & small/big_head_url from contact.db (contact + stranger)
    contact_names: dict[str, str] = dict(roster_by_wxid)
    contact_head_urls: dict[str, str] = {}
    if getattr(db, "contact_db", None) and Path(db.contact_db).exists():
        try:
            with db.connect(Path(db.contact_db)) as cconn:
                for tbl_nm in ("contact", "stranger"):
                    try:
                        cols = {c[1] for c in cconn.execute(f"PRAGMA table_info({tbl_nm})").fetchall()}
                        if not cols:
                            continue
                        sel_surl = "small_head_url" if "small_head_url" in cols else "''"
                        sel_burl = "big_head_url" if "big_head_url" in cols else "''"
                        for row in cconn.execute(f"SELECT username, remark, nick_name, {sel_surl}, {sel_burl} FROM {tbl_nm}").fetchall():
                            u = str(row[0] or "").strip()
                            disp = str(row[1] or row[2] or "").strip()
                            hurl = qw_common.normalize_avatar_url(str(row[3] or row[4] or "").strip())
                            if u and disp and u not in contact_names:
                                contact_names[u] = disp
                            if u and hurl and u not in contact_head_urls:
                                contact_head_urls[u] = hurl
                    except Exception:
                        continue
        except Exception:
            pass

    # 2. Fast SQL GROUP BY across message_*.db for exact all-time message counts per member
    tbl = rwr.message_table(username)
    total_all = 0
    latest_all_ts = 0
    stats_by_wxid: dict[str, dict[str, Any]] = {}
    for mdb in getattr(db, "message_dbs", []) or []:
        try:
            with db.connect(Path(mdb)) as conn:
                if not conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (tbl,)).fetchone():
                    continue
                c_tot = int(conn.execute(f'SELECT COUNT(*) FROM "{tbl}"').fetchone()[0] or 0)
                total_all += c_tot
                q = f"""
                    SELECT n.user_name, COUNT(*) AS cnt, MAX(m.create_time) AS last_ts
                    FROM "{tbl}" m
                    LEFT JOIN Name2Id n ON m.real_sender_id = n.rowid
                    GROUP BY m.real_sender_id
                """
                for row in conn.execute(q).fetchall():
                    wxid = str(row[0] or "").strip()
                    cnt = int(row[1] or 0)
                    ct = int(row[2] or 0)
                    if ct > 10_000_000_000:
                        ct //= 1000
                    if ct > latest_all_ts:
                        latest_all_ts = ct
                    if not wxid or (self_uname and wxid == self_uname):
                        continue
                    rec = stats_by_wxid.get(wxid)
                    if not rec:
                        stats_by_wxid[wxid] = {"count": cnt, "lastTs": ct}
                    else:
                        rec["count"] += cnt
                        if ct > rec["lastTs"]:
                            rec["lastTs"] = ct
        except Exception:
            continue

    # 3. Merge complete roster + all-time speakers, and sync group display_name -> wxid avatar URI
    av_existing = qw_common.load_avatars_map()
    new_wx_avs: dict[str, str] = {}
    by_display: dict[str, dict[str, Any]] = {}
    all_wxids = set(roster_by_wxid.keys()) | set(stats_by_wxid.keys())
    for wxid in all_wxids:
        if self_uname and wxid == self_uname:
            continue
        disp = contact_names.get(wxid) or wxid
        if not disp or disp in skip_names or disp.endswith("@chatroom"):
            continue
        av_url = qw_common.normalize_avatar_url(
            av_existing.get(wxid) or av_existing.get(disp) or contact_head_urls.get(wxid) or ""
        )
        if av_url:
            if wxid and av_existing.get(wxid) != av_url and not str(av_existing.get(wxid) or "").startswith("file://"):
                new_wx_avs[wxid] = av_url
            if disp and av_existing.get(disp) != av_url and not str(av_existing.get(disp) or "").startswith("file://"):
                new_wx_avs[disp] = av_url
        st = stats_by_wxid.get(wxid) or {"count": 0, "lastTs": 0}
        ct = int(st["lastTs"] or 0)
        d_str = dt.datetime.fromtimestamp(ct).strftime("%Y-%m-%d") if ct > 0 else ""
        prev = by_display.get(disp)
        if not prev:
            by_display[disp] = {"count": int(st["count"]), "lastDate": d_str, "lastTs": ct, "wxid": wxid, "avatar": av_url}
        else:
            prev["count"] += int(st["count"])
            if av_url and not prev.get("avatar"):
                prev["avatar"] = av_url
            if ct >= prev["lastTs"]:
                prev["lastTs"] = ct
                if d_str:
                    prev["lastDate"] = d_str
                if av_url:
                    prev["avatar"] = av_url

    if new_wx_avs:
        qw_common.merge_avatars_map(new_wx_avs, prefer_new=False)

    ranked = sorted(by_display.items(), key=lambda kv: (-kv[1]["count"], -kv[1]["lastTs"], kv[0]))
    members = [
        {"name": nm, "count": info["count"], "lastDate": info["lastDate"], "wxid": info["wxid"], "avatar": info.get("avatar") or ""}
        for nm, info in ranked
    ]
    return {
        "ok": True,
        "source": "wechat_db",
        "username": username,
        "totalAll": total_all,
        "rosterCount": len(roster_by_wxid),
        "latestTs": latest_all_ts,
        "members": members,
    }


def read_full_chat_history(chat_title_or_user: str, max_messages: int = 300) -> list[dict[str, Any]]:
    import wx_archive
    u = str(chat_title_or_user or "").strip()
    if not (u.startswith("qq_") or u.endswith("@chatroom") or u.startswith("wxid_")):
        chats, _ = wx_archive.load_catalog()
        for c in chats:
            t = str(c.get("title") or c.get("name") or "")
            if t == u or t.replace("[QQ] ", "") == u.replace("[QQ] ", ""):
                u = str(c.get("username") or "")
                break
    if not u:
        return []
    res = fetch_qq_history(u, max_msgs=max_messages) if u.startswith("qq_") else fetch_wechat_history(u, max_msgs=max_messages)
    return (res.get("messages") or []) if res.get("ok") else []


def main() -> None:
    parser = argparse.ArgumentParser(description="单会话直读全量/零缺口增量聊天历史")
    parser.add_argument("username", help="会话 username（qq_grp_... / qq_c2c_... / wxid_... / ...@chatroom）")
    parser.add_argument("--after-ts", type=int, default=0, help="仅读取该时间戳之后的新增消息（0 表示全量）")
    parser.add_argument("--max-msgs", type=int, default=50000, help="最多拉取消息条数")
    parser.add_argument("--members-only", action="store_true", help="毫秒级统计群聊全量成员与各自真实总发言数")
    args = parser.parse_args()

    try:
        if args.members_only:
            if args.username.startswith("qq_"):
                res = fetch_qq_group_members(args.username)
            else:
                res = fetch_wechat_group_members(args.username)
        elif args.username.startswith("qq_"):
            res = fetch_qq_history(args.username, after_ts=args.after_ts, max_msgs=args.max_msgs)
        else:
            res = fetch_wechat_history(args.username, after_ts=args.after_ts, max_msgs=args.max_msgs)
    except Exception as exc:
        res = {"ok": False, "reason": str(exc)}
    print(json.dumps(res, ensure_ascii=False))


if __name__ == "__main__":
    main()
