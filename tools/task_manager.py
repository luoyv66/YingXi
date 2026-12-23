#!/usr/bin/env python3
"""
四象限工作台 · 统一后台任务执行队列与双端同步调控引擎（里程碑二核心模块）
- 持久化保存同步调控策略（~/.quadrant_workbench/sync_policy.json）：
  * 会话/用户黑名单（支持「仅排除 AI 自动建档/分析」或「连同消息同步一并排除」）与重点优先白名单；
  * 无新增消息 0-Token 自动跳过、增量触发条数门槛（minNewMsgsForUpdate）、新会话首次建档门槛（minTotalMsgsForNew）与纳入策略；
  * 并发度限流（1~4 路并发，防上百会话同时打爆模型 API）、暂停/恢复队列、单任务取消与失败重试；
  * 后台定时增量同步与每日定时自动剖析调度器。
"""
from __future__ import annotations

import datetime as dt
import json
import os
import re
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path
from typing import Any

TOOLS_DIR = Path(__file__).resolve().parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import qw_common  # noqa: E402

_RION_VENV_PY = Path.home() / ".local" / "share" / "rion-wechat-cli" / "venv" / "bin" / "python"

OFFICIAL_OR_NOISE_KEYWORDS = (
    "公众号",
    "服务号",
    "微信团队",
    "微信支付",
    "文件传输助手",
    "腾讯新闻",
    "QQ邮箱提醒",
    "订阅号",
    "系统通知",
    "验证消息",
    "王者荣耀",
    "京东",
    "拼多多",
    "顺丰速运",
    "菜鸟",
)

DEFAULT_POLICY: dict[str, Any] = {
    "concurrency": 2,
    "skipZeroNew": True,
    "minNewMsgsForUpdate": 15,
    "minTotalMsgsForNew": 25,
    "newUserPolicy": "threshold",  # "threshold" | "existing_only" | "whitelist_only"
    "autoSkipOfficialAndSystem": True,
    "blacklist": [],  # [{ "key": str, "title": str, "platform": "wechat"|"qq", "chatType": "group"|"private", "excludeSync": bool, "addedAt": str }]
    "whitelist": [],  # [{ "key": str, "title": str, "platform": "wechat"|"qq", "chatType": "group"|"private", "addedAt": str }]
    "autoSyncEnabled": False,
    "autoSyncIntervalMin": 20,
    "autoProfileScheduleEnabled": False,
    "autoProfileTime": "23:00",
    "autoProfileMaxPerRun": 15,
    "autoProfileIncludeGroups": True,
    "autoProfileIncludePrivate": True,
    "onboardingDailyQuotaEnabled": False,
    "onboardingDailyQuota": 30,
    "onboardingMemberMinMsgs": 30,
    "onboardingMemberTopN": 15,
    "defaultEngine": "",
    "defaultModel": "",
    "lastAutoSyncTs": 0,
    "lastAutoProfileDate": "",
}

_POLICY_LOCK = threading.Lock()


def _safe_data_dir() -> Path:
    try:
        return qw_common.data_dir()
    except PermissionError:
        d = qw_common.vault_root() / ".data" / "runtime_state"
        d.mkdir(parents=True, exist_ok=True)
        return d


def _policy_file() -> Path:
    return _safe_data_dir() / "sync_policy.json"


def _history_file() -> Path:
    return _safe_data_dir() / "task_history.json"


def _clean_title(title: str) -> str:
    return re.sub(r"^\[QQ\]\s*", "", str(title or ""), flags=re.I).strip()


def _detect_platform(username: str, title: str) -> str:
    u = str(username or "").strip()
    t = str(title or "").strip()
    if u.startswith("qq_") or t.upper().startswith("[QQ]"):
        return "qq"
    return "wechat"


def _is_official_or_noise(username: str, title: str) -> bool:
    u = str(username or "").strip().lower()
    clean = _clean_title(title)
    if u.startswith(("gh_", "notifymessage", "weixin", "fmessage", "filehelper", "qqmail", "lbsapp", "qmessage", "floatbottle", "medianote")):
        return True
    for kw in OFFICIAL_OR_NOISE_KEYWORDS:
        if kw in clean:
            return True
    return False


def load_sync_policy() -> dict[str, Any]:
    p = _policy_file()
    out = dict(DEFAULT_POLICY)
    out["blacklist"] = []
    out["whitelist"] = []
    if p.is_file():
        try:
            raw = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                for k, v in raw.items():
                    if k in DEFAULT_POLICY:
                        out[k] = v
        except Exception:
            pass
    out["concurrency"] = max(1, min(4, int(out.get("concurrency") or 2)))
    out["minNewMsgsForUpdate"] = max(1, min(5000, int(out.get("minNewMsgsForUpdate") or 15)))
    out["minTotalMsgsForNew"] = max(1, min(10000, int(out.get("minTotalMsgsForNew") or 25)))
    out["autoSyncIntervalMin"] = max(5, min(720, int(out.get("autoSyncIntervalMin") or 20)))
    out["autoProfileMaxPerRun"] = max(1, min(200, int(out.get("autoProfileMaxPerRun") or 15)))
    out["onboardingDailyQuota"] = max(5, min(200, int(out.get("onboardingDailyQuota") or 30)))
    out["onboardingMemberMinMsgs"] = max(5, min(500, int(out.get("onboardingMemberMinMsgs") or 30)))
    out["onboardingMemberTopN"] = max(3, min(100, int(out.get("onboardingMemberTopN") or 15)))
    if not isinstance(out.get("blacklist"), list):
        out["blacklist"] = []
    if not isinstance(out.get("whitelist"), list):
        out["whitelist"] = []
    return out


def save_sync_policy(patch: dict[str, Any]) -> dict[str, Any]:
    with _POLICY_LOCK:
        cur = load_sync_policy()
        for k, v in (patch or {}).items():
            if k in DEFAULT_POLICY:
                cur[k] = v
        cur["concurrency"] = max(1, min(4, int(cur.get("concurrency") or 2)))
        cur["minNewMsgsForUpdate"] = max(1, min(5000, int(cur.get("minNewMsgsForUpdate") or 15)))
        cur["minTotalMsgsForNew"] = max(1, min(10000, int(cur.get("minTotalMsgsForNew") or 25)))
        cur["autoSyncIntervalMin"] = max(5, min(720, int(cur.get("autoSyncIntervalMin") or 20)))
        cur["autoProfileMaxPerRun"] = max(1, min(200, int(cur.get("autoProfileMaxPerRun") or 15)))
        cur["onboardingDailyQuota"] = max(5, min(200, int(cur.get("onboardingDailyQuota") or 30)))
        cur["onboardingMemberMinMsgs"] = max(5, min(500, int(cur.get("onboardingMemberMinMsgs") or 30)))
        cur["onboardingMemberTopN"] = max(3, min(100, int(cur.get("onboardingMemberTopN") or 15)))
        p = _policy_file()
        tmp = p.parent / f".sync_policy.{os.getpid()}.tmp"
        tmp.write_text(json.dumps(cur, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, p)
        return cur


def get_sync_excluded_sets(policy: dict[str, Any] | None = None) -> tuple[set[str], set[str]]:
    """
    供 sync_rion_wechat_to_archive.py / sync_qq_to_archive.py 快速判断哪些会话被设为「连同消息同步一并排除」。
    返回 (excluded_keys_or_usernames, excluded_clean_titles)。
    """
    pol = policy or load_sync_policy()
    ex_keys: set[str] = set()
    ex_titles: set[str] = set()
    for item in (pol.get("blacklist") or []):
        if not isinstance(item, dict) or not item.get("excludeSync"):
            continue
        k = str(item.get("key") or "").strip()
        t = str(item.get("title") or "").strip()
        if k:
            ex_keys.add(k)
        if t:
            ex_titles.add(t)
            ex_titles.add(_clean_title(t))
    return ex_keys, ex_titles


def _build_rule_lookup(items: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    mp: dict[str, dict[str, Any]] = {}
    for it in (items or []):
        if not isinstance(it, dict):
            continue
        k = str(it.get("key") or "").strip()
        t = str(it.get("title") or "").strip()
        ct = _clean_title(t)
        if k:
            mp[k] = it
        if t and t not in mp:
            mp[t] = it
        if ct and ct not in mp:
            mp[ct] = it
    return mp


def match_rule_entry(
    lookup: dict[str, dict[str, Any]],
    username: str = "",
    chat_name: str = "",
    member_name: str = "",
) -> dict[str, Any] | None:
    if member_name:
        comp_k = f"{chat_name}::{member_name}"
        comp_clean = f"{_clean_title(chat_name)}::{member_name}"
        return lookup.get(comp_k) or lookup.get(comp_clean) or lookup.get(member_name)
    u = str(username or "").strip()
    t = str(chat_name or "").strip()
    ct = _clean_title(t)
    return (lookup.get(u) if u else None) or (lookup.get(t) if t else None) or (lookup.get(ct) if ct else None)


def list_batch_candidates(
    mode: str = "groups",
    chat_name: str = "",
    platform_filter: str = "all",
    query: str = "",
) -> dict[str, Any]:
    """
    毫秒级生成批量剖析与黑白名单候选清单：
    - mode == "groups": 全部微信/QQ 群聊生态候选
    - mode == "private": 全部微信/QQ 私聊联系人候选
    - mode == "group_members": 指定群聊内的全部发言/在群成员候选
    - mode == "all_sessions": 全部群聊+私聊（供黑白名单全局管理）
    """
    import person_profile
    import wx_archive

    pol = load_sync_policy()
    bl_map = _build_rule_lookup(pol.get("blacklist") or [])
    wl_map = _build_rule_lookup(pol.get("whitelist") or [])
    sync_state = person_profile._load_sync_state()
    q_low = str(query or "").strip().lower()

    if mode == "group_members":
        target_chat = str(chat_name or "").strip()
        if not target_chat:
            return {"ok": True, "mode": mode, "chatName": "", "items": [], "summary": {}}
        if target_chat == "__ALL_GROUPS__":
            import identity_graph
            return identity_graph.list_cross_group_members(
                platform_filter=platform_filter,
                query=query,
                min_msgs=max(5, min(int(pol.get("minTotalMsgsForNew") or 25), 15)),
                limit=400,
            )
        res = person_profile.get_group_members_fast(target_chat, limit=3000)
        raw_members = res.get("members") or []
        clean_grp = _clean_title(target_chat)
        plat = _detect_platform("", target_chat)
        items: list[dict[str, Any]] = []
        for mb in raw_members:
            nm = str(mb.get("name") or "").strip()
            if not nm:
                continue
            if q_low and q_low not in nm.lower():
                continue
            cnt = int(mb.get("count") or 0)
            has_card = bool(mb.get("hasCard"))
            st = sync_state.get(f"member::{clean_grp}::{nm}") or {}
            last_cnt = int(st.get("last_msg_count") or 0)
            last_upd = str(st.get("last_updated") or "")
            if has_card and last_cnt > 0:
                new_msgs = max(0, cnt - last_cnt)
            elif has_card:
                new_msgs = 0
            else:
                new_msgs = cnt
            comp_key = f"{target_chat}::{nm}"
            bl_hit = match_rule_entry(bl_map, "", target_chat, nm)
            wl_hit = match_rule_entry(wl_map, "", target_chat, nm)
            is_bl = bl_hit is not None
            is_wl = wl_hit is not None
            if is_bl:
                rec = "excluded"
            elif has_card and new_msgs == 0:
                rec = "up_to_date"
            elif has_card and new_msgs < pol["minNewMsgsForUpdate"]:
                rec = "below_update_threshold"
            elif has_card:
                rec = "ready_update"
            elif cnt < pol["minTotalMsgsForNew"] and not is_wl:
                rec = "below_new_threshold"
            else:
                rec = "ready_create"
            items.append({
                "key": comp_key,
                "chatName": target_chat,
                "memberName": nm,
                "title": nm,
                "subtitle": f"{clean_grp} · 群成员",
                "platform": plat,
                "chatType": "member",
                "totalMsgs": cnt,
                "newMsgs": new_msgs,
                "hasCard": has_card,
                "lastUpdated": last_upd,
                "lastDate": str(mb.get("lastDate") or ""),
                "avatar": str(mb.get("avatar") or ""),
                "isBlacklisted": is_bl,
                "excludeSync": False,
                "isWhitelisted": is_wl,
                "recommend": rec,
            })
        return {
            "ok": True,
            "mode": mode,
            "chatName": target_chat,
            "totalMsgs": int(res.get("totalMsgs") or 0),
            "items": items,
        }

    chats, _ = wx_archive.load_catalog()
    existing_group_mtimes = {p.stem: int(p.stat().st_mtime) for p in person_profile._groups_dir().glob("*.md")}
    existing_person_mtimes = {
        p.stem: int(p.stat().st_mtime)
        for p in person_profile._persons_dir().glob("*.md")
        if p.name != "示例联系人.md"
    }

    items = []
    for c in chats:
        ctype = str(c.get("chat_type") or "private")
        if mode == "groups" and ctype != "group":
            continue
        if mode == "private" and ctype == "group":
            continue
        uname = str(c.get("username") or "").strip()
        title = str(c.get("title") or c.get("name") or uname).strip()
        clean = _clean_title(title)
        plat = _detect_platform(uname, title)
        if platform_filter in ("wechat", "qq") and plat != platform_filter:
            continue
        if q_low and (q_low not in title.lower() and q_low not in uname.lower() and q_low not in str(c.get("summary") or "").lower()):
            continue

        total_msgs = int(c.get("message_count") or 0)
        safe_clean = person_profile._safe_filename(clean)
        card_mtime = 0
        if ctype == "group":
            card_mtime = existing_group_mtimes.get(safe_clean, 0)
            has_card = card_mtime > 0
            st_key = f"group::{clean}"
        else:
            card_mtime = existing_person_mtimes.get(safe_clean, 0)
            if card_mtime <= 0:
                pf = person_profile.find_person_file(clean)
                if pf and pf.is_file():
                    card_mtime = int(pf.stat().st_mtime)
            has_card = card_mtime > 0
            st_key = clean

        st = sync_state.get(st_key) or {}
        last_cnt = int(st.get("last_msg_count") or 0)
        last_ts = int(st.get("last_msg_ts") or 0)
        last_upd = str(st.get("last_updated") or "")

        last_time_str = str(c.get("last_time") or "")
        sess_last_ts = 0
        if last_time_str:
            try:
                sess_last_ts = int(dt.datetime.strptime(last_time_str[:19], "%Y-%m-%d %H:%M:%S").timestamp())
            except Exception:
                sess_last_ts = 0

        if has_card:
            if not last_upd and card_mtime > 0:
                last_upd = dt.datetime.fromtimestamp(card_mtime).strftime("%Y-%m-%d %H:%M")
            eff_ts = last_ts or card_mtime
            if last_cnt > 0:
                new_msgs = max(0, total_msgs - last_cnt)
                if new_msgs == 0 and eff_ts > 0 and sess_last_ts > eff_ts + 60:
                    new_msgs = 1
            elif eff_ts > 0 and (sess_last_ts <= 0 or sess_last_ts <= eff_ts + 180):
                new_msgs = 0
            elif eff_ts > 0:
                # Fallback when sync_state entry was missing: count only messages newer than .md mtime
                try:
                    local_msgs = wx_archive.get_messages(c)
                    delta_cnt = sum(1 for m in local_msgs if person_profile._msg_ts(m) > eff_ts)
                except Exception:
                    delta_cnt = 1
                new_msgs = max(1, delta_cnt)
            else:
                new_msgs = 0
        else:
            new_msgs = total_msgs

        bl_hit = match_rule_entry(bl_map, uname, title, "")
        wl_hit = match_rule_entry(wl_map, uname, title, "")
        is_bl = bl_hit is not None
        ex_sync = bool(bl_hit.get("excludeSync")) if bl_hit else False
        is_wl = wl_hit is not None
        is_noise = _is_official_or_noise(uname, title)

        if is_bl:
            rec = "excluded"
        elif pol.get("autoSkipOfficialAndSystem") and is_noise and not is_wl:
            rec = "official_noise"
        elif has_card and new_msgs == 0:
            rec = "up_to_date"
        elif has_card and new_msgs < pol["minNewMsgsForUpdate"] and not is_wl:
            rec = "below_update_threshold"
        elif has_card:
            rec = "ready_update"
        elif total_msgs < pol["minTotalMsgsForNew"] and not is_wl:
            rec = "below_new_threshold"
        else:
            rec = "ready_create"

        items.append({
            "key": uname or title,
            "username": uname,
            "chatName": title,
            "memberName": "",
            "title": clean,
            "rawTitle": title,
            "subtitle": str(c.get("summary") or "")[:60],
            "platform": plat,
            "chatType": ctype,
            "totalMsgs": total_msgs,
            "newMsgs": new_msgs,
            "hasCard": has_card,
            "lastUpdated": last_upd,
            "lastTime": last_time_str[:16],
            "isBlacklisted": is_bl,
            "excludeSync": ex_sync,
            "isWhitelisted": is_wl,
            "isOfficialNoise": is_noise,
            "recommend": rec,
        })

    # Sort: whitelisted first, then ready_update/ready_create with highest newMsgs, then totalMsgs
    def _sort_key(it: dict[str, Any]) -> tuple[int, int, int, int]:
        pri = 0 if it["isWhitelisted"] else (2 if it["isBlacklisted"] else 1)
        ready = 0 if it["recommend"] in ("ready_update", "ready_create") else 1
        return (pri, ready, -int(it["newMsgs"]), -int(it["totalMsgs"]))

    items.sort(key=_sort_key)
    summary = {
        "total": len(items),
        "readyUpdate": sum(1 for x in items if x["recommend"] == "ready_update"),
        "readyCreate": sum(1 for x in items if x["recommend"] == "ready_create"),
        "upToDate": sum(1 for x in items if x["recommend"] == "up_to_date"),
        "excluded": sum(1 for x in items if x["isBlacklisted"]),
        "whitelisted": sum(1 for x in items if x["isWhitelisted"]),
    }
    return {"ok": True, "mode": mode, "items": items, "summary": summary}


class TaskCenterEngine:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._wakeup = threading.Event()
        self._paused = False
        self._queue: list[dict[str, Any]] = []
        self._running: dict[str, dict[str, Any]] = {}
        self._cancelled_ids: set[str] = set()
        self._history: list[dict[str, Any]] = self._load_history()
        self._profile_events: list[dict[str, Any]] = []  # ring buffer of recent completed profile updates for UI sync
        self._event_seq = 0
        self._started = False
        self._overview_cache: tuple[float, dict[str, Any]] | None = None

    def _load_history(self) -> list[dict[str, Any]]:
        p = _history_file()
        if not p.is_file():
            return []
        try:
            arr = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(arr, list):
                return [x for x in arr if isinstance(x, dict)][:120]
        except Exception:
            pass
        return []

    def _persist_history_unlocked(self) -> None:
        p = _history_file()
        try:
            tmp = p.parent / f".task_history.{os.getpid()}.tmp"
            tmp.write_text(json.dumps(self._history[:120], ensure_ascii=False, indent=2), encoding="utf-8")
            os.replace(tmp, p)
        except Exception:
            pass

    def start(self) -> None:
        with self._lock:
            if self._started:
                return
            self._started = True
        def _auto_reconcile_once() -> None:
            try:
                import person_profile
                person_profile.reconcile_sync_state_from_vault()
            except Exception:
                pass
        threading.Thread(target=_auto_reconcile_once, name="TaskSyncStateReconcile", daemon=True).start()
        threading.Thread(target=self._dispatcher_loop, name="TaskDispatcher", daemon=True).start()
        threading.Thread(target=self._scheduler_loop, name="TaskCronScheduler", daemon=True).start()

    def _dedup_signature(self, item: dict[str, Any]) -> str:
        kind = str(item.get("kind") or "")
        cn = str(item.get("chatName") or "").strip()
        mn = str(item.get("memberName") or "").strip()
        if kind == "chat_sync":
            return f"chat_sync::{item.get('syncTarget') or 'both'}"
        if kind == "briefing":
            return f"briefing::{item.get('period') or 'daily'}"
        if kind == "mainline_radar":
            return f"mainline_radar::{item.get('mainlineId') or 'all'}"
        if kind == "cross_person_synthesis":
            return f"cross_person_synthesis::{item.get('canonicalName') or mn or cn}"
        return f"{kind}::{cn}::{mn}"

    def enqueue_tasks(self, raw_tasks: list[dict[str, Any]], source: str = "manual") -> dict[str, Any]:
        pol = load_sync_policy()
        added: list[dict[str, Any]] = []
        deduped = 0
        now_ts = time.time()
        with self._lock:
            existing_sigs = {self._dedup_signature(t) for t in self._queue} | {
                self._dedup_signature(t) for t in self._running.values()
            }
            for rt in (raw_tasks or []):
                if not isinstance(rt, dict):
                    continue
                kind = str(rt.get("kind") or "private_profile").strip()
                chat_name = str(rt.get("chatName") or "").strip()
                member_name = str(rt.get("memberName") or "").strip()
                sync_target = str(rt.get("syncTarget") or "both").strip()
                brf_period = "weekly" if str(rt.get("period") or "") == "weekly" else "daily"
                ml_id = str(rt.get("mainlineId") or "").strip()
                ml_title = str(rt.get("mainlineTitle") or "").strip()
                raw_rm = str(rt.get("radarMode") or rt.get("mode") or "").lower()
                radar_mode = raw_rm if raw_rm in ("full", "bootstrap", "incremental") else "incremental"
                lb_days = rt.get("lookbackDays")
                sig_probe = {
                    "kind": kind,
                    "chatName": chat_name,
                    "memberName": member_name,
                    "syncTarget": sync_target,
                    "period": brf_period,
                    "mainlineId": ml_id,
                }
                sig = self._dedup_signature(sig_probe)
                if sig in existing_sigs:
                    deduped += 1
                    continue

                clean_cn = _clean_title(chat_name)
                if kind == "group_profile":
                    title = f"群生态剖析 · {clean_cn}"
                elif kind == "member_profile":
                    title = f"群成员剖析 · {member_name}（{clean_cn}）"
                elif kind == "private_profile":
                    title = f"人物档案剖析 · {clean_cn}"
                elif kind == "chat_sync":
                    lbl = "微信+QQ双端" if sync_target == "both" else ("QQ" if sync_target == "qq" else "微信")
                    title = f"增量消息同步 · {lbl}"
                elif kind == "briefing":
                    title = "生成每周双端深度周报" if brf_period == "weekly" else "生成每日双端简报"
                elif kind == "mainline_radar":
                    lbl_ml = ml_title or "全部活跃主线"
                    title = {"full": f"主线全库回溯 · {lbl_ml}", "bootstrap": f"主线直属群建档 · {lbl_ml}"}.get(radar_mode, f"主线目标雷达 · {lbl_ml}")
                elif kind == "cross_person_synthesis":
                    cname_t = str(rt.get("canonicalName") or member_name or clean_cn or "人物").strip()
                    title = f"跨群综合剖析 · {cname_t}"
                else:
                    title = str(rt.get("title") or clean_cn or kind)

                plat = str(rt.get("platform") or "") or (
                    "system" if kind in ("chat_sync", "briefing", "mainline_radar") else _detect_platform(str(rt.get("username") or ""), chat_name)
                )
                task_obj: dict[str, Any] = {
                    "id": "tsk_" + uuid.uuid4().hex[:10],
                    "kind": kind,
                    "title": title,
                    "platform": plat,
                    "username": str(rt.get("username") or ""),
                    "chatName": chat_name,
                    "memberName": member_name,
                    "canonicalName": str(rt.get("canonicalName") or member_name or clean_cn or "").strip(),
                    "identityGroupId": str(rt.get("identityGroupId") or rt.get("groupId") or "").strip(),
                    "syncTarget": sync_target,
                    "period": brf_period,
                    "mainlineId": ml_id,
                    "mainlineTitle": ml_title,
                    "radarMode": radar_mode,
                    "lookbackDays": lb_days,
                    "quick": bool(rt.get("quick", True)),
                    "force": bool(rt.get("force", False)),
                    "respectThresholds": bool(rt.get("respectThresholds", source != "manual")),
                    "engine": str(rt.get("engine") or pol.get("defaultEngine") or ""),
                    "model": str(rt.get("model") or pol.get("defaultModel") or ""),
                    "source": source,
                    "status": "queued",
                    "progressText": "排队等待执行...",
                    "createdAt": now_ts,
                    "startedAt": 0.0,
                    "finishedAt": 0.0,
                    "analyzedMsgs": 0,
                    "modeDesc": "",
                    "error": "",
                }
                self._queue.append(task_obj)
                existing_sigs.add(sig)
                added.append(task_obj)
        if added:
            self._wakeup.set()
        return {"ok": True, "addedCount": len(added), "dedupedCount": deduped, "added": added}

    def control(self, action: str, task_id: str = "") -> dict[str, Any]:
        act = str(action or "").strip()
        with self._lock:
            if act == "pause":
                self._paused = True
                return {"ok": True, "paused": True}
            if act == "resume":
                self._paused = False
                self._wakeup.set()
                return {"ok": True, "paused": False}
            if act == "cancel" and task_id:
                for idx, qt in enumerate(self._queue):
                    if qt["id"] == task_id:
                        removed = self._queue.pop(idx)
                        removed["status"] = "cancelled"
                        removed["finishedAt"] = time.time()
                        removed["progressText"] = "已从排队列表取消"
                        self._history.insert(0, removed)
                        self._persist_history_unlocked()
                        return {"ok": True, "cancelled": task_id}
                if task_id in self._running:
                    self._cancelled_ids.add(task_id)
                    self._running[task_id]["progressText"] = "正在中止（当前步骤结束后停止）..."
                    return {"ok": True, "cancellingRunning": task_id}
                return {"ok": False, "error": "任务已完成或不存在"}
            if act == "clear_queue":
                now_f = time.time()
                cnt = len(self._queue)
                for qt in self._queue:
                    qt["status"] = "cancelled"
                    qt["finishedAt"] = now_f
                    qt["progressText"] = "批量清空排队"
                    self._history.insert(0, qt)
                self._queue.clear()
                if cnt:
                    self._persist_history_unlocked()
                return {"ok": True, "cleared": cnt}
            if act == "clear_history":
                self._history.clear()
                self._persist_history_unlocked()
                return {"ok": True}
            if act == "retry" and task_id:
                target = next((h for h in self._history if h.get("id") == task_id), None)
                if not target:
                    return {"ok": False, "error": "未找到历史任务"}
                clone = dict(target)
        if act == "retry" and task_id:
            return self.enqueue_tasks([clone], source="manual")
        return {"ok": False, "error": f"未知操作: {act}"}

    def get_state(self, since_seq: int = 0) -> dict[str, Any]:
        pol = load_sync_policy()
        today_prefix = dt.date.today().isoformat()
        with self._lock:
            running_list = sorted(self._running.values(), key=lambda x: float(x.get("startedAt") or 0))
            queued_list = list(self._queue)
            hist_list = list(self._history[:80])
            events = [e for e in self._profile_events if int(e.get("seq") or 0) > since_seq]
            cur_seq = self._event_seq
            paused = self._paused

        done_today = 0
        skipped_today = 0
        failed_today = 0
        for h in hist_list:
            ft = float(h.get("finishedAt") or 0)
            if ft <= 0:
                continue
            d_str = dt.datetime.fromtimestamp(ft).strftime("%Y-%m-%d")
            if d_str != today_prefix:
                continue
            st = h.get("status")
            if st == "done":
                done_today += 1
            elif st == "skipped":
                skipped_today += 1
            elif st == "failed":
                failed_today += 1

        return {
            "ok": True,
            "paused": paused,
            "concurrency": pol["concurrency"],
            "running": running_list,
            "queued": queued_list,
            "history": hist_list,
            "stats": {
                "runningCount": len(running_list),
                "queuedCount": len(queued_list),
                "doneToday": done_today,
                "skippedToday": skipped_today,
                "failedToday": failed_today,
            },
            "eventSeq": cur_seq,
            "profileEvents": events,
            "policy": pol,
        }

    def _dispatcher_loop(self) -> None:
        while True:
            self._wakeup.wait(timeout=1.5)
            self._wakeup.clear()
            while True:
                pol = load_sync_policy()
                max_conc = max(1, min(4, int(pol.get("concurrency") or 2)))
                next_task: dict[str, Any] | None = None
                with self._lock:
                    if self._paused or not self._queue or len(self._running) >= max_conc:
                        break
                    next_task = self._queue.pop(0)
                    next_task["status"] = "running"
                    next_task["startedAt"] = time.time()
                    next_task["progressText"] = "正在准备上下文并执行..."
                    self._running[next_task["id"]] = next_task
                if next_task is not None:
                    threading.Thread(
                        target=self._run_single_task,
                        args=(next_task,),
                        name=f"TaskWorker-{next_task['id']}",
                        daemon=True,
                    ).start()

    def _finish_task(self, task: dict[str, Any], status: str, progress_text: str, error: str = "", profile_payload: dict[str, Any] | None = None) -> None:
        tid = task["id"]
        with self._lock:
            self._running.pop(tid, None)
            was_cancelled = tid in self._cancelled_ids
            self._cancelled_ids.discard(tid)
            task["status"] = "cancelled" if was_cancelled and status != "done" else status
            task["finishedAt"] = time.time()
            task["progressText"] = progress_text
            task["error"] = error
            self._history.insert(0, dict(task))
            if len(self._history) > 120:
                self._history = self._history[:120]
            self._persist_history_unlocked()
            if task.get("kind") in ("group_profile", "member_profile", "private_profile", "cross_person_synthesis", "chat_sync"):
                self._overview_cache = None
            if profile_payload is not None:
                self._event_seq += 1
                self._profile_events.append({
                    "seq": self._event_seq,
                    "taskId": tid,
                    "chatName": task.get("chatName") or "",
                    "memberName": task.get("memberName") or "",
                    "status": task["status"],
                    "modeDesc": task.get("modeDesc") or "",
                    "analyzedMsgs": task.get("analyzedMsgs") or 0,
                    "profile": profile_payload,
                })
                if len(self._profile_events) > 40:
                    self._profile_events = self._profile_events[-40:]
        self._wakeup.set()

    def _run_single_task(self, task: dict[str, Any]) -> None:
        tid = task["id"]
        kind = task["kind"]
        pol = load_sync_policy()

        if tid in self._cancelled_ids:
            self._finish_task(task, "cancelled", "执行前已取消")
            return

        try:
            if kind == "chat_sync":
                py_bin = str(_RION_VENV_PY) if _RION_VENV_PY.is_file() else sys.executable
                sync_target = task.get("syncTarget") or "both"
                quick = bool(task.get("quick", True))
                parts_done: list[str] = []
                task["progressPct"] = 3

                def _run_sync_stream(cmd_list: list[str], pct_base: int, pct_span: int, fallback_lbl: str) -> int:
                    proc_s = subprocess.Popen(cmd_list, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)

                    def _drain_s() -> None:
                        assert proc_s.stderr is not None
                        for raw_ln in proc_s.stderr:
                            s_ln = raw_ln.strip()
                            if s_ln.startswith("SYNC_PROGRESS:"):
                                body_p = s_ln.replace("SYNC_PROGRESS:", "", 1).strip()
                                sp = body_p.split(" ", 1)
                                try:
                                    sub_pct = max(0, min(100, int(sp[0])))
                                    txt_p = sp[1].strip() if len(sp) > 1 else fallback_lbl
                                    task["progressPct"] = min(99, pct_base + int(sub_pct * pct_span / 100))
                                    task["progressText"] = txt_p
                                    with self._lock:
                                        self._seq += 1
                                except Exception:
                                    pass

                    def _drain_out() -> None:
                        if proc_s.stdout is not None:
                            try:
                                proc_s.stdout.read()
                            except Exception:
                                pass

                    th = threading.Thread(target=_drain_s, daemon=True)
                    th_out = threading.Thread(target=_drain_out, daemon=True)
                    th.start()
                    th_out.start()
                    try:
                        proc_s.wait(timeout=240)
                    except subprocess.TimeoutExpired:
                        proc_s.kill()
                    th.join(timeout=2)
                    th_out.join(timeout=2)
                    return int(proc_s.returncode or 0)

                if sync_target in ("both", "wechat"):
                    task["progressText"] = "正在只读增量同步微信消息库..."
                    task["progressPct"] = 5
                    cmd_wx = [py_bin, "-X", "utf8", str(TOOLS_DIR / "sync_rion_wechat_to_archive.py"), "--no-qq"]
                    if quick:
                        cmd_wx.append("--quick")
                    rc_wx = _run_sync_stream(cmd_wx, 5, 45 if sync_target == "both" else 90, "正在同步微信...")
                    if rc_wx == 0:
                        parts_done.append("微信已同步")
                if sync_target in ("both", "qq") and tid not in self._cancelled_ids:
                    task["progressText"] = "正在只读增量同步 QQ 消息库..."
                    task["progressPct"] = 52 if sync_target == "both" else 5
                    cmd_qq = [py_bin, "-X", "utf8", str(TOOLS_DIR / "sync_qq_to_archive.py")]
                    if quick:
                        cmd_qq.append("--quick")
                    rc_qq = _run_sync_stream(cmd_qq, 52 if sync_target == "both" else 5, 46 if sync_target == "both" else 90, "正在同步 QQ...")
                    if rc_qq == 0:
                        parts_done.append("QQ 已同步")
                task["progressPct"] = 100
                save_sync_policy({"lastAutoSyncTs": int(time.time())})
                summary_txt = " / ".join(parts_done) if parts_done else "同步脚本已执行完毕"
                self._finish_task(task, "done", summary_txt)
                return

            if kind == "briefing":
                brf_period = "weekly" if str(task.get("period") or "") == "weekly" else "daily"
                lbl_p = "每周双端深度周报" if brf_period == "weekly" else "每日双端简报"
                task["progressText"] = f"正在按偏好与三级信源规则提炼{lbl_p}..."
                py_bin = str(_RION_VENV_PY) if _RION_VENV_PY.is_file() else sys.executable
                cmd_brf = [py_bin, str(TOOLS_DIR / "daily_briefing.py"), "generate", "--period", brf_period]
                brf_eng = str(task.get("engine") or "").strip()
                brf_mod = str(task.get("model") or "").strip()
                if not brf_eng:
                    m_eng, m_mod = qw_common.resolve_module_engine_model("briefing")
                    if m_eng:
                        brf_eng = m_eng
                        if not brf_mod and m_mod:
                            brf_mod = m_mod
                if brf_eng:
                    cmd_brf.extend(["--engine", brf_eng])
                if brf_mod:
                    cmd_brf.extend(["--model", brf_mod])
                proc = subprocess.Popen(cmd_brf, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
                stderr_lines: list[str] = []

                def _drain_stderr() -> None:
                    assert proc.stderr is not None
                    for raw_ln in proc.stderr:
                        s_ln = raw_ln.strip()
                        if s_ln.startswith("BRIEFING_PROGRESS:"):
                            raw_bp = s_ln.replace("BRIEFING_PROGRESS:", "", 1).strip()
                            if "|" in raw_bp:
                                p_str, msg_bp = raw_bp.split("|", 1)
                                try:
                                    task["progressPct"] = max(0, min(100, int(p_str.strip())))
                                except Exception:
                                    pass
                                task["progressText"] = msg_bp.strip()
                            else:
                                task["progressText"] = raw_bp
                            with self._lock:
                                self._seq += 1
                        elif s_ln:
                            stderr_lines.append(s_ln)

                t_err = threading.Thread(target=_drain_stderr, daemon=True)
                t_err.start()
                try:
                    stdout_str = (proc.stdout.read() if proc.stdout else "")
                    proc.wait(timeout=720)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    stdout_str = ""
                t_err.join(timeout=2)
                if proc.returncode == 0:
                    snap_out = ""
                    try:
                        j_out = json.loads(stdout_str.strip())
                        snap_out = str(j_out.get("id") or "")
                    except Exception:
                        snap_out = ""
                    task["snapId"] = snap_out
                    self._finish_task(
                        task,
                        "done",
                        f"{lbl_p}已生成并写入知识库",
                        profile_payload={"__briefingCompleted": True, "snapId": snap_out, "period": brf_period},
                    )
                    # 双轨解耦旁路：每日简报完全写完后，自动为活跃主线排入独立增量目标雷达（绝不干扰简报）
                    if brf_period == "daily":
                        try:
                            import mainline_store
                            act_mls = [m for m in mainline_store.list_mainlines() if m.get("status") == "active"]
                            if act_mls:
                                self.enqueue_tasks(
                                    [
                                        {
                                            "kind": "mainline_radar",
                                            "mainlineId": str(m.get("id") or ""),
                                            "mainlineTitle": str(m.get("title") or ""),
                                            "radarMode": "incremental",
                                        }
                                        for m in act_mls[:5]
                                    ],
                                    source="post_briefing",
                                )
                        except Exception:
                            pass
                else:
                    err_msg = ("\n".join(stderr_lines) or stdout_str or "简报生成失败").strip()[:160]
                    self._finish_task(task, "failed", f"生成失败：{err_msg}", error=err_msg)
                return

            if kind == "mainline_radar":
                ml_id = str(task.get("mainlineId") or "").strip()
                ml_title = str(task.get("mainlineTitle") or "活跃主线").strip()
                raw_rm_exec = str(task.get("radarMode") or "").lower()
                r_mode = raw_rm_exec if raw_rm_exec in ("full", "bootstrap", "incremental") else "incremental"
                lb_val = task.get("lookbackDays")
                task["progressPct"] = 2
                task["progressText"] = f"正在准备{ {'full': '全库历史回溯', 'bootstrap': '直属群反向建档'}.get(r_mode, '水位线增量雷达') }「{ml_title}」..."
                py_bin = str(_RION_VENV_PY) if _RION_VENV_PY.is_file() else sys.executable
                cmd_rad = [
                    py_bin,
                    str(TOOLS_DIR / "goal_radar.py"),
                    "scan",
                    "--mode",
                    r_mode,
                ]
                if ml_id:
                    cmd_rad.extend(["--mainline-id", ml_id])
                if lb_val is not None and str(lb_val).strip() != "":
                    try:
                        cmd_rad.extend(["--lookback-days", str(int(lb_val))])
                    except Exception:
                        pass
                rad_eng = str(task.get("engine") or "").strip()
                rad_mod = str(task.get("model") or "").strip()
                if not rad_eng:
                    m_eng, m_mod = qw_common.resolve_module_engine_model("mainlines")
                    if m_eng:
                        rad_eng = m_eng
                        if not rad_mod and m_mod:
                            rad_mod = m_mod
                if rad_eng:
                    cmd_rad.extend(["--engine", rad_eng])
                if rad_mod:
                    cmd_rad.extend(["--model", rad_mod])

                rad_env = dict(os.environ)
                rad_env["PYTHONUNBUFFERED"] = "1"
                proc = subprocess.Popen(cmd_rad, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, bufsize=1, env=rad_env)
                stderr_lines_r: list[str] = []

                def _drain_radar_stderr() -> None:
                    assert proc.stderr is not None
                    for raw_ln in proc.stderr:
                        s_ln = raw_ln.strip()
                        if s_ln.startswith("RADAR_PROGRESS:"):
                            raw_rp = s_ln.replace("RADAR_PROGRESS:", "", 1).strip()
                            if "|" in raw_rp:
                                p_str, msg_rp = raw_rp.split("|", 1)
                                try:
                                    task["progressPct"] = max(0, min(100, int(p_str.strip())))
                                except Exception:
                                    pass
                                task["progressText"] = msg_rp.strip()
                            else:
                                task["progressText"] = raw_rp
                            with self._lock:
                                self._seq += 1
                        elif s_ln:
                            stderr_lines_r.append(s_ln)

                t_rerr = threading.Thread(target=_drain_radar_stderr, daemon=True)
                t_rerr.start()
                stdout_r = ""
                try:
                    # 轮询支持任务面板实时取消，同时允许全库回溯长跑（最高 30 分钟）
                    t_start = time.time()
                    while proc.poll() is None:
                        if task.get("status") == "cancelled":
                            proc.terminate()
                            break
                        if time.time() - t_start > 1800:
                            proc.kill()
                            break
                        time.sleep(0.4)
                    stdout_r = (proc.stdout.read() if proc.stdout else "")
                    proc.wait(timeout=5)
                except Exception:
                    try:
                        proc.kill()
                    except Exception:
                        pass
                t_rerr.join(timeout=2)

                if task.get("status") == "cancelled":
                    self._finish_task(task, "cancelled", "已停止扫描，已完成会话的水位线已保存（下次可续扫）")
                    return
                if proc.returncode == 0:
                    msg_done = f"主线雷达完成（{ml_title}）"
                    added_cnt = 0
                    try:
                        j_r = json.loads(stdout_r.strip().splitlines()[-1])
                        msg_done = str(j_r.get("message") or msg_done)
                        added_cnt = int(j_r.get("addedCount") or 0)
                    except Exception:
                        pass
                    task["progressPct"] = 100
                    self._finish_task(
                        task,
                        "done",
                        msg_done,
                        profile_payload={"__mainlineRadarCompleted": True, "mainlineId": ml_id, "addedCount": added_cnt},
                    )
                else:
                    err_r = ("\n".join(stderr_lines_r[-4:]) or stdout_r or "目标雷达扫描失败").strip()[:160]
                    self._finish_task(task, "failed", f"扫描失败：{err_r}", error=err_r)
                return

            # Cross-group / cross-account unified person synthesis
            if kind == "cross_person_synthesis":
                import person_profile

                cname_x = str(task.get("canonicalName") or task.get("memberName") or _clean_title(str(task.get("chatName") or ""))).strip()
                plat_x = str(task.get("platform") or "all").strip()
                if plat_x not in ("wechat", "qq"):
                    plat_x = "all"
                gid_x = str(task.get("identityGroupId") or "").strip()
                chat_hint_x = str(task.get("chatName") or "").strip()
                use_eng_x = str(task.get("engine") or "").strip() or None
                use_mod_x = str(task.get("model") or "").strip() or None
                if not use_eng_x:
                    fb_e, fb_m = qw_common.resolve_module_engine_model("profile")
                    if fb_e:
                        use_eng_x = fb_e
                        if not use_mod_x:
                            use_mod_x = fb_m

                def _on_x_prog(pct: int, msg_p: str) -> None:
                    task["progressPct"] = max(0, min(100, int(pct)))
                    if msg_p:
                        task["progressText"] = msg_p
                    with self._lock:
                        self._seq += 1

                res_x = person_profile.ai_synthesize_cross_person(
                    canonical_name=cname_x,
                    platform=plat_x,
                    account_id=str(task.get("username") or ""),
                    group_id=gid_x,
                    chat_name=chat_hint_x,
                    engine=use_eng_x,
                    model=use_mod_x,
                    progress_cb=_on_x_prog,
                )
                if res_x.get("ok"):
                    self._finish_task(
                        task,
                        "done",
                        f"已完成跨场域综合剖析并写入 Obsidian（{res_x.get('mode') or ''}）",
                        analyzed_msgs=int(res_x.get("analyzedMsgs") or 0),
                        mode_desc=str(res_x.get("mode") or ""),
                        profile_payload=res_x.get("profile"),
                    )
                elif res_x.get("skipped"):
                    self._finish_task(task, "skipped", str(res_x.get("reason") or "未找到跨场域发言"))
                else:
                    err_x = str(res_x.get("reason") or "跨群综合剖析失败")
                    self._finish_task(task, "failed", f"剖析失败：{err_x}", error=err_x)
                return

            # Profile tasks: group_profile / member_profile / private_profile
            import person_profile

            chat_name = str(task.get("chatName") or "").strip()
            member_name = str(task.get("memberName") or "").strip()
            force = bool(task.get("force", False))
            username = str(task.get("username") or "").strip()

            # 1) Check exclusion blacklist (unless manual force=True explicitly triggered by user)
            bl_map = _build_rule_lookup(pol.get("blacklist") or [])
            if not force and match_rule_entry(bl_map, username, chat_name, member_name) is not None:
                self._finish_task(task, "skipped", "命中排除名单，已自动零消耗跳过")
                return

            # 2) Pre-check zero-new / incremental threshold for batch & scheduled runs
            prof_before = person_profile.get_profile(chat_name, member_name=member_name)
            sync_meta = prof_before.get("syncMeta") or {}
            new_msgs = int(sync_meta.get("newMsgs") or 0)
            total_msgs = int(sync_meta.get("totalMsgs") or 0)
            has_card = bool(prof_before.get("exists"))

            if not force and pol.get("skipZeroNew", True) and has_card and new_msgs <= 0:
                self._finish_task(task, "skipped", "无新增聊天记录，已自动跳过（0 Token 消耗）", profile_payload=prof_before)
                return

            if not force and task.get("respectThresholds"):
                wl_map = _build_rule_lookup(pol.get("whitelist") or [])
                is_wl = match_rule_entry(wl_map, username, chat_name, member_name) is not None
                if has_card and 0 < new_msgs < int(pol.get("minNewMsgsForUpdate") or 15) and not is_wl:
                    self._finish_task(
                        task,
                        "skipped",
                        f"新增 {new_msgs} 条未达增量阈值（≥{pol['minNewMsgsForUpdate']} 条），暂缓更新",
                        profile_payload=prof_before,
                    )
                    return
                if not has_card and total_msgs < int(pol.get("minTotalMsgsForNew") or 25) and not is_wl:
                    self._finish_task(
                        task,
                        "skipped",
                        f"总消息 {total_msgs} 条未达首次建档门槛（≥{pol['minTotalMsgsForNew']} 条），自动跳过",
                        profile_payload=prof_before,
                    )
                    return

            task["progressText"] = (
                f"正在通读全库分段剖析（共 {total_msgs} 条）..."
                if (force or not has_card)
                else f"正在增量剖析新增记录（+{new_msgs} 条）..."
            )

            use_eng = str(task.get("engine") or "").strip() or None
            use_mod = str(task.get("model") or "").strip() or None
            if not use_eng:
                mm = qw_common.load_module_models()
                plat_slot = "qq" if str(task.get("platform") or "") == "qq" else "wechat"
                is_bg = str(task.get("source") or "") in ("batch", "scheduled")
                chain = ("tasks", "profile", plat_slot, "__global__") if is_bg else ("profile", plat_slot, "__global__")
                for cand_slot in chain:
                    if mm.get(cand_slot):
                        fb_eng, fb_mod = qw_common.resolve_module_engine_model(cand_slot)
                        if fb_eng:
                            use_eng = fb_eng
                            if not use_mod:
                                use_mod = fb_mod
                            break

            def _on_prof_progress(pct: int, msg_p: str) -> None:
                task["progressPct"] = max(0, min(100, int(pct)))
                if msg_p:
                    task["progressText"] = msg_p
                with self._lock:
                    self._seq += 1

            task["progressPct"] = 5
            res = person_profile.ai_update_profile(
                chat_name,
                engine=use_eng,
                model=use_mod,
                force=force,
                member_name=member_name,
                progress_cb=_on_prof_progress,
            )
            task["progressPct"] = 100
            if res.get("skipped"):
                self._finish_task(
                    task,
                    "skipped",
                    str(res.get("reason") or "暂无新消息，已零消耗跳过"),
                    profile_payload=res.get("profile"),
                )
            elif res.get("ok"):
                analyzed = int(res.get("analyzedMsgs") or 0)
                mode_d = str(res.get("mode") or "")
                task["analyzedMsgs"] = analyzed
                task["modeDesc"] = mode_d
                done_msg = f"已完成并写入 Obsidian（{mode_d or f'通读 {analyzed} 条'}）"
                self._finish_task(task, "done", done_msg, profile_payload=res.get("profile"))
            else:
                err_s = str(res.get("reason") or "剖析失败")
                self._finish_task(task, "failed", f"失败：{err_s}", error=err_s, profile_payload=res.get("profile"))
        except Exception as exc:
            err_s = str(exc)[:180]
            self._finish_task(task, "failed", f"执行异常：{err_s}", error=err_s)

    def trigger_smart_auto_enqueue(self, source: str = "scheduled") -> dict[str, Any]:
        """按当前同步调控策略（黑白名单 + 增量阈值 + 新用户策略 + 单轮上限）自动筛选达标会话并推入队列。"""
        pol = load_sync_policy()
        cap = max(1, int(pol.get("autoProfileMaxPerRun") or 15))
        new_pol = str(pol.get("newUserPolicy") or "threshold")
        picked: list[dict[str, Any]] = []

        pools: list[tuple[str, str]] = []
        if pol.get("autoProfileIncludeGroups", True):
            pools.append(("groups", "group_profile"))
        if pol.get("autoProfileIncludePrivate", True):
            pools.append(("private", "private_profile"))

        candidates_all: list[tuple[dict[str, Any], str]] = []
        for mode_k, kind_k in pools:
            c_res = list_batch_candidates(mode=mode_k)
            for it in (c_res.get("items") or []):
                if it.get("isBlacklisted") or it.get("recommend") == "official_noise":
                    continue
                rec = it.get("recommend")
                if it.get("hasCard"):
                    if rec == "ready_update" or (it.get("isWhitelisted") and int(it.get("newMsgs") or 0) > 0):
                        candidates_all.append((it, kind_k))
                else:
                    if new_pol == "existing_only" and not it.get("isWhitelisted"):
                        continue
                    if new_pol == "whitelist_only" and not it.get("isWhitelisted"):
                        continue
                    if rec == "ready_create" or (it.get("isWhitelisted") and int(it.get("totalMsgs") or 0) > 0):
                        candidates_all.append((it, kind_k))

        # Whitelisted first, then highest newMsgs
        candidates_all.sort(key=lambda pair: (0 if pair[0].get("isWhitelisted") else 1, -int(pair[0].get("newMsgs") or 0)))
        for it, kind_k in candidates_all[:cap]:
            picked.append({
                "kind": kind_k,
                "username": it.get("username") or "",
                "chatName": it.get("chatName") or "",
                "memberName": "",
                "platform": it.get("platform") or "",
                "force": False,
                "respectThresholds": True,
            })

        if not picked:
            return {"ok": True, "addedCount": 0, "dedupedCount": 0, "message": "当前无满足增量门槛的待更新会话（0 消耗）"}
        return self.enqueue_tasks(picked, source=source)

    def get_onboarding_overview(self, force: bool = False) -> dict[str, Any]:
        """
        汇总全库冷启动建档进度（结合模式一分层与模式二总进度）：
        - 活跃群聊（达标总数 / 已建档 / 待首次建档）
        - 活跃私聊（达标总数 / 已建档 / 待首次建档）
        - 重点群核心成员（达标总数 / 已建档 / 待首次建档）
        以及保守的 Token 估算提示。
        """
        now_ov = time.time()
        if not force and self._overview_cache and (now_ov - self._overview_cache[0]) < 15.0:
            return self._overview_cache[1]
        pol = load_sync_policy()
        grp_res = list_batch_candidates(mode="groups")
        prv_res = list_batch_candidates(mode="private")
        min_m_msgs = max(5, int(pol.get("onboardingMemberMinMsgs") or 30))
        top_n = max(3, int(pol.get("onboardingMemberTopN") or 15))

        def _split_pool(items: list[dict[str, Any]]) -> tuple[int, int, list[dict[str, Any]]]:
            qualifying = [
                it for it in items
                if not it.get("isBlacklisted")
                and it.get("recommend") != "official_noise"
                and (it.get("hasCard") or it.get("recommend") == "ready_create" or it.get("isWhitelisted"))
            ]
            done = sum(1 for it in qualifying if it.get("hasCard"))
            pending = [it for it in qualifying if not it.get("hasCard")]
            pending.sort(key=lambda x: (0 if x.get("isWhitelisted") else 1, -int(x.get("totalMsgs") or 0)))
            return len(qualifying), done, pending

        grp_total, grp_done, grp_pending = _split_pool(grp_res.get("items") or [])
        prv_total, prv_done, prv_pending = _split_pool(prv_res.get("items") or [])

        # Priority groups for core member onboarding: whitelisted groups first, else top 6 active groups
        all_grps = [
            it for it in (grp_res.get("items") or [])
            if not it.get("isBlacklisted") and it.get("recommend") != "official_noise"
        ]
        wl_grps = [it for it in all_grps if it.get("isWhitelisted")]
        target_grps = wl_grps if wl_grps else sorted(all_grps, key=lambda x: -int(x.get("totalMsgs") or 0))[:6]

        mem_total = 0
        mem_done = 0
        mem_pending_cnt = 0
        for g in target_grps[:12]:
            try:
                m_res = list_batch_candidates(mode="group_members", chat_name=str(g.get("chatName") or ""))
                m_items = [
                    m for m in (m_res.get("items") or [])
                    if int(m.get("totalMsgs") or 0) >= min_m_msgs
                ][:top_n]
                mem_total += len(m_items)
                d_c = sum(1 for m in m_items if m.get("hasCard"))
                mem_done += d_c
                mem_pending_cnt += max(0, len(m_items) - d_c)
            except Exception:
                continue

        total_all = grp_total + prv_total + mem_total
        done_all = grp_done + prv_done + mem_done
        pending_all = len(grp_pending) + len(prv_pending) + mem_pending_cnt
        # 粗估：每群约 12k tokens、每私聊约 8k tokens、每核心群成员约 6k tokens
        est_tokens_k = len(grp_pending) * 12 + len(prv_pending) * 8 + mem_pending_cnt * 6
        res_ov = {
            "ok": True,
            "groups": {"total": grp_total, "done": grp_done, "pending": len(grp_pending), "estTokensK": len(grp_pending) * 12},
            "private": {"total": prv_total, "done": prv_done, "pending": len(prv_pending), "estTokensK": len(prv_pending) * 8},
            "priorityMembers": {
                "total": mem_total,
                "done": mem_done,
                "pending": mem_pending_cnt,
                "estTokensK": mem_pending_cnt * 6,
                "groupCount": len(target_grps[:12]),
                "minMsgs": min_m_msgs,
                "topN": top_n,
                "fromWhitelist": bool(wl_grps),
            },
            "overall": {
                "total": total_all,
                "done": done_all,
                "pending": pending_all,
                "estTokensK": est_tokens_k,
                "pct": round(done_all * 100 / total_all, 1) if total_all > 0 else 100.0,
            },
            "policy": {
                "onboardingDailyQuotaEnabled": bool(pol.get("onboardingDailyQuotaEnabled")),
                "onboardingDailyQuota": int(pol.get("onboardingDailyQuota") or 30),
                "autoProfileTime": str(pol.get("autoProfileTime") or "23:00"),
            },
        }
        self._overview_cache = (time.time(), res_ov)
        return res_ov

    def enqueue_onboarding_tier(
        self,
        tier: str = "groups",
        daily_quota: int = 0,
        engine: str = "",
        model: str = "",
        source: str = "onboarding",
    ) -> dict[str, Any]:
        """一键分级入队：groups / private / priority_members / all_quota。"""
        pol = load_sync_policy()
        min_m_msgs = max(5, int(pol.get("onboardingMemberMinMsgs") or 30))
        top_n = max(3, int(pol.get("onboardingMemberTopN") or 15))
        tasks: list[dict[str, Any]] = []

        def _collect_unbuilt(mode_k: str, kind_k: str) -> list[dict[str, Any]]:
            res = list_batch_candidates(mode=mode_k)
            out: list[dict[str, Any]] = []
            for it in (res.get("items") or []):
                if it.get("isBlacklisted") or it.get("recommend") == "official_noise" or it.get("hasCard"):
                    continue
                if it.get("recommend") == "ready_create" or it.get("isWhitelisted"):
                    out.append({
                        "kind": kind_k,
                        "username": it.get("username") or "",
                        "chatName": it.get("chatName") or "",
                        "memberName": "",
                        "platform": it.get("platform") or "",
                        "force": False,
                        "respectThresholds": False,
                        "engine": engine,
                        "model": model,
                        "_prio": (0 if it.get("isWhitelisted") else 1, -int(it.get("totalMsgs") or 0)),
                    })
            out.sort(key=lambda x: x.pop("_prio"))
            return out

        def _collect_priority_members() -> list[dict[str, Any]]:
            grp_res = list_batch_candidates(mode="groups")
            all_grps = [
                it for it in (grp_res.get("items") or [])
                if not it.get("isBlacklisted") and it.get("recommend") != "official_noise"
            ]
            wl_grps = [it for it in all_grps if it.get("isWhitelisted")]
            target_grps = wl_grps if wl_grps else sorted(all_grps, key=lambda x: -int(x.get("totalMsgs") or 0))[:6]
            out: list[dict[str, Any]] = []
            for g in target_grps[:12]:
                try:
                    m_res = list_batch_candidates(mode="group_members", chat_name=str(g.get("chatName") or ""))
                    m_items = [
                        m for m in (m_res.get("items") or [])
                        if int(m.get("totalMsgs") or 0) >= min_m_msgs and not m.get("hasCard")
                    ][:top_n]
                    for m in m_items:
                        out.append({
                            "kind": "member_profile",
                            "username": m.get("username") or "",
                            "chatName": m.get("chatName") or str(g.get("chatName") or ""),
                            "memberName": m.get("memberName") or "",
                            "platform": m.get("platform") or str(g.get("platform") or ""),
                            "force": False,
                            "respectThresholds": False,
                            "engine": engine,
                            "model": model,
                        })
                except Exception:
                    continue
            return out

        if tier == "groups":
            tasks = _collect_unbuilt("groups", "group_profile")
        elif tier == "private":
            tasks = _collect_unbuilt("private", "private_profile")
        elif tier == "priority_members":
            tasks = _collect_priority_members()
        elif tier == "all_quota":
            cap = max(1, int(daily_quota or pol.get("onboardingDailyQuota") or 30))
            tasks = _collect_unbuilt("groups", "group_profile")
            if len(tasks) < cap:
                tasks.extend(_collect_unbuilt("private", "private_profile"))
            if len(tasks) < cap:
                tasks.extend(_collect_priority_members())
            tasks = tasks[:cap]

        if not tasks:
            return {"ok": True, "addedCount": 0, "dedupedCount": 0, "message": "该层级所有达标对象均已建档完成，无需重复消耗 Token"}
        return self.enqueue_tasks(tasks, source=source)

    def _scheduler_loop(self) -> None:
        while True:
            time.sleep(25)
            try:
                pol = load_sync_policy()
                now_ts = int(time.time())
                now_dt = dt.datetime.now()

                # 1. Periodic background WeChat + QQ incremental sync
                if pol.get("autoSyncEnabled"):
                    interval_sec = max(5, int(pol.get("autoSyncIntervalMin") or 20)) * 60
                    last_sync = int(pol.get("lastAutoSyncTs") or 0)
                    if now_ts - last_sync >= interval_sec:
                        self.enqueue_tasks(
                            [{"kind": "chat_sync", "syncTarget": "both", "quick": True}],
                            source="scheduled",
                        )

                # 2. Scheduled daily auto-profiling + cold-start backlog daily quota at configured HH:MM
                if pol.get("autoProfileScheduleEnabled") or pol.get("onboardingDailyQuotaEnabled"):
                    today_ymd = now_dt.strftime("%Y-%m-%d")
                    if str(pol.get("lastAutoProfileDate") or "") != today_ymd:
                        sched_hm = str(pol.get("autoProfileTime") or "23:00").strip()
                        cur_hm = now_dt.strftime("%H:%M")
                        if len(sched_hm) == 5 and cur_hm >= sched_hm:
                            save_sync_policy({"lastAutoProfileDate": today_ymd})
                            # 先做一次低磨损双端增量同步，再执行增量更新 + 冷启动每日配额消化
                            self.enqueue_tasks(
                                [{"kind": "chat_sync", "syncTarget": "both", "quick": True}],
                                source="scheduled",
                            )
                            if pol.get("autoProfileScheduleEnabled"):
                                self.trigger_smart_auto_enqueue(source="scheduled")
                            if pol.get("onboardingDailyQuotaEnabled"):
                                self.enqueue_onboarding_tier(
                                    tier="all_quota",
                                    daily_quota=int(pol.get("onboardingDailyQuota") or 30),
                                    source="scheduled_quota",
                                )

                # 3. Scheduled Daily & Weekly Briefing generation (from briefing_config.json)
                import daily_briefing
                bcfg = daily_briefing.load_briefing_config()
                cur_hm2 = now_dt.strftime("%H:%M")
                today_ymd2 = now_dt.strftime("%Y-%m-%d")
                if bcfg.get("dailyAutoEnabled"):
                    d_hm = str(bcfg.get("dailyAutoTime") or "21:30").strip()
                    if str(bcfg.get("lastDailyAutoDate") or "") != today_ymd2 and len(d_hm) == 5 and cur_hm2 >= d_hm:
                        daily_briefing.save_briefing_config({"lastDailyAutoDate": today_ymd2})
                        self.enqueue_tasks(
                            [{"kind": "chat_sync", "syncTarget": "both", "quick": True}, {"kind": "briefing", "period": "daily"}],
                            source="scheduled",
                        )
                if bcfg.get("weeklyAutoEnabled"):
                    iso_y, iso_w, _ = now_dt.date().isocalendar()
                    w_key = f"{iso_y}-W{iso_w:02d}"
                    target_wd = int(bcfg.get("weeklyAutoWeekday") if bcfg.get("weeklyAutoWeekday") is not None else 6)
                    w_hm = str(bcfg.get("weeklyAutoTime") or "21:00").strip()
                    if (
                        str(bcfg.get("lastWeeklyAutoKey") or "") != w_key
                        and now_dt.weekday() == target_wd
                        and len(w_hm) == 5
                        and cur_hm2 >= w_hm
                    ):
                        daily_briefing.save_briefing_config({"lastWeeklyAutoKey": w_key})
                        self.enqueue_tasks(
                            [{"kind": "chat_sync", "syncTarget": "both", "quick": True}, {"kind": "briefing", "period": "weekly"}],
                            source="scheduled",
                        )
            except Exception:
                continue


ENGINE = TaskCenterEngine()
