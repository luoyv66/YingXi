#!/usr/bin/env python3
"""
四象限工作台 · 聊天混合交互后端（本地即时指令 + AI 上下文对话）
从 stdin 读取 JSON：
  {
    "channel": "assistant" | "wechat" | "qq" | "todos",
    "message": "用户输入",
    "chatName": "当前选中的微信/QQ会话名（可选）",
    "history": [{"role": "user"|"assistant", "text": "..."}]
  }
输出 JSON：
  {
    "ok": true,
    "reply": "...",
    "cards": [...],
    "refreshTodos": false
  }
"""
from __future__ import annotations

import datetime as dt
import json
import re
import sys
import uuid
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR / "tools"))

import ai_gateway  # noqa: E402
import briefing_digest  # noqa: E402
import qw_common  # noqa: E402
import rem  # noqa: E402
import wx_archive  # noqa: E402

VAULT_DIR = qw_common.vault_root()
BRIEFING_DIR = VAULT_DIR / "00_总控台" / "复盘" / "每日简报"


def detect_quadrant(text: str) -> str:
    if "重要不紧急" in text:
        return "重要不紧急"
    if "紧急不重要" in text:
        return "紧急不重要"
    if "不重要不紧急" in text:
        return "不重要不紧急"
    if "灵感" in text:
        return "灵感池"
    if "紧急" in text or "马上" in text or "今天" in text or "立刻" in text:
        return "重要紧急"
    return "重要不紧急"


def add_todo_directly(list_name: str, name: str, body: str = "") -> dict[str, Any]:
    store = rem.load_store(auto_create=True)
    item = {
        "id": str(uuid.uuid4()),
        "list": list_name,
        "name": name.strip(),
        "body": body.strip(),
        "due": None,
        "priority": 0,
        "weekly": None,
        "completed": False,
        "createdAt": rem.now_iso(),
        "doneAt": None,
    }
    store.setdefault("items", []).append(item)
    rem.save_store(store)
    return item


def get_active_todos() -> list[dict[str, Any]]:
    store = rem.load_store(auto_create=True)
    return [it for it in store.get("items", []) if not it.get("completed")]


def get_latest_briefing_excerpt(max_chars: int = 2600) -> str:
    if not BRIEFING_DIR.is_dir():
        return ""
    files = sorted(BRIEFING_DIR.glob("*.md"), key=lambda p: p.name, reverse=True)
    if not files:
        return ""
    txt = files[0].read_text(encoding="utf-8", errors="replace")
    if txt.startswith("---"):
        parts = txt.split("---", 2)
        if len(parts) == 3:
            txt = parts[2].strip()
    return txt[:max_chars]


def search_wx(query: str, source_filter: str = "all", limit: int = 8) -> list[dict[str, Any]]:
    q = query.strip()
    if not q:
        return []
    chats, _ = wx_archive.load_catalog()
    ql = q.lower()
    hits: list[dict[str, Any]] = []
    for c in chats:
        is_qq = str(c.get("username") or "").startswith("qq_") or str(c.get("title") or "").startswith("[QQ]")
        if source_filter == "wechat" and is_qq:
            continue
        if source_filter == "qq" and not is_qq:
            continue
        title = str(c.get("title") or c.get("name") or "")
        msgs = wx_archive.get_messages(c)
        title_hit = ql in title.lower()
        for m in reversed(msgs):
            content = str(m.get("content") or "")
            sender = str(m.get("sender") or "")
            if title_hit or ql in content.lower() or ql in sender.lower():
                hits.append({
                    "chat_name": title,
                    "chat_type": c.get("chat_type", "private"),
                    "time": m.get("time", ""),
                    "sender": sender,
                    "content": re.sub(r"\s+", " ", content).strip()[:220],
                })
                if len(hits) >= limit:
                    return hits
    return hits


def scan_promises(days: int = 14, limit: int = 10) -> list[dict[str, Any]]:
    chats, _ = wx_archive.load_catalog()
    cutoff = (dt.datetime.now() - dt.timedelta(days=days)).strftime("%Y-%m-%d")
    results: list[dict[str, Any]] = []
    for c in chats:
        if c.get("chat_type") != "private":
            continue
        last_t = str(c.get("last_time") or "")
        if last_t and last_t[:10] < cutoff:
            continue
        title = str(c.get("title") or c.get("name") or "")
        msgs = wx_archive.get_messages(c)
        for m in reversed(msgs):
            t = str(m.get("time") or "")
            if t and t[:10] < cutoff:
                continue
            content = str(m.get("content") or "").strip()
            if not content or len(content) > 600:
                continue
            matched = [kw for kw in wx_archive.PROMISE_KEYWORDS if kw in content]
            if matched:
                results.append({
                    "chat_name": title,
                    "time": t,
                    "sender": str(m.get("sender") or ""),
                    "keywords": matched[:3],
                    "content": re.sub(r"\s+", " ", content)[:180],
                })
                break
        if len(results) >= limit:
            break
    results.sort(key=lambda x: x.get("time", ""), reverse=True)
    return results


def try_local_command(channel: str, msg: str) -> dict[str, Any] | None:
    s = msg.strip()
    if not s:
        return None

    # 1) Create todo command
    add_m = re.match(
        r"^(?:新增待办|新建待办|添加待办|加个待办|加待办|记一下|提醒我|待办|todo|\+)\s*[：: ]?\s*(.+)$",
        s,
        re.I,
    )
    if add_m:
        raw_task = add_m.group(1).strip()
        quad = detect_quadrant(s)
        clean_title = re.sub(
            r"^(?:重要紧急|重要不紧急|紧急不重要|不重要不紧急|灵感池)[：: ，,]*",
            "",
            raw_task,
        ).strip()
        if not clean_title:
            clean_title = raw_task
        item = add_todo_directly(quad, clean_title, body="来源：对话指令创建")
        return {
            "ok": True,
            "reply": f"已为你加入「{quad}」，你可以直接在下方卡片勾选完成、修改内容或调整优先级：",
            "cards": [{"type": "todo_created", "todo": item}],
            "refreshTodos": True,
        }

    # 2) Promise scan command
    if re.search(r"(?:扫|查|看|找).{0,6}(?:承诺|答应|漏掉|忘掉|待跟进)|^(?:承诺线索|扫承诺)$", s):
        items = scan_promises(days=14, limit=10)
        if not items:
            return {
                "ok": True,
                "reply": "最近 14 天私聊中没有发现明显的待跟进承诺线索。",
                "cards": [],
                "refreshTodos": False,
            }
        return {
            "ok": True,
            "reply": f"我从最近 14 天的私聊里筛出了 {len(items)} 条可能需要跟进的承诺线索，点右侧「＋加待办」可直接转成任务：",
            "cards": [{"type": "promises", "title": "最近 14 天承诺线索", "items": items}],
            "refreshTodos": False,
        }

    # 3) Search WeChat / QQ command
    search_m = re.match(r"^(?:搜一下|搜索|查一下|找一下|查找|搜|查)\s*(?:微信|qq|QQ|聊天)?\s*[：: ]?\s*(.+)$", s)
    if search_m and len(search_m.group(1).strip()) >= 1:
        kw = search_m.group(1).strip().strip("？?。！!")
        if kw not in ("待办", "任务", "今天要做什么", "简报"):
            src = "qq" if channel == "qq" else ("wechat" if channel == "wechat" else "all")
            hits = search_wx(kw, source_filter=src, limit=8)
            if not hits:
                return {
                    "ok": True,
                    "reply": f"在本地已同步的聊天记录中，没有找到包含「{kw}」的消息。",
                    "cards": [],
                    "refreshTodos": False,
                }
            return {
                "ok": True,
                "reply": f"在本地聊天记录中为你找到了 {len(hits)} 条与「{kw}」相关的消息：",
                "cards": [{"type": "wx_hits", "query": kw, "hits": hits}],
                "refreshTodos": False,
            }

    # 4) Show active todos
    if re.search(r"^(?:有哪些待办|今天要做什么|看看待办|待办清单|我的任务|待办)$", s):
        active = get_active_todos()
        return {
            "ok": True,
            "reply": f"你当前还有 {len(active)} 项进行中的待办，可直接在下方卡片勾选或编辑：",
            "cards": [{"type": "todo_list", "title": "当前待办事项", "items": active}],
            "refreshTodos": False,
        }

    return None


_TOPIC_REFS_RE = re.compile(r"\[\[TOPIC_REFS:(\[.*?\])\]\]\s*", re.S)
_FULL_SOURCE_RE = re.compile(r"\[\[FULL_SOURCE\]\]\s*")
_ACTION_BLOCK_RE = re.compile(r"```quadrant_actions\s*([\s\S]*?)```", re.I)
_MAINLINE_ACTION_BLOCK_RE = re.compile(r"```mainline_actions\s*([\s\S]*?)```", re.I)
_WIDGET_SPEC_RE = re.compile(r"(?:<<<WIDGET_SPEC\s*([\s\S]*?)\s*WIDGET_SPEC>>>|```widget_spec\s*([\s\S]*?)```)", re.I)
_WIDGET_CODE_RE = re.compile(r"(?:<<<WIDGET_CODE\s*([\s\S]*?)\s*WIDGET_CODE>>>|```widget_code\s*([\s\S]*?)```)", re.I)


def _parse_topic_refs(message: str) -> tuple[list[dict[str, Any]], bool, str]:
    txt = str(message or "")
    refs: list[dict[str, Any]] = []
    m = _TOPIC_REFS_RE.search(txt)
    if m:
        try:
            parsed = json.loads(m.group(1))
            if isinstance(parsed, list):
                refs = [r for r in parsed if isinstance(r, dict)]
        except Exception:
            pass
        txt = _TOPIC_REFS_RE.sub("", txt, count=1)
    full_source = bool(_FULL_SOURCE_RE.search(txt))
    if full_source:
        txt = _FULL_SOURCE_RE.sub("", txt)
    return refs, full_source, txt.strip()


def _extract_action_cards(raw_reply: str, channel: str = "") -> tuple[str, list[dict[str, Any]]]:
    text = str(raw_reply or "").strip()
    actions: list[dict[str, Any]] = []
    cards: list[dict[str, Any]] = []

    m_w = _WIDGET_SPEC_RE.search(text)
    m_c = _WIDGET_CODE_RE.search(text)
    if m_w or m_c:
        raw_spec = ((m_w.group(1) or m_w.group(2)) if m_w else "{}").strip()
        raw_code = ((m_c.group(1) or m_c.group(2)) if m_c else "").strip()
        # Strip optional ```python fences if model wrapped inside WIDGET_CODE
        raw_code = re.sub(r"^```(?:python)?\s*", "", raw_code, flags=re.I)
        raw_code = re.sub(r"\s*```$", "", raw_code)
        text = _WIDGET_SPEC_RE.sub("", text)
        text = _WIDGET_CODE_RE.sub("", text).strip()
        if channel and channel not in ("today", "briefing", "promises") and not channel.startswith("copilot::"):
            try:
                import widget_engine
                spec_obj = json.loads(raw_spec) if raw_spec else {}
                if isinstance(spec_obj, dict):
                    if raw_code and not spec_obj.get("collector_py"):
                        spec_obj["collector_py"] = raw_code
                    w_res = widget_engine.install_widget_from_spec(channel, spec_obj)
                    if w_res.get("ok"):
                        mf = w_res.get("manifest") or {}
                        cards.append({
                            "type": "widget_updated",
                            "topicId": channel,
                            "title": mf.get("title") or "扩展状态面板",
                            "icon": mf.get("icon") or "🧩",
                            "widget": w_res,
                        })
            except Exception as ex:
                cards.append({
                    "type": "widget_error",
                    "topicId": channel,
                    "error": f"扩展面板配置解析失败：{ex}",
                })

    if channel and channel not in ("today", "briefing", "promises", "todos_copilot", "mainline_copilot") and not channel.startswith("copilot::") and not channel.startswith("mainline::"):
        try:
            import miniapp_engine
            extracted_html, cleaned_text = miniapp_engine.extract_miniapp_from_reply(text)
            if extracted_html:
                m_res = miniapp_engine.save_miniapp(channel, extracted_html)
                if m_res.get("ok"):
                    text = (
                        (cleaned_text + "\n\n" if cleaned_text else "")
                        + f"✨ 已将小程序「{m_res.get('icon', '🧩')} {m_res.get('title', '自定义小程序')}」（v{m_res.get('version', 1)}）挂载到主面板运行，你可以直接在左侧使用或继续对话让我迭代改版。"
                    )
                    cards.append({
                        "type": "miniapp_updated",
                        "topicId": channel,
                        "title": m_res.get("title") or "自定义小程序",
                        "icon": m_res.get("icon") or "🧩",
                        "version": m_res.get("version") or 1,
                        "miniapp": m_res,
                    })
        except Exception:
            pass

    m = _ACTION_BLOCK_RE.search(text)
    if m:
        try:
            arr = json.loads(m.group(1).strip())
            if isinstance(arr, list):
                for it in arr[:8]:
                    if isinstance(it, dict) and it.get("action"):
                        actions.append(it)
        except Exception:
            pass
        text = _ACTION_BLOCK_RE.sub("", text).strip()
    if actions:
        cards.append({"type": "collab_actions", "items": actions})

    m_ml = _MAINLINE_ACTION_BLOCK_RE.search(text)
    if m_ml:
        ml_actions: list[dict[str, Any]] = []
        try:
            arr_ml = json.loads(m_ml.group(1).strip())
            if isinstance(arr_ml, list):
                for it in arr_ml[:12]:
                    if isinstance(it, dict) and it.get("action"):
                        ml_actions.append(it)
        except Exception:
            pass
        text = _MAINLINE_ACTION_BLOCK_RE.sub("", text).strip()
        if ml_actions:
            mid_val = channel.split("mainline::", 1)[1] if channel.startswith("mainline::") else ""
            cards.append({"type": "mainline_actions", "mainlineId": mid_val, "items": ml_actions})
    return text, cards


def _find_chat_record(chats: list[dict[str, Any]], hint_chat: str, fallback_text: str = "") -> dict[str, Any] | None:
    """Locate the best matching archived WeChat/QQ chat by explicit name or keywords in todo/promise."""
    hc = (hint_chat or "").strip().lower()
    if hc:
        for c in chats:
            t = str(c.get("title") or c.get("name") or "").strip().lower()
            if t == hc or t.replace("[qq] ", "") == hc.replace("[qq] ", ""):
                return c
        for c in chats:
            t = str(c.get("title") or c.get("name") or "").strip().lower()
            if hc in t or (len(t) >= 2 and t in hc):
                return c
    ft = (fallback_text or "").strip().lower()
    if ft:
        best_c, best_len = None, 0
        for c in chats:
            raw_t = str(c.get("title") or c.get("name") or "").strip()
            clean_t = re.sub(r"^\[QQ\]\s*", "", raw_t, flags=re.I).strip()
            if len(clean_t) >= 2 and clean_t.lower() in ft and len(clean_t) > best_len:
                best_c, best_len = c, len(clean_t)
        if best_c:
            return best_c
    return None


def _extract_expanded_messages(chat_rec: dict[str, Any], anchor_text: str, full_source: bool = False) -> list[dict[str, Any]]:
    """Pull original messages from chat_rec: ±15 messages around matched anchor, or up to 220 messages in full_source mode."""
    msgs = wx_archive.get_messages(chat_rec) or []
    if full_source:
        try:
            import db_history_reader
            title = str(chat_rec.get("title") or chat_rec.get("name") or "")
            db_msgs = db_history_reader.read_full_chat_history(title, max_messages=300)
            if db_msgs and len(db_msgs) > len(msgs):
                msgs = db_msgs
        except Exception:
            pass
        return msgs[-220:]

    if not msgs:
        return []

    # Build anchor tokens from todo/promise title+snippet to locate the exact original scene
    tokens = [t for t in re.split(r"[\s，。！？、：；:;,/（）()\[\]【】「」\"'·\-]+", anchor_text or "") if len(t) >= 2]
    tokens = [t for t in tokens if t not in ("微信", "来源", "来自", "待办", "跟进", "处理", "一下", "确认", "回复", "提醒")][:8]
    hit_idx = -1
    if tokens:
        best_score = 0
        for idx in range(len(msgs) - 1, -1, -1):
            c_txt = str(msgs[idx].get("content") or "")
            if not c_txt:
                continue
            sc = sum(1 for tok in tokens if tok in c_txt)
            if sc > best_score:
                best_score = sc
                hit_idx = idx
                if sc >= 2:
                    break
    if hit_idx >= 0:
        lo = max(0, hit_idx - 15)
        hi = min(len(msgs), hit_idx + 16)
        return msgs[lo:hi]
    return msgs[-35:]


_LIVE_MENTION_CACHE: dict[str, tuple[float, int, list[dict[str, Any]]]] = {}


def _merge_live_tail_for_mention(c_user: str, base_msgs: list[dict[str, Any]], max_live: int = 160) -> list[dict[str, Any]]:
    """
    On-demand single-session live DB tail read for @-mentions (zero .md writes, 30s in-memory cache).
    Ensures @-referencing any WeChat/QQ chat or group member always sees real-time messages even when
    background auto-sync polling is disabled.
    """
    if not c_user:
        return base_msgs
    last_ts = 0
    for m in reversed(base_msgs or []):
        t_val = int(m.get("ts") or 0)
        if t_val <= 0:
            t_str = str(m.get("time") or "").strip()
            if len(t_str) >= 19:
                try:
                    t_val = int(dt.datetime.strptime(t_str[:19], "%Y-%m-%d %H:%M:%S").timestamp())
                except Exception:
                    t_val = 0
        if t_val > 0:
            last_ts = t_val
            break
    now_t = time.time()
    cached = _LIVE_MENTION_CACHE.get(c_user)
    if cached and (now_t - cached[0]) < 30.0 and cached[1] == last_ts:
        fresh = cached[2]
    else:
        fresh = []
        try:
            import person_profile
            ok_db, db_m, _ = person_profile._fetch_direct_db_messages(c_user, after_ts=last_ts, max_msgs=max_live)
            if ok_db and db_m:
                fresh = db_m
        except Exception:
            fresh = []
        _LIVE_MENTION_CACHE[c_user] = (now_t, last_ts, fresh)
    if not fresh:
        return base_msgs
    if not base_msgs:
        return fresh[-max_live:]
    seen_tail = {
        (str(m.get("time") or ""), str(m.get("sender") or ""), str(m.get("content") or "")[:60])
        for m in base_msgs[-40:]
    }
    merged = list(base_msgs)
    for fm in fresh:
        sig = (str(fm.get("time") or ""), str(fm.get("sender") or ""), str(fm.get("content") or "")[:60])
        if sig not in seen_tail:
            merged.append(fm)
            seen_tail.add(sig)
    return merged


def _hydrate_topic_refs(
    channel: str,
    refs: list[dict[str, Any]],
    clean_message: str,
    full_source: bool,
) -> tuple[str, list[str]]:
    """Hydrate referenced briefings, todos, promises, and quadrants with their real original source messages & profiles."""
    if not refs:
        return "", []

    chats, _ = wx_archive.load_catalog()
    blocks: list[str] = []
    traces: list[str] = []

    for ref in refs[:8]:
        kind = str(ref.get("kind") or "").strip()
        label = str(ref.get("label") or ref.get("id") or "").strip()

        if kind == "vault":
            rel_path = str(ref.get("relPath") or ref.get("id") or "").strip()
            if rel_path:
                try:
                    import vault
                    ctx = vault.ENGINE.build_ai_context_for_note(
                        rel_path,
                        max_chars=12000 if full_source else 6500,
                    )
                    if ctx:
                        blocks.append(ctx)
                        traces.append(f"Obsidian知识库：{label or rel_path}")
                except Exception:
                    pass
            continue

        if kind in ("briefing", "week"):
            snap_ids = ref.get("snapIds") if isinstance(ref.get("snapIds"), list) else [ref.get("id")]
            snap_ids = [str(s).strip() for s in snap_ids if str(s or "").strip()][:5]
            combined_md_parts: list[str] = []
            source_chat_hints: list[str] = []
            for sid in snap_ids:
                p = briefing_digest.BRIEFING_DIR / f"{sid}.md"
                if not p.is_file():
                    continue
                md = p.read_text(encoding="utf-8", errors="replace").strip()
                cap = 14000 if full_source else 6500
                combined_md_parts.append(f"--- 简报原文：{sid} ---\n{md[:cap]}")
                # Extract source chat hints from lines like "来源：项目交流群 / ..."
                for m_src in re.finditer(r"来源[：:]\s*([^\n]+)", md):
                    seg = m_src.group(1)
                    for part in re.split(r"[/、,，&｜|]", seg):
                        p_clean = part.strip()
                        if 2 <= len(p_clean) <= 24 and p_clean not in source_chat_hints:
                            source_chat_hints.append(p_clean)
            if combined_md_parts:
                blocks.append(f"【引用的简报全文：{label}】\n" + "\n\n".join(combined_md_parts))
                traces.append(f"简报全文：{label}（{len(combined_md_parts)} 篇）")
                # Trace original source chats mentioned in user's question OR briefing sources
                matched_chats: list[dict[str, Any]] = []
                seen_titles: set[str] = set()
                # Prioritize chats explicitly mentioned in user's question
                for c in chats:
                    raw_t = str(c.get("title") or c.get("name") or "").strip()
                    clean_t = re.sub(r"^\[QQ\]\s*", "", raw_t, flags=re.I).strip()
                    if len(clean_t) >= 2 and clean_t.lower() in clean_message.lower() and raw_t not in seen_titles:
                        matched_chats.append(c)
                        seen_titles.add(raw_t)
                for h in source_chat_hints:
                    if len(matched_chats) >= (3 if full_source else 2):
                        break
                    hit_c = _find_chat_record(chats, h)
                    if hit_c:
                        rt = str(hit_c.get("title") or hit_c.get("name") or "")
                        if rt not in seen_titles:
                            matched_chats.append(hit_c)
                            seen_titles.add(rt)
                for mc in matched_chats[: (3 if full_source else 2)]:
                    mc_title = str(mc.get("title") or mc.get("name") or "")
                    exp_msgs = _extract_expanded_messages(mc, clean_message, full_source=full_source)
                    if exp_msgs:
                        mlines = [f"[{m.get('time','')}] {m.get('sender','')}: {str(m.get('content',''))[:220]}" for m in exp_msgs]
                        blocks.append(f"【简报溯源原始聊天：{mc_title}（共 {len(mlines)} 条）】\n" + "\n".join(mlines))
                        traces.append(f"溯源聊天「{mc_title}」{len(mlines)} 条")

        elif kind in ("todo", "promise"):
            note = str(ref.get("note") or ref.get("snippet") or "").strip()
            hint_chat = str(ref.get("chat") or ref.get("sourceChat") or "").strip()
            q_list = str(ref.get("list") or "").strip()
            due = str(ref.get("due") or "").strip()
            sender = str(ref.get("sender") or "").strip()
            meta_line = f"标题：{label}"
            if q_list:
                meta_line += f" | 象限：{q_list}"
            if due:
                meta_line += f" | 截止：{due}"
            if sender:
                meta_line += f" | 相关人：{sender}"
            if note:
                meta_line += f"\n备注/摘要：{note}"
            blocks.append(f"【引用的{'待办' if kind == 'todo' else '承诺线索'}】\n{meta_line}")

            # Trace back to original chat + expand ±15 messages (or full history) + Obsidian profile
            if not hint_chat and note:
                m_from = re.search(r"(?:来源|来自)[：:\s]*(?:微信|QQ)?[\s·\-]*([^\s，,。；;|]+)", note)
                if m_from:
                    hint_chat = m_from.group(1).strip()
            chat_rec = _find_chat_record(chats, hint_chat, f"{label} {note} {sender}")
            if chat_rec:
                c_title = str(chat_rec.get("title") or chat_rec.get("name") or "")
                exp_msgs = _extract_expanded_messages(chat_rec, f"{label} {note}", full_source=full_source)
                if exp_msgs:
                    mlines = [f"[{m.get('time','')}] {m.get('sender','')}: {str(m.get('content',''))[:240]}" for m in exp_msgs]
                    mode_s = "全量出处记录" if full_source else "命中处上下各扩展 15 条"
                    blocks.append(f"【自动溯源原始对话：{c_title}（{mode_s}，共 {len(mlines)} 条）】\n" + "\n".join(mlines))
                    traces.append(f"溯源「{c_title}」原文 {len(mlines)} 条（{'全量' if full_source else '前后扩展'}）")
                # Also load Obsidian person/group profile if available
                try:
                    import person_profile
                    prof = person_profile.get_profile(c_title)
                    if prof and prof.get("exists"):
                        ev = prof.get("evaluation") or prof.get("groupEval") or {}
                        p_lines = [f"- {k}：{str(v)[:200]}" for k, v in ev.items() if str(v or "").strip()][:5]
                        if p_lines:
                            blocks.append(f"【溯源对象长期档案：{c_title}】\n" + "\n".join(p_lines))
                            traces.append(f"已加载「{c_title}」档案")
                except Exception:
                    pass
            else:
                traces.append(f"已引用：{label}")

        elif kind == "quadrant":
            active = [it for it in get_active_todos() if str(it.get("list") or "") == label]
            q_lines = [
                f"- {it.get('name')}" + (f"（备注：{str(it.get('note',''))[:120]}）" if it.get("note") else "")
                for it in active[:30]
            ] or ["（该象限暂无待办）"]
            blocks.append(f"【引用象限：{label}（{len(active)} 项）】\n" + "\n".join(q_lines))
            traces.append(f"象限「{label}」{len(active)} 项")

        elif kind == "chat":
            raw_chat = str(ref.get("chat") or label or "").strip()
            chat_rec = _find_chat_record(chats, raw_chat, label)
            if chat_rec:
                c_title = str(chat_rec.get("title") or chat_rec.get("name") or "")
                c_user = str(chat_rec.get("username") or "").strip()
                is_qq = c_user.startswith("qq_") or c_title.startswith("[QQ]")
                plat = "QQ" if is_qq else "微信"
                clean_c = re.sub(r"^\[QQ\]\s*", "", c_title, flags=re.I).strip()
                has_prof_card = False
                try:
                    import person_profile
                    prof = person_profile.get_profile(c_title)
                    if prof and prof.get("exists"):
                        ev = prof.get("evaluation") or prof.get("groupEval") or {}
                        p_lines = [f"- {k}：{str(v)[:200]}" for k, v in ev.items() if str(v or "").strip()][:6]
                        if p_lines:
                            has_prof_card = True
                            blocks.append(f"【关联档案：{plat}·{clean_c}】\n" + "\n".join(p_lines))
                            traces.append(f"已加载「{clean_c}」档案")
                except Exception:
                    pass
                exp_msgs = _extract_expanded_messages(chat_rec, clean_message, full_source=full_source)
                if c_user:
                    exp_msgs = _merge_live_tail_for_mention(c_user, exp_msgs or [], max_live=160 if full_source else 100)
                if exp_msgs:
                    cap_c = 160 if full_source else (80 if not has_prof_card else 60)
                    mlines = [f"[{m.get('time','')}] {m.get('sender','')}: {str(m.get('content',''))[:220]}" for m in exp_msgs[-cap_c:]]
                    unprof_note = "" if has_prof_card else "（注：该对象尚未生成固定档案卡，已直接拉取其真实原始聊天记录，请直接基于下方一手对话进行分析！）\n"
                    blocks.append(f"【主动引用会话：{plat}·{clean_c}（共 {len(mlines)} 条）】\n{unprof_note}" + "\n".join(mlines))
                    traces.append(f"直读「{plat}·{clean_c}」原消息 {len(mlines)} 条" + ("" if has_prof_card else "（未建档自动读原文）"))

        elif kind == "chat_member":
            raw_chat = str(ref.get("chat") or "").strip()
            member = str(ref.get("member") or "").strip()
            chat_rec = _find_chat_record(chats, raw_chat, label)
            if chat_rec and member:
                c_title = str(chat_rec.get("title") or chat_rec.get("name") or "")
                c_user = str(chat_rec.get("username") or "").strip()
                is_qq = c_user.startswith("qq_") or c_title.startswith("[QQ]")
                plat = "QQ" if is_qq else "微信"
                clean_c = re.sub(r"^\[QQ\]\s*", "", c_title, flags=re.I).strip()
                try:
                    import person_profile
                    has_member_card = False
                    m_prof = person_profile.get_profile(c_title, member_name=member)
                    if m_prof and m_prof.get("exists"):
                        ev = m_prof.get("evaluation") or {}
                        props = m_prof.get("props") or {}
                        p_lines = []
                        if props.get("friction_stage") or props.get("tags"):
                            p_lines.append(f"- 关系阶段：{props.get('friction_stage') or '仅认识'} | 标签：{', '.join(props.get('tags') or [])}")
                        for k, v in ev.items():
                            if str(v or "").strip():
                                p_lines.append(f"- {k}：{str(v)[:240]}")
                        if p_lines:
                            has_member_card = True
                            blocks.append(f"【主动引用群成员个人档案：{plat}·{clean_c} / {member}】\n" + "\n".join(p_lines[:8]))
                            traces.append(f"已加载「{member}」个人档案")
                    g_prof = person_profile.get_profile(c_title, member_name="")
                    if g_prof and g_prof.get("exists"):
                        gev = g_prof.get("groupEval") or {}
                        if gev.get("summary"):
                            blocks.append(f"【所属群聊背景：{plat}·{clean_c}】\n- 群生态总评：{str(gev.get('summary'))[:240]}")
                    _, all_msgs = person_profile._get_chat_messages(c_title)
                    if not all_msgs:
                        all_msgs = wx_archive.get_messages(chat_rec)
                    if c_user:
                        all_msgs = _merge_live_tail_for_mention(c_user, all_msgs or [], max_live=200)
                    # If target member didn't speak in recent .md snapshot, pull deeper directly from local DB!
                    has_own = any(str(m.get("sender") or "").strip() == member for m in (all_msgs or []))
                    if not has_own and c_user:
                        ok_db, db_m, _ = person_profile._fetch_direct_db_messages(c_user, after_ts=0, max_msgs=25000)
                        if ok_db and db_m:
                            all_msgs = db_m
                    _, ctx_lines = person_profile._extract_member_msgs_with_ctx(
                        all_msgs,
                        member,
                        limit=(140 if full_source else 45),
                        before_win=6,
                        after_win=6,
                        full_text_threshold_chars=0,
                    )
                    if ctx_lines:
                        cap_n = 220 if full_source else 100
                        picked_lines = ctx_lines[-cap_n:]
                        unprof_hint = (
                            ""
                            if has_member_card
                            else f"（注：「{member}」尚未生成固定人物档案看板，以下已为你直读其在群内的真实原始发言与前后互动语境，请直接基于这些一手发言现场剖析其观点、性格与沟通建议，切勿回答引用为空！）\n"
                        )
                        blocks.append(
                            f"【群成员真实发言与前后群聊语境：{plat}·{clean_c} / {member}（共 {len(picked_lines)} 行）】\n{unprof_hint}"
                            + "\n".join(picked_lines)
                        )
                        traces.append(
                            f"直读「{plat}·{clean_c}/{member}」语境 {len(picked_lines)} 行"
                            + ("" if has_member_card else "（未建档自动读原消息）")
                        )
                except Exception:
                    pass

    return ("\n\n".join(blocks) + "\n") if blocks else "", traces


_COLLIDE_STOPWORDS = {
    "帮我", "一下", "一个", "这个", "那个", "可以", "觉得", "我想", "想法", "灵感", "记录", "总结",
    "分析", "看看", "怎么", "什么", "如何", "需要", "应该", "希望", "如果", "就是", "然后", "或者",
    "今天", "明天", "最近", "现在", "目前", "问题", "功能", "东西", "内容", "方式", "地方", "一下吧",
}


def _extract_collision_keywords(text: str) -> list[str]:
    s = str(text or "").strip()
    if len(s) < 4:
        return []
    # Extract English/alphanumeric tokens (3+ chars) and Chinese 2-4 char segments
    raw_tokens = re.findall(r"[A-Za-z0-9_+#.-]{3,24}|[\u4e00-\u9fff]{2,6}", s)
    kws: list[str] = []
    seen: set[str] = set()
    for tk in raw_tokens:
        low = tk.lower()
        if low in seen or tk in _COLLIDE_STOPWORDS:
            continue
        if tk.isdigit():
            continue
        seen.add(low)
        kws.append(tk)
        # Also split 4+ char Chinese phrases into 2-char sub-terms for recall without losing precision
        if len(tk) >= 4 and re.fullmatch(r"[\u4e00-\u9fff]+", tk):
            for sub in (tk[:2], tk[-2:]):
                if sub not in _COLLIDE_STOPWORDS and sub not in seen:
                    seen.add(sub)
                    kws.append(sub)
    return kws[:14]


def _build_14d_collision_context(
    clean_msg: str,
    existing_refs: list[dict[str, Any]],
    days: int = 14,
) -> tuple[str, list[str]]:
    """
    14 天高阈值精准碰撞引擎（宁缺毋滥，绝不强行跨度过大乱引用）：
    - 在最近 14 天的微信 + QQ 会话中按关键词高阈值检索，仅返回真正主题高度重合的 1~3 段内容；
    - 每段严格带 [QQ·群名] 或 [微信·群名] 平台标识，供 AI 输出带角标的碰撞建议。
    """
    kws = _extract_collision_keywords(clean_msg)
    if len(kws) < 1:
        return "", []

    cutoff_dt = dt.datetime.now() - dt.timedelta(days=days)
    cutoff_str = cutoff_dt.strftime("%Y-%m-%d")
    already_chats = {str(r.get("chat") or r.get("sourceChat") or r.get("label") or "").strip().lower() for r in (existing_refs or [])}

    chats, _ = wx_archive.load_catalog()
    scored_hits: list[tuple[int, str, str, list[str]]] = []  # (score, plat, clean_title, snippet_lines)

    for c in chats:
        raw_title = str(c.get("title") or c.get("name") or "").strip()
        if not raw_title:
            continue
        is_qq = str(c.get("username") or "").startswith("qq_") or raw_title.startswith("[QQ]")
        plat = "QQ" if is_qq else "微信"
        clean_title = re.sub(r"^\[QQ\]\s*", "", raw_title, flags=re.I).strip()
        if clean_title.lower() in already_chats or raw_title.lower() in already_chats:
            continue

        msgs = wx_archive.get_messages(c)[-120:]
        recent_msgs = [m for m in msgs if str(m.get("time") or "")[:10] >= cutoff_str]
        if not recent_msgs:
            continue

        best_idx = -1
        best_score = 0
        # Title match bonus
        title_low = clean_title.lower()
        title_bonus = 2 if any(k.lower() in title_low and len(k) >= 2 for k in kws) else 0

        for idx, m in enumerate(recent_msgs):
            content = str(m.get("content") or "").strip()
            if len(content) < 6 or len(content) > 800:
                continue
            low = content.lower()
            hit_kws = {k for k in kws if k.lower() in low}
            if not hit_kws:
                continue
            # Score: distinct keyword hits + bonus for longer exact terms (3+ chars)
            sc = len(hit_kws) + sum(1 for k in hit_kws if len(k) >= 3) + title_bonus
            if sc > best_score:
                best_score = sc
                best_idx = idx

        # High relevance threshold: must hit at least 2 distinct keywords or a strong 3+ char keyword + context
        if best_idx >= 0 and best_score >= 3:
            lo = max(0, best_idx - 2)
            hi = min(len(recent_msgs) - 1, best_idx + 3)
            snips = []
            for j in range(lo, hi + 1):
                mm = recent_msgs[j]
                cc = _clean_media_for_prompt(str(mm.get("content") or "")).strip()
                if cc:
                    snips.append(f"  [{str(mm.get('time',''))[5:16]}] {mm.get('sender','')}: {cc[:180]}")
            if snips:
                scored_hits.append((best_score, plat, clean_title, snips))

    if not scored_hits:
        return "", []

    scored_hits.sort(key=lambda x: x[0], reverse=True)
    top_hits = scored_hits[:3]
    blocks = []
    traces = []
    for _, plat, clean_title, snips in top_hits:
        blocks.append(f"### 来源：`[来源:{plat}·{clean_title}]`（近 {days} 天高相关碰撞片段）\n" + "\n".join(snips))
        traces.append(f"💡 14天碰撞：{plat}·{clean_title}")

    ctx = (
        "\n【近 14 天微信/QQ 高相关碰撞素材（仅在真正启发当前想法时引用，不相关可忽略）】\n"
        + "\n\n".join(blocks)
        + "\n"
    )
    return ctx, traces


def _extract_drag_quotes(raw_msg: str) -> tuple[list[dict[str, Any]], str]:
    """解析前端拖拽投放或划词引用附带的 `[[QUOTES:[...]]]` 前缀，返回 (quotes_list, clean_msg)。"""
    s = str(raw_msg or "")
    quotes: list[dict[str, Any]] = []
    marker = "[[QUOTES:"
    while True:
        pos = s.find(marker)
        if pos == -1:
            break
        json_start = pos + len(marker)
        try:
            dec = json.JSONDecoder()
            obj, end_rel = dec.raw_decode(s[json_start:])
            tail_pos = json_start + end_rel
            if s[tail_pos:tail_pos + 2] == "]]":
                if isinstance(obj, list):
                    for item in obj:
                        if isinstance(item, dict):
                            quotes.append(item)
                s = (s[:pos] + s[tail_pos + 2:]).strip()
                continue
        except Exception:
            pass
        break
    return quotes, s


def _extract_msg_anchor_window(
    source_msgs: list[dict[str, Any]],
    sender: str,
    msg_time: str,
    snippet: str,
    before_win: int = 10,
    after_win: int = 10,
) -> str:
    """在会话记录中精准定位用户拖入副驾驶的单条消息气泡，并展开其前后 ±10 条完整逻辑上下文。"""
    if not source_msgs:
        return ""
    snip_clean = re.sub(r"\s+", " ", str(snippet or "")).strip()[:48]
    time_clean = str(msg_time or "").strip()
    sender_clean = str(sender or "").strip()
    hit_idx = -1
    for i in range(len(source_msgs) - 1, -1, -1):
        m = source_msgs[i]
        m_txt = re.sub(r"\s+", " ", _clean_media_for_prompt(str(m.get("content") or ""))).strip()
        m_time = str(m.get("time") or "").strip()
        m_sender = str(m.get("sender") or "").strip()
        time_ok = (not time_clean) or (time_clean in m_time) or (m_time.endswith(time_clean))
        sender_ok = (not sender_clean) or (sender_clean == m_sender)
        txt_ok = bool(snip_clean) and (snip_clean in m_txt or m_txt[:36] in snip_clean)
        if time_ok and sender_ok and txt_ok:
            hit_idx = i
            break
    if hit_idx == -1 and snip_clean:
        for i in range(len(source_msgs) - 1, -1, -1):
            m_txt = re.sub(r"\s+", " ", _clean_media_for_prompt(str(source_msgs[i].get("content") or ""))).strip()
            if snip_clean[:24] in m_txt:
                hit_idx = i
                break
    if hit_idx == -1:
        return ""
    lo = max(0, hit_idx - before_win)
    hi = min(len(source_msgs), hit_idx + after_win + 1)
    lines: list[str] = []
    for j in range(lo, hi):
        m = source_msgs[j]
        txt = re.sub(r"\s+", " ", _clean_media_for_prompt(str(m.get("content") or ""))).strip()[:260]
        if not txt:
            continue
        mark = "👉【拖入锚点消息】" if j == hit_idx else "  "
        lines.append(f"{mark}[{str(m.get('time',''))[5:16]}] {m.get('sender','')}: {txt}")
    return "\n".join(lines)


def _format_drag_quotes_block(
    quotes: list[dict[str, Any]],
    source_msgs: list[dict[str, Any]] | None = None,
) -> tuple[str, list[str]]:
    """将用户拖拽或划词引用的多条精准摘录格式化为高权重上下文块。"""
    if not quotes:
        return "", []
    blocks: list[str] = []
    traces: list[str] = []
    for idx, q in enumerate(quotes[:12], 1):
        kind = str(q.get("kind") or "selection").strip()
        label = str(q.get("label") or "").strip()
        source = str(q.get("source") or "").strip()
        text = str(q.get("text") or "").strip()[:2400]
        sender = str(q.get("sender") or "").strip()
        msg_time = str(q.get("time") or "").strip()
        if kind == "chat_msg" and source_msgs:
            win_txt = _extract_msg_anchor_window(source_msgs, sender, msg_time, text, before_win=10, after_win=10)
            hdr = f"### 🎯 拖入消息锚点 #{idx}（{source or f'{sender} {msg_time}'.strip()}）"
            body = f"锚点原话：{text}\n"
            if win_txt:
                body += f"该条消息前后 ±10 条完整上下文：\n{win_txt}"
            blocks.append(f"{hdr}\n{body}")
            traces.append(f"🎯 消息锚点：{label or sender or '对话片段'}")
        else:
            kind_lbl = {
                "selection": "划词精准摘录",
                "widget_card": "自定义拓展面板卡片",
                "briefing_card": "简报/资源卡片",
                "promise": "承诺/跟进线索",
                "todo": "四象限待办卡片",
                "chat_msg": "聊天消息引用",
            }.get(kind, "精准引用")
            hdr = f"### 🔖 {kind_lbl} #{idx}" + (f"（来源：{source}）" if source else "")
            blocks.append(f"{hdr}\n{text or label}")
            traces.append(f"🔖 {kind_lbl}：{(label or source or text)[:28]}")
    ctx = (
        "\n【用户主动拖拽 / 划词精准引用的重点内容（请优先围绕这些确切原文与上下文作答）】\n"
        + "\n\n".join(blocks)
        + "\n"
    )
    return ctx, traces


def build_ai_prompt(
    channel: str,
    message: str,
    chat_name: str,
    history: list[dict[str, Any]],
    context_scope: dict[str, Any] | None = None,
) -> tuple[str, list[str]]:
    is_custom_topic = bool(
        channel
        and channel not in ("today", "briefing", "promises", "todos_copilot", "mainline_copilot")
        and not channel.startswith("mainline::")
        and not channel.startswith("copilot::")
    )
    default_scope = {
        "todos": not is_custom_topic,
        "briefing": not is_custom_topic,
        "chat": not is_custom_topic,
        "vault": True,
        "network": True,
        "ai": True,
    }
    scope = dict(default_scope)
    if isinstance(context_scope, dict):
        for k in default_scope:
            if k in context_scope:
                scope[k] = bool(context_scope[k])

    drag_quotes, msg_no_quotes = _extract_drag_quotes(message)
    refs, full_source, clean_msg = _parse_topic_refs(msg_no_quotes)
    ref_context, trace_sources = _hydrate_topic_refs(channel, refs, clean_msg, full_source)
    if drag_quotes:
        dq_ctx, dq_traces = _format_drag_quotes_block(drag_quotes)
        ref_context = dq_ctx + ref_context
        trace_sources = dq_traces + trace_sources

    collide_ctx = ""
    if scope["chat"]:
        collide_ctx, collide_traces = _build_14d_collision_context(clean_msg, refs, days=14)
        if collide_traces:
            trace_sources.extend(collide_traces)

    todo_section = ""
    if scope["todos"]:
        active = get_active_todos()
        todo_lines = "\n".join(
            f"- [{it.get('list')}] {it.get('name')}"
            + (f" (截止 {str(it.get('due'))[:10]})" if it.get("due") else "")
            + (f" — {str(it.get('note'))[:80]}" if it.get("note") else "")
            for it in active[:25]
        ) or "（暂无活跃待办）"
        todo_section = f"\n【用户当前的四象限待办与灵感池】\n{todo_lines}\n"

    brief_section = ""
    if scope["briefing"]:
        kn = briefing_digest.search_knowledge(clean_msg or message, limit=5)
        kn_lines = []
        if kn.get("latestSummary"):
            kn_lines.append(f"- 最新双端简报提要：{kn['latestSummary']}")
        if kn.get("matchedResources"):
            kn_lines.append("- 按需检索到的历史资源：")
            for r in kn["matchedResources"]:
                kn_lines.append(f"  * [{r.get('category')}] {r.get('name')} ({r.get('url')}) — {r.get('desc')}（来源：{r.get('source') or '简报'}）")
        if kn.get("matchedFollowups"):
            kn_lines.append("- 按需检索到的未闭环跟进：")
            for fu in kn["matchedFollowups"]:
                kn_lines.append(f"  * {fu.get('who')}：{fu.get('what')} → {fu.get('action')}")
        brief_excerpt = "\n".join(kn_lines) if kn_lines else "（暂无相关简报摘要）"
        brief_section = f"\n【双端简报与知识库摘要】\n{brief_excerpt}\n"

    chat_context = ""
    if chat_name and scope["chat"]:
        chats, _ = wx_archive.load_catalog()
        for c in chats:
            if str(c.get("title") or c.get("name") or "") == chat_name:
                msgs = wx_archive.get_messages(c)[-20:]
                lines = [f"[{m.get('time','')}] {m.get('sender','')}: {str(m.get('content',''))[:180]}" for m in msgs]
                chat_context = f"\n【当前查看的会话：{chat_name}（最近 {len(lines)} 条）】\n" + "\n".join(lines)
                break

    hist_lines = []
    for h in history[-6:]:
        role = "用户" if h.get("role") == "user" else "助理"
        hist_lines.append(f"{role}：{str(h.get('text', ''))[:300]}")
    hist_block = "\n".join(hist_lines) if hist_lines else "（首轮对话）"

    widget_guide = ""
    if is_custom_topic:
        try:
            import agent_runtime
            widget_guide = agent_runtime.build_agent_prompt_injection(channel, scope)
        except Exception:
            widget_guide = ""
        try:
            import miniapp_engine
            cur_ma = miniapp_engine.get_miniapp(channel)
            if cur_ma.get("exists") and cur_ma.get("html"):
                widget_guide += (
                    f"\n【当前已挂载小程序「{cur_ma.get('title')}」(v{cur_ma.get('version')}) 源码参考（修改时请输出更新后的完整 ```artifact 代码块）】\n"
                    f"```html\n{str(cur_ma['html'])[:14000]}\n```\n"
                )
        except Exception:
            pass

    if is_custom_topic and not scope["todos"] and not scope["briefing"] and not scope["chat"]:
        # Clean Pure Dev / Mini-App Mode: zero noisy todos/briefings/chat dumps!
        prompt = f"""你是用户的私人中文 AI 助手与小程序开发工程师，运行在 macOS「四象限工作台」的纯净自定义话题中。
当前会话处于【纯净模式】：未注入无关的四象限待办、每日简报或聊天记录，请专注回应用户当前需求（如开发/修改小程序、讨论问题或分析用户主动 `@` 引用的材料）。
{widget_guide}
{ref_context}

【最近对话上下文】
{hist_block}

【用户刚刚发来的消息】
{clean_msg}
"""
        return prompt, trace_sources

    todos_focus_guide = ""
    if channel == "todos_copilot":
        todos_focus_guide = (
            "0. **四象限专属副驾驶职责**：你当前位于用户的「四象限工作台」右侧 AI 副驾驶。请围绕用户的四象限待办与灵感池，"
            "优先协助用户做任务优先级排布（重要紧急四象限法）、复杂待办微步骤拆解、批量建待办/移象限/销项、周期复盘，以及结合 `@` 引用的原始微信/QQ对话上下文还原任务前因后果。\n"
        )
    elif channel == "mainline_copilot" or channel.startswith("mainline::"):
        try:
            import mainline_store
            _mid = channel.split("mainline::", 1)[1] if channel.startswith("mainline::") else ""
            _ml_ctx = mainline_store.build_copilot_context(_mid)
        except Exception:
            _ml_ctx = ""
        todos_focus_guide = (
            "0. **主线脉络可执行架构副驾驶职责（非常重要！）**：你当前位于「应汐 · 主线脉络（倒置汇流树）」右侧 AI 副驾驶。\n"
            "你不仅是问答顾问，更是能**直接帮用户演化主线、校准雷达检索画像、调度全库/增量回溯、把情报转为执行任务**的协作搭档。\n"
            "当用户跟你讨论方向调整、增删改支流、挂载关注群聊、校准雷达强锚点/弱词/排除词、将某条雷达情报转为任务、或要求启动全库回溯/增量雷达时，"
            "请在清晰简洁的中文讨论回复**最后**，附上一个结构化 JSON 动作提案块（前端会渲染成「一键确认应用到主线」卡片，用户点击后即实时更新左侧画布与后台队列）：\n"
            "```mainline_actions\n"
            "[\n"
            '  {"action": "update_mainline", "title": "新标题(可选)", "vision": "新愿景(可选)", "deadline": "YYYY-MM-DD(可选)"},\n'
            '  {"action": "upsert_branch", "branchId": "已有支流ID或留空新建", "title": "支流名", "status": "active|blocked|done", "owner": "协作者(可选)", "keywords": ["关键词1","关键词2"], "sources": ["关注群名"]},\n'
            '  {"action": "delete_branch", "branchId": "要移除的支流ID", "branchTitle": "支流名"},\n'
            '  {"action": "add_node", "branchId": "支流ID", "branchTitle": "支流名", "title": "可执行任务/里程碑标题", "snippet": "简要说明", "addToQuadrant": false},\n'
            '  {"action": "update_radar_profile", "mode": "merge|replace", "strongAnchors": ["强锚点术语"], "weakSignals": ["弱领域词"], "negativeTerms": ["负向排除词"], "lookbackDays": 180},\n'
            '  {"action": "add_linked_chat", "chatName": "微信群名或[QQ] 群名", "platform": "wechat|qq", "branchTitle": "可选归属支流名"},\n'
            '  {"action": "promote_intel", "intelId": "上下文中的intelId", "branchId": "支流ID", "addToQuadrant": true},\n'
            '  {"action": "trigger_radar", "mode": "full|incremental", "lookbackDays": 180}\n'
            "]\n"
            "```\n"
            "（规则：仅在确实涉及主线修改、画像校准、转任务或启动雷达时输出该块，只列实际需要执行的动作；纯聊天/纯解读无需输出。）\n"
            f"{_ml_ctx}\n"
        )

    actions_guide = ""
    if scope["todos"]:
        actions_guide = """4. 当用户希望你记录灵感、新增待办、标记完成、调整象限，或你在分析中提炼出了值得落盘的任务/灵感时，请在正常中文回复的**最后**附上一个可选的 JSON 动作块（用户点击按钮才会生效，绝不强行改动）：
```quadrant_actions
[
  {"action": "add_todo", "list": "重要紧急|重要不紧急|紧急不重要|灵感备忘", "name": "简洁待办或灵感标题", "note": "补充背景或出处（如 [QQ·xxx] / 灵感碰撞）", "due": ""},
  {"action": "complete_todo", "name": "已有待办的标题关键词"},
  {"action": "move_todo", "name": "已有待办的标题关键词", "toList": "重要紧急|重要不紧急|紧急不重要|灵感备忘"},
  {"action": "save_obsidian", "title": "沉淀笔记标题", "content": "提炼后的 Markdown 摘要"}
]
```
（仅在确实有需要落盘的任务/灵感/笔记时输出该块；纯问答无需输出。）
"""

    prompt = f"""你是用户的私人中文工作协作与灵感碰撞助理，正运行在用户的 macOS 桌面「四象限工作台」中。
请用简洁、自然、高信息密度的中文直接回复用户。
重要原则：
{todos_focus_guide}1. **聚焦当前已开放的信息范围**：仅结合下方已提供的上下文（以及用户主动 `@` 引用或拖拽的内容）给出高价值回应，严禁编造或强行牵扯无关内容。
2. **句末来源角标规范（重要！）**：只要某段话或某条建议引用了具体出处，请在该段最后一个字后直接附上标准角标（前端会自动渲染为精致右下角脚标并支持点击跳转）：
   - 来自 QQ 会话：`[来源:QQ·群名或人名]`（注意：仅当信息确实来自 QQ 时才标 QQ）
   - 来自微信会话：`[来源:微信·群名或人名]`
   - 来自四象限待办：`[来源:四象限·象限名]`
   - 来自每日简报：`[来源:简报·日期]`
   - 用户新灵感：`[来源:灵感]`
3. 如果下方已加载【引用的简报全文 / 自动溯源原始对话 / 长期档案 / Obsidian 知识库笔记】，必须**严格基于原始事实**分析，绝不凭标题猜测。
{actions_guide}{widget_guide}{todo_section}{brief_section}{ref_context}{collide_ctx}{chat_context}

【最近对话上下文】
{hist_block}

【用户刚刚发来的消息】
{clean_msg}
"""
    return prompt, trace_sources


def extract_chat_promises(chat_name: str, limit: int = 10) -> list[dict[str, Any]]:
    chats, _ = wx_archive.load_catalog()
    results: list[dict[str, Any]] = []
    for c in chats:
        title = str(c.get("title") or c.get("name") or "")
        if title != chat_name:
            continue
        msgs = wx_archive.get_messages(c)[-80:]
        for m in reversed(msgs):
            content = str(m.get("content") or "").strip()
            if not content or len(content) > 600:
                continue
            matched = [kw for kw in wx_archive.PROMISE_KEYWORDS if kw in content]
            if matched:
                results.append({
                    "chat_name": title,
                    "time": str(m.get("time") or ""),
                    "sender": str(m.get("sender") or ""),
                    "keywords": matched[:3],
                    "content": re.sub(r"\s+", " ", content)[:180],
                })
                if len(results) >= limit:
                    break
        break
    return results


_MEDIA_TAG_RE = re.compile(r"\[\[(IMG|FILE|VIDEO|FACE)\|([^\]]+)\]\]")


def _fmt_size(num: int) -> str:
    n = int(num or 0)
    if n <= 0:
        return "未知大小"
    if n < 1024:
        return f"{n} B"
    if n < 1024 * 1024:
        return f"{n / 1024:.1f} KB"
    return f"{n / (1024 * 1024):.1f} MB"


def _parse_kv_fields(raw: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for seg in raw.split("|"):
        if "=" in seg:
            k, v = seg.split("=", 1)
            out[k.strip()] = v.strip()
    return out


def _clean_media_for_prompt(text: str) -> str:
    """将结构化媒体标签清洗为轻量元数据文本，默认绝不自动读取大文件或视频正文。"""
    def _rep(m: re.Match[str]) -> str:
        kind = m.group(1)
        kv = _parse_kv_fields(m.group(2))
        name = kv.get("name") or "未命名"
        sz = int(kv.get("size") or 0)
        sz_s = f", {_fmt_size(sz)}" if sz > 0 else ""
        if kind == "FACE":
            return f"[{name}]"
        if kind == "IMG":
            if kv.get("sticker") == "1":
                return f"[表情: {name}]"
            return f"[图片: {name}{sz_s}]"
        if kind == "FILE":
            return f"[文件: {name}{sz_s}（默认未读取全文，需用户授权）]"
        if kind == "VIDEO":
            dur = kv.get("dur")
            dur_s = f", {dur}秒" if dur and dur != "0" else ""
            return f"[视频: {name}{sz_s}{dur_s}（默认未读取，需用户授权）]"
        return m.group(0)
    return _MEDIA_TAG_RE.sub(_rep, text)


_IMG_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".heic"}
_VID_EXTS = {".mp4", ".mov", ".mkv", ".avi", ".webm", ".m4v"}
_AUD_EXTS = {".mp3", ".m4a", ".wav", ".ogg", ".amr", ".silk", ".aac", ".flac"}


def classify_attachment_kind(raw_kind: str, filename: str) -> str:
    rk = str(raw_kind or "").strip().lower()
    ext = Path(str(filename or "")).suffix.lower()
    if rk in ("img", "image") or ext in _IMG_EXTS:
        return "img"
    if rk == "video" or ext in _VID_EXTS:
        return "video"
    if rk in ("audio", "voice") or ext in _AUD_EXTS:
        return "audio"
    return "file"


def scan_chat_attachments(chat_name: str, limit: int = 60) -> list[dict[str, Any]]:
    """扫描指定会话最近 200 条消息中的图片、视频、音频与文件，供用户在授权面板分类勾选。"""
    chats, _ = wx_archive.load_catalog()
    items: list[dict[str, Any]] = []
    seen: set[str] = set()
    for c in chats:
        if str(c.get("title") or c.get("name") or "") != chat_name:
            continue
        msgs = wx_archive.get_messages(c)[-200:]
        for m in reversed(msgs):
            content = str(m.get("content") or "")
            for match in _MEDIA_TAG_RE.finditer(content):
                kind = match.group(1)
                kv = _parse_kv_fields(match.group(2))
                if kind in ("IMG", "FACE") and (kind == "FACE" or kv.get("sticker") == "1"):
                    continue
                name = kv.get("name") or ("图片" if kind == "IMG" else ("语音/音频" if kind in ("AUDIO", "VOICE") else "未命名"))
                path_val = kv.get("path") or ""
                src_val = kv.get("src") or ""
                if kind == "IMG" and not path_val and src_val.startswith("file://"):
                    from urllib.parse import unquote
                    path_val = unquote(src_val[7:])
                size_bytes = int(kv.get("size") or 0)
                if size_bytes <= 0 and path_val and Path(path_val).is_file():
                    try:
                        size_bytes = Path(path_val).stat().st_size
                    except Exception:
                        pass
                dedup = f"{kind}:{name}:{path_val}"
                if dedup in seen:
                    continue
                seen.add(dedup)
                norm_kind = classify_attachment_kind(kind, name)
                ext = Path(name).suffix.lower()
                if norm_kind == "video" or size_bytes >= 5 * 1024 * 1024:
                    risk = "high"
                    risk_label = "大文件/视频"
                elif size_bytes >= 200 * 1024 or ext in (".pdf", ".zip", ".rar", ".7z"):
                    risk = "medium"
                    risk_label = "中等体积"
                else:
                    risk = "low"
                    risk_label = "轻量快读"
                items.append({
                    "kind": norm_kind,
                    "name": name,
                    "size": size_bytes,
                    "sizeLabel": _fmt_size(size_bytes),
                    "risk": risk,
                    "riskLabel": risk_label,
                    "path": path_val,
                    "src": src_val,
                    "available": bool(path_val and Path(path_val).is_file()),
                    "sender": str(m.get("sender") or ""),
                    "time": str(m.get("time") or "")[5:16],
                })
                if len(items) >= limit:
                    break
            if len(items) >= limit:
                break
        break
    return items


def prepare_attachments_for_ai(
    attachments: list[dict[str, Any]] | None,
    max_images: int = 6,
) -> tuple[str, list[dict[str, Any]]]:
    """将已授权的聊天附件与用户主动上传的本机文件转为安全文本块 + 多模态 media_parts。"""
    import base64
    import mimetypes
    import shutil
    import subprocess
    import tempfile

    if not attachments:
        return "", []

    text_blocks: list[str] = []
    media_parts: list[dict[str, Any]] = []
    img_count = 0

    for item in attachments:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or "未命名附件").strip()
        path_str = str(item.get("path") or "").strip()
        data_url = str(item.get("dataUrl") or "").strip()
        kind = classify_attachment_kind(str(item.get("kind") or ""), name)

        # 1) Directly pasted / inline base64 image
        if data_url.startswith("data:image/") and ";base64," in data_url:
            header, b64 = data_url.split(";base64,", 1)
            mime = header[5:].strip() or "image/png"
            if img_count < max_images and len(b64) <= 12 * 1024 * 1024:
                media_parts.append({"kind": "image", "mime": mime, "b64": b64, "name": name})
                img_count += 1
                text_blocks.append(f"【附带图片：{name}】（已以多模态视觉图像传入，请结合画面内容分析）")
            else:
                text_blocks.append(f"【附带图片：{name}】（超出单次图片数量/体积上限，未加载画面）")
            continue

        if not path_str:
            continue
        p = Path(path_str)
        if not p.is_file():
            text_blocks.append(f"【附件：{name}】本地未找到文件（可能尚未下载到本地）")
            continue

        sz = p.stat().st_size
        sz_lbl = _fmt_size(sz)
        mime = str(item.get("mime") or "").strip() or (mimetypes.guess_type(str(p))[0] or "application/octet-stream")

        if kind == "img":
            if img_count < max_images and sz <= 8 * 1024 * 1024:
                try:
                    b64 = base64.b64encode(p.read_bytes()).decode("ascii")
                    if not mime.startswith("image/"):
                        mime = "image/png"
                    media_parts.append({"kind": "image", "mime": mime, "b64": b64, "name": name})
                    img_count += 1
                    text_blocks.append(f"【附带图片：{name} ({sz_lbl})】（已以多模态视觉图像传入）")
                except Exception as ex:
                    text_blocks.append(f"【附带图片：{name}】读取失败：{ex}")
            else:
                text_blocks.append(f"【附带图片：{name} ({sz_lbl})】体积超过 8MB 或已达单次 6 张图片上限，跳过图像传入")
            continue

        if kind == "video":
            ffmpeg_bin = shutil.which("ffmpeg")
            extracted = 0
            if ffmpeg_bin and img_count < max_images:
                try:
                    with tempfile.TemporaryDirectory(prefix="qw_vid_") as td:
                        out_pat = str(Path(td) / "frame_%02d.jpg")
                        # Extract up to 3 lightweight keyframes (max width 720px) quickly
                        subprocess.run(
                            [ffmpeg_bin, "-y", "-i", str(p), "-vf", "fps=1/5,scale='min(720,iw)':-1", "-vframes", "3", "-q:v", "5", out_pat],
                            capture_output=True,
                            timeout=20,
                        )
                        frames = sorted(Path(td).glob("frame_*.jpg"))
                        if not frames:
                            subprocess.run(
                                [ffmpeg_bin, "-y", "-i", str(p), "-vframes", "1", "-vf", "scale='min(720,iw)':-1", "-q:v", "5", str(Path(td) / "frame_01.jpg")],
                                capture_output=True,
                                timeout=15,
                            )
                            frames = sorted(Path(td).glob("frame_*.jpg"))
                        for idx, fp in enumerate(frames[:3], 1):
                            if img_count >= max_images:
                                break
                            b64 = base64.b64encode(fp.read_bytes()).decode("ascii")
                            media_parts.append({"kind": "image", "mime": "image/jpeg", "b64": b64, "name": f"{name}#帧{idx}"})
                            img_count += 1
                            extracted += 1
                except Exception:
                    extracted = 0
            if extracted > 0:
                text_blocks.append(f"【附带视频：{name} ({sz_lbl})】（已自动抽取 {extracted} 张关键帧画面传入，请结合画面内容分析）")
            else:
                text_blocks.append(f"【附带视频：{name} ({sz_lbl})】（本机未检测到 ffmpeg 或抽帧超时，当前仅提供文件元信息）")
            continue

        if kind == "audio":
            if sz <= 10 * 1024 * 1024:
                try:
                    b64 = base64.b64encode(p.read_bytes()).decode("ascii")
                    if not mime.startswith("audio/"):
                        mime = "audio/mpeg"
                    media_parts.append({"kind": "audio", "mime": mime, "b64": b64, "name": name})
                    text_blocks.append(f"【附带音频：{name} ({sz_lbl})】（已附带音频数据；支持原生音频的 Gemini 通道可直接听取，其他纯文本/视觉通道仅可见元信息）")
                except Exception as ex:
                    text_blocks.append(f"【附带音频：{name}】读取失败：{ex}")
            else:
                text_blocks.append(f"【附带音频：{name} ({sz_lbl})】体积超过 10MB，仅提供元信息")
            continue

        # Document / text / code / PDF / docx / xlsx
        ok_read, doc_txt = read_authorized_file(path_str, max_chars=12000)
        if ok_read:
            text_blocks.append(f"【附带文档：{name} ({sz_lbl})】\n{doc_txt}")
        else:
            text_blocks.append(f"【附带文档：{name} ({sz_lbl})】{doc_txt}")

    if not text_blocks:
        return "", media_parts
    combined = (
        "\n\n=== 本次附带 / 已授权读取的附件材料（请务必结合这些材料回答） ===\n"
        + "\n\n".join(text_blocks)
        + "\n=== 附件材料结束 ===\n"
    )
    return combined, media_parts


def read_authorized_file(path_str: str, max_chars: int = 12000) -> tuple[bool, str]:
    """仅在用户明确授权后，以安全字数上限只读解析单个本地文件（防长小说/大视频爆费）。"""
    import zipfile
    import xml.etree.ElementTree as ET

    p = Path(path_str)
    if not p.is_file():
        return False, f"本地未找到文件（可能尚未在微信/QQ内点击下载）：{p.name}"
    sz = p.stat().st_size
    ext = p.suffix.lower()

    if ext in (".mp4", ".mov", ".mkv", ".avi", ".webm"):
        return True, f"【视频元数据】文件名：{p.name}，体积：{_fmt_size(sz)}（为防止高耗时与高额 Token 费用，未将原始视频流送入文本模型；如需分析请先转字幕或提供关键截图）。"

    if ext in (".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp"):
        return True, f"【本地图片】文件名：{p.name}，体积：{_fmt_size(sz)}，路径：{p}（已纳入本次上下文，若当前模型不支持直接看图，请简述关注点或切换到多模态视觉模型）。"

    if ext in (".zip", ".rar", ".7z", ".dmg", ".exe", ".pkg"):
        if ext == ".zip" and sz <= 30 * 1024 * 1024:
            try:
                with zipfile.ZipFile(p) as zf:
                    names = zf.namelist()[:40]
                return True, f"【压缩包目录】{p.name}（{_fmt_size(sz)}，共 {len(names)}+ 项）：\n" + "\n".join(f"- {n}" for n in names)
            except Exception:
                pass
        return True, f"【二进制/安装包文件】{p.name}（{_fmt_size(sz)}），非纯文本文档，已跳过正文读取。"

    if ext == ".docx":
        try:
            with zipfile.ZipFile(p) as zf:
                xml_bytes = zf.read("word/document.xml")
            root = ET.fromstring(xml_bytes)
            paras = []
            for el in root.iter():
                if el.tag.endswith("}p"):
                    txt = "".join(t.text or "" for t in el.iter() if t.tag.endswith("}t")).strip()
                    if txt:
                        paras.append(txt)
            full = "\n".join(paras)
            if len(full) > max_chars:
                return True, full[:max_chars] + f"\n\n[⚠️ 安全截断：原文共 {len(full)} 字，已仅取前 {max_chars} 字以控制耗时与费用]"
            return True, full or "（Word 文档正文为空）"
        except Exception as exc:
            return False, f"解析 Word 失败：{exc}"

    if ext == ".pdf":
        for mod_name in ("pypdf", "PyPDF2", "fitz"):
            try:
                if mod_name in ("pypdf", "PyPDF2"):
                    mod = __import__(mod_name)
                    reader = mod.PdfReader(str(p))
                    chunks = []
                    total = 0
                    for idx, page in enumerate(reader.pages[:30]):
                        t = (page.extract_text() or "").strip()
                        if t:
                            chunks.append(f"--- 第 {idx + 1} 页 ---\n{t}")
                            total += len(t)
                            if total >= max_chars:
                                break
                    full = "\n".join(chunks)
                    if len(full) > max_chars:
                        full = full[:max_chars] + f"\n\n[⚠️ 安全截断：已取前 {max_chars} 字]"
                    return True, full or "（PDF 未提取到可选中文本，可能是扫描图片版）"
            except Exception:
                continue
        return True, f"【PDF 文件】{p.name}（{_fmt_size(sz)}）：当前 Python 环境未安装 pypdf，建议在系统预览中打开或安装 pypdf 后再读取正文。"

    # 纯文本 / 代码 / Markdown / CSV / JSON / HTML
    if sz > 10 * 1024 * 1024:
        return True, f"【超大文本文件】{p.name}（{_fmt_size(sz)}）：为防止长小说/大日志爆费，仅读取文件开头 {max_chars} 字符：\n" + p.read_bytes()[:max_chars * 3].decode("utf-8", errors="ignore")[:max_chars]
    try:
        raw_bytes = p.read_bytes()
        try:
            txt = raw_bytes.decode("utf-8")
        except UnicodeDecodeError:
            txt = raw_bytes.decode("gb18030", errors="ignore")
        if len(txt) > max_chars:
            return True, txt[:max_chars] + f"\n\n[⚠️ 安全截断：原文共 {len(txt)} 字，已仅取前 {max_chars} 字以控制耗时与费用]"
        return True, txt
    except Exception as exc:
        return False, f"读取文本失败：{exc}"


def _format_profile_memory_block(prof: dict[str, Any]) -> str:
    """将 Obsidian 人物档案或群聊生态档案压缩为高密度长期记忆块，供副驾驶直接调用。"""
    if not prof or not prof.get("exists"):
        return ""
    kind = prof.get("profileKind") or "person"
    p = prof.get("props") or {}
    lines: list[str] = []
    if kind == "group":
        ge = prof.get("groupEval") or {}
        if ge.get("summary"): lines.append(f"- 群生态总评：{ge['summary']}")
        if ge.get("positioning"): lines.append(f"- 群定位：{ge['positioning']}")
        if ge.get("topics"): lines.append(f"- 核心话题与风向：{ge['topics']}")
        if ge.get("key_people"): lines.append(f"- 群内核心人物格局：{ge['key_people']}")
        if ge.get("strategy"): lines.append(f"- 参与与链接策略：{ge['strategy']}")
        if ge.get("rules_risk"): lines.append(f"- 群氛围与雷区：{ge['rules_risk']}")
        if p.get("next_step"): lines.append(f"- 当前建议动作：{p['next_step']}")
    else:
        ev = prof.get("evaluation") or {}
        meta_bits = [x for x in [p.get("friction_stage"), p.get("status"), p.get("company"), p.get("role")] if x]
        if meta_bits:
            lines.append(f"- 关系阶段与背景：{' / '.join(meta_bits)}")
        if p.get("tags"):
            lines.append(f"- 关键词标签：{', '.join(p['tags'])}")
        if ev.get("summary"): lines.append(f"- 核心研判：{ev['summary']}")
        if ev.get("personality"): lines.append(f"- 性格与行事风格：{ev['personality']}")
        if ev.get("desires"): lines.append(f"- 核心所求与痛点：{ev['desires']}")
        if ev.get("likes"): lines.append(f"- 偏好与喜欢：{ev['likes']}")
        if ev.get("dislikes"): lines.append(f"- 讨厌与雷区：{ev['dislikes']}")
        if ev.get("prediction"): lines.append(f"- 行为倾向与反应预测：{ev['prediction']}")
        if ev.get("verification"): lines.append(f"- 言行核验：{ev['verification']}")
        if p.get("next_step"): lines.append(f"- 下一步建议：{p['next_step']}")
    return "\n".join(lines)


def _extract_copilot_mentions(message: str, known_members: list[str]) -> tuple[list[str], bool, str]:
    """解析用户消息中通过「[[FULLSCAN]]」「[[REF:成员1|成员2]]」或「@成员」传入的控制标记与多成员引用。"""
    refs: list[str] = []
    full_scan = False
    clean_msg = str(message or "")
    if clean_msg.startswith("[[FULLSCAN]]"):
        full_scan = True
        clean_msg = clean_msg[len("[[FULLSCAN]]"):].lstrip()
    m_ref = re.match(r"^\[\[REF:([^\]]+)\]\]\s*", clean_msg)
    if m_ref:
        for item in m_ref.group(1).split("|"):
            it = item.strip()
            if it and it not in refs:
                refs.append(it)
        clean_msg = clean_msg[m_ref.end():].strip()

    if "@" in clean_msg and known_members:
        for name in sorted(known_members, key=len, reverse=True):
            if name and f"@{name}" in clean_msg and name not in refs:
                refs.append(name)
    return refs[:6], full_scan, clean_msg


def build_copilot_prompt(
    chat_name: str,
    scene: str,
    message: str,
    history: list[dict[str, Any]],
    engine: str | None = None,
    model: str | None = None,
) -> str:
    import concurrent.futures
    import person_profile

    chats, _ = wx_archive.load_catalog()
    all_chat_msgs: list[dict[str, Any]] = []
    chat_type = "private"
    username = ""
    for c in chats:
        if str(c.get("title") or c.get("name") or "") == chat_name:
            all_chat_msgs = wx_archive.get_messages(c)
            chat_type = str(c.get("chat_type") or "private")
            username = str(c.get("username") or "").strip()
            break

    # 第 1 层：自动联动当前会话的 Obsidian 长期档案
    base_prof = person_profile.get_profile(chat_name, member_name="")
    base_mem_txt = _format_profile_memory_block(base_prof)
    known_members = [mb["name"] for mb in (base_prof.get("members") or []) if mb.get("name")]

    # 第 2 层：解析拖拽/划词精准引用（[[QUOTES:...]]）+ 全域跨模块引用（[[TOPIC_REFS:...]]）+ @ 多成员引用与「全库深扫」开关
    drag_quotes, msg_no_quotes = _extract_drag_quotes(message)
    topic_refs, topic_full_src, msg_no_trefs = _parse_topic_refs(msg_no_quotes)
    mentioned, full_scan, clean_user_msg = _extract_copilot_mentions(msg_no_trefs, known_members)
    if "[[TOPIC_REFS:" in clean_user_msg or "[[FULL_SOURCE]]" in clean_user_msg:
        trefs_extra, tfs_extra, clean_user_msg = _parse_topic_refs(clean_user_msg)
        if trefs_extra:
            topic_refs = (topic_refs or []) + trefs_extra
        topic_full_src = topic_full_src or tfs_extra
    global_ref_ctx = ""
    if topic_refs:
        global_ref_ctx, _ = _hydrate_topic_refs(
            f"copilot::{chat_name}",
            topic_refs,
            clean_user_msg,
            bool(topic_full_src or full_scan),
        )

    # 若用户手动开启「📚 全库深扫」，直连本地原库拉取该会话真正全量历史
    source_msgs_for_refs = all_chat_msgs
    full_scan_note = ""
    if full_scan and username:
        db_ok, db_msgs, db_total = person_profile._fetch_direct_db_messages(username, after_ts=0, max_msgs=person_profile.MAX_PROFILE_MSGS)
        if db_ok and db_msgs:
            source_msgs_for_refs = db_msgs
            raw_lines, valid_cnt = person_profile._denoise_and_merge_msgs(db_msgs, max_per_msg=320)
            packed_lines, _ = person_profile._pack_full_history(raw_lines, max_chars=person_profile.MAX_TOTAL_CHARS)
            total_chars = sum(len(x) + 1 for x in packed_lines)
            if total_chars <= 110000:
                chat_block = "\n".join(packed_lines)
                full_scan_note = f"（已开启全库深扫：直读原库全部 {len(db_msgs)}/{db_total} 条 → 去噪 {valid_cnt} 条，共 {len(packed_lines)} 行）"
            else:
                chunks = person_profile._split_into_chunks(packed_lines, chunk_chars=person_profile.CHUNK_CHARS)
                use_eng = engine if (engine and not str(engine).startswith("app:")) else None
                use_model = model if (use_eng and model and str(model).isascii()) else (None if use_eng == "codex_cli" else (model if use_eng else None))
                stage_memos: list[str] = [""] * len(chunks)
                focus_q = f"请围绕用户问题「{clean_user_msg[:120]}」提炼本阶段所有相关事实、原话观点、人物表态与脉络。"
                with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
                    futs = {
                        pool.submit(
                            person_profile._summarize_chunk_cached,
                            f"copilot_full::{chat_name}", i + 1, len(chunks), ch, chat_name, focus_q, use_eng, use_model
                        ): i
                        for i, ch in enumerate(chunks)
                    }
                    for fut in concurrent.futures.as_completed(futs):
                        idx = futs[fut]
                        ok_c, txt_c, _ = fut.result()
                        stage_memos[idx] = f"### 第 {idx + 1}/{len(chunks)} 阶段\n{txt_c if ok_c else '（本段跳过）'}"
                chat_block = "\n\n".join(stage_memos)
                full_scan_note = f"（已开启全库深扫：直读原库全部 {len(db_msgs)}/{db_total} 条 → 分 {len(chunks)} 段并行提炼归并）"
        else:
            full_scan = False

    if not full_scan:
        lines: list[str] = []
        for m in all_chat_msgs[-60:]:
            raw_txt = _clean_media_for_prompt(str(m.get("content") or ""))
            txt = re.sub(r"\s+", " ", raw_txt).strip()[:260]
            if txt:
                lines.append(f"[{str(m.get('time',''))[5:16]}] {m.get('sender','')}: {txt}")
        chat_block = "\n".join(lines) if lines else "（暂未读取到该会话的近期文本消息）"
        full_scan_note = f"（共 {len(lines)} 条）"

    # 为每个 @ 引用的成员提取长期档案 + 前 10 句 / 后 10 句完整群聊逻辑片段
    ref_blocks: list[str] = []
    for ref_name in mentioned:
        if ref_name in ("本群档案", "本群生态", "本群总览"):
            if base_mem_txt:
                ref_blocks.append(f"### 📎 引用档案：本群生态档案（{chat_name}）\n{base_mem_txt}")
            continue
        m_prof = person_profile.get_profile(chat_name, member_name=ref_name)
        m_mem = _format_profile_memory_block(m_prof)
        _, m_scenes = person_profile._extract_member_msgs_with_ctx(
            source_msgs_for_refs, ref_name, after_ts=0, limit=10, before_win=10, after_win=10
        )
        scene_snip = "\n".join(m_scenes[-120:]) if m_scenes else ""
        if m_mem:
            blk = f"### 👤 引用成员档案：{ref_name}（已沉淀 Obsidian 长期档案）\n{m_mem}"
            if scene_snip:
                blk += f"\n- 该成员近期群内互动片段（前10句/后10句完整逻辑上下文）：\n{scene_snip}"
            ref_blocks.append(blk)
        elif scene_snip:
            ref_blocks.append(f"### 👤 引用成员：{ref_name}（尚未建档，以下为实时提取的前10句/后10句主视角互动片段）\n{scene_snip}")

    memory_section = ""
    if base_mem_txt:
        lbl = "本群长期生态档案（Obsidian 长期记忆）" if chat_type == "group" else f"「{chat_name}」长期人物档案（Obsidian 长期记忆）"
        memory_section += f"\n【{lbl}】\n{base_mem_txt}\n"
    if drag_quotes:
        dq_ctx, _ = _format_drag_quotes_block(drag_quotes, source_msgs=source_msgs_for_refs)
        memory_section += dq_ctx
    if global_ref_ctx:
        memory_section += f"\n【用户本次通过 @ 全域引用附加的跨模块资料（请结合当前会话一并分析）】\n{global_ref_ctx}\n"
    if ref_blocks:
        memory_section += f"\n【用户本次 @ 精准引用的成员档案（共 {len(ref_blocks)} 位，请重点结合分析）】\n" + "\n\n".join(ref_blocks) + "\n"

    hist_lines = []
    for h in history[-6:]:
        role = "用户" if h.get("role") == "user" else "AI副驾驶"
        hist_lines.append(f"{role}：{str(h.get('text', ''))[:300]}")
    hist_block = "\n".join(hist_lines) if hist_lines else "（首次针对该会话分析）"

    scene_instruction = {
        "review": (
            "请以「个人成长与讨论复盘教练」的身份，综合长期档案与聊天记录，严格按以下 3 点简洁输出：\n"
            "1. **我暴露出的核心问题 / 卡点**（如果有）\n"
            "2. **对方给出的关键思路与方向**（分条提炼，最多 4 点）\n"
            "3. **值得沉淀到知识库的方法论 & 下一步行动**"
        ),
        "client": (
            "请以「高情商沟通与客户意图分析顾问」的身份，结合对方长期性格/偏好/雷区档案与对话，严格按以下 3 点简洁输出：\n"
            "1. **对方真实意图与核心诉求**（帮我读懂潜台词与逻辑）\n"
            "2. **回复避坑提醒**（结合他的雷区与行事风格，避免哪些踩雷回复）\n"
            "3. **推荐回复草稿**（给出 2 版简短自然、可直接复制发给对方的回复，标明适用语气）"
        ),
    }.get(scene, f"请综合长期档案（如有）、本次 @ 引用的成员档案与前10后10句完整上下文（如有）以及聊天记录，直接回答用户的问题或按用户意见修改内容：{clean_user_msg}")

    owner_disp = qw_common.owner_display_name()
    return f"""你是用户的私人沟通副驾驶与知识沉淀助理，当前正在辅助用户分析与「{chat_name}」的真实聊天记录（用户本人称呼为「{owner_disp}」）。
你同时拥有【长期浓缩档案】与【聊天原始记录/全库摘要】两层上下文，请把两者协调结合——既看清人物长期性格、偏好与雷区，又紧贴完整对话逻辑，用清晰、自然、直接可执行的中文回复。
{memory_section}
【与「{chat_name}」的聊天记录{full_scan_note}】
{chat_block}

【本会话副驾驶历史对话】
{hist_block}

【本次任务要求】
{scene_instruction}
"""


def main() -> None:
    raw = sys.stdin.read().strip()
    if not raw:
        print(json.dumps({"ok": False, "reply": "未收到输入内容", "cards": [], "refreshTodos": False}, ensure_ascii=False))
        return
    try:
        payload = json.loads(raw)
    except Exception:
        print(json.dumps({"ok": False, "reply": "请求格式错误", "cards": [], "refreshTodos": False}, ensure_ascii=False))
        return

    channel = str(payload.get("channel") or "assistant")
    message = str(payload.get("message") or "").strip()
    chat_name = str(payload.get("chatName") or "").strip()
    scene = str(payload.get("scene") or "").strip()
    engine = str(payload.get("engine") or "").strip() or None
    model = str(payload.get("model") or "").strip() or None
    history = payload.get("history") or []

    # Dedicated scene: refine a raw/truncated todo into a crisp actionable title
    if scene == "refine_todo":
        todo_id = str(payload.get("todoId") or "").strip()
        raw_title = str(payload.get("rawTitle") or message).strip()
        raw_body = str(payload.get("rawBody") or "").strip()
        refine_prompt = (
            "请把下面这条来自聊天记录的待办事项，提炼成**更精炼、一眼能看懂要干嘛的中文待办标题**（比原标题更短、更聚焦动作）。\n"
            "要求：\n"
            "1. 长度严格控制在 10~22 个汉字以内，必须精简掉冗余修饰词；\n"
            "2. 格式：`【对象/群名】核心动作`（无明确对象则直接写动词开头）；\n"
            "3. **只输出提炼后的这一行标题**，不要引号、不要解释。\n\n"
            f"原标题：{raw_title}\n"
            f"来源会话：{chat_name or '未知'}\n"
            f"备注/原消息：\n{raw_body[:1000]}"
        )
        use_eng = engine if (engine and not engine.startswith("app:")) else None
        use_model = model if (use_eng and model and model.isascii()) else (None if use_eng == "codex_cli" else (model if use_eng else None))
        if use_eng == "codex_cli" and not use_model:
            use_model = "gpt-6.3-astra"
        ok, out, _ = ai_gateway.complete(refine_prompt, engine=use_eng, model=use_model, fast=True)
        if ok and out.strip():
            new_title = re.sub(r'^["\'「『*#\-\s]+|["\'」』*\s]+$', "", out.strip().splitlines()[0]).strip()
            if todo_id and new_title:
                store = rem.load_store(auto_create=True)
                for it in store.get("items", []):
                    if it.get("id") == todo_id:
                        it["name"] = new_title
                        break
                rem.save_store(store)
            print(json.dumps({
                "ok": True,
                "refinedTitle": new_title,
                "reply": f"已提炼为：{new_title}",
                "cards": [],
                "refreshTodos": True,
            }, ensure_ascii=False))
        else:
            print(json.dumps({
                "ok": False,
                "reply": f"提炼失败：{out[:120]}",
                "cards": [],
                "refreshTodos": False,
            }, ensure_ascii=False))
        return

    # Dedicated per-chat Copilot scene: local promise extraction
    if scene == "promises" and chat_name:
        items = extract_chat_promises(chat_name, limit=10)
        if not items:
            print(json.dumps({
                "ok": True,
                "reply": f"在「{chat_name}」最近 80 条记录中，暂未检测到明显的待办或承诺关键词。",
                "cards": [],
                "refreshTodos": False,
            }, ensure_ascii=False))
            return
        print(json.dumps({
            "ok": True,
            "reply": f"从「{chat_name}」最近记录中为你提取了 {len(items)} 条待跟进线索，点「＋加待办」可直接收入四象限：",
            "cards": [{"type": "promises", "title": f"{chat_name} · 待跟进线索", "items": items}],
            "refreshTodos": False,
        }, ensure_ascii=False))
        return

    # 本机 Agent / 官方桌面端复用：若对应官方静默无痕通道已登录，优先后台静默调用额度（不弹窗、不在本地 Agent 留存历史记录）！
    if engine and engine.startswith("app:"):
        import model_registry
        silent_map = {
            "app:chatgpt": ("codex_cli", "ChatGPT"),
            "app:codexpp": ("codex_cli", "Codex++"),
            "app:gemini": ("gemini_cli", "Gemini"),
            "app:claude": ("claude_cli", "Claude"),
        }
        silent_info = silent_map.get(engine)
        if silent_info:
            silent_eng, short_name = silent_info
            cat = model_registry.build_catalog()
            eng_models = [
                m for m in (cat.get("inlineModels") or [])
                if (m.get("engine") == silent_eng or (silent_eng == "gemini_cli" and m.get("engine") == "agy_cli"))
                and m.get("ready")
            ]
            if eng_models:
                req_model = str(model or "").strip()
                if req_model.startswith("app:"):
                    req_model = ""
                picked = next(
                    (m for m in eng_models if m.get("model") == req_model or m.get("id") == req_model or m.get("name") == req_model),
                    None,
                ) or eng_models[0]
                chosen_model_id = str(picked.get("model") or "").strip() or None
                chosen_label = str(picked.get("name") or chosen_model_id or "默认模型")
                prompt = (
                    build_copilot_prompt(chat_name, scene or "free", message, history, engine=silent_eng, model=chosen_model_id)
                    if chat_name
                    else build_ai_prompt(channel, message, chat_name, history)[0]
                )
                ok, out, used_eng = ai_gateway.complete(prompt, engine=silent_eng, model=chosen_model_id)
                if ok:
                    print(json.dumps({
                        "ok": True,
                        "reply": out.strip(),
                        "cards": [],
                        "engine": f"{short_name} 后台无痕复用 · {chosen_label}",
                        "refreshTodos": False,
                    }, ensure_ascii=False))
                    return
                print(json.dumps({
                    "ok": False,
                    "reply": f"⚠️ {short_name} 后台无痕调用（{chosen_label}）失败：{out}",
                    "cards": [],
                    "engine": f"{short_name} · {chosen_label}",
                    "refreshTodos": False,
                }, ensure_ascii=False))
                return

        prompt = (
            build_copilot_prompt(chat_name, scene or "free", message, history)
            if chat_name
            else build_ai_prompt(channel, message, chat_name, history)[0]
        )
        app_names = {
            "app:antigravity": "Antigravity 客户端",
            "app:chatgpt": "ChatGPT 客户端",
            "app:claude": "Claude 客户端",
            "app:gemini": "Gemini 客户端",
            "app:codexpp": "Codex++ 客户端",
        }
        aname = app_names.get(engine, engine)
        print(json.dumps({
            "ok": True,
            "reply": f"🚀 「{aname}」暂无官方后台无头接口，已为你打包上下文并切到客户端窗口（注意：外部窗口粘贴会留存在该 App 自身对话记录中；如需零留痕纯额度调用，建议改用已登录的后台无痕通道）。",
            "handoff": {"app": engine, "prompt": prompt},
            "cards": [],
            "refreshTodos": False,
        }, ensure_ascii=False))
        return

    # Zero-Terminal browser OAuth login for official OpenAI / Google / Anthropic accounts
    if scene == "oauth_login":
        import oauth_login
        res = oauth_login.login_provider(message or "openai")
        print(json.dumps({
            "ok": bool(res.get("ok")),
            "oauthAction": "login",
            "provider": str(res.get("provider") or message),
            "message": str(res.get("message") or ""),
            "cards": [],
            "refreshTodos": False,
        }, ensure_ascii=False))
        return

    # Dedicated per-chat Contact/Group Profile Panel scenes (bidirectional with Obsidian)
    if scene in ("profile_get", "profile_save", "profile_update") and chat_name:
        import person_profile
        try:
            msg_obj = json.loads(message) if message else {}
        except Exception:
            msg_obj = {}
        member_name = str(msg_obj.get("memberName") or "").strip()
        if scene == "profile_get":
            prof = person_profile.get_profile(chat_name, member_name=member_name)
            print(json.dumps({"ok": True, "profileAction": "get", "profile": prof, "cards": [], "refreshTodos": False}, ensure_ascii=False))
            return
        if scene == "profile_save":
            prof = person_profile.save_profile(
                chat_name,
                props_patch=msg_obj.get("props") or {},
                eval_patch=msg_obj.get("evaluation") or msg_obj.get("groupEval") or {},
                preserve_user_fields=False,
                member_name=member_name,
            )
            print(json.dumps({"ok": True, "profileAction": "save", "profile": prof, "cards": [], "refreshTodos": False}, ensure_ascii=False))
            return
        if scene == "profile_update":
            res = person_profile.ai_update_profile(
                chat_name,
                engine=engine,
                model=model,
                force=bool(msg_obj.get("force")),
                member_name=member_name,
            )
            print(json.dumps({
                "ok": bool(res.get("ok")),
                "profileAction": "update",
                "skipped": bool(res.get("skipped")),
                "reason": str(res.get("reason") or ""),
                "mode": str(res.get("mode") or ""),
                "analyzedMsgs": int(res.get("analyzedMsgs") or 0),
                "profile": res.get("profile"),
                "cards": [],
                "refreshTodos": False,
            }, ensure_ascii=False))
            return

    # Dedicated per-chat Copilot scene: list attachments for explicit user consent (zero AI cost!)
    if scene == "list_attachments" and chat_name:
        atts = scan_chat_attachments(chat_name, limit=12)
        if not atts:
            print(json.dumps({
                "ok": True,
                "reply": f"在「{chat_name}」最近 100 条记录中，暂未检测到本地文件、视频或图片附件。",
                "cards": [],
                "refreshTodos": False,
            }, ensure_ascii=False))
            return
        print(json.dumps({
            "ok": True,
            "reply": f"检测到本会话近期共有 {len(atts)} 个附件/媒体。为避免大文件、长小说或视频导致高耗时与高额费用，AI 默认不会自动读取正文；请勾选需要分析的文件后点授权：",
            "cards": [{"type": "file_consent", "chatName": chat_name, "items": atts}],
            "refreshTodos": False,
        }, ensure_ascii=False))
        return

    # Dedicated per-chat Copilot scene: read ONLY user-authorized files with bounded token safety
    if scene == "read_files" and chat_name:
        try:
            req_data = json.loads(message)
            paths = req_data.get("paths") or []
            user_q = str(req_data.get("question") or "请帮我提炼这些已授权文件的核心要点、关键结论与下一步行动建议。").strip()
        except Exception:
            paths = []
            user_q = message or "请分析已授权文件"
        if not paths:
            print(json.dumps({
                "ok": True,
                "reply": "你尚未勾选任何可读取的本地文件，请先勾选至少一个文件再授权读取。",
                "cards": [],
                "refreshTodos": False,
            }, ensure_ascii=False))
            return
        file_blocks = []
        for fp in paths[:4]:
            ok_f, ftxt = read_authorized_file(str(fp), max_chars=12000)
            file_blocks.append(f"=== 已授权附件：{Path(str(fp)).name} ===\n{ftxt}")
        joined_files = "\n\n".join(file_blocks)
        prompt = (
            f"你是用户的私人沟通副驾驶，用户刚刚明确授权你只读分析来自会话「{chat_name}」的以下 {len(file_blocks)} 个附件。\n"
            f"请严格基于以下已授权附件内容，用清晰、结构化的中文回答用户要求：{user_q}\n\n"
            f"{joined_files}"
        )
        ok, out, used_engine = ai_gateway.complete(prompt, engine=engine, model=model)
        if ok:
            print(json.dumps({
                "ok": True,
                "reply": out.strip(),
                "cards": [],
                "engine": used_engine,
                "refreshTodos": False,
            }, ensure_ascii=False))
        else:
            print(json.dumps({
                "ok": True,
                "reply": f"已安全提取所选附件内容，但当前模型通道（{engine or '默认'}）暂未连通：{out[:140]}",
                "cards": [{"type": "action_hint", "hint": "configure_ai"}],
                "refreshTodos": False,
            }, ensure_ascii=False))
        return

    if scene in ("review", "client", "free") and chat_name:
        prompt = build_copilot_prompt(chat_name, scene, message, history, engine=engine, model=model)
        ok, out, used_engine = ai_gateway.complete(prompt, engine=engine, model=model)
        # 若近期消息包含本地文件/视频，且用户未授权，顺带附一张轻量授权提醒卡（仅展示文件/视频）
        extra_cards: list[dict[str, Any]] = []
        try:
            fv = [a for a in scan_chat_attachments(chat_name, limit=6) if a["kind"] in ("file", "video")]
            if fv:
                extra_cards.append({"type": "file_consent", "chatName": chat_name, "items": fv, "compact": True})
        except Exception:
            pass
        if ok:
            print(json.dumps({
                "ok": True,
                "reply": out.strip(),
                "cards": extra_cards,
                "engine": used_engine,
                "refreshTodos": False,
            }, ensure_ascii=False))
        else:
            print(json.dumps({
                "ok": True,
                "reply": (
                    f"当前所选通道（{engine or '默认'} / {model or '默认'}）暂未连通：{out[:140]}。\n"
                    "你可以直接点击上方模型选择器切换到「🚀 本机官方客户端（Antigravity / ChatGPT / Claude）」免费直用官方会员，或在设置中配置 Key。"
                ),
                "cards": [{"type": "action_hint", "hint": "configure_ai"}],
                "refreshTodos": False,
            }, ensure_ascii=False))
        return

    _, _, clean_for_local = _parse_topic_refs(message)
    local_res = try_local_command(channel, clean_for_local)
    if local_res is not None:
        print(json.dumps(local_res, ensure_ascii=False))
        return

    prompt, trace_sources = build_ai_prompt(channel, message, chat_name, history)
    ok, out, used_engine = ai_gateway.complete(prompt, engine=engine, model=model)
    if ok:
        clean_reply, action_cards = _extract_action_cards(out, channel=channel)
        all_cards = []
        if trace_sources:
            all_cards.append({"type": "trace_banner", "sources": trace_sources})
        all_cards.extend(action_cards)
        print(json.dumps({
            "ok": True,
            "reply": clean_reply,
            "cards": all_cards,
            "engine": used_engine,
            "refreshTodos": False,
        }, ensure_ascii=False))
    else:
        print(json.dumps({
            "ok": True,
            "reply": (
                f"当前所选模型通道（{engine or '默认'} / {model or '默认'}）暂未连通：{out[:160]}。\n"
                "请在右下角模型选择器中切换至已登录的官方 CLI、本地网关或 API 模型后重试。"
            ),
            "cards": [{"type": "action_hint", "hint": "configure_ai", "detail": out[:160]}],
            "refreshTodos": False,
        }, ensure_ascii=False))


if __name__ == "__main__":
    main()
