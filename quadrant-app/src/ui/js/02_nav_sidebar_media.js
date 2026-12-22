/* Native macOS Top Horizontal Navigation Bar (Centered Modules, Prominent Left Toggle, Settings at Top-Right) */
function renderIconRail() {
  const m = getSessionModelEntry();
  const activeTodos = allActiveTodos().length;
  const wxUnreadSessions = wechatSessions().filter(s => (s.unread_count || 0) > 0).length;
  const wxBadge = wxUnreadSessions > 0 ? wxUnreadSessions : (wechatSessions().length || S.wxChatCount || 0);
  const qqUnreadSessions = qqSessions().filter(s => (s.unread_count || 0) > 0).length;
  const qqBadge = qqUnreadSessions > 0 ? qqUnreadSessions : qqSessions().length;
  const liveStreamCnt = Object.keys(S.activeStreams || {}).length;
  const backendRunningCnt = ((S.taskCenter && S.taskCenter.running) ? S.taskCenter.running.length : 0) + (S.isSyncingChat ? 1 : 0) + (S.isGeneratingBriefing ? 1 : 0);
  const backendQueuedCnt = (S.taskCenter && S.taskCenter.queued) ? S.taskCenter.queued.length : 0;
  const totalRunningTasks = liveStreamCnt + backendRunningCnt;
  const tasksNavBadge = totalRunningTasks + backendQueuedCnt;
  const mlInboxBadge = typeof totalMainlineInboxCount === "function" ? totalMainlineInboxCount() : 0;

  function navTab(id, iconNode, label, badge, badgeRed = false, badgePulse = false) {
    return el("button", {
      className: `top-nav-btn${UI.module === id ? " active" : ""}`,
      title: label,
      onClick: () => {
        const prevMod = UI.module;
        UI.module = id;
        UI.showModelMenu = false;
        UI.fullscreenDoc = null;
        if (id === "wechat" || id === "qq") {
          post("loadWxSessions");
          const nowMs = Date.now();
          if (prevMod !== id && !S.isSyncingChat && (nowMs - (UI.lastOnDemandChatSyncMs || 0) >= 60000)) {
            UI.lastOnDemandChatSyncMs = nowMs;
            post("syncChats", { quick: true });
          }
        }
        if (id === "todos") post("loadDone");
        if (id === "mainlines" && typeof loadMainlinesFromServer === "function") loadMainlinesFromServer(false);
        if (id === "tasks") {
          pollTaskCenterState(true);
          if (UI.tasksTab === "batch" || UI.tasksTab === "rules") ensureTaskCandidatesLoaded(true);
        }
        render();
      }
    }, [
      iconNode,
      el("span", { text: label }),
      badge ? el("span", { className: `top-nav-badge${badgePulse ? " pulsing" : (badgeRed ? " red" : "")}`, text: badge > 99 ? "99+" : String(badge) }) : null
    ]);
  }

  return el("header", {
    className: "top-nav-bar",
    onMousedown: e => { if (e.button === 0 && !e.target.closest("button, input, select")) post("startDrag"); }
  }, [
    el("div", { className: "top-nav-left" }, [
      el("button", {
        className: `top-nav-toggle${UI.leftSidebarCollapsed ? " active" : ""}`,
        title: UI.leftSidebarCollapsed ? "展开左侧目录栏" : "折叠左侧目录栏（仅留图标）",
        onClick: () => {
          UI.leftSidebarCollapsed = !UI.leftSidebarCollapsed;
          try { localStorage.setItem("qw_left_collapsed", UI.leftSidebarCollapsed ? "1" : "0"); } catch (_) {}
          render();
        }
      }, [
        uiSvgNode(UI.leftSidebarCollapsed ? "sidebar_closed" : "sidebar_open", 20)
      ])
    ]),
    el("div", { className: "top-nav-tabs" }, [
      navTab("assistant", modelIconNode(m.icon, 18), "AI 助理", 0),
      navTab("todos", quadrantEmblemNode(19), "四象限", activeTodos, true),
      navTab("mainlines", uiSvgNode("vein", 19), "主线", mlInboxBadge, mlInboxBadge > 0),
      navTab("wechat", socialIconNode("wechat", 19), "微信", wxBadge, wxUnreadSessions > 0),
      navTab("qq", socialIconNode("qq", 19), "QQ", qqBadge, qqUnreadSessions > 0),
      navTab("tasks", uiSvgNode("tasks", 19), "任务进度", tasksNavBadge, false, totalRunningTasks > 0)
    ]),
    el("div", { className: "top-nav-right", style: { display: "flex", alignItems: "center", gap: "4px" } }, [
      el("button", {
        className: `top-nav-settings-btn${UI.showTutorial ? " active" : ""}`,
        title: "应汐使用指南与初始化向导",
        onClick: () => {
          UI.showTutorial = !UI.showTutorial;
          UI.showModelMenu = false;
          render();
        }
      }, [
        uiSvgNode("book", 19)
      ]),
      el("button", {
        className: `top-nav-settings-btn${UI.module === "settings" ? " active" : ""}`,
        title: "模型、同步与系统设置",
        onClick: () => { UI.module = "settings"; UI.showModelMenu = false; render(); }
      }, [
        uiSvgNode("settings", 20)
      ])
    ])
  ]);
}

function makeRightPanelResizer(panelSelector) {
  const handle = el("div", {
    className: "split-resizer",
    title: "左右拖拽自由调整右侧栏宽度（双击恢复默认宽度）",
    onDblclick: () => {
      UI.rightPanelWidth = 410;
      try { localStorage.setItem("qw_right_width", "410"); } catch (_) {}
      const target = document.querySelector(panelSelector);
      if (target) target.style.width = "410px";
    },
    onMousedown: (e) => {
      if (e.button !== 0) return;
      e.preventDefault();
      const target = document.querySelector(panelSelector);
      if (!target) return;
      const startX = e.clientX;
      const startW = target.getBoundingClientRect().width || UI.rightPanelWidth || 410;
      handle.classList.add("dragging");
      document.body.style.cursor = "col-resize";
      document.body.style.userSelect = "none";

      const onMove = (ev) => {
        const maxW = Math.max(360, Math.min(760, window.innerWidth - 360));
        const nextW = Math.round(Math.max(280, Math.min(maxW, startW + (startX - ev.clientX))));
        UI.rightPanelWidth = nextW;
        target.style.width = nextW + "px";
      };
      const onUp = () => {
        handle.classList.remove("dragging");
        document.body.style.cursor = "";
        document.body.style.userSelect = "";
        try { localStorage.setItem("qw_right_width", String(UI.rightPanelWidth)); } catch (_) {}
        window.removeEventListener("mousemove", onMove);
        window.removeEventListener("mouseup", onUp);
      };
      window.addEventListener("mousemove", onMove);
      window.addEventListener("mouseup", onUp);
    }
  });
  return handle;
}

/* Column 2: Contextual Topic / Directory Sidebar */
const AVATAR_PALETTE = [
  "#2B85E4", "#19BE6B", "#F59E0B", "#E5484D", "#7C3AED",
  "#0EA5E9", "#10B981", "#EC4899", "#6366F1", "#EA580C", "#0D9488"
];
function hashColor(str) {
  let h = 0;
  const s = String(str || "?");
  for (let i = 0; i < s.length; i++) h = ((h << 5) - h + s.charCodeAt(i)) | 0;
  return AVATAR_PALETTE[Math.abs(h) % AVATAR_PALETTE.length];
}
function avatarInitial(name) {
  const clean = String(name || "?").replace(/^\[QQ\]\s*/, "").replace(/^[^\p{L}\p{N}]+/u, "").trim();
  if (!clean) return String(name || "?").slice(0, 1);
  return clean.slice(0, 1).toUpperCase();
}
function qqOfficialAvatarUrl(username) {
  const u = String(username || "");
  const mGrp = u.match(/^qq_grp_(\d+)$/);
  if (mGrp) return `https://p.qlogo.cn/gh/${mGrp[1]}/${mGrp[1]}/100/`;
  const mC2c = u.match(/^qq_c2c_(\d+)$/);
  if (mC2c) return `https://q1.qlogo.cn/g?b=qq&nk=${mC2c[1]}&s=100`;
  return "";
}

let _avatarSessionLookupLen = -1;
let _avatarSessionLookupMap = new Map();

function resolveAvatarUsername(name) {
  const sessions = S.wxSessions || [];
  if (sessions.length !== _avatarSessionLookupLen) {
    _avatarSessionLookupLen = sessions.length;
    _avatarSessionLookupMap = new Map();
    sessions.forEach(s => {
      const u = String(s.username || "").trim();
      const rawT = String(s.title || s.name || "").trim();
      if (!u || !rawT) return;
      _avatarSessionLookupMap.set(rawT, u);
      const cleanT = rawT.replace(/^\[QQ\]\s*/i, "").trim();
      if (cleanT && !_avatarSessionLookupMap.has(cleanT)) {
        _avatarSessionLookupMap.set(cleanT, u);
      }
    });
  }
  const nm = String(name || "").trim();
  if (!nm) return "";
  return _avatarSessionLookupMap.get(nm) || _avatarSessionLookupMap.get("[QQ] " + nm) || "";
}

function makeLoadingSpinnerNode(text = "正在加载中...", small = false) {
  if (small) {
    return el("span", { style: { display: "inline-flex", alignItems: "center", gap: "6px", fontSize: "11.5px", color: "var(--fg-muted)" } }, [
      el("span", { className: "qw-spinner sm" }),
      el("span", { text })
    ]);
  }
  return el("div", { className: "qw-loading-box" }, [
    el("div", { className: "qw-spinner" }),
    el("div", { text })
  ]);
}

let _avatarHydrateInFlight = false;
let _lastAvatarHydrateAt = 0;
function normalizeAvatarUrl(u) {
  const s = String(u || "").trim();
  if (!s) return "";
  if (s.startsWith("local:")) {
    const fn = s.slice(6).trim().split("/").pop();
    return fn ? `${STREAM_API_BASE}/avatar_file/${encodeURIComponent(fn)}` : "";
  }
  const mLocal = s.match(/^file:\/\/.*\/wx_avatars\/([^/?#]+)$/i);
  if (mLocal && mLocal[1]) {
    let fn = mLocal[1];
    try { fn = decodeURIComponent(fn); } catch (_) {}
    fn = fn.split("/").pop();
    return fn ? `${STREAM_API_BASE}/avatar_file/${encodeURIComponent(fn)}` : "";
  }
  if (/^http:\/\/[a-z0-9.-]+\.(?:qlogo\.cn|qpic\.cn|wechat\.com)\//i.test(s)) {
    return "https://" + s.slice(7);
  }
  return s;
}

function getOwnerDisplayName() {
  return (S.ownerProfile && S.ownerProfile.displayName) || "我";
}

function getOwnerAliasSet() {
  const set = new Set(["我", "自己", "me", "Me", "ME"]);
  const op = S.ownerProfile;
  if (op && Array.isArray(op.aliases)) {
    op.aliases.forEach(a => { const s = String(a || "").trim(); if (s) set.add(s); });
  }
  return set;
}

function getOwnerSkipSet() {
  const set = getOwnerAliasSet();
  ["", "群成员", "系统消息", "未知"].forEach(x => set.add(x));
  return set;
}

async function hydrateAvatarsFromServer(force = false) {
  const now = Date.now();
  if (_avatarHydrateInFlight) return;
  if (!force && now - _lastAvatarHydrateAt < 12000) return;
  _avatarHydrateInFlight = true;
  _lastAvatarHydrateAt = now;
  try {
    const resp = await fetch(`${STREAM_API_BASE}/avatars`);
    const data = await resp.json();
    let changed = 0;
    if (data && data.owner && typeof data.owner === "object") {
      const prevDisp = S.ownerProfile && S.ownerProfile.displayName;
      const prevLen = (S.ownerProfile && Array.isArray(S.ownerProfile.aliases)) ? S.ownerProfile.aliases.length : 0;
      S.ownerProfile = data.owner;
      const nextLen = Array.isArray(data.owner.aliases) ? data.owner.aliases.length : 0;
      if (prevDisp !== data.owner.displayName || prevLen !== nextLen) changed++;
    }
    if (data && data.ok && data.avatars && typeof data.avatars === "object") {
      for (const [k, rawV] of Object.entries(data.avatars)) {
        const v = normalizeAvatarUrl(rawV);
        if (k && v && S.wxAvatars[k] !== v) {
          const cur = normalizeAvatarUrl(S.wxAvatars[k] || "");
          const vIsLocal = v.includes("/avatar_file/");
          const curIsLocal = cur.includes("/avatar_file/");
          if (!cur || (vIsLocal && !curIsLocal) || (v.startsWith("https://") && cur.startsWith("http://") && !curIsLocal) || cur !== String(S.wxAvatars[k] || "")) {
            S.wxAvatars[k] = v;
            changed++;
          }
        }
      }
    }
    if (changed > 0 && !isLiveMiniAppIframeActive()) render();
  } catch (_) {
  } finally {
    _avatarHydrateInFlight = false;
  }
}

function makeWxAvatar(name, isGroup = false, small = false, username = "", unreadCount = 0, explicitUrl = "") {
  const wrap = el("div", { className: "wx-avatar-wrap" });
  const cleanNm = String(name || "").replace(/^\[QQ\]\s*/i, "").trim();
  const effUser = username || resolveAvatarUsername(name) || resolveAvatarUsername(cleanNm);
  const numericQqUrl = (!isGroup && /^\d{5,12}$/.test(cleanNm)) ? `https://q1.qlogo.cn/g?b=qq&nk=${cleanNm}&s=100` : "";
  const avUrl = normalizeAvatarUrl(
    explicitUrl
    || (effUser && S.wxAvatars[effUser])
    || qqOfficialAvatarUrl(effUser)
    || S.wxAvatars[name]
    || (cleanNm && S.wxAvatars[cleanNm])
    || (cleanNm && S.wxAvatars["[QQ] " + cleanNm])
    || numericQqUrl
    || ""
  );

  function buildFallback() {
    if (isGroup) {
      const clean = String(name || "群").replace(/^\[QQ\]\s*/, "").trim();
      const chars = [clean.slice(0, 1) || "群", clean.slice(1, 2) || "聊", clean.slice(2, 3) || "·", clean.slice(3, 4) || "群"];
      return el("div", { className: `wx-avatar group-grid${small ? " sm" : ""}` }, chars.map((ch, idx) =>
        el("span", { style: { background: hashColor(name + idx) }, text: ch })
      ));
    }
    return el("div", {
      className: `wx-avatar${small ? " sm" : ""}`,
      style: { background: hashColor(cleanNm || name) },
      text: avatarInitial(cleanNm || name)
    });
  }

  if (avUrl) {
    const img = el("img", {
      className: `wx-avatar-img${small ? " sm" : ""}`,
      src: avUrl,
      alt: name || "",
      decoding: "async",
      referrerPolicy: "no-referrer",
      onLoad: () => {
        if (img.naturalWidth <= 1 || img.naturalHeight <= 1) {
          img.replaceWith(buildFallback());
        }
      },
      onError: () => {
        img.replaceWith(buildFallback());
      }
    });
    wrap.appendChild(img);
  } else {
    if (!isGroup && cleanNm && cleanNm !== "群成员" && cleanNm !== "系统消息") {
      hydrateAvatarsFromServer(false);
    }
    wrap.appendChild(buildFallback());
  }

  if (unreadCount > 0) {
    wrap.appendChild(el("span", {
      className: "wx-unread-badge",
      text: unreadCount > 99 ? "99+" : String(unreadCount)
    }));
  }
  return wrap;
}
function formatWxShortTime(timeStr) {
  const s = String(timeStr || "").trim();
  if (s.length < 16) return s;
  const today = new Date();
  const ymd = `${today.getFullYear()}-${String(today.getMonth() + 1).padStart(2, "0")}-${String(today.getDate()).padStart(2, "0")}`;
  const yest = new Date(today.getTime() - 86400000);
  const yestYmd = `${yest.getFullYear()}-${String(yest.getMonth() + 1).padStart(2, "0")}-${String(yest.getDate()).padStart(2, "0")}`;
  const dPart = s.slice(0, 10);
  const hm = s.slice(11, 16);
  if (dPart === ymd) return hm;
  if (dPart === yestYmd) return "昨天 " + hm;
  return `${parseInt(s.slice(5, 7), 10)}月${parseInt(s.slice(8, 10), 10)}日 ${hm}`;
}
function parseMsgEpochMs(timeStr) {
  const s = String(timeStr || "").replace(" ", "T");
  const t = Date.parse(s);
  return isNaN(t) ? 0 : t;
}
function isMySender(sender, chatTitle, chatType) {
  const sn = String(sender || "").trim();
  if (!sn) return false;
  const ownerSet = getOwnerAliasSet();
  if (ownerSet.has(sn)) return true;
  if (chatType === "private") {
    const cleanTitle = String(chatTitle || "").replace(/^\[QQ\]\s*/, "").trim();
    if (cleanTitle && sn !== cleanTitle && !ownerSet.has(cleanTitle)) return true;
  }
  return false;
}
function fmtBytes(n) {
  const v = Number(n || 0);
  if (!v || v <= 0) return "";
  if (v < 1024) return `${v} B`;
  if (v < 1024 * 1024) return `${(v / 1024).toFixed(1)} KB`;
  return `${(v / (1024 * 1024)).toFixed(1)} MB`;
}
function openMediaLightbox(src, title = "") {
  const existing = document.getElementById("media-lightbox-overlay");
  if (existing) existing.remove();
  const overlay = el("div", {
    id: "media-lightbox-overlay",
    className: "media-lightbox",
    onClick: (e) => { if (e.target === overlay) overlay.remove(); }
  }, [
    el("img", { src, alt: title || "预览图片", referrerPolicy: "no-referrer" }),
    el("div", { className: "media-lightbox-bar" }, [
      el("span", { text: title || "图片预览" }),
      src.startsWith("file://") ? el("button", {
        className: "btn btn-xs",
        text: "用系统预览打开",
        onClick: () => post("openUrl", { url: src })
      }) : null,
      el("button", { className: "btn btn-xs btn-primary", text: "关闭 (Esc)", onClick: () => overlay.remove() })
    ])
  ]);
  const onKey = (e) => {
    if (e.key === "Escape") { overlay.remove(); document.removeEventListener("keydown", onKey); }
  };
  document.addEventListener("keydown", onKey);
  document.body.appendChild(overlay);
}
function parseMediaTagKV(raw) {
  const out = {};
  String(raw || "").split("|").forEach(seg => {
    const i = seg.indexOf("=");
    if (i > 0) out[seg.slice(0, i).trim()] = seg.slice(i + 1).trim();
  });
  return out;
}
function sendAuthorizedFiles(chatName, selectedItems, question = "") {
  if (!chatName || !selectedItems || !selectedItems.length || S.isChatThinking) return;
  const valid = selectedItems.filter(it => it && it.path);
  if (!valid.length) {
    showToast("所选附件尚未下载到本地，请先在微信/QQ内点击下载后再授权 AI 读取");
    return;
  }
  const threadKey = "copilot::" + chatName;
  if (!S.chatThreads[threadKey]) S.chatThreads[threadKey] = [];
  const namesStr = valid.map(it => `${it.name}${it.sizeLabel ? ` (${it.sizeLabel})` : ""}`).join("、");
  const q = question || `请帮我提炼已授权附件的核心要点与可执行结论`;
  const nowStr = new Date().toTimeString().slice(0, 5);
  S.chatThreads[threadKey].push({
    id: "cu_" + Date.now(),
    role: "user",
    text: `已授权 AI 只读分析（${valid.length} 个文件）：${namesStr}`,
    scene: "read_files",
    time: nowStr,
    cards: []
  });
  S.isChatThinking = true;
  UI.copilotOpen = true;
  const history = S.chatThreads[threadKey].slice(-6).map(m => ({ role: m.role, text: m.text }));
  const m = getSessionModelEntry(threadKey);
  persistChatThreads();
  render();
  post("chatSend", {
    reqId: "req_" + Date.now(),
    channel: threadKey,
    chatName,
    scene: "read_files",
    engine: m.engine,
    model: m.model,
    message: JSON.stringify({ paths: valid.map(it => it.path), question: q }),
    history
  });
}
function makeSvgIcon(svgHtml, size = 13) {
  const span = document.createElement("span");
  span.style.display = "inline-flex";
  span.style.alignItems = "center";
  span.style.justifyContent = "center";
  span.style.width = `${size}px`;
  span.style.height = `${size}px`;
  span.style.flexShrink = "0";
  span.innerHTML = svgHtml;
  return span;
}
const ICON_OPEN_FILE = `<svg viewBox="0 0 24 24" width="13" height="13" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6"/><polyline points="15 3 21 3 21 9"/><line x1="10" y1="14" x2="21" y2="3"/></svg>`;
const ICON_AI_READ = `<svg viewBox="0 0 24 24" width="13" height="13" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3l1.9 4.6L18.5 9.5l-4.6 1.9L12 16l-1.9-4.6L5.5 9.5l4.6-1.9L12 3z"/><path d="M19 15l.9 2.1L22 18l-2.1.9L19 21l-.9-2.1L16 18l2.1-.9L19 15z"/></svg>`;
const ICON_FILE_DOC = `<svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><polyline points="14 2 14 8 20 8"/><line x1="16" y1="13" x2="8" y2="13"/><line x1="16" y1="17" x2="8" y2="17"/></svg>`;
const ICON_FILE_ARCHIVE = `<svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M21 8v13H3V8"/><path d="M1 3h22v5H1z"/><path d="M10 12h4"/></svg>`;

let _wxEmojiHydrateInFlight = false;
async function hydrateWxEmojisFromServer(force = false) {
  if (_wxEmojiHydrateInFlight) return;
  if (!force && S.wxEmojis && Object.keys(S.wxEmojis).length > 0) return;
  _wxEmojiHydrateInFlight = true;
  try {
    const resp = await fetch("http://127.0.0.1:18791/wx_emojis");
    const data = await resp.json();
    if (data && data.ok && data.emojis && typeof data.emojis === "object") {
      S.wxEmojis = data.emojis;
      render();
    }
  } catch (_) {
  } finally {
    _wxEmojiHydrateInFlight = false;
  }
}

function normalizeWxMediaSrc(u) {
  const s = String(u || "").trim();
  if (!s) return "";
  if (/^http:\/\/[a-z0-9.-]+\.(?:tc\.qq\.com|qpic\.cn|qlogo\.cn|wechat\.com)\//i.test(s)) {
    return `http://127.0.0.1:18791/wx_media_proxy?u=${encodeURIComponent(s)}`;
  }
  return s;
}

function renderWxTextWithEmojis(text) {
  const raw = String(text || "");
  if (!raw || !S.wxEmojis || !Object.keys(S.wxEmojis).length || !raw.includes("[")) {
    return renderFormattedLine(raw);
  }
  const span = el("span");
  const parts = raw.split(/(\[[^\s\[\]]{1,12}\])/g);
  parts.forEach(p => {
    if (!p) return;
    const uri = S.wxEmojis[p];
    if (uri) {
      const fImg = el("img", {
        className: "qq-inline-face",
        src: uri,
        alt: p,
        title: p,
        loading: "lazy",
        decoding: "async",
        onError: () => { fImg.replaceWith(document.createTextNode(p)); }
      });
      span.appendChild(fImg);
    } else {
      span.appendChild(renderFormattedLine(p));
    }
  });
  return span;
}

function renderWxBubbleContent(content, msgKey = "", chatName = "") {
  const txt = String(content || "").trim();
  const tagRe = /\[\[(IMG|FILE|VIDEO|FACE)\|([^\]]+)\]\]/g;
  if (tagRe.test(txt)) {
    tagRe.lastIndex = 0;
    const nodes = [];
    let inlineBuf = [];
    function flushInline() {
      if (inlineBuf.length) {
        nodes.push(el("span", { style: { wordBreak: "break-word" } }, inlineBuf));
        inlineBuf = [];
      }
    }
    let lastIdx = 0;
    let match;
    while ((match = tagRe.exec(txt)) !== null) {
      if (match.index > lastIdx) {
        const before = txt.slice(lastIdx, match.index);
        if (before) inlineBuf.push(renderWxTextWithEmojis(before));
      }
      const kind = match[1];
      const kv = parseMediaTagKV(match[2]);
      if (kind === "FACE") {
        const fsrc = kv.src || "";
        const fname = kv.name || "表情";
        if (fsrc) {
          const fImg = el("img", {
            className: "qq-inline-face",
            src: fsrc,
            alt: `[${fname}]`,
            title: `[${fname}]`,
            loading: "lazy",
            decoding: "async",
            onError: () => { fImg.replaceWith(document.createTextNode(`[${fname}]`)); }
          });
          inlineBuf.push(fImg);
        } else {
          inlineBuf.push(document.createTextNode(`[${fname}]`));
        }
      } else if (kind === "IMG") {
        flushInline();
        const src = normalizeWxMediaSrc(kv.src || "");
        const isStk = kv.sticker === "1";
        if (src) {
          const imgEl = el("img", {
            className: isStk ? "wx-chat-sticker" : "wx-chat-img",
            src,
            alt: kv.name || (isStk ? "表情" : "图片"),
            loading: "lazy",
            decoding: "async",
            referrerPolicy: "no-referrer",
            title: "点击查看大图",
            onClick: (e) => { e.stopPropagation(); openMediaLightbox(src, kv.name || "图片预览"); },
            onError: () => {
              imgEl.replaceWith(el("span", { className: "wx-media-tag", text: isStk ? "[表情]" : "[图片]" }));
            }
          });
          nodes.push(imgEl);
        } else {
          nodes.push(el("span", { className: "wx-media-tag", text: isStk ? "[表情]" : "[图片]" }));
        }
      } else if (kind === "FILE") {
        flushInline();
        const fname = kv.name || "未命名文件";
        const fsize = Number(kv.size || 0);
        const fpath = kv.path || "";
        const ext = (fname.includes(".") ? fname.split(".").pop() : "FILE").toUpperCase();
        const isArc = /^(DMG|EXE|PKG|ZIP|RAR|7Z)$/i.test(ext);
        const isPdf = /^PDF$/i.test(ext);
        const isSheet = /^(XLSX?|CSV)$/i.test(ext);
        const badgeCls = isPdf ? "pdf" : (isSheet ? "sheet" : (isArc ? "archive" : "doc"));
        const szTxt = fmtBytes(fsize);
        const isBig = fsize >= 5 * 1024 * 1024;
        const isMed = !isBig && fsize >= 200 * 1024;
        const riskCls = !fpath ? "none" : (isBig ? "high" : (isMed ? "medium" : "low"));
        const riskTxt = !fpath ? "未下载" : (isBig ? "大文件" : (isMed ? "中等" : "轻量"));
        nodes.push(el("div", { className: "wx-file-card" }, [
          el("div", { className: "wx-file-top" }, [
            el("div", { className: `wx-file-badge ${badgeCls}` }, [makeSvgIcon(isArc ? ICON_FILE_ARCHIVE : ICON_FILE_DOC, 20)]),
            el("div", { style: { minWidth: 0, flex: 1 } }, [
              el("div", { className: "wx-file-name", text: fname, title: fname }),
              el("div", { className: "wx-file-meta-row" }, [
                el("span", { text: `${ext}${szTxt ? " · " + szTxt : ""}` }),
                el("span", { className: `wx-risk-dot ${riskCls}`, text: riskTxt })
              ])
            ])
          ]),
          fpath ? el("div", { className: "wx-file-actions" }, [
            el("button", {
              className: "wx-file-btn",
              title: "用系统默认应用打开文件",
              onClick: (e) => { e.stopPropagation(); post("openUrl", { url: "file://" + encodeURI(fpath) }); }
            }, [makeSvgIcon(ICON_OPEN_FILE, 13), el("span", { text: "打开文件" })]),
            chatName ? el("button", {
              className: "wx-file-btn ai",
              title: "按需授权 AI 仅读取此文件（上限 12,000 字防爆费）",
              onClick: (e) => {
                e.stopPropagation();
                const warn = isBig ? `「${fname}」体积较大（${szTxt}），将仅安全截取前 12,000 字以控费，确认授权 AI 读取吗？` : `确认授权 AI 只读分析「${fname}」${szTxt ? `（${szTxt}）` : ""}吗？`;
                if (window.confirm(warn)) {
                  sendAuthorizedFiles(chatName, [{ name: fname, path: fpath, sizeLabel: szTxt }]);
                }
              }
            }, [makeSvgIcon(ICON_AI_READ, 13), el("span", { text: "授权 AI 读取" })]) : null
          ]) : null
        ]));
      } else if (kind === "VIDEO") {
        flushInline();
        const vname = kv.name || "视频.mp4";
        const vsize = Number(kv.size || 0);
        const vdur = Number(kv.dur || 0);
        const thumb = kv.thumb || "";
        const vpath = kv.path || "";
        const durTxt = vdur > 0 ? `${Math.floor(vdur / 60)}:${String(vdur % 60).padStart(2, "0")}` : "";
        const szTxt = fmtBytes(vsize);
        nodes.push(el("div", {
          className: "wx-video-card",
          title: vpath ? "点击用系统播放器打开视频（默认不让 AI 读取以省费）" : "视频尚未下载到本地",
          onClick: (e) => {
            e.stopPropagation();
            if (vpath) post("openUrl", { url: "file://" + encodeURI(vpath) });
            else if (thumb) openMediaLightbox(thumb, vname);
            else showToast("该视频尚未在本地下载完整文件");
          }
        }, [
          el("div", { className: "wx-video-thumb-wrap" }, [
            thumb ? el("img", { className: "wx-video-thumb", src: thumb, alt: vname, referrerPolicy: "no-referrer" }) : el("span", { style: { color: "#9ca3af", display: "inline-flex" } }, [uiSvgNode("video", 26)]),
            el("div", { className: "wx-video-play", text: "▶" })
          ]),
          el("div", { className: "wx-video-meta" }, [
            el("span", { text: `视频${durTxt ? " " + durTxt : ""}` }),
            el("span", { text: szTxt || (vpath ? "本地可播" : "未下载") })
          ])
        ]));
      }
      lastIdx = tagRe.lastIndex;
    }
    if (lastIdx < txt.length) {
      const after = txt.slice(lastIdx);
      if (after) inlineBuf.push(renderWxTextWithEmojis(after));
    }
    flushInline();
    return el("div", {}, nodes);
  }

  // Legacy single-line filename detection
  const fileM = txt.match(/^([^\n\/\\]{1,120}\.(docx?|xlsx?|pptx?|pdf|zip|rar|7z|dmg|exe|pkg|mp4|mov|mp3|csv|txt|md))$/i);
  if (fileM) {
    const fname = fileM[1];
    const ext = fname.split(".").pop().toUpperCase();
    const iconKey = fileKindIconKey(ext);
    return el("div", { className: "wx-file-card" }, [
      el("div", { className: "wx-file-top" }, [
        el("div", { className: "wx-file-icon" }, [uiSvgNode(iconKey, 22)]),
        el("div", { style: { minWidth: 0 } }, [
          el("div", { className: "wx-file-name", text: fname }),
          el("div", { className: "wx-file-ext", text: `${ext} 文件` })
        ])
      ])
    ]);
  }
  if (txt === "[图片]") return el("span", { className: "wx-media-tag", text: "[图片]" });
  if (txt === "[视频]") return el("span", { className: "wx-media-tag", text: "[视频]" });
  if (txt === "[语音]") return el("span", { className: "wx-media-tag", text: "[语音消息]" });
  if (txt === "[动画表情]") return el("span", { className: "wx-media-tag", text: "[动画表情]" });

  const lineCount = txt.split(/\r?\n/).length;
  const isLong = txt.length > 650 || lineCount > 16;
  if (!isLong || !msgKey) {
    return renderWxTextWithEmojis(txt);
  }
  const expanded = !!UI.expandedWxMsgs[msgKey];
  const textDiv = el("div", { className: expanded ? "" : "wx-long-clamped" }, [renderWxTextWithEmojis(txt)]);
  const toggleBtn = el("button", {
    className: "wx-expand-btn",
    text: expanded ? "收起长消息 ▲" : `展开全文（共 ${txt.length} 字）▼`,
    onClick: (e) => {
      e.stopPropagation();
      const next = !UI.expandedWxMsgs[msgKey];
      UI.expandedWxMsgs[msgKey] = next;
      // In-place DOM toggle: zero full re-render, zero scroll jump!
      textDiv.className = next ? "" : "wx-long-clamped";
      toggleBtn.textContent = next ? "收起长消息 ▲" : `展开全文（共 ${txt.length} 字）▼`;
    }
  });
  return el("div", {}, [textDiv, toggleBtn]);
}

function renderTopicSidebar() {
  if (UI.module === "tasks") {
    const tc = S.taskCenter || {};
    const pol = tc.policy || {};
    const liveCnt = Object.keys(S.activeStreams || {}).length + ((tc.running || []).length) + (S.isSyncingChat ? 1 : 0) + (S.isGeneratingBriefing ? 1 : 0);
    const qCnt = (tc.queued || []).length;
    const blCnt = Array.isArray(pol.blacklist) ? pol.blacklist.length : 0;
    const wlCnt = Array.isArray(pol.whitelist) ? pol.whitelist.length : 0;
    const idCnt = Array.isArray(tc.identityLinks) ? tc.identityLinks.length : 0;
    const taskNavs = [
      { id: "queue", svg: "queue", title: "实时执行进度", sub: liveCnt ? `${liveCnt} 项执行中 · ${qCnt} 排队` : "流式对话 · 剖析 · 同步百分比", cnt: (liveCnt + qCnt) || null },
      { id: "batch", svg: "layers", title: "批量建档与冷启动", sub: "群聊 · 跨群成员 · 私聊批量入队", cnt: null }
    ];
    const activeTaskTab = (UI.tasksTab === "batch") ? "batch" : "queue";
    return el("aside", { className: "topic-col" }, [
      el("div", { className: "topic-head", onMousedown: e => { if (e.button === 0) post("startDrag"); } }, [
        el("span", { className: "topic-head-title", text: "任务执行中心" })
      ]),
      el("div", { className: "topic-scroll" }, [
        el("div", { className: "topic-sec-label", text: "执行与批量任务" }),
        ...taskNavs.map(item => el("button", {
          className: `topic-item${activeTaskTab === item.id ? " active" : ""}`,
          title: item.title,
          onClick: () => {
            UI.tasksTab = item.id;
            if (item.id === "batch") ensureTaskCandidatesLoaded(true);
            pollTaskCenterState(true);
            render();
          }
        }, [
          el("span", { className: "topic-item-icon", style: { display: "inline-flex", alignItems: "center", justifyContent: "center" } }, [uiSvgNode(item.svg, 17)]),
          el("div", { className: "topic-item-body" }, [
            el("div", { className: "topic-item-title", text: item.title }),
            el("div", { className: "topic-item-sub", text: item.sub })
          ]),
          item.cnt ? el("span", { className: "topic-count", text: String(item.cnt) }) : null
        ])),
        el("div", { className: "topic-sec-label", style: { marginTop: "14px" }, text: "规则与治理（设置）" }),
        ...[
          { tab: "sync", svg: "clock", title: "同步与定时调度", sub: "简报/刷新/每晚配额" },
          { tab: "rules", svg: "filter", title: "信源与黑白名单", sub: `排除 ${blCnt} · 核心 ${wlCnt}` },
          { tab: "identities", svg: "link", title: "跨群人物与身份关联", sub: `综合剖析 · 已绑定 ${idCnt} 组` }
        ].map(lnk => el("button", {
          className: "topic-item",
          onClick: () => {
            UI.module = "settings";
            UI.settingsTab = lnk.tab;
            if (lnk.tab === "rules") ensureTaskCandidatesLoaded(true);
            if (lnk.tab === "identities" && typeof ensureIdentityLinksLoaded === "function") ensureIdentityLinksLoaded(true);
            pollTaskCenterState(true);
            render();
          }
        }, [
          el("span", { className: "topic-item-icon", style: { display: "inline-flex", alignItems: "center", justifyContent: "center" } }, [uiSvgNode(lnk.svg, 16)]),
          el("div", { className: "topic-item-body" }, [
            el("div", { className: "topic-item-title", text: lnk.title }),
            el("div", { className: "topic-item-sub", text: lnk.sub })
          ]),
          el("span", { style: { fontSize: "11px", color: "var(--fg-muted)" }, text: "↗" })
        ]))
      ])
    ]);
  }
  if (UI.module === "settings") {
    const tc = S.taskCenter || {};
    const pol = tc.policy || {};
    const blCnt = Array.isArray(pol.blacklist) ? pol.blacklist.length : 0;
    const wlCnt = Array.isArray(pol.whitelist) ? pol.whitelist.length : 0;
    const idCnt = Array.isArray(tc.identityLinks) ? tc.identityLinks.length : 0;
    const navItems = [
      { id: "models", svg: "models", title: "模型与渠道", sub: "应汐云 API · 官方 CLI 登录" },
      { id: "sync", svg: "sync", title: "同步与定时调度", sub: "刷新频率 · 简报与每晚配额" },
      { id: "rules", svg: "filter", title: "信源与黑白名单", sub: `核心 ${wlCnt} · 屏蔽 ${blCnt}` },
      { id: "identities", svg: "link", title: "跨群人物与身份关联", sub: idCnt ? `综合剖析 · 已绑 ${idCnt} 组` : "跨群人物剖析 · 多号绑定" },
      { id: "appearance", svg: "palette", title: "外观与交互", sub: "主题 · 粘贴 · 知识库" }
    ];
    const curTab = (UI.settingsTab === "providers" || UI.settingsTab === "accounts") ? "models" : (UI.settingsTab || "models");
    return el("aside", { className: "topic-col" }, [
      el("div", { className: "topic-head", onMousedown: e => { if (e.button === 0) post("startDrag"); } }, [
        el("span", { className: "topic-head-title", text: "系统与治理设置" })
      ]),
      el("div", { className: "topic-list", style: { padding: "8px", display: "flex", flexDirection: "column", gap: "4px" } }, navItems.map(item =>
        el("button", {
          className: `settings-nav-item${curTab === item.id ? " active" : ""}`,
          onClick: () => {
            UI.settingsTab = item.id;
            if (item.id === "rules") ensureTaskCandidatesLoaded(true);
            if (item.id === "identities" && typeof ensureIdentityLinksLoaded === "function") ensureIdentityLinksLoaded(true);
            if (item.id === "sync" || item.id === "rules") pollTaskCenterState(true);
            render();
          }
        }, [
          el("span", { style: { display: "inline-flex", alignItems: "center", justifyContent: "center", width: "20px", height: "20px", flexShrink: 0 } }, [uiSvgNode(item.svg, 17)]),
          el("div", { style: { minWidth: 0, flex: 1 } }, [
            el("div", { text: item.title }),
            el("div", { style: { fontSize: "10.5px", color: "var(--fg-muted)", fontWeight: "400", marginTop: "1px" }, text: item.sub })
          ])
        ])
      ))
    ]);
  }

  if (UI.module === "assistant") {
    const urgentCnt = (S.lists["重要紧急"] || []).length;
    const totalCnt = allActiveTodos().length;
    const promCnt = Array.isArray(S.wxHits) ? S.wxHits.length : null;

    function topicBtn(id, icon, title, sub, count, deletable = false) {
      const isEditing = deletable && UI.renamingTopicId === id;
      let titleNode = el("div", { className: "topic-item-title", text: title });
      if (isEditing) {
        const rin = el("input", {
          id: "topic-rename-input",
          className: "topic-rename-input",
          value: UI.renamingTopicVal ?? title,
          onClick: e => e.stopPropagation(),
          onInput: e => { UI.renamingTopicVal = e.target.value; },
          onKeydown: e => {
            if (e.key === "Enter") {
              e.preventDefault();
              const nv = String(UI.renamingTopicVal || "").trim();
              if (nv) {
                const tm = S.topicsMeta.find(x => x.id === id);
                if (tm) { tm.title = nv; persistThreads(); }
              }
              UI.renamingTopicId = "";
              render();
            } else if (e.key === "Escape") {
              UI.renamingTopicId = "";
              render();
            }
          },
          onBlur: () => {
            const nv = String(UI.renamingTopicVal || "").trim();
            if (nv) {
              const tm = S.topicsMeta.find(x => x.id === id);
              if (tm) { tm.title = nv; persistThreads(); }
            }
            UI.renamingTopicId = "";
            render();
          }
        });
        rin.value = UI.renamingTopicVal ?? title;
        titleNode = rin;
      }

      return el("button", {
        className: `topic-item${UI.activeTopic === id ? " active" : ""}`,
        title: sub ? `${title} — ${sub}` : title,
        onClick: () => {
          if (isEditing) return;
          UI.activeTopic = id;
          if (id === "promises" && !S.wxHits) post("scanWxPromises");
          render();
        },
        onDblclick: (e) => {
          if (!deletable) return;
          e.stopPropagation();
          UI.renamingTopicId = id;
          UI.renamingTopicVal = title;
          render();
          setTimeout(() => { const elIn = document.getElementById("topic-rename-input"); if (elIn) { elIn.focus(); elIn.select(); } }, 20);
        }
      }, [
        el("span", { className: "topic-item-icon", style: { display: "inline-flex", alignItems: "center", justifyContent: "center" } }, [
          typeof icon === "string" && icon.startsWith("svg:") ? uiSvgNode(icon.slice(4), 16) : document.createTextNode(icon || "")
        ]),
        el("div", { className: "topic-item-body" }, [
          titleNode,
          sub ? el("div", { className: "topic-item-sub", text: sub }) : null
        ]),
        count !== null && count !== undefined ? el("span", { className: "topic-count", text: String(count) }) : null,
        deletable && !isEditing ? el("span", {
          className: "topic-del-btn", text: "✎", title: "重命名话题（也可双击）",
          onClick: (e) => {
            e.stopPropagation();
            UI.renamingTopicId = id;
            UI.renamingTopicVal = title;
            render();
            setTimeout(() => { const elIn = document.getElementById("topic-rename-input"); if (elIn) { elIn.focus(); elIn.select(); } }, 20);
          }
        }) : null,
        deletable && !isEditing ? el("span", {
          className: "topic-del-btn", text: "✕", title: "删除该话题",
          onClick: (e) => { e.stopPropagation(); deleteTopic(id); }
        }) : null
      ]);
    }

    const topicQ = String(UI.topicSearch || "").trim().toLowerCase();
    const filteredTopics = topicQ
      ? S.topicsMeta.filter(t => String(t.title || "").toLowerCase().includes(topicQ))
      : S.topicsMeta;

    const topicSearchEl = S.topicsMeta.length >= 2 ? el("input", {
      id: "topic-sidebar-search",
      className: "field-input",
      placeholder: "筛选话题...",
      style: { width: "100%", padding: "5px 9px", fontSize: "12px", marginBottom: "6px", boxSizing: "border-box" },
      value: UI.topicSearch || "",
      onCompositionstart: () => { UI.isComposing = true; },
      onCompositionend: e => { UI.isComposing = false; UI.topicSearch = e.target.value; render(); },
      onInput: e => { UI.topicSearch = e.target.value; if (!UI.isComposing && !e.isComposing) render(); }
    }) : null;
    if (topicSearchEl) topicSearchEl.value = UI.topicSearch || "";

    return el("aside", { className: "topic-col" }, [
      el("div", { className: "topic-head", onMousedown: e => { if (e.button === 0 && !e.target.closest("button")) post("startDrag"); } }, [
        el("span", { className: "topic-head-title", text: "话题目录" }),
        el("div", { style: { display: "flex", alignItems: "center", gap: "4px" } }, [
          !UI.leftSidebarCollapsed ? el("button", {
            className: "btn btn-soft btn-xs",
            title: "导入他人分享的小程序（支持 .qwapp.json 分享包或 .html 文件）",
            text: "导入",
            onClick: () => openMiniAppImportModal()
          }) : null,
          el("button", {
            className: "btn btn-primary btn-xs",
            title: "新建独立对话话题",
            text: UI.leftSidebarCollapsed ? "＋" : "＋ 新建",
            style: UI.leftSidebarCollapsed ? { width: "32px", height: "32px", padding: "0", fontSize: "16px", justifyContent: "center" } : {},
            onClick: createNewTopic
          })
        ])
      ]),
      el("div", { className: "topic-scroll" }, [
        topicSearchEl ? el("div", { style: { padding: "0 4px" } }, [topicSearchEl]) : null,
        el("div", { className: "topic-sec-label", text: "置顶频道（主次分流）" }),
        topicBtn("today", "svg:flame", "今日优先待办", urgentCnt ? `${urgentCnt} 项紧急待处理` : "当前聚焦任务", totalCnt),
        topicBtn("briefing", "svg:briefing", "每日双端简报", S.briefing.id ? S.briefing.id.replace("_", " ") : "微信+QQ干货与链接", (S.briefing.snaps || []).length || null),
        topicBtn("promises", "svg:pin", "承诺线索跟进", "微信+QQ 近14天扫描", promCnt),

        el("div", { className: "topic-sec-label", style: { display: "flex", alignItems: "center", justifyContent: "space-between" } }, [
          el("span", { text: `自定义话题 (${S.topicsMeta.length})` }),
          S.topicsMeta.length ? el("button", {
            className: "btn btn-xs",
            style: { padding: "1px 6px", fontSize: "10.5px" },
            text: "＋ 新建",
            onClick: createNewTopic
          }) : null
        ]),
        ...(filteredTopics.length
          ? filteredTopics.map(t => topicBtn(t.id, "svg:chat", t.title, t.updated || "自由对话 · 双击改名", (S.chatThreads[t.id] || []).length || null, true))
          : (S.topicsMeta.length
              ? [el("div", { style: { fontSize: "12px", color: "var(--fg-muted)", padding: "10px 12px" }, text: `未找到匹配「${UI.topicSearch}」的话题` })]
              : [el("button", {
                  className: "topic-empty-cta",
                  onClick: createNewTopic
                }, [
                  el("div", { style: { fontWeight: "700", color: "var(--accent)", marginBottom: "3px" }, text: "＋ 点击直接新建独立对话话题" }),
                  el("div", { text: "按事情拆分对话（如写方案、查资料、复盘），每个话题可独立选模型、双击改名、互不干扰。" })
                ])]))
      ])
    ]);
  }

  if (UI.module === "mainlines" && typeof renderMainlineSidebar === "function") {
    return renderMainlineSidebar();
  }

  if (UI.module === "todos") {
    function filterBtn(id, iconNode, label, cnt) {
      return el("button", {
        className: `topic-item${UI.todoFilter === id ? " active" : ""}`,
        onClick: () => {
          UI.todoFilter = id;
          if (id === "done") post("loadDone");
          render();
        }
      }, [
        el("span", { className: "topic-item-icon", style: { display: "inline-flex", alignItems: "center", justifyContent: "center" } }, [iconNode]),
        el("div", { className: "topic-item-body" }, [el("div", { className: "topic-item-title", text: label })]),
        el("span", { className: "topic-count", text: String(cnt) })
      ]);
    }
    return el("aside", { className: "topic-col" }, [
      el("div", { className: "topic-head", onMousedown: e => { if (e.button === 0) post("startDrag"); } }, [
        el("span", { className: "topic-head-title", text: "待办视图" })
      ]),
      el("div", { className: "topic-scroll" }, [
        el("div", { className: "topic-sec-label", text: "总览" }),
        filterBtn("quadrant", uiSvgNode("grid", 16), "四象限全景", allActiveTodos().length),
        el("div", { className: "topic-sec-label", text: "按象限筛选" }),
        ...QUADS.map(q => filterBtn(q.key, quadIconNode(q.key, 15), q.label, (S.lists[q.key] || []).length)),
        el("div", { className: "topic-sec-label", text: "归档" }),
        filterBtn("done", uiSvgNode("check_circle", 16), "最近已完成", (S.doneItems || []).length),
      ])
    ]);
  }

  if (UI.module === "wechat" || UI.module === "qq") {
    const isQq = UI.module === "qq";
    let list = isQq ? qqSessions() : wechatSessions();
    const curFilter = isQq ? UI.qqFilter : UI.wxFilter;
    const curSearch = isQq ? UI.qqSearch : UI.wxSearch;
    if (curFilter === "group") list = list.filter(s => s.chat_type === "group");
    if (curFilter === "private") list = list.filter(s => s.chat_type !== "group");
    if (curFilter === "unread") list = list.filter(s => (s.unread_count || 0) > 0);
    if (curSearch.trim()) {
      const q = curSearch.trim().toLowerCase();
      list = list.filter(s => String(s.title || s.name || "").toLowerCase().includes(q) || String(s.summary || "").toLowerCase().includes(q));
    }
    const searchInput = el("input", {
      id: "wx-sidebar-search",
      placeholder: isQq ? `搜索 QQ (${list.length})` : "搜索",
      value: curSearch,
      onCompositionstart: () => { UI.isComposing = true; },
      onCompositionend: e => {
        UI.isComposing = false;
        if (isQq) { UI.qqSearch = e.target.value; UI.qqSessionLimit = 22; }
        else { UI.wxSearch = e.target.value; UI.wxSessionLimit = 22; }
        render();
      },
      onInput: e => {
        if (isQq) { UI.qqSearch = e.target.value; UI.qqSessionLimit = 22; }
        else { UI.wxSearch = e.target.value; UI.wxSessionLimit = 22; }
        if (!UI.isComposing && !e.isComposing) render();
      }
    });
    searchInput.value = curSearch;

    const filterDefs = [{ k: "all", t: "全部" }, { k: "unread", t: "未读" }, { k: "group", t: "群聊" }, { k: "private", t: "私聊" }];

    return el("aside", { className: "topic-col wx-col" }, [
      el("div", {
        className: "wx-search-header",
        onMousedown: e => { if (e.button === 0 && !e.target.closest("button, input")) post("startDrag"); }
      }, [
        el("div", { className: "wx-search-row" }, [
          el("div", { className: "wx-search-pill" }, [
            el("span", { style: { display: "inline-flex", opacity: 0.55 } }, [uiSvgNode("search", 13)]),
            searchInput
          ]),
          isQq
            ? el("button", { className: "btn btn-xs", title: "同步最新 QQ 与微信记录", disabled: S.isSyncingChat, onClick: () => post("syncChats", { quick: false }) }, [S.isSyncingChat ? document.createTextNode("…") : uiSvgNode("sync", 13)])
            : el("button", { className: "btn btn-xs", title: S.lastWxSyncTime ? `快速同步微信（上次：${S.lastWxSyncTime}）` : "快速同步微信最新消息与未读数（约 3 秒）", disabled: S.isSyncingChat, onClick: () => post("syncChats", { quick: true }) }, [S.isSyncingChat ? document.createTextNode("…") : uiSvgNode("sync", 13)])
        ]),
        (!isQq && S.wxNeedsFda) ? el("div", {
          style: { background: "var(--amber-soft)", color: "var(--amber)", padding: "8px 10px", borderRadius: "8px", fontSize: "11.5px", lineHeight: "1.45", display: "flex", flexDirection: "column", gap: "6px" }
        }, [
          el("div", { text: "需给「四象限桌面看板.app」开启一次完全磁盘访问权限，才能实时自动刷新微信新消息。" }),
          el("button", {
            className: "btn btn-primary btn-xs",
            text: "一键打开权限设置并定位本应用",
            onClick: () => post("openFullDiskAccessSettings")
          })
        ]) : null,
        el("div", { className: "wx-filter-tabs", style: { gridTemplateColumns: `repeat(${filterDefs.length}, 1fr)` } }, filterDefs.map(f => el("button", {
          className: `wx-filter-tab${curFilter === f.k ? " active" : ""}`, text: f.t,
          onClick: () => {
            if (isQq) { UI.qqFilter = f.k; UI.qqSessionLimit = 22; }
            else { UI.wxFilter = f.k; UI.wxSessionLimit = 22; }
            render();
          }
        })))
      ]),
      (() => {
        const curLimit = isQq ? (UI.qqSessionLimit || 22) : (UI.wxSessionLimit || 22);
        const selTitle = isQq ? UI.selectedQqChat : UI.selectedWxChat;
        let visibleList = list.slice(0, curLimit);
        if (selTitle && !visibleList.some(x => (x.title || x.name) === selTitle)) {
          const selObj = list.find(x => (x.title || x.name) === selTitle);
          if (selObj) visibleList = [selObj, ...visibleList];
        }
        const hasMore = list.length > visibleList.length;
        const loadNextBatch = () => {
          if (UI._batchTicking) return;
          UI._batchTicking = true;
          requestAnimationFrame(() => {
            if (isQq) UI.qqSessionLimit = Math.min(list.length, (UI.qqSessionLimit || 22) + 20);
            else UI.wxSessionLimit = Math.min(list.length, (UI.wxSessionLimit || 22) + 20);
            UI._batchTicking = false;
            render();
          });
        };
        const sessNodes = [];
        if (S.isSyncingChat && !list.length) {
          sessNodes.push(makeLoadingSpinnerNode(isQq ? "正在分批读取本地 QQ 会话..." : "正在分批读取本地微信会话..."));
        } else if (visibleList.length) {
          visibleList.forEach(s => {
            const title = s.title || s.name || "";
            const displayTitle = isQq ? title.replace(/^\[QQ\]\s*/, "") : title;
            const active = selTitle === title;
            sessNodes.push(el("button", {
              className: `wx-session-item${active ? " active" : ""}`,
              onClick: () => {
                UI.wxInChatSearch = "";
                UI.selectedProfileMember = "";
                UI.memberSearch = "";
                UI.showAllMembers = false;
                UI.mentionMenu = null;
                UI.armedMention = null;
                if (isQq) UI.selectedQqChat = title;
                else UI.selectedWxChat = title;
                UI.loadingTimelineChat = title;
                post("loadWxTimeline", { chatName: title, limit: 45 });
                if (UI.copilotOpen) loadPersonProfile(title, "");
                render();
              }
            }, [
              makeWxAvatar(displayTitle, s.chat_type === "group", false, s.username || "", s.unread_count || 0),
              el("div", { className: "wx-sess-body" }, [
                el("div", { className: "wx-sess-top" }, [
                  el("div", { className: "wx-sess-name", text: displayTitle }),
                  el("div", { className: "wx-sess-time", text: formatWxShortTime(s.last_time).split(" ")[0] })
                ]),
                el("div", { className: "wx-sess-prev", text: s.summary || `共 ${s.message_count || s.msg_count || 0} 条消息` })
              ])
            ]));
          });
          if (hasMore) {
            sessNodes.push(el("div", {
              className: "qw-batch-footer",
              title: "为保护不同设备性能，采用温和分批加载，下滑或点击加载下一批",
              onClick: loadNextBatch
            }, [
              el("span", { className: "qw-spinner sm" }),
              el("span", { text: `已加载 ${visibleList.length} / ${list.length} 个会话 · 下滑或点击加载下一批` })
            ]));
          }
        } else {
          sessNodes.push(el("div", { className: "quad-empty", text: isQq ? "未找到匹配的 QQ 会话" : "未找到匹配的会话" }));
        }
        return el("div", {
          className: "wx-session-list",
          onScroll: (e) => {
            if (!hasMore) return;
            const node = e.currentTarget;
            if (node.scrollHeight - node.scrollTop - node.clientHeight < 110) {
              loadNextBatch();
            }
          }
        }, sessNodes);
      })()
    ]);
  }
  return null;
}

/* Clean Top Header (Model Switcher now lives next to Send button in composers; shown in header only on non-chat views like Settings/Todos) */
function renderMainHeader(title, sub, extraActions = [], sessionKey = null, showModelInHeader = null) {
  const autoShow = showModelInHeader !== null
    ? showModelInHeader
    : false;
  const pickerNodes = autoShow ? buildModelPickerControl(sessionKey || currentSessionKey(), "down", false) : [];

  return el("header", {
    className: "main-header",
    onMousedown: e => { if (e.button === 0 && !e.target.closest("button, select, input, .model-menu")) post("startDrag"); }
  }, [
    el("div", { className: "main-header-left" }, [
      el("div", {}, [
        el("div", { className: "main-header-title", text: title }),
        sub ? el("div", { className: "main-header-sub", text: sub }) : null
      ])
    ]),
    el("div", { className: "main-header-actions" }, [...extraActions, ...pickerNodes])
  ]);
}

function getTopicWidgetViewMode(topicId, wData) {
  const saved = UI.topicWidgetViewMode[topicId];
  if (saved === "chat" || saved === "split" || saved === "panel") return saved;
  if (UI.topicWidgetOpen[topicId] === false) return "chat";
  if (UI.topicWidgetOpen[topicId] === true) return "split";
  return (wData && wData.exists) ? "split" : "chat";
}

function setTopicWidgetViewMode(topicId, mode) {
  if (!topicId) return;
  UI.topicWidgetViewMode[topicId] = mode;
  UI.topicWidgetOpen[topicId] = (mode !== "chat");
  if (mode !== "chat") {
    ensureTopicWidgetLoaded(topicId, false);
  }
  render();
}

