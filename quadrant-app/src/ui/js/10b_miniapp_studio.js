/* ==================== M4: Mini-App Studio (Sandboxed Iframe + WorkbenchSDK + Scope Control) ==================== */
if (!S.topicMiniApps) S.topicMiniApps = {};
if (!UI.miniAppReloadNonce) UI.miniAppReloadNonce = {};

const _TOPIC_SCOPE_KEY = "qw_topic_scopes_v1";
function _loadAllTopicScopes() {
  try {
    const raw = localStorage.getItem(_TOPIC_SCOPE_KEY);
    const parsed = raw ? JSON.parse(raw) : {};
    return (parsed && typeof parsed === "object") ? parsed : {};
  } catch (_) {
    return {};
  }
}
function getTopicScope(topicId) {
  const isCustom = !!(topicId && !["today", "briefing", "promises", "todos_copilot"].includes(topicId) && !String(topicId).startsWith("copilot::"));
  const defaults = {
    todos: !isCustom,
    briefing: !isCustom,
    chat: !isCustom,
    vault: true,
    network: true,
    ai: true
  };
  const all = _loadAllTopicScopes();
  const saved = all[topicId];
  return (saved && typeof saved === "object") ? { ...defaults, ...saved } : defaults;
}
function setTopicScope(topicId, nextScope) {
  const all = _loadAllTopicScopes();
  all[topicId] = { ...getTopicScope(topicId), ...(nextScope || {}) };
  try { localStorage.setItem(_TOPIC_SCOPE_KEY, JSON.stringify(all)); } catch (_) {}
  render();
}
function getTopicScopeBadge(topicId) {
  const sc = getTopicScope(topicId);
  const ctxCount = (sc.todos ? 1 : 0) + (sc.briefing ? 1 : 0) + (sc.chat ? 1 : 0);
  if (ctxCount === 0) return "纯净模式";
  if (ctxCount === 3) return "全量开放";
  return `已关联 ${ctxCount} 项`;
}

function openTopicScopeModal(topicId) {
  const existing = document.getElementById("topic-scope-modal");
  if (existing) existing.remove();

  const renderInner = (container) => {
    const sc = getTopicScope(topicId);
    const rows = [
      { k: "todos", group: "AI 对话自动读取范围（关闭后仅按你主动 @ 引用读取，零噪音）", icon: "svg:grid", title: "四象限待办与灵感池", desc: "开启后，AI 每次对话会自动读取活跃待办并可提议建待办/销项；开发独立小程序建议关闭。" },
      { k: "briefing", group: "AI 对话自动读取范围（关闭后仅按你主动 @ 引用读取，零噪音）", icon: "svg:briefing", title: "每日简报与承诺线索", desc: "开启后，AI 会检索近期双端简报与未闭环跟进作为背景参考。" },
      { k: "chat", group: "AI 对话自动读取范围（关闭后仅按你主动 @ 引用读取，零噪音）", icon: "svg:chat", title: "近 14 天微信/QQ 自动灵感碰撞", desc: "开启后，AI 会自动跨端检索近 14 天聊天记录进行碰撞；关闭后仍支持你手动 @ 指定群/人。" },
      { k: "vault", group: "小程序运行沙箱权限（WorkbenchSDK）", icon: "svg:book", title: "Obsidian 知识库检索权限", desc: "允许小程序通过 WorkbenchSDK.searchVault 检索你的 Obsidian 精选笔记。" },
      { k: "network", group: "小程序运行沙箱权限（WorkbenchSDK）", icon: "svg:globe", title: "公网联网代理（httpFetch）", desc: "允许小程序请求天气、汇率、资讯等公网接口（始终禁止内网与本机地址）；关闭即完全离线运行。" },
      { k: "ai", group: "小程序运行沙箱权限（WorkbenchSDK）", icon: "svg:models", title: "小程序内置调用大模型（askAI）", desc: "允许小程序内部调用当前工作台已配置的 AI 模型（例如翻译器、提示词工具等）。" }
    ];

    container.innerHTML = "";
    container.appendChild(el("div", { style: { display: "flex", gap: "8px", flexWrap: "wrap", marginBottom: "10px" } }, [
      el("button", {
        className: "btn btn-sm btn-primary",
        text: "纯净开发模式（推荐造小程序）",
        onClick: () => {
          setTopicScope(topicId, { todos: false, briefing: false, chat: false, vault: true, network: true, ai: true });
          renderInner(container);
          showToast("已切换为「纯净开发模式」：不注入无关待办/简报/聊天");
        }
      }),
      el("button", {
        className: "btn btn-sm btn-soft",
        text: "全能协作模式（全部开放）",
        onClick: () => {
          setTopicScope(topicId, { todos: true, briefing: true, chat: true, vault: true, network: true, ai: true });
          renderInner(container);
          showToast("已切换为「全能协作模式」");
        }
      })
    ]));

    let lastGroup = "";
    rows.forEach(item => {
      if (item.group !== lastGroup) {
        lastGroup = item.group;
        container.appendChild(el("div", {
          style: { fontSize: "11.5px", fontWeight: "700", color: "var(--fg-muted)", margin: "10px 0 6px 0" },
          text: item.group
        }));
      }
      const checked = !!sc[item.k];
      container.appendChild(el("label", {
        style: {
          display: "flex", alignItems: "flex-start", justifyContent: "space-between", gap: "12px",
          padding: "9px 11px", borderRadius: "9px", border: "1px solid var(--border)",
          background: checked ? "var(--accent-soft)" : "var(--bg-subtle)",
          cursor: "pointer", marginBottom: "6px"
        }
      }, [
        el("div", { style: { minWidth: 0, flex: 1 } }, [
          el("div", { style: { fontSize: "12.5px", fontWeight: "700", color: "var(--fg)" }, text: `${item.title}` }),
          el("div", { style: { fontSize: "11.5px", color: "var(--fg-muted)", marginTop: "2px", lineHeight: "1.45" }, text: item.desc })
        ]),
        el("input", {
          type: "checkbox",
          checked,
          style: { width: "16px", height: "16px", marginTop: "2px", accentColor: "var(--accent)", cursor: "pointer", flexShrink: 0 },
          onChange: (e) => {
            setTopicScope(topicId, { [item.k]: !!e.target.checked });
            renderInner(container);
          }
        })
      ]));
    });
  };

  const bodyEl = el("div", { className: "miniapp-modal-body" });
  renderInner(bodyEl);

  const overlay = el("div", {
    id: "topic-scope-modal",
    className: "miniapp-modal-overlay",
    onClick: (e) => { if (e.target === overlay) overlay.remove(); }
  }, [
    el("div", { className: "miniapp-modal-card", style: { width: "min(560px, 92vw)" } }, [
      el("div", { className: "miniapp-modal-head" }, [
        el("div", { style: { fontWeight: "700", fontSize: "14px" }, text: "本会话开放范围与小程序权限设置" }),
        el("button", { className: "btn btn-xs", text: "✕ 完成", onClick: () => overlay.remove() })
      ]),
      bodyEl
    ])
  ]);
  document.body.appendChild(overlay);
}

async function ensureTopicMiniAppLoaded(topicId, force = false) {
  if (!topicId || topicId === "today" || topicId === "briefing" || topicId === "promises" || topicId === "todos_copilot") return;
  const cur = S.topicMiniApps[topicId];
  if (!force && cur && (cur.loading || cur.loaded)) return;
  S.topicMiniApps[topicId] = { ...(cur || {}), loading: true, loaded: false };
  try {
    const resp = await fetch(`http://127.0.0.1:18791/miniapps/get?appId=${encodeURIComponent(topicId)}&_t=${Date.now()}`, { cache: "no-store" });
    const data = await resp.json();
    if (data && data.ok) {
      S.topicMiniApps[topicId] = { ...data, loading: false, loaded: true, runtimeError: "" };
      if (data.exists && !UI.topicWidgetViewMode[topicId]) {
        UI.topicWidgetViewMode[topicId] = "split";
        UI.topicWidgetSwapped[topicId] = true; // Default: Mini-App on LEFT main canvas, AI Copilot on RIGHT!
      }
      render();
      return;
    }
  } catch (_) {}
  S.topicMiniApps[topicId] = { ...(S.topicMiniApps[topicId] || {}), loading: false, loaded: true, exists: false };
}

function buildMiniAppSdkShim(appId) {
  const safeId = JSON.stringify(String(appId || ""));
  const openTag = "<" + "script>";
  const closeTag = "</" + "script>";
  return openTag + `
(function(){
  const APP_ID = ${safeId};
  let _seq = 1;
  const _pending = Object.create(null);
  function _call(method, params) {
    return new Promise((resolve, reject) => {
      const reqId = "ma_" + (++_seq) + "_" + Date.now();
      _pending[reqId] = { resolve, reject };
      window.parent.postMessage({ __qwMiniApp: 1, appId: APP_ID, reqId, method, params: params || {} }, "*");
      setTimeout(() => {
        if (_pending[reqId]) {
          delete _pending[reqId];
          reject(new Error("WorkbenchSDK timeout: " + method));
        }
      }, 30000);
    });
  }
  window.addEventListener("message", function(ev) {
    const d = ev && ev.data;
    if (!d || d.__qwMiniAppResp !== 1 || !d.reqId || !_pending[d.reqId]) return;
    const h = _pending[d.reqId];
    delete _pending[d.reqId];
    if (d.ok) h.resolve(d.result);
    else h.reject(new Error(d.error || "SDK error"));
  });
  window.WorkbenchSDK = {
    appId: APP_ID,
    storage: {
      async get(key, fallback) {
        const r = await _call("kv", { op: "get", key: String(key || "") });
        return (r && r.exists) ? r.value : fallback;
      },
      async set(key, value) {
        return _call("kv", { op: "set", key: String(key || ""), value });
      },
      async remove(key) {
        return _call("kv", { op: "delete", key: String(key || "") });
      },
      async getAll() {
        const r = await _call("kv", { op: "get_all" });
        return (r && r.data) || {};
      }
    },
    async httpFetch(url, opts) {
      const o = opts || {};
      const r = await _call("httpFetch", { url: String(url || ""), method: o.method || "GET", headers: o.headers || {}, body: o.body });
      if (r && typeof r.text === "string") {
        try { r.json = JSON.parse(r.text); } catch (_) { r.json = null; }
      }
      return r;
    },
    async askAI(prompt, opts) {
      const o = opts || {};
      const r = await _call("askAI", { prompt: String(prompt || ""), system: o.system || "" });
      return (r && r.reply) || "";
    },
    async searchVault(query, limit) {
      const r = await _call("searchVault", { query: String(query || ""), limit: limit || 20 });
      return (r && r.items) || [];
    },
    toast(msg) {
      window.parent.postMessage({ __qwMiniApp: 1, appId: APP_ID, method: "toast", params: { message: String(msg || "") } }, "*");
    }
  };
  function _reportErr(msg) {
    try {
      window.parent.postMessage({ __qwMiniApp: 1, appId: APP_ID, method: "runtimeError", params: { error: String(msg || "").slice(0, 400) } }, "*");
    } catch (_) {}
  }
  window.addEventListener("error", function(e) {
    _reportErr((e && e.message) ? (e.message + (e.lineno ? " (line " + e.lineno + ")" : "")) : "Script error");
  });
  window.addEventListener("unhandledrejection", function(e) {
    const r = e && e.reason;
    _reportErr("Promise rejected: " + (r && r.message ? r.message : String(r || "unknown")));
  });
})();
` + closeTag;
}

function buildMiniAppSrcDoc(appId, rawHtml) {
  const shim = buildMiniAppSdkShim(appId);
  const src = String(rawHtml || "");
  if (/<head[^>]*>/i.test(src)) {
    return src.replace(/<head([^>]*)>/i, `<head$1>\n${shim}\n`);
  }
  if (/<html[^>]*>/i.test(src)) {
    return src.replace(/<html([^>]*)>/i, `<html$1><head>${shim}</head>`);
  }
  return `<!DOCTYPE html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">${shim}</head><body>${src}</body></html>`;
}

if (!window.__qwMiniAppBridgeBound) {
  window.__qwMiniAppBridgeBound = true;
  window.addEventListener("message", async (ev) => {
    const d = ev && ev.data;
    if (!d || d.__qwMiniApp !== 1 || !d.appId) return;
    const appId = String(d.appId);
    const method = String(d.method || "");
    const params = d.params || {};
    const reply = (ok, result, error) => {
      if (!d.reqId || !ev.source) return;
      try {
        ev.source.postMessage({ __qwMiniAppResp: 1, reqId: d.reqId, ok, result, error }, "*");
      } catch (_) {}
    };
    if (method === "toast") {
      if (params.message) showToast(params.message);
      return;
    }
    if (method === "runtimeError") {
      if (S.topicMiniApps[appId]) {
        S.topicMiniApps[appId].runtimeError = String(params.error || "运行异常");
        render();
      }
      return;
    }
    try {
      if (method === "kv") {
        const resp = await fetch("http://127.0.0.1:18791/miniapps/kv", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ appId, op: params.op || "get_all", key: params.key || "", value: params.value })
        });
        const j = await resp.json();
        reply(!!j.ok, j, j.error || "");
        return;
      }
      if (method === "httpFetch") {
        if (!getTopicScope(appId).network) {
          reply(true, { ok: false, status: 403, error: "当前会话未开放公网联网权限，请在顶栏「开放范围」中开启" }, "");
          return;
        }
        const resp = await fetch("http://127.0.0.1:18791/miniapps/fetch", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(params)
        });
        const j = await resp.json();
        reply(true, j, "");
        return;
      }
      if (method === "askAI") {
        if (!getTopicScope(appId).ai) {
          reply(false, null, "当前会话未开放小程序调用 AI 权限，请在顶栏「开放范围」中开启");
          return;
        }
        const resp = await fetch("http://127.0.0.1:18791/miniapps/ask_ai", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(params)
        });
        const j = await resp.json();
        reply(!!j.ok, j, j.error || "");
        return;
      }
      if (method === "searchVault") {
        if (!getTopicScope(appId).vault) {
          reply(false, null, "当前会话未开放 Obsidian 知识库检索权限，请在顶栏「开放范围」中开启");
          return;
        }
        const q = encodeURIComponent(String(params.query || ""));
        const lim = Number(params.limit || 20);
        const resp = await fetch(`http://127.0.0.1:18791/vault/search?q=${q}&limit=${lim}`, { cache: "no-store" });
        const j = await resp.json();
        reply(!!j.ok, j, j.error || "");
        return;
      }
      reply(false, null, "unknown method: " + method);
    } catch (err) {
      reply(false, null, err && err.message ? err.message : String(err));
    }
  });
}

async function openMiniAppSourceModal(topicId) {
  let mData = S.topicMiniApps[topicId];
  if (!mData || !mData.exists || !mData.html) {
    try {
      const r = await fetch(`http://127.0.0.1:18791/miniapps/get?appId=${encodeURIComponent(topicId)}&_t=${Date.now()}`, { cache: "no-store" });
      const d = await r.json();
      if (d && d.ok && d.exists) {
        mData = { ...d, loading: false, loaded: true, runtimeError: "" };
        S.topicMiniApps[topicId] = mData;
      }
    } catch (_) {}
  }
  if (!mData || !mData.exists) {
    showToast("当前会话尚未挂载小程序");
    return;
  }
  const existing = document.getElementById("miniapp-src-modal");
  if (existing) existing.remove();
  const srcText = String(mData.html || "");
  const lineCnt = srcText ? srcText.split(/\r?\n/).length : 0;
  const ta = el("textarea", { className: "miniapp-src-textarea", spellcheck: "false" });
  ta.value = srcText;
  const overlay = el("div", {
    id: "miniapp-src-modal",
    className: "miniapp-modal-overlay",
    onClick: (e) => { if (e.target === overlay) overlay.remove(); }
  }, [
    el("div", { className: "miniapp-modal-card", style: { width: "min(860px, 92vw)" } }, [
      el("div", { className: "miniapp-modal-head" }, [
        el("div", { style: { fontWeight: "700", fontSize: "14px" }, text: `小程序源码 · ${mData.title || topicId} (v${mData.version || 1} · ${lineCnt} 行)` }),
        el("div", { style: { display: "flex", gap: "6px" } }, [
          el("button", {
            className: "btn btn-xs btn-soft",
            text: "复制源码",
            onClick: () => {
              navigator.clipboard && navigator.clipboard.writeText(ta.value).then(
                () => showToast("已复制完整源码"),
                () => showToast("复制失败，请手动全选复制")
              );
            }
          }),
          el("button", { className: "btn btn-xs", text: "✕ 关闭", onClick: () => overlay.remove() })
        ])
      ]),
      el("div", { className: "miniapp-modal-body", style: { display: "flex", flexDirection: "column", gap: "8px" } }, [
        el("div", { style: { fontSize: "11.5px", color: "var(--fg-muted)" }, text: `本地路径：${mData.path || "99_系统与模板/小程序/" + topicId + "/index.html"}（支持直接编辑后保存热重载）` }),
        ta
      ]),
      el("div", { className: "modal-foot", style: { display: "flex", justifyContent: "flex-end", gap: "8px", padding: "10px 14px", borderTop: "1px solid var(--border)" } }, [
        el("button", { className: "btn btn-sm", text: "取消", onClick: () => overlay.remove() }),
        el("button", {
          className: "btn btn-sm btn-primary",
          text: "保存并热重载",
          onClick: async () => {
            try {
              const resp = await fetch("http://127.0.0.1:18791/miniapps/save", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ appId: topicId, html: ta.value, title: mData.title, icon: mData.icon })
              });
              const j = await resp.json();
              if (j && j.ok) {
                S.topicMiniApps[topicId] = { ...j, loading: false, loaded: true, runtimeError: "" };
                UI.miniAppReloadNonce[topicId] = (UI.miniAppReloadNonce[topicId] || 0) + 1;
                overlay.remove();
                showToast(`已保存并热重载「${j.title}」(v${j.version})`);
                render();
              } else {
                showToast(`保存失败：${(j && j.error) || "未知错误"}`);
              }
            } catch (err) {
              showToast(`保存失败：${err.message || err}`);
            }
          }
        })
      ])
    ])
  ]);
  document.body.appendChild(overlay);
}

function buildMiniAppSharePackage(topicId, mData) {
  const sc = getTopicScope(topicId);
  return {
    format: "qw-miniapp-v1",
    title: mData.title || "自定义小程序",
    icon: mData.icon || "",
    desc: mData.desc || "",
    version: mData.version || 1,
    exportedAt: new Date().toISOString(),
    recommendedScope: {
      todos: false,
      briefing: false,
      chat: false,
      vault: !!sc.vault,
      network: !!sc.network,
      ai: !!sc.ai
    },
    html: String(mData.html || "")
  };
}

function openMiniAppShareModal(topicId) {
  const mData = S.topicMiniApps[topicId];
  if (!mData || !mData.exists) {
    showToast("当前会话尚未挂载小程序");
    return;
  }
  const existing = document.getElementById("miniapp-share-modal");
  if (existing) existing.remove();

  const pkg = buildMiniAppSharePackage(topicId, mData);
  const pkgJson = JSON.stringify(pkg, null, 2);
  const safeBase = String(mData.title || "miniapp").replace(/[^\w\u4e00-\u9fff-]+/g, "_") || "miniapp";

  const overlay = el("div", {
    id: "miniapp-share-modal",
    className: "miniapp-modal-overlay",
    onClick: (e) => { if (e.target === overlay) overlay.remove(); }
  }, [
    el("div", { className: "miniapp-modal-card", style: { width: "min(560px, 92vw)" } }, [
      el("div", { className: "miniapp-modal-head" }, [
        el("div", { style: { fontWeight: "700", fontSize: "14px" }, text: `分享与导出 · ${mData.title || "小程序"}` }),
        el("button", { className: "btn btn-xs", text: "✕ 关闭", onClick: () => overlay.remove() })
      ]),
      el("div", { className: "miniapp-modal-body", style: { display: "flex", flexDirection: "column", gap: "10px" } }, [
        el("div", { style: { fontSize: "12px", color: "var(--fg-muted)", lineHeight: "1.55", padding: "8px 10px", borderRadius: "8px", background: "var(--bg-subtle)" }, text: "隐私保护：分享包仅包含小程序源码、图标、名称与建议权限，绝不包含你的个人数据（data.json）、API Key、待办或聊天记录。" }),
        el("button", {
          className: "miniapp-starter-card",
          style: { width: "100%" },
          onClick: async () => {
            try {
              const resp = await fetch("http://127.0.0.1:18791/export_doc", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ title: `${safeBase}.qwapp.json`, filename: `${safeBase}.qwapp.json`, content: pkgJson, reveal: true })
              });
              const j = await resp.json();
              if (j && j.ok) { showToast(`已导出分享包：${j.filename}`); overlay.remove(); }
              else if (!(j && j.cancelled)) showToast(`导出失败：${(j && j.error) || ""}`);
            } catch (err) { showToast(`导出失败：${err.message || err}`); }
          }
        }, [
          el("div", { style: { fontSize: "13px", fontWeight: "700" }, text: "导出工作台分享包（.qwapp.json）" }),
          el("div", { style: { fontSize: "11.5px", color: "var(--fg-muted)" }, text: "直接发到微信/QQ 群，朋友在工作台点「导入」即可一键安装运行。" })
        ]),
        el("button", {
          className: "miniapp-starter-card",
          style: { width: "100%" },
          onClick: () => {
            if (navigator.clipboard) {
              navigator.clipboard.writeText(pkgJson).then(
                () => { showToast("已复制小程序分享包 JSON，发给朋友粘贴即可导入"); overlay.remove(); },
                () => showToast("复制失败，请尝试导出 .qwapp.json 文件")
              );
            }
          }
        }, [
          el("div", { style: { fontSize: "13px", fontWeight: "700" }, text: "复制分享代码（剪贴板直传）" }),
          el("div", { style: { fontSize: "11.5px", color: "var(--fg-muted)" }, text: "一键复制完整分享包，朋友点「导入」粘贴即可运行。" })
        ]),
        el("button", {
          className: "miniapp-starter-card",
          style: { width: "100%" },
          onClick: async () => {
            try {
              const resp = await fetch("http://127.0.0.1:18791/export_doc", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ title: `${safeBase}.html`, filename: `${safeBase}.html`, content: String(mData.html || ""), reveal: true })
              });
              const j = await resp.json();
              if (j && j.ok) { showToast(`已导出独立网页：${j.filename}`); overlay.remove(); }
              else if (!(j && j.cancelled)) showToast(`导出失败：${(j && j.error) || ""}`);
            } catch (err) { showToast(`导出失败：${err.message || err}`); }
          }
        }, [
          el("div", { style: { fontSize: "13px", fontWeight: "700" }, text: "导出独立 HTML 网页（.html）" }),
          el("div", { style: { fontSize: "11.5px", color: "var(--fg-muted)" }, text: "纯前端小程序可直接用任意浏览器打开，也支持被工作台导入。" })
        ])
      ])
    ])
  ]);
  document.body.appendChild(overlay);
}

function parseImportedMiniAppText(rawText, fallbackName = "") {
  const s = String(rawText || "").trim();
  if (!s) return null;
  if (s.startsWith("{")) {
    try {
      const obj = JSON.parse(s);
      if (obj && typeof obj === "object" && typeof obj.html === "string" && obj.html.trim().length >= 20) {
        return {
          title: String(obj.title || fallbackName || "导入的小程序").trim(),
          icon: String(obj.icon || "").trim(),
          desc: String(obj.desc || "").trim(),
          scope: (obj.recommendedScope && typeof obj.recommendedScope === "object") ? obj.recommendedScope : null,
          html: obj.html.trim()
        };
      }
    } catch (_) {}
  }
  if (s.includes("<") && s.includes(">") && s.length >= 30) {
    const mTitle = s.match(/<title[^>]*>(.*?)<\/title>/i);
    const t = mTitle ? mTitle[1].replace(/<[^>]+>/g, "").trim() : "";
    return {
      title: t || fallbackName.replace(/\.(html?|qwapp\.json|json)$/i, "") || "导入的网页小程序",
      icon: "svg:globe",
      desc: "从外部 HTML 导入",
      scope: null,
      html: s
    };
  }
  return null;
}

function openMiniAppImportModal() {
  const existing = document.getElementById("miniapp-import-modal");
  if (existing) existing.remove();

  let parsedApp = null;
  let loadedFileName = "";
  const ta = el("textarea", {
    className: "miniapp-src-textarea",
    style: { minHeight: "170px" },
    placeholder: "粘贴朋友分享的 .qwapp.json 内容或完整 HTML 源码，或点击上方「选择文件」直接导入..."
  });
  const previewBox = el("div", { style: { fontSize: "12px", color: "var(--fg-muted)" }, text: "尚未检测到有效的小程序内容。" });
  const importBtn = el("button", { className: "btn btn-sm btn-primary", text: "导入并挂载运行", disabled: true });

  const refreshPreview = () => {
    parsedApp = parseImportedMiniAppText(ta.value, loadedFileName);
    if (parsedApp) {
      importBtn.disabled = false;
      const sc = parsedApp.scope || { network: true, ai: true, vault: false };
      const perms = [
        sc.network ? "公网联网" : "离线运行",
        sc.ai ? "调用AI" : null,
        sc.vault ? "知识库检索" : null
      ].filter(Boolean).join(" · ");
      previewBox.innerHTML = "";
      previewBox.appendChild(el("div", { style: { padding: "9px 11px", borderRadius: "9px", border: "1px solid var(--accent)", background: "var(--accent-soft)" } }, [
        el("div", { style: { fontWeight: "700", fontSize: "13px", color: "var(--fg)" }, text: `${parsedApp.title}` }),
        parsedApp.desc ? el("div", { style: { fontSize: "11.5px", color: "var(--fg-muted)", marginTop: "2px" }, text: parsedApp.desc }) : null,
        el("div", { style: { fontSize: "11px", color: "var(--fg-muted)", marginTop: "4px" }, text: `源码长度：${parsedApp.html.length} 字符 · 沙箱权限：${perms}（默认纯净模式，不读取待办与聊天）` })
      ]));
    } else {
      importBtn.disabled = true;
      previewBox.textContent = ta.value.trim() ? "未识别为有效的 .qwapp.json 分享包或 HTML 源码，请检查内容是否完整。" : "尚未检测到有效的小程序内容。";
    }
  };

  ta.addEventListener("input", refreshPreview);

  const fileInput = el("input", {
    type: "file",
    accept: ".json,.qwapp,.html,.htm,text/html,application/json",
    style: { display: "none" },
    onChange: (e) => {
      const f = e.target.files && e.target.files[0];
      if (!f) return;
      loadedFileName = f.name || "";
      const reader = new FileReader();
      reader.onload = () => {
        ta.value = String(reader.result || "");
        refreshPreview();
      };
      reader.readAsText(f, "utf-8");
    }
  });

  importBtn.addEventListener("click", async () => {
    if (!parsedApp) return;
    importBtn.disabled = true;
    try {
      const newId = "topic_" + Date.now();
      const resp = await fetch("http://127.0.0.1:18791/miniapps/save", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          appId: newId,
          html: parsedApp.html,
          title: parsedApp.title,
          icon: parsedApp.icon,
          desc: parsedApp.desc
        })
      });
      const j = await resp.json();
      if (!j || !j.ok) {
        showToast(`导入失败：${(j && j.error) || "保存失败"}`);
        importBtn.disabled = false;
        return;
      }
      S.topicsMeta.unshift({ id: newId, title: `${parsedApp.title}`, updated: new Date().toTimeString().slice(0, 5) });
      S.chatThreads[newId] = [{
        id: "imp_" + Date.now(),
        role: "assistant",
        text: `已成功导入小程序「${parsedApp.title}」并挂载到左侧主面板运行！你可以直接使用，或在右侧继续对话让我帮你二次改造。`,
        time: new Date().toTimeString().slice(0, 5),
        cards: [{ type: "miniapp_updated", topicId: newId, title: j.title, icon: j.icon, version: j.version, miniapp: j }]
      }];
      S.topicMiniApps[newId] = { ...j, loading: false, loaded: true, runtimeError: "" };
      setTopicScope(newId, {
        todos: false,
        briefing: false,
        chat: false,
        vault: !!(parsedApp.scope && parsedApp.scope.vault),
        network: parsedApp.scope ? !!parsedApp.scope.network : true,
        ai: parsedApp.scope ? !!parsedApp.scope.ai : true
      });
      UI.module = "assistant";
      UI.activeTopic = newId;
      UI.topicWidgetViewMode[newId] = "split";
      UI.topicWidgetOpen[newId] = true;
      UI.topicWidgetSwapped[newId] = true;
      persistThreads();
      overlay.remove();
      showToast(`已导入并启动「${j.title}」`);
      render();
    } catch (err) {
      showToast(`导入失败：${err.message || err}`);
      importBtn.disabled = false;
    }
  });

  const overlay = el("div", {
    id: "miniapp-import-modal",
    className: "miniapp-modal-overlay",
    onClick: (e) => { if (e.target === overlay) overlay.remove(); }
  }, [
    el("div", { className: "miniapp-modal-card", style: { width: "min(620px, 92vw)" } }, [
      el("div", { className: "miniapp-modal-head" }, [
        el("div", { style: { fontWeight: "700", fontSize: "14px" }, text: "导入他人分享的小程序" }),
        el("button", { className: "btn btn-xs", text: "✕ 关闭", onClick: () => overlay.remove() })
      ]),
      el("div", { className: "miniapp-modal-body", style: { display: "flex", flexDirection: "column", gap: "10px" } }, [
        fileInput,
        el("div", { style: { display: "flex", alignItems: "center", gap: "8px", flexWrap: "wrap" } }, [
          el("button", { className: "btn btn-sm btn-soft", text: "选择本地文件（.qwapp.json / .html）", onClick: () => fileInput.click() }),
          el("span", { style: { fontSize: "11.5px", color: "var(--fg-muted)" }, text: "或直接将分享内容粘贴到下方输入框" })
        ]),
        ta,
        previewBox
      ]),
      el("div", { className: "modal-foot", style: { display: "flex", justifyContent: "flex-end", gap: "8px", padding: "10px 14px", borderTop: "1px solid var(--border)" } }, [
        el("button", { className: "btn btn-sm", text: "取消", onClick: () => overlay.remove() }),
        importBtn
      ])
    ])
  ]);
  document.body.appendChild(overlay);
}

async function doRollbackMiniApp(topicId, targetVer, onDone) {
  try {
    const resp = await fetch("http://127.0.0.1:18791/miniapps/rollback", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ appId: topicId, version: targetVer })
    });
    const j = await resp.json();
    if (j && j.ok) {
      S.topicMiniApps[topicId] = { ...j, loading: false, loaded: true, runtimeError: "" };
      UI.miniAppReloadNonce[topicId] = (UI.miniAppReloadNonce[topicId] || 0) + 1;
      showToast(`已切换到 v${targetVer}（未新增重复版本）`);
      if (onDone) onDone();
      render();
    } else {
      showToast(`回退失败：${(j && j.error) || "未知错误"}`);
    }
  } catch (err) {
    showToast(`回退失败：${err.message || err}`);
  }
}

async function openMiniAppHistoryModal(topicId) {
  const existing = document.getElementById("miniapp-hist-modal");
  if (existing) existing.remove();
  let versions = [];
  let curVer = 1;
  try {
    const resp = await fetch(`http://127.0.0.1:18791/miniapps/history?appId=${encodeURIComponent(topicId)}&_t=${Date.now()}`, { cache: "no-store" });
    const d = await resp.json();
    if (d && d.ok) {
      versions = Array.isArray(d.versions) ? d.versions : [];
      curVer = Number(d.currentVersion || 1);
    }
  } catch (_) {}

  const overlay = el("div", {
    id: "miniapp-hist-modal",
    className: "miniapp-modal-overlay",
    onClick: (e) => { if (e.target === overlay) overlay.remove(); }
  }, [
    el("div", { className: "miniapp-modal-card", style: { width: "min(560px, 92vw)" } }, [
      el("div", { className: "miniapp-modal-head" }, [
        el("div", { style: { fontWeight: "700", fontSize: "14px" }, text: `小程序版本历史（当前 v${curVer}）` }),
        el("button", { className: "btn btn-xs", text: "✕ 关闭", onClick: () => overlay.remove() })
      ]),
      el("div", { className: "miniapp-modal-body", style: { display: "flex", flexDirection: "column", gap: "8px" } },
        versions.length ? versions.map(v =>
          el("div", {
            style: {
              display: "flex", alignItems: "center", justifyContent: "space-between", gap: "10px",
              padding: "10px 12px", borderRadius: "9px",
              border: v.isCurrent ? "1px solid var(--accent)" : "1px solid var(--border)",
              background: v.isCurrent ? "var(--accent-soft)" : "var(--bg-subtle)"
            }
          }, [
            el("div", { style: { minWidth: 0, flex: 1 } }, [
              el("div", { style: { fontSize: "13px", fontWeight: "700", display: "flex", alignItems: "center", gap: "6px" } }, [
                el("span", { text: `v${v.version} · ${v.title || "小程序"}` }),
                v.isCurrent ? el("span", { className: "miniapp-ver-pill", text: "当前运行" }) : null
              ]),
              el("div", { style: { fontSize: "11px", color: "var(--fg-muted)", marginTop: "2px" }, text: `${String(v.updated || "").replace("T", " ").slice(0, 19)} · ${v.lines || 0} 行 · ${fmtBytes(v.size || 0)}` })
            ]),
            v.isCurrent
              ? el("span", { style: { fontSize: "11px", color: "var(--accent)", fontWeight: "600", flexShrink: 0 }, text: "运行中" })
              : el("button", {
                  className: "btn btn-xs btn-primary",
                  text: `切换到 v${v.version}`,
                  onClick: () => doRollbackMiniApp(topicId, v.version, () => overlay.remove())
                })
          ])
        ) : [el("div", { className: "quad-empty", text: "暂无历史版本（每次 AI 迭代或编辑保存源码后会自动留存历史快照，最多保留 20 版）" })]
      )
    ])
  ]);
  document.body.appendChild(overlay);
}

function renderMiniAppRunnerPanel(topicId, mData, isMain) {
  const nonce = UI.miniAppReloadNonce[topicId] || 0;
  const errTxt = mData.runtimeError || "";
  const iframeEl = el("iframe", {
    className: "miniapp-iframe",
    sandbox: "allow-scripts allow-forms allow-downloads allow-modals",
    srcdoc: buildMiniAppSrcDoc(topicId, mData.html || ""),
    "data-ma-key": `${topicId}:${mData.version || 1}:${nonce}`
  });

  return el("div", {
    className: `miniapp-stage${isMain ? "" : " is-side"}`,
    style: isMain ? {} : { width: `${UI.rightPanelWidth}px` }
  }, [
    el("div", { className: "miniapp-toolbar" }, [
      el("div", { className: "miniapp-title-wrap" }, [
        el("span", { style: { display: "inline-flex", color: "var(--fg-2)" } }, [artifactIconNode("miniapp", 15)]),
        el("span", { style: { fontWeight: "700", fontSize: "13px", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }, text: mData.title || "自定义小程序" }),
        el("button", {
          className: "miniapp-ver-pill",
          style: { border: "none", cursor: "pointer" },
          title: "查看版本历史并支持一键回退到任意旧版",
          text: `v${mData.version || 1}`,
          onClick: () => openMiniAppHistoryModal(topicId)
        })
      ]),
      el("div", { style: { display: "flex", alignItems: "center", gap: "5px", flexWrap: "wrap" } }, [
        Number(mData.version || 1) > 1 ? el("button", {
          className: "btn btn-xs btn-soft",
          text: "↩️ 历史回退",
          title: "查看历史版本或一键回退上一版",
          onClick: () => openMiniAppHistoryModal(topicId)
        }) : null,
        el("button", {
          className: "btn btn-xs btn-soft",
          text: "重载",
          title: "重新运行当前小程序",
          onClick: () => {
            S.topicMiniApps[topicId].runtimeError = "";
            UI.miniAppReloadNonce[topicId] = (UI.miniAppReloadNonce[topicId] || 0) + 1;
            render();
          }
        }),
        el("button", {
          className: "btn btn-xs btn-soft",
          text: "源码",
          title: "查看或手动微调小程序 HTML/CSS/JS 源码",
          onClick: () => openMiniAppSourceModal(topicId)
        }),
        el("button", {
          className: "btn btn-xs btn-soft",
          text: "分享/导出",
          title: "导出 .qwapp.json 分享包、复制分享口令或导出独立 HTML 网页",
          onClick: () => openMiniAppShareModal(topicId)
        }),
        el("button", {
          className: "btn btn-xs btn-danger",
          text: "卸载",
          title: "卸载当前话题挂载的小程序",
          onClick: async () => {
            try {
              await fetch("http://127.0.0.1:18791/miniapps/delete", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ appId: topicId })
              });
              S.topicMiniApps[topicId] = { loading: false, loaded: true, exists: false };
              UI.topicWidgetViewMode[topicId] = "chat";
              showToast("已卸载该小程序");
              render();
            } catch (err) {
              showToast(`卸载失败：${err.message || err}`);
            }
          }
        })
      ])
    ]),
    el("div", { className: "miniapp-frame-wrap" }, [iframeEl]),
    errTxt ? el("div", { className: "miniapp-err-bar" }, [
      el("span", { style: { overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }, text: `运行报错：${errTxt}` }),
      el("button", {
        className: "btn btn-xs btn-primary",
        text: "一键让 AI 修复",
        onClick: () => {
          S.topicMiniApps[topicId].runtimeError = "";
          sendTopicMessage(topicId, `刚才运行小程序时触发了报错：「${errTxt}」，请直接定位并输出修复后的完整 miniapp 代码。`);
        }
      })
    ]) : null
  ]);
}

/* ==================== M6: Multi-Artifact Session Collection & Capabilities Hub ==================== */
if (!S.topicArtifacts) S.topicArtifacts = {};
if (!UI.activeArtifactByTopic) UI.activeArtifactByTopic = {};
if (!UI.artifactReloadNonce) UI.artifactReloadNonce = {};

async function ensureTopicArtifactsLoaded(topicId, force = false) {
  if (!topicId || ["today", "briefing", "promises", "todos_copilot"].includes(topicId) || String(topicId).startsWith("copilot::")) return;
  const cur = S.topicArtifacts[topicId];
  if (!force && cur && (cur.loading || cur.loaded)) return;
  S.topicArtifacts[topicId] = { ...(cur || {}), loading: true, loaded: false, items: (cur && cur.items) || [], byId: (cur && cur.byId) || {} };
  try {
    const resp = await fetch(`http://127.0.0.1:18791/artifacts/list?topicId=${encodeURIComponent(topicId)}&_t=${Date.now()}`, { cache: "no-store" });
    const d = await resp.json();
    if (d && d.ok && Array.isArray(d.items)) {
      const prevById = (S.topicArtifacts[topicId] && S.topicArtifacts[topicId].byId) || {};
      S.topicArtifacts[topicId] = { loading: false, loaded: true, items: d.items, byId: prevById };
      if (d.items.length) {
        const activeId = UI.activeArtifactByTopic[topicId] || d.items[0].artifactId;
        UI.activeArtifactByTopic[topicId] = activeId;
        if (!UI.topicWidgetViewMode[topicId]) {
          UI.topicWidgetViewMode[topicId] = "split";
          UI.topicWidgetSwapped[topicId] = true;
        }
        await loadSingleArtifactContent(topicId, activeId, false);
      }
      render();
      return;
    }
  } catch (_) {}
  S.topicArtifacts[topicId] = { ...(S.topicArtifacts[topicId] || {}), loading: false, loaded: true, items: (cur && cur.items) || [], byId: (cur && cur.byId) || {} };
}

async function loadSingleArtifactContent(topicId, artifactId, force = false) {
  if (!topicId || !artifactId) return null;
  if (!S.topicArtifacts[topicId]) S.topicArtifacts[topicId] = { loading: false, loaded: true, items: [], byId: {} };
  const byId = S.topicArtifacts[topicId].byId || (S.topicArtifacts[topicId].byId = {});
  if (!force && byId[artifactId] && typeof byId[artifactId].content === "string") return byId[artifactId];
  try {
    const r = await fetch(`http://127.0.0.1:18791/artifacts/get?topicId=${encodeURIComponent(topicId)}&artifactId=${encodeURIComponent(artifactId)}&_t=${Date.now()}`, { cache: "no-store" });
    const d = await r.json();
    if (d && d.ok && d.exists) {
      byId[artifactId] = d;
      render();
      return d;
    }
  } catch (_) {}
  return null;
}

function handleArtifactUpdatedFromStream(topicId, artObj) {
  if (!topicId || !artObj || !artObj.artifactId) return;
  if (!S.topicArtifacts[topicId]) S.topicArtifacts[topicId] = { loading: false, loaded: true, items: [], byId: {} };
  const store = S.topicArtifacts[topicId];
  store.byId[artObj.artifactId] = artObj;
  const idx = store.items.findIndex(x => x.artifactId === artObj.artifactId);
  const summary = {
    topicId, artifactId: artObj.artifactId, kind: artObj.kind, title: artObj.title,
    icon: artObj.icon, desc: artObj.desc, filename: artObj.filename,
    version: artObj.version, updated: artObj.updated, size: artObj.size, lines: artObj.lines
  };
  if (idx >= 0) store.items[idx] = summary;
  else store.items.unshift(summary);
  UI.activeArtifactByTopic[topicId] = artObj.artifactId;
  UI.artifactReloadNonce[`${topicId}::${artObj.artifactId}`] = (UI.artifactReloadNonce[`${topicId}::${artObj.artifactId}`] || 0) + 1;
  UI.topicWidgetViewMode[topicId] = "split";
  UI.topicWidgetOpen[topicId] = true;
  UI.topicWidgetSwapped[topicId] = true;
}

function openFloatingArtifactModal(artObj, fallbackPath = "") {
  const existing = document.getElementById("floating-artifact-preview-modal");
  if (existing) existing.remove();
  if (!artObj) return;
  const title = artObj.title || artObj.filename || "文档预览";
  const content = String(artObj.content || "");
  const kind = String(artObj.kind || "markdown");
  const absPath = artObj.absPath || artObj.sourcePath || fallbackPath || "";
  const isHtml = kind === "html" || kind === "miniapp";
  const isCode = kind === "code" || kind === "json" || kind === "csv";

  const close = () => {
    const node = document.getElementById("floating-artifact-preview-modal");
    if (node) node.remove();
    document.removeEventListener("keydown", onEsc);
    if (typeof flushDeferredBgRender === "function") flushDeferredBgRender();
  };
  const onEsc = (e) => { if (e.key === "Escape") close(); };
  document.addEventListener("keydown", onEsc);

  let bodyEl = null;
  if (isHtml && content) {
    bodyEl = el("iframe", {
      style: { width: "100%", height: "100%", minHeight: "520px", border: "none", background: "#fff", borderRadius: "8px" },
      sandbox: "allow-scripts allow-forms allow-same-origin",
      srcdoc: content
    });
  } else if (isCode) {
    bodyEl = el("pre", {
      style: { margin: 0, padding: "16px", fontSize: "12.5px", lineHeight: "1.6", whiteSpace: "pre-wrap", wordBreak: "break-word", fontFamily: "ui-monospace, SFMono-Regular, Menlo, monospace", color: "var(--fg)", background: "var(--bg-subtle)", borderRadius: "10px" },
      text: content
    });
  } else {
    bodyEl = (typeof renderMarkdownDoc === "function")
      ? renderMarkdownDoc(content)
      : el("div", { className: "fs-doc-article", style: { whiteSpace: "pre-wrap" }, text: content });
  }

  const overlay = el("div", {
    id: "floating-artifact-preview-modal",
    className: "yx-modal-backdrop",
    style: { zIndex: "26000" },
    onClick: close
  }, [
    el("div", {
      className: "yx-wizard-card",
      style: { width: "min(860px, 88vw)", height: "min(84vh, 760px)", maxHeight: "88vh", display: "flex", flexDirection: "column" },
      onClick: e => e.stopPropagation()
    }, [
      el("div", { className: "yx-wizard-head" }, [
        el("div", { style: { minWidth: 0, flex: 1 } }, [
          el("div", { style: { fontSize: "15px", fontWeight: "700", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }, text: title }),
          absPath ? el("div", { style: { fontSize: "11px", color: "var(--fg-muted)", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap", marginTop: "2px" }, text: absPath }) : null
        ]),
        el("div", { style: { display: "flex", gap: "6px", flexShrink: 0, flexWrap: "wrap" } }, [
          el("button", {
            className: "btn btn-xs btn-soft",
            text: "复制全文",
            onClick: () => {
              if (typeof copyText === "function") copyText(content);
              else if (navigator.clipboard) navigator.clipboard.writeText(content);
              showToast("已复制文档全文");
            }
          }),
          el("button", {
            className: "btn btn-xs btn-soft",
            text: "存 Obsidian",
            onClick: () => {
              post("saveNoteToObsidian", { chatName: title.replace(/\.[^.]+$/, ""), content, source: "文档预览", kind: "topic" });
            }
          }),
          absPath ? el("button", {
            className: "btn btn-xs btn-soft",
            text: "外部打开",
            onClick: () => {
              const p = String(absPath);
              post("openUrl", { url: p.startsWith("file://") ? p : ("file://" + encodeURI(p)) });
            }
          }) : null,
          el("button", { className: "btn btn-xs btn-primary", text: "关闭", onClick: close })
        ])
      ]),
      el("div", {
        className: "yx-wizard-body",
        style: { flex: "1", overflowY: "auto", padding: "16px 20px" }
      }, [bodyEl])
    ])
  ]);
  document.body.appendChild(overlay);
}

async function openLocalFileInMainPanel(topicId, fileUrlOrPath, label = "") {
  const tid = topicId || UI.activeTopic || "default_topic";
  const inAssistant = UI.module === "assistant";
  const cleanPath = String(fileUrlOrPath || "").startsWith("file://")
    ? decodeURIComponent(String(fileUrlOrPath).slice(7))
    : String(fileUrlOrPath || "");
  try {
    const resp = await fetch("http://127.0.0.1:18791/artifacts/ingest_local", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ topicId: tid, path: fileUrlOrPath, label })
    });
    const j = await resp.json();
    if (j && j.ok && j.artifactId) {
      if (inAssistant) {
        handleArtifactUpdatedFromStream(tid, j);
        showToast(`已在主面板打开「${j.title}」`);
        render();
        return;
      }
      // 在微信/QQ/四象限/主线等主面板已被占用的模块中，直接弹出浮层文档阅读器，不打断当前上下文！
      const fullArt = (typeof j.content === "string" && j.content.length)
        ? j
        : (await loadSingleArtifactContent(tid, j.artifactId, true) || j);
      openFloatingArtifactModal({ ...j, ...fullArt, absPath: j.absPath || cleanPath }, cleanPath);
      return;
    }
    if (j && j.absPath) {
      post("openUrl", { url: "file://" + encodeURI(j.absPath) });
      return;
    }
    showToast(`打开失败：${(j && j.error) || "无法读取该文件"}`);
  } catch (err) {
    showToast(`打开失败：${err.message || err}`);
  }
}

async function openTopicArtifactInMain(topicId, artifactId) {
  if (UI.module !== "assistant") {
    const fullArt = await loadSingleArtifactContent(topicId, artifactId, false);
    if (fullArt) {
      openFloatingArtifactModal(fullArt, fullArt.absPath || "");
      return;
    }
  }
  UI.activeArtifactByTopic[topicId] = artifactId;
  UI.topicWidgetViewMode[topicId] = "split";
  UI.topicWidgetOpen[topicId] = true;
  UI.topicWidgetSwapped[topicId] = true;
  await loadSingleArtifactContent(topicId, artifactId, false);
  render();
}

async function openArtifactHistoryModal(topicId, artifactId) {
  const existing = document.getElementById("miniapp-hist-modal");
  if (existing) existing.remove();
  let versions = [];
  let curVer = 1;
  try {
    const resp = await fetch(`http://127.0.0.1:18791/artifacts/history?topicId=${encodeURIComponent(topicId)}&artifactId=${encodeURIComponent(artifactId)}&_t=${Date.now()}`, { cache: "no-store" });
    const d = await resp.json();
    if (d && d.ok) { versions = d.versions || []; curVer = Number(d.currentVersion || 1); }
  } catch (_) {}

  const overlay = el("div", {
    id: "miniapp-hist-modal",
    className: "miniapp-modal-overlay",
    onClick: (e) => { if (e.target === overlay) overlay.remove(); }
  }, [
    el("div", { className: "miniapp-modal-card", style: { width: "min(560px, 92vw)" } }, [
      el("div", { className: "miniapp-modal-head" }, [
        el("div", { style: { fontWeight: "700", fontSize: "14px" }, text: `产物版本历史（当前 v${curVer}）` }),
        el("button", { className: "btn btn-xs", text: "✕ 关闭", onClick: () => overlay.remove() })
      ]),
      el("div", { className: "miniapp-modal-body", style: { display: "flex", flexDirection: "column", gap: "8px" } },
        versions.length ? versions.map(v =>
          el("div", {
            style: {
              display: "flex", alignItems: "center", justifyContent: "space-between", gap: "10px",
              padding: "10px 12px", borderRadius: "9px",
              border: v.isCurrent ? "1px solid var(--accent)" : "1px solid var(--border)",
              background: v.isCurrent ? "var(--accent-soft)" : "var(--bg-subtle)"
            }
          }, [
            el("div", { style: { minWidth: 0, flex: 1 } }, [
              el("div", { style: { fontSize: "13px", fontWeight: "700", display: "flex", alignItems: "center", gap: "6px" } }, [
                el("span", { text: `v${v.version} · ${v.title || artifactId}` }),
                v.isCurrent ? el("span", { className: "miniapp-ver-pill", text: "当前" }) : null
              ]),
              el("div", { style: { fontSize: "11px", color: "var(--fg-muted)", marginTop: "2px" }, text: `${String(v.updated || "").replace("T", " ").slice(0, 19)} · ${v.lines || 0} 行 · ${fmtBytes(v.size || 0)}` })
            ]),
            v.isCurrent
              ? el("span", { style: { fontSize: "11px", color: "var(--accent)", fontWeight: "600", flexShrink: 0 }, text: "展示中" })
              : el("button", {
                  className: "btn btn-xs btn-primary",
                  text: `切换到 v${v.version}`,
                  onClick: async () => {
                    try {
                      const r = await fetch("http://127.0.0.1:18791/artifacts/switch", {
                        method: "POST",
                        headers: { "Content-Type": "application/json" },
                        body: JSON.stringify({ topicId, artifactId, version: v.version })
                      });
                      const j = await r.json();
                      if (j && j.ok) {
                        handleArtifactUpdatedFromStream(topicId, j);
                        overlay.remove();
                        showToast(`已切换到 v${v.version}`);
                        render();
                      }
                    } catch (err) { showToast(`切换失败：${err.message || err}`); }
                  }
                })
          ])
        ) : [el("div", { className: "quad-empty", text: "暂无更多历史版本" })]
      )
    ])
  ]);
  document.body.appendChild(overlay);
}

async function openArtifactSourceModal(topicId, artifactId) {
  const art = await loadSingleArtifactContent(topicId, artifactId, true);
  if (!art) { showToast("未能读取产物源码"); return; }
  const existing = document.getElementById("miniapp-src-modal");
  if (existing) existing.remove();
  const srcText = String(art.content || "");
  const ta = el("textarea", { className: "miniapp-src-textarea", spellcheck: "false" });
  ta.value = srcText;
  const overlay = el("div", {
    id: "miniapp-src-modal",
    className: "miniapp-modal-overlay",
    onClick: (e) => { if (e.target === overlay) overlay.remove(); }
  }, [
    el("div", { className: "miniapp-modal-card", style: { width: "min(860px, 92vw)" } }, [
      el("div", { className: "miniapp-modal-head" }, [
        el("div", { style: { fontWeight: "700", fontSize: "14px" }, text: `产物源码 · ${art.title} (v${art.version} · ${srcText.split(/\r?\n/).length} 行)` }),
        el("div", { style: { display: "flex", gap: "6px" } }, [
          el("button", { className: "btn btn-xs btn-soft", text: "复制", onClick: () => navigator.clipboard && navigator.clipboard.writeText(ta.value).then(() => showToast("已复制")) }),
          el("button", { className: "btn btn-xs", text: "✕ 关闭", onClick: () => overlay.remove() })
        ])
      ]),
      el("div", { className: "miniapp-modal-body", style: { display: "flex", flexDirection: "column", gap: "8px" } }, [
        el("div", { style: { fontSize: "11.5px", color: "var(--fg-muted)" }, text: `文件：${art.path || art.filename}` }),
        ta
      ]),
      el("div", { className: "modal-foot", style: { display: "flex", justifyContent: "flex-end", gap: "8px", padding: "10px 14px", borderTop: "1px solid var(--border)" } }, [
        el("button", { className: "btn btn-sm", text: "取消", onClick: () => overlay.remove() }),
        el("button", {
          className: "btn btn-sm btn-primary",
          text: "保存为新版本并刷新",
          onClick: async () => {
            try {
              const r = await fetch("http://127.0.0.1:18791/artifacts/save", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ topicId, artifactId, kind: art.kind, title: art.title, icon: art.icon, filename: art.filename, content: ta.value })
              });
              const j = await r.json();
              if (j && j.ok) {
                handleArtifactUpdatedFromStream(topicId, j);
                overlay.remove();
                showToast(`已保存为 v${j.version}`);
                render();
              }
            } catch (err) { showToast(`保存失败：${err.message || err}`); }
          }
        })
      ])
    ])
  ]);
  document.body.appendChild(overlay);
}

function renderTopicArtifactsPanel(topicId, isMain) {
  const store = S.topicArtifacts[topicId] || { items: [], byId: {} };
  const items = store.items || [];
  if (!items.length) return null;
  const activeId = (UI.activeArtifactByTopic[topicId] && items.some(x => x.artifactId === UI.activeArtifactByTopic[topicId]))
    ? UI.activeArtifactByTopic[topicId]
    : items[0].artifactId;
  const activeMeta = items.find(x => x.artifactId === activeId) || items[0];
  const fullArt = (store.byId && store.byId[activeId]) || null;
  if (!fullArt) loadSingleArtifactContent(topicId, activeId, false);

  const kind = String((fullArt && fullArt.kind) || activeMeta.kind || "markdown");
  const isHtmlPreview = (kind === "miniapp" || kind === "html_doc" || kind === "slides");
  const nonceKey = `${topicId}::${activeId}`;
  const nonce = UI.artifactReloadNonce[nonceKey] || 0;

  let bodyNode;
  if (!fullArt) {
    bodyNode = el("div", { className: "quad-empty", style: { padding: "40px" }, text: "正在加载产物预览…" });
  } else if (isHtmlPreview) {
    bodyNode = el("div", { className: "miniapp-frame-wrap" }, [
      el("iframe", {
        className: "miniapp-iframe",
        sandbox: "allow-scripts allow-forms allow-downloads allow-modals",
        srcdoc: buildMiniAppSrcDoc(topicId, fullArt.content || ""),
        "data-art-key": `${nonceKey}:${fullArt.version || 1}:${nonce}`
      })
    ]);
  } else if (kind === "markdown") {
    bodyNode = el("div", { className: "artifact-md-stage" }, [renderMarkdownDoc(fullArt.content || "")]);
  } else {
    bodyNode = el("pre", { className: "artifact-code-stage", text: fullArt.content || "" });
  }

  return el("div", {
    className: `miniapp-stage${isMain ? "" : " is-side"}`,
    style: isMain ? {} : { width: `${UI.rightPanelWidth}px` }
  }, [
    // Multi-Artifact Switcher Tabs Bar (switch freely between ALL artifacts in this session!)
    items.length > 1 ? el("div", { className: "artifact-tabs-bar" }, [
      el("span", { style: { fontSize: "11px", color: "var(--fg-muted)", fontWeight: "700", flexShrink: 0, marginRight: "2px" }, text: `产物(${items.length}):` }),
      ...items.map(it =>
        el("button", {
          className: `artifact-tab-pill${it.artifactId === activeId ? " active" : ""}`,
          text: `${it.title} v${it.version || 1}`,
          onClick: () => openTopicArtifactInMain(topicId, it.artifactId)
        })
      )
    ]) : null,
    el("div", { className: "miniapp-toolbar" }, [
      el("div", { className: "miniapp-title-wrap" }, [
        el("span", { style: { display: "inline-flex", color: "var(--fg-2)" } }, [artifactIconNode(activeMeta.kind, 15)]),
        el("span", { style: { fontWeight: "700", fontSize: "13px", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }, text: activeMeta.title || activeId }),
        el("button", {
          className: "miniapp-ver-pill",
          style: { border: "none", cursor: "pointer" },
          title: "查看版本历史并自由切换版本",
          text: `v${activeMeta.version || 1}`,
          onClick: () => openArtifactHistoryModal(topicId, activeId)
        })
      ]),
      el("div", { style: { display: "flex", alignItems: "center", gap: "5px", flexWrap: "wrap" } }, [
        isHtmlPreview ? el("button", {
          className: "btn btn-xs btn-soft",
          text: "重载",
          onClick: () => { UI.artifactReloadNonce[nonceKey] = nonce + 1; render(); }
        }) : null,
        el("button", {
          className: "btn btn-xs btn-soft",
          text: "源码",
          onClick: () => openArtifactSourceModal(topicId, activeId)
        }),
        el("button", {
          className: "btn btn-xs btn-soft",
          text: "分享/导出",
          onClick: async () => {
            if (!fullArt) return;
            if (isHtmlPreview) {
              S.topicMiniApps[topicId] = { exists: true, title: fullArt.title, icon: fullArt.icon, desc: fullArt.desc, version: fullArt.version, html: fullArt.content };
              openMiniAppShareModal(topicId);
            } else {
              const resp = await fetch("http://127.0.0.1:18791/export_doc", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ title: fullArt.title, filename: fullArt.filename || `${fullArt.title}.md`, content: fullArt.content || "", reveal: true })
              });
              const j = await resp.json();
              if (j && j.ok) showToast(`已导出：${j.filename}`);
            }
          }
        }),
        el("button", {
          className: "btn btn-xs btn-danger",
          text: "删除",
          title: "删除当前这个产物",
          onClick: async () => {
            await fetch("http://127.0.0.1:18791/artifacts/delete", {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ topicId, artifactId: activeId })
            });
            store.items = store.items.filter(x => x.artifactId !== activeId);
            delete store.byId[activeId];
            if (!store.items.length) UI.topicWidgetViewMode[topicId] = "chat";
            else UI.activeArtifactByTopic[topicId] = store.items[0].artifactId;
            showToast("已删除该产物");
            render();
          }
        }),
        el("button", {
          className: "btn btn-xs",
          text: "✕ 收起预览",
          title: "仅隐藏主面板预览切回纯对话（不删除任何产物，随时可从顶栏重新打开）",
          onClick: () => setTopicWidgetViewMode(topicId, "chat")
        })
      ])
    ]),
    bodyNode
  ]);
}

async function openCapabilitiesHubModal() {
  const existing = document.getElementById("capabilities-hub-modal");
  if (existing) existing.remove();
  let data = { artifacts: [], tools: [] };
  try {
    const r = await fetch(`http://127.0.0.1:18791/capabilities/overview?_t=${Date.now()}`, { cache: "no-store" });
    const j = await r.json();
    if (j && j.ok) data = j;
  } catch (_) {}

  const arts = data.artifacts || [];
  const tools = data.tools || [];
  const overlay = el("div", {
    id: "capabilities-hub-modal",
    className: "miniapp-modal-overlay",
    onClick: (e) => { if (e.target === overlay) overlay.remove(); }
  }, [
    el("div", { className: "miniapp-modal-card", style: { width: "min(720px, 92vw)" } }, [
      el("div", { className: "miniapp-modal-head" }, [
        el("div", { style: { fontWeight: "700", fontSize: "14px" }, text: `能力与产物中心（${arts.length} 个本地产物 · ${tools.length} 项 Agent 工具）` }),
        el("div", { style: { display: "flex", gap: "6px" } }, [
          el("button", { className: "btn btn-xs btn-primary", text: "导入小程序", onClick: () => { overlay.remove(); openMiniAppImportModal(); } }),
          el("button", { className: "btn btn-xs", text: "✕ 关闭", onClick: () => overlay.remove() })
        ])
      ]),
      el("div", { className: "miniapp-modal-body", style: { display: "flex", flexDirection: "column", gap: "14px" } }, [
        el("div", {}, [
          el("div", { style: { fontSize: "12px", fontWeight: "700", color: "var(--fg-muted)", marginBottom: "6px" }, text: "本机全部会话产物（点击直接跳转打开预览）" }),
          arts.length ? el("div", { style: { display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(200px, 1fr))", gap: "8px" } }, arts.map(a =>
            el("button", {
              className: "miniapp-starter-card",
              onClick: () => {
                overlay.remove();
                UI.module = "assistant";
                UI.activeTopic = a.topicId;
                openTopicArtifactInMain(a.topicId, a.artifactId);
              }
            }, [
              el("div", { style: { fontSize: "12.5px", fontWeight: "700" }, text: `${a.title}` }),
              el("div", { style: { fontSize: "11px", color: "var(--fg-muted)" }, text: `${a.kind} · v${a.version || 1} · ${String(a.updated || "").slice(0, 10)}` })
            ])
          )) : el("div", { className: "quad-empty", text: "暂未产出任何小程序或文档产物" })
        ]),
        el("div", {}, [
          el("div", { style: { fontSize: "12px", fontWeight: "700", color: "var(--fg-muted)", marginBottom: "6px" }, text: "本地 Agent 通用工具能力（受各会话「开放范围」管控）" }),
          el("div", { style: { display: "flex", flexDirection: "column", gap: "6px" } }, tools.map(tl =>
            el("div", { style: { display: "flex", alignItems: "center", justifyContent: "space-between", padding: "8px 10px", borderRadius: "8px", border: "1px solid var(--border)", background: "var(--bg-subtle)" } }, [
              el("div", {}, [
                el("div", { style: { fontSize: "12.5px", fontWeight: "700" }, text: `${tl.name}` }),
                el("div", { style: { fontSize: "11px", color: "var(--fg-muted)" }, text: tl.desc })
              ]),
              el("span", { className: "miniapp-ver-pill", text: tl.scope === "confirm" ? "需人工确认" : (tl.scope === "always" ? "常驻可用" : `范围:${tl.scope}`) })
            ])
          ))
        ])
      ])
    ])
  ]);
  document.body.appendChild(overlay);
}
