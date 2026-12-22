#!/usr/bin/env python3
"""
四象限工作台 · 人物统一身份图谱与跨群聚合引擎
设计原则：
  1. 同账号跨群自动关联：同一平台（QQ / 微信）下同一成员在多个群聊及私聊中的发言自动汇聚；
  2. 跨账号 / 跨平台手动关联：QQ主号 + QQ小号、QQ + 微信等跨账号身份由用户显式绑定，存储于 vault/.data/identity_links.json；
  3. 跨群成员批量聚合：支持在全部活跃群聊中按账号去重聚合群成员，一键批量推入剖析队列。
"""
from __future__ import annotations

import datetime as dt
import json
import os
import re
import sys
import threading
import uuid
from pathlib import Path
from typing import Any

TOOLS_DIR = Path(__file__).resolve().parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import qw_common
import wx_archive

_LOCK = threading.Lock()


def _my_senders() -> set[str]:
    return qw_common.owner_names_set()


def _links_file() -> Path:
    d = qw_common.vault_root() / ".data"
    d.mkdir(parents=True, exist_ok=True)
    return d / "identity_links.json"


def _clean_title(t: str) -> str:
    return re.sub(r"^\[QQ\]\s*", "", str(t or ""), flags=re.I).strip()


def _detect_platform(username: str, title: str) -> str:
    u = str(username or "").strip()
    t = str(title or "").strip()
    if u.startswith("qq_") or t.upper().startswith("[QQ]"):
        return "qq"
    return "wechat"


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", str(s or "")).strip().lower()


def load_identity_links() -> list[dict[str, Any]]:
    p = _links_file()
    if not p.is_file():
        return []
    try:
        raw = json.loads(p.read_text(encoding="utf-8"))
        groups = raw.get("groups") if isinstance(raw, dict) else (raw if isinstance(raw, list) else [])
        return [g for g in groups if isinstance(g, dict) and isinstance(g.get("members"), list)]
    except Exception:
        return []


def _save_identity_links(groups: list[dict[str, Any]]) -> None:
    p = _links_file()
    tmp = p.parent / f".identity_links.{os.getpid()}.tmp"
    payload = {"version": 1, "updatedAt": dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S"), "groups": groups}
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, p)


def list_links() -> dict[str, Any]:
    groups = load_identity_links()
    return {"ok": True, "groups": groups, "count": len(groups)}


def upsert_link(
    canonical_name: str,
    members: list[dict[str, Any]],
    group_id: str = "",
    note: str = "",
) -> dict[str, Any]:
    cname = str(canonical_name or "").strip()
    clean_members: list[dict[str, str]] = []
    seen_sig: set[str] = set()
    for m in (members or []):
        if not isinstance(m, dict):
            continue
        plat = "qq" if str(m.get("platform") or "").lower() == "qq" else "wechat"
        label = str(m.get("label") or m.get("name") or "").strip()
        acc_id = str(m.get("accountId") or m.get("username") or label).strip()
        chat_hint = str(m.get("chatHint") or m.get("chatName") or "").strip()
        if not label and not acc_id:
            continue
        sig = f"{plat}::{_norm(acc_id or label)}"
        if sig in seen_sig:
            continue
        seen_sig.add(sig)
        clean_members.append({
            "platform": plat,
            "accountId": acc_id,
            "label": label or acc_id,
            "chatHint": chat_hint,
        })
    if len(clean_members) < 2:
        return {"ok": False, "error": "跨账号关联至少需要选择 2 个不同的账号"}
    if not cname:
        cname = clean_members[0]["label"]

    now_s = dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with _LOCK:
        groups = load_identity_links()
        gid = str(group_id or "").strip()
        updated_item: dict[str, Any] | None = None
        if gid:
            for idx, g in enumerate(groups):
                if str(g.get("id") or "") == gid:
                    updated_item = {
                        "id": gid,
                        "canonicalName": cname,
                        "note": str(note or "").strip(),
                        "members": clean_members,
                        "updatedAt": now_s,
                    }
                    groups[idx] = updated_item
                    break
        if updated_item is None:
            updated_item = {
                "id": "idg_" + uuid.uuid4().hex[:10],
                "canonicalName": cname,
                "note": str(note or "").strip(),
                "members": clean_members,
                "updatedAt": now_s,
            }
            groups.insert(0, updated_item)
        _save_identity_links(groups)
    return {"ok": True, "group": updated_item, "groups": groups}


def delete_link(group_id: str) -> dict[str, Any]:
    gid = str(group_id or "").strip()
    if not gid:
        return {"ok": False, "error": "缺少 group_id"}
    with _LOCK:
        groups = load_identity_links()
        new_groups = [g for g in groups if str(g.get("id") or "") != gid]
        _save_identity_links(new_groups)
    return {"ok": True, "deleted": len(groups) != len(new_groups), "groups": new_groups}


def find_linked_group(platform: str, label: str, account_id: str = "") -> dict[str, Any] | None:
    p_low = "qq" if str(platform or "").lower() == "qq" else "wechat"
    l_low = _norm(label)
    a_low = _norm(account_id)
    for g in load_identity_links():
        for m in (g.get("members") or []):
            mp = "qq" if str(m.get("platform") or "").lower() == "qq" else "wechat"
            if mp != p_low:
                continue
            ml = _norm(m.get("label") or "")
            ma = _norm(m.get("accountId") or "")
            if (l_low and l_low in (ml, ma)) or (a_low and a_low in (ml, ma)):
                return g
    return None


def _collect_single_identity_msgs(
    chats: list[dict[str, Any]],
    platform: str,
    target_name: str,
    exclude_chat_clean: str = "",
    tag_prefix: str = "跨群自动关联",
    max_lines: int = 120,
) -> tuple[list[str], list[str]]:
    """从同平台其他群聊和私聊中收集某目标账号的发言记录。"""
    p_low = "qq" if str(platform or "").lower() == "qq" else "wechat"
    plat_lbl = "QQ" if p_low == "qq" else "微信"
    t_norm = _norm(target_name)
    ex_norm = _norm(exclude_chat_clean)
    if not t_norm or target_name in _my_senders():
        return [], []

    collected: list[str] = []
    matched_sources: list[str] = []

    for c in chats:
        if len(collected) >= max_lines:
            break
        u = str(c.get("username") or "").strip()
        raw_t = str(c.get("title") or c.get("name") or "")
        c_plat = _detect_platform(u, raw_t)
        if c_plat != p_low:
            continue
        clean_t = _clean_title(raw_t)
        if ex_norm and _norm(clean_t) == ex_norm:
            continue
        ctype = str(c.get("chat_type") or "private")

        # 1) Private chat with this exact person
        if ctype != "group":
            if _norm(clean_t) != t_norm and _norm(u) != t_norm:
                continue
            msgs = wx_archive.get_messages(c)
            if not msgs:
                continue
            picked_here = 0
            for m in msgs[-35:]:
                txt = str(m.get("content") or "").replace("\n", " ").strip()
                if not txt:
                    continue
                t_s = str(m.get("time") or "")[:16]
                snd = str(m.get("sender") or "")
                collected.append(f"[{t_s}] [{tag_prefix}·{plat_lbl}私聊·{clean_t}] {snd}: {txt[:220]}")
                picked_here += 1
                if len(collected) >= max_lines:
                    break
            if picked_here:
                matched_sources.append(f"{plat_lbl}私聊·{clean_t}({picked_here}条)")
            continue

        # 2) Other group chats where this person spoke
        msgs = wx_archive.get_messages(c)
        if not msgs:
            continue
        picked_here = 0
        for m in msgs[-400:]:
            snd = str(m.get("sender") or "").strip()
            if _norm(snd) != t_norm:
                continue
            txt = str(m.get("content") or "").replace("\n", " ").strip()
            if not txt:
                continue
            t_s = str(m.get("time") or "")[:16]
            collected.append(f"[{t_s}] [{tag_prefix}·{plat_lbl}群·{clean_t}] {snd}: {txt[:220]}")
            picked_here += 1
            if picked_here >= 25 or len(collected) >= max_lines:
                break
        if picked_here:
            matched_sources.append(f"{plat_lbl}群·{clean_t}({picked_here}条)")

    return collected, matched_sources


def collect_cross_group_and_linked_messages(
    chat_name: str,
    target_name: str,
    platform: str,
    account_id: str = "",
    max_total_lines: int = 220,
) -> dict[str, Any]:
    """
    综合收集：
      1) 同账号在其他群聊/私聊的自动关联消息；
      2) 用户手动绑定的跨账号/跨平台（如 QQ 小号、微信账号）的消息。
    """
    chats, _ = wx_archive.load_catalog()
    clean_cur = _clean_title(chat_name)
    auto_lines, auto_sources = _collect_single_identity_msgs(
        chats,
        platform=platform,
        target_name=target_name,
        exclude_chat_clean=clean_cur,
        tag_prefix="同号跨群自动关联",
        max_lines=max_total_lines // 2,
    )

    manual_lines: list[str] = []
    manual_sources: list[str] = []
    linked_group = find_linked_group(platform, target_name, account_id=account_id)
    linked_accounts: list[str] = []
    if linked_group:
        p_low = "qq" if str(platform or "").lower() == "qq" else "wechat"
        t_norm = _norm(target_name)
        for m in (linked_group.get("members") or []):
            mp = "qq" if str(m.get("platform") or "").lower() == "qq" else "wechat"
            ml = str(m.get("label") or "").strip()
            if mp == p_low and _norm(ml) == t_norm:
                continue
            linked_accounts.append(f"{'QQ' if mp == 'qq' else '微信'}:{ml}")
            mlines, msrcs = _collect_single_identity_msgs(
                chats,
                platform=mp,
                target_name=ml,
                exclude_chat_clean="",
                tag_prefix=f"手动关联账号({ml})",
                max_lines=max(40, max_total_lines // 2),
            )
            manual_lines.extend(mlines)
            manual_sources.extend(msrcs)

    all_lines = (auto_lines + manual_lines)[:max_total_lines]
    summary_parts: list[str] = []
    if auto_sources:
        summary_parts.append(f"自动跨群关联 {len(auto_sources)} 处")
    if linked_accounts:
        summary_parts.append(f"手动绑定 {len(linked_accounts)} 个关联账号（{'、'.join(linked_accounts[:3])}）")
    return {
        "lines": all_lines,
        "autoSources": auto_sources,
        "manualSources": manual_sources,
        "linkedGroup": linked_group,
        "linkedAccounts": linked_accounts,
        "summary": " + ".join(summary_parts),
    }


def list_cross_group_members(
    platform_filter: str = "all",
    query: str = "",
    min_msgs: int = 10,
    limit: int = 300,
) -> dict[str, Any]:
    """
    跨全部活跃群聊自动去重聚合群成员（同平台同名自动归并，已手动绑定的多账号标注关联徽章），
    支持在「批量剖析工作台」一次全选批量剖析跨群群成员。
    """
    import person_profile

    chats, _ = wx_archive.load_catalog()
    q_low = _norm(query)
    sync_state = person_profile._load_sync_state()

    agg: dict[str, dict[str, Any]] = {}
    group_cnt_scanned = 0
    for c in chats:
        if c.get("chat_type") != "group":
            continue
        u = str(c.get("username") or "").strip()
        raw_t = str(c.get("title") or c.get("name") or "")
        plat = _detect_platform(u, raw_t)
        if platform_filter in ("wechat", "qq") and plat != platform_filter:
            continue
        clean_t = _clean_title(raw_t)
        msgs = wx_archive.get_messages(c)
        if not msgs:
            continue
        group_cnt_scanned += 1
        local_cnt: dict[str, int] = {}
        local_last: dict[str, str] = {}
        for m in msgs:
            snd = str(m.get("sender") or "").strip()
            if not snd or snd in _my_senders() or snd in ("系统消息", "群成员", "未知"):
                continue
            local_cnt[snd] = local_cnt.get(snd, 0) + 1
            t_s = str(m.get("time") or "")
            if t_s > local_last.get(snd, ""):
                local_last[snd] = t_s

        for snd, cnt in local_cnt.items():
            key = f"{plat}::{_norm(snd)}"
            rec = agg.get(key)
            if rec is None:
                rec = {
                    "key": f"xmember::{plat}::{snd}",
                    "platform": plat,
                    "memberName": snd,
                    "title": snd,
                    "totalMsgs": 0,
                    "groups": [],
                    "primaryChat": raw_t,
                    "primaryChatUsername": u,
                    "primaryChatMsgs": 0,
                    "lastTime": "",
                }
                agg[key] = rec
            rec["totalMsgs"] += cnt
            rec["groups"].append({"title": clean_t, "rawTitle": raw_t, "msgs": cnt})
            if cnt > rec["primaryChatMsgs"]:
                rec["primaryChatMsgs"] = cnt
                rec["primaryChat"] = raw_t
                rec["primaryChatUsername"] = u
            if local_last.get(snd, "") > rec["lastTime"]:
                rec["lastTime"] = local_last.get(snd, "")

    items: list[dict[str, Any]] = []
    for rec in agg.values():
        if rec["totalMsgs"] < min_msgs:
            continue
        snd = rec["memberName"]
        plat = rec["platform"]
        rec["groups"].sort(key=lambda g: -g["msgs"])
        grp_names = [g["title"] for g in rec["groups"][:4]]
        if q_low and q_low not in _norm(snd) and not any(q_low in _norm(gn) for gn in grp_names):
            continue
        primary_clean = _clean_title(rec["primaryChat"])
        st_key = f"member::{primary_clean}::{snd}"
        st = sync_state.get(st_key) or {}
        has_card = bool(st.get("last_updated"))
        last_cnt = int(st.get("last_msg_count") or 0)
        new_msgs = max(0, rec["primaryChatMsgs"] - last_cnt) if has_card else rec["totalMsgs"]
        linked_g = find_linked_group(plat, snd)
        linked_cnt = len(linked_g.get("members") or []) if linked_g else 0
        recommend = ("ready_update" if new_msgs >= 15 else "up_to_date") if has_card else "ready_create"
        items.append({
            "key": rec["key"],
            "username": rec["primaryChatUsername"],
            "chatName": rec["primaryChat"],
            "memberName": snd,
            "title": snd,
            "subtitle": f"跨 {len(rec['groups'])} 个群（{' / '.join(grp_names[:3])}）" + (f" · 🔗已关联{linked_cnt}账号" if linked_cnt > 1 else ""),
            "platform": plat,
            "chatType": "member",
            "totalMsgs": rec["totalMsgs"],
            "newMsgs": new_msgs,
            "groupCount": len(rec["groups"]),
            "groups": grp_names,
            "linkedCount": linked_cnt,
            "linkedCanonical": str((linked_g or {}).get("canonicalName") or ""),
            "hasCard": has_card,
            "lastUpdated": str(st.get("last_updated") or ""),
            "lastTime": rec["lastTime"],
            "isWhitelisted": False,
            "isBlacklisted": False,
            "recommend": recommend,
        })

    items.sort(key=lambda x: (-x["groupCount"], -x["totalMsgs"]))
    return {
        "ok": True,
        "mode": "group_members",
        "chatName": "__ALL_GROUPS__",
        "groupsScanned": group_cnt_scanned,
        "items": items[:limit],
        "summary": {
            "total": len(items),
            "readyCount": sum(1 for x in items if x["recommend"] in ("ready_create", "ready_update")),
        },
    }


def list_linkable_accounts(query: str = "", platform: str = "all", limit: int = 120) -> dict[str, Any]:
    """供前端「跨账号关联」选择器检索本机所有微信/QQ 私聊联系人及活跃群成员。"""
    chats, _ = wx_archive.load_catalog()
    q_low = _norm(query)
    seen: dict[str, dict[str, Any]] = {}

    # 1) Private contacts first
    for c in chats:
        if c.get("chat_type") == "group":
            continue
        u = str(c.get("username") or "").strip()
        raw_t = str(c.get("title") or c.get("name") or "")
        plat = _detect_platform(u, raw_t)
        if platform in ("wechat", "qq") and plat != platform:
            continue
        clean_t = _clean_title(raw_t)
        if not clean_t or clean_t in _my_senders():
            continue
        if q_low and q_low not in _norm(clean_t) and q_low not in _norm(u):
            continue
        sig = f"{plat}::{_norm(clean_t)}"
        if sig not in seen:
            seen[sig] = {
                "platform": plat,
                "accountId": u or clean_t,
                "label": clean_t,
                "chatHint": raw_t,
                "kind": "private",
                "msgs": int(c.get("message_count") or 0),
            }

    # 2) Active group members
    xmem = list_cross_group_members(platform_filter=platform, query=query, min_msgs=3, limit=200)
    for m in (xmem.get("items") or []):
        plat = m["platform"]
        lbl = m["memberName"]
        sig = f"{plat}::{_norm(lbl)}"
        if sig not in seen:
            seen[sig] = {
                "platform": plat,
                "accountId": lbl,
                "label": lbl,
                "chatHint": m["chatName"],
                "kind": "group_member",
                "msgs": int(m["totalMsgs"] or 0),
                "groupCount": int(m["groupCount"] or 1),
            }
        else:
            seen[sig]["groupCount"] = int(m["groupCount"] or 0)

    out = sorted(seen.values(), key=lambda x: (-int(x.get("msgs") or 0), x["label"]))
    return {"ok": True, "accounts": out[:limit], "total": len(out)}


def get_person_footprint(
    target_name: str,
    platform: str = "all",
    account_id: str = "",
    group_id: str = "",
) -> dict[str, Any]:
    """解析某人在全部微信/QQ 群聊与私聊中的完整跨场域足迹（含手动绑定小号/跨平台账号）。"""
    t_name = str(target_name or "").strip()
    p_req = str(platform or "all").lower().strip()
    gid_req = str(group_id or "").strip()

    linked_group: dict[str, Any] | None = None
    if gid_req:
        for g in load_identity_links():
            if str(g.get("id") or "") == gid_req:
                linked_group = g
                break
    if linked_group is None and t_name:
        if p_req in ("wechat", "qq"):
            linked_group = find_linked_group(p_req, t_name, account_id=account_id)
        else:
            linked_group = find_linked_group("wechat", t_name, account_id=account_id) or find_linked_group("qq", t_name, account_id=account_id)

    identities: list[dict[str, str]] = []
    seen_id: set[str] = set()
    if linked_group:
        canonical_name = str(linked_group.get("canonicalName") or t_name).strip()
        for m in (linked_group.get("members") or []):
            mp = "qq" if str(m.get("platform") or "").lower() == "qq" else "wechat"
            ml = str(m.get("label") or "").strip()
            ma = str(m.get("accountId") or ml).strip()
            if not ml:
                continue
            sig = f"{mp}::{_norm(ml)}"
            if sig not in seen_id:
                seen_id.add(sig)
                identities.append({"platform": mp, "label": ml, "accountId": ma})
    else:
        canonical_name = t_name
        if t_name:
            plats = [p_req] if p_req in ("wechat", "qq") else ["wechat", "qq"]
            for mp in plats:
                sig = f"{mp}::{_norm(t_name)}"
                if sig not in seen_id:
                    seen_id.add(sig)
                    identities.append({"platform": mp, "label": t_name, "accountId": account_id or t_name})

    if not identities:
        return {
            "ok": True,
            "canonicalName": canonical_name,
            "linkedGroupId": str((linked_group or {}).get("id") or ""),
            "linkedAccounts": [],
            "scenes": [],
            "sceneCount": 0,
            "groupCount": 0,
            "privateCount": 0,
            "totalMsgs": 0,
            "otherPlatformHint": False,
        }

    chats, _ = wx_archive.load_catalog()
    scenes: list[dict[str, Any]] = []
    seen_scene: set[str] = set()
    other_plat_hit = False
    other_plat = "qq" if p_req == "wechat" else ("wechat" if p_req == "qq" else "")
    t_norm_req = _norm(t_name)

    for c in chats:
        u = str(c.get("username") or "").strip()
        raw_t = str(c.get("title") or c.get("name") or "")
        c_plat = _detect_platform(u, raw_t)
        clean_t = _clean_title(raw_t)
        ctype = str(c.get("chat_type") or "private")

        matched_alias = ""
        msg_cnt = 0
        last_time = ""

        # Check if same name also appears on the other platform when not yet manually linked
        if not linked_group and other_plat and c_plat == other_plat and t_norm_req and not other_plat_hit:
            if ctype != "group" and _norm(clean_t) == t_norm_req:
                other_plat_hit = True
            elif ctype == "group":
                for m in wx_archive.get_messages(c)[-200:]:
                    if _norm(str(m.get("sender") or "")) == t_norm_req:
                        other_plat_hit = True
                        break

        cand_aliases = [it for it in identities if it["platform"] == c_plat]
        if not cand_aliases:
            continue

        if ctype != "group":
            for it in cand_aliases:
                if _norm(clean_t) == _norm(it["label"]) or (it["accountId"] and _norm(u) == _norm(it["accountId"])):
                    msgs = wx_archive.get_messages(c)
                    msg_cnt = len(msgs)
                    if msg_cnt > 0:
                        matched_alias = it["label"]
                        last_time = str(msgs[-1].get("time") or "")[:16]
                    break
        else:
            alias_norm_map = {_norm(it["label"]): it["label"] for it in cand_aliases}
            msgs = wx_archive.get_messages(c)
            for m in msgs:
                sn = _norm(str(m.get("sender") or ""))
                if sn in alias_norm_map:
                    msg_cnt += 1
                    matched_alias = alias_norm_map[sn]
                    t_s = str(m.get("time") or "")[:16]
                    if t_s > last_time:
                        last_time = t_s

        if msg_cnt > 0 and raw_t not in seen_scene:
            seen_scene.add(raw_t)
            scenes.append({
                "chatName": raw_t,
                "cleanTitle": clean_t,
                "platform": c_plat,
                "chatType": ctype,
                "username": u,
                "msgs": msg_cnt,
                "lastTime": last_time,
                "matchedAlias": matched_alias,
            })

    scenes.sort(key=lambda s: (0 if s["chatType"] != "group" else 1, -int(s["msgs"] or 0)))
    grp_cnt = sum(1 for s in scenes if s["chatType"] == "group")
    prv_cnt = sum(1 for s in scenes if s["chatType"] != "group")
    return {
        "ok": True,
        "canonicalName": canonical_name,
        "linkedGroupId": str((linked_group or {}).get("id") or ""),
        "linkedAccounts": identities,
        "scenes": scenes,
        "sceneCount": len(scenes),
        "groupCount": grp_cnt,
        "privateCount": prv_cnt,
        "totalMsgs": sum(int(s["msgs"] or 0) for s in scenes),
        "otherPlatformHint": other_plat_hit,
    }


def collect_cross_scene_dossier(
    target_name: str,
    platform: str = "all",
    account_id: str = "",
    group_id: str = "",
    max_scenes: int = 10,
    max_lines_per_scene: int = 65,
) -> dict[str, Any]:
    """
    为「跨群/跨账号综合人物剖析」构建均衡、带前后对话语境的多场域档案素材包：
    - 私聊优先采集最近完整双向对话；
    - 每个群聊按该人物发言截取前 2 句 + 本人发言 + 后 2 句上下文，确保 AI 看懂触发前因与群内互动角色；
    - 各场域均衡配额，防止单个灌水大群淹没私聊与核心项目群。
    """
    fp = get_person_footprint(target_name, platform=platform, account_id=account_id, group_id=group_id)
    scenes = fp.get("scenes") or []
    if not scenes:
        return {"ok": False, "footprint": fp, "dossier": "", "sceneSummaries": [], "totalSampledLines": 0}

    chats, _ = wx_archive.load_catalog()
    chat_by_title = {str(c.get("title") or c.get("name") or ""): c for c in chats}

    blocks: list[str] = []
    scene_summaries: list[str] = []
    total_sampled = 0

    for idx, sc in enumerate(scenes[:max_scenes], 1):
        raw_t = sc["chatName"]
        c_obj = chat_by_title.get(raw_t)
        if not c_obj:
            continue
        msgs = wx_archive.get_messages(c_obj)
        if not msgs:
            continue
        plat_cn = "QQ" if sc["platform"] == "qq" else "微信"
        kind_cn = "群聊" if sc["chatType"] == "group" else "私聊"
        alias = sc.get("matchedAlias") or fp["canonicalName"]
        alias_norm = _norm(alias)

        lines_here: list[str] = []
        if sc["chatType"] != "group":
            for m in msgs[-max_lines_per_scene:]:
                txt = re.sub(r"\s+", " ", str(m.get("content") or "")).strip()
                if not txt:
                    continue
                t_s = str(m.get("time") or "")[:16]
                snd = str(m.get("sender") or "")
                lines_here.append(f"[{t_s}] {snd}: {txt[:260]}")
        else:
            hit_indices = [i for i, m in enumerate(msgs) if _norm(str(m.get("sender") or "")) == alias_norm]
            # Sample across both earlier and recent interactions evenly if very active
            if len(hit_indices) > 22:
                step_hits = hit_indices[:6] + hit_indices[-16:]
            else:
                step_hits = hit_indices
            picked_idx: set[int] = set()
            for hi in step_hits:
                for off in range(-2, 3):
                    ni = hi + off
                    if 0 <= ni < len(msgs):
                        picked_idx.add(ni)
            ordered = sorted(picked_idx)[-max_lines_per_scene:]
            prev_i = -10
            for i in ordered:
                if prev_i >= 0 and i > prev_i + 1:
                    lines_here.append("  ···")
                prev_i = i
                m = msgs[i]
                txt = re.sub(r"\s+", " ", str(m.get("content") or "")).strip()
                if not txt:
                    continue
                t_s = str(m.get("time") or "")[:16]
                snd = str(m.get("sender") or "")
                mark = "★" if _norm(snd) == alias_norm else " "
                lines_here.append(f"{mark}[{t_s}] {snd}: {txt[:240]}")

        if lines_here:
            total_sampled += len(lines_here)
            sc_label = f"{plat_cn}{kind_cn}·{sc['cleanTitle']}（{sc['msgs']}条）"
            scene_summaries.append(sc_label)
            blocks.append(
                f"### 场域 {idx}：{sc_label}（该场域称呼：{alias}）\n" + "\n".join(lines_here)
            )

    return {
        "ok": bool(blocks),
        "footprint": fp,
        "dossier": "\n\n".join(blocks),
        "sceneSummaries": scene_summaries,
        "totalSampledLines": total_sampled,
    }


def list_cross_scene_people(
    platform_filter: str = "all",
    query: str = "",
    min_scenes: int = 2,
    min_msgs: int = 12,
    limit: int = 120,
) -> dict[str, Any]:
    """
    汇总所有适合做「跨群/跨账号综合人物剖析」的对象：
    1) 用户已手动绑定的跨账号/跨平台身份组（置顶）；
    2) 自动识别出活跃于 ≥2 个群聊或「群聊+私聊」的同号人物。
    """
    import person_profile

    chats, _ = wx_archive.load_catalog()
    q_low = _norm(query)
    sync_state = person_profile._load_sync_state()
    linked_groups = load_identity_links()

    bound_sigs: set[str] = set()
    for g in linked_groups:
        for m in (g.get("members") or []):
            mp = "qq" if str(m.get("platform") or "").lower() == "qq" else "wechat"
            ml = _norm(m.get("label") or "")
            if ml:
                bound_sigs.add(f"{mp}::{ml}")

    # Aggregate all scenes (both group and private) per platform+name
    agg: dict[str, dict[str, Any]] = {}
    for c in chats:
        u = str(c.get("username") or "").strip()
        raw_t = str(c.get("title") or c.get("name") or "")
        plat = _detect_platform(u, raw_t)
        if platform_filter in ("wechat", "qq") and plat != platform_filter:
            continue
        clean_t = _clean_title(raw_t)
        ctype = str(c.get("chat_type") or "private")
        msgs = wx_archive.get_messages(c)
        if not msgs:
            continue

        if ctype != "group":
            if not clean_t or clean_t in _my_senders():
                continue
            key = f"{plat}::{_norm(clean_t)}"
            rec = agg.setdefault(key, {
                "platform": plat,
                "name": clean_t,
                "totalMsgs": 0,
                "scenes": [],
                "primaryChat": raw_t,
                "primaryMsgs": 0,
                "lastTime": "",
            })
            cnt = len(msgs)
            rec["totalMsgs"] += cnt
            rec["scenes"].append({"chatName": raw_t, "cleanTitle": clean_t, "chatType": "private", "platform": plat, "msgs": cnt})
            if cnt > rec["primaryMsgs"]:
                rec["primaryMsgs"] = cnt
                rec["primaryChat"] = raw_t
            lt = str(msgs[-1].get("time") or "")[:16]
            if lt > rec["lastTime"]:
                rec["lastTime"] = lt
        else:
            local_cnt: dict[str, int] = {}
            local_last: dict[str, str] = {}
            for m in msgs:
                snd = str(m.get("sender") or "").strip()
                if not snd or snd in _my_senders() or snd in ("系统消息", "群成员", "未知"):
                    continue
                local_cnt[snd] = local_cnt.get(snd, 0) + 1
                ts = str(m.get("time") or "")[:16]
                if ts > local_last.get(snd, ""):
                    local_last[snd] = ts
            for snd, cnt in local_cnt.items():
                key = f"{plat}::{_norm(snd)}"
                rec = agg.setdefault(key, {
                    "platform": plat,
                    "name": snd,
                    "totalMsgs": 0,
                    "scenes": [],
                    "primaryChat": raw_t,
                    "primaryMsgs": 0,
                    "lastTime": "",
                })
                rec["totalMsgs"] += cnt
                rec["scenes"].append({"chatName": raw_t, "cleanTitle": clean_t, "chatType": "group", "platform": plat, "msgs": cnt})
                if cnt > rec["primaryMsgs"]:
                    rec["primaryMsgs"] = cnt
                    rec["primaryChat"] = raw_t
                if local_last.get(snd, "") > rec["lastTime"]:
                    rec["lastTime"] = local_last[snd]

    results: list[dict[str, Any]] = []

    # 1) Manually linked cross-account groups first
    for g in linked_groups:
        cname = str(g.get("canonicalName") or "").strip()
        if not cname:
            continue
        fp = get_person_footprint(cname, group_id=str(g.get("id") or ""))
        scene_titles = [s["cleanTitle"] for s in (fp.get("scenes") or [])]
        if q_low and q_low not in _norm(cname) and not any(q_low in _norm(st) for st in scene_titles):
            continue
        st_x = sync_state.get(f"xperson::{cname}") or {}
        pf = person_profile.find_person_file(cname)
        rel_path = f"01_关系库/人物/{pf.name}" if (pf and pf.is_file()) else ""
        results.append({
            "id": str(g.get("id") or ""),
            "canonicalName": cname,
            "isManualLink": True,
            "platform": "cross",
            "linkedAccounts": g.get("members") or [],
            "sceneCount": fp["sceneCount"],
            "groupCount": fp["groupCount"],
            "privateCount": fp["privateCount"],
            "totalMsgs": fp["totalMsgs"],
            "scenes": (fp.get("scenes") or [])[:8],
            "primaryChat": (fp["scenes"][0]["chatName"] if fp.get("scenes") else ""),
            "hasCrossSynthesis": bool(st_x.get("last_updated")),
            "crossUpdatedAt": str(st_x.get("last_updated") or ""),
            "relPath": rel_path,
        })

    # 2) Auto-detected cross-scene people (skipping those already in a manual link group)
    auto_items: list[dict[str, Any]] = []
    for key, rec in agg.items():
        if key in bound_sigs:
            continue
        if len(rec["scenes"]) < min_scenes or rec["totalMsgs"] < min_msgs:
            continue
        name = rec["name"]
        rec["scenes"].sort(key=lambda s: (0 if s["chatType"] != "group" else 1, -s["msgs"]))
        scene_titles = [s["cleanTitle"] for s in rec["scenes"]]
        if q_low and q_low not in _norm(name) and not any(q_low in _norm(st) for st in scene_titles):
            continue
        st_x = sync_state.get(f"xperson::{name}") or {}
        pf = person_profile.find_person_file(name)
        rel_path = f"01_关系库/人物/{pf.name}" if (pf and pf.is_file()) else ""
        auto_items.append({
            "id": f"auto::{key}",
            "canonicalName": name,
            "isManualLink": False,
            "platform": rec["platform"],
            "linkedAccounts": [{"platform": rec["platform"], "label": name}],
            "sceneCount": len(rec["scenes"]),
            "groupCount": sum(1 for s in rec["scenes"] if s["chatType"] == "group"),
            "privateCount": sum(1 for s in rec["scenes"] if s["chatType"] != "group"),
            "totalMsgs": rec["totalMsgs"],
            "scenes": rec["scenes"][:8],
            "primaryChat": rec["primaryChat"],
            "hasCrossSynthesis": bool(st_x.get("last_updated")),
            "crossUpdatedAt": str(st_x.get("last_updated") or ""),
            "relPath": rel_path,
        })

    auto_items.sort(key=lambda x: (-x["sceneCount"], -x["totalMsgs"]))
    merged = results + auto_items
    return {
        "ok": True,
        "items": merged[:limit],
        "total": len(merged),
        "manualCount": len(results),
        "autoCount": len(auto_items),
    }
