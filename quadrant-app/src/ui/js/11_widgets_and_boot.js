/* ==================== Milestone 3: Briefing Planner & Live Extension Widgets ==================== */

async function loadBriefingConfigFromServer() {
  try {
    const resp = await fetch("http://127.0.0.1:18791/briefing_config");
    const data = await resp.json();
    if (data && data.ok) {
      S.briefingConfig = data.config || null;
      S.briefingPresetDomains = Array.isArray(data.presetDomains) ? data.presetDomains : [];
      if (UI.briefingConfigModal && !UI.isComposing) render();
    }
  } catch (_) {}
}

async function saveBriefingConfigPatch(patch, toastMsg = "") {
  try {
    const resp = await fetch("http://127.0.0.1:18791/briefing_config", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(patch)
    });
    const data = await resp.json();
    if (data && data.ok && data.config) {
      S.briefingConfig = data.config;
      if (Array.isArray(data.presetDomains)) S.briefingPresetDomains = data.presetDomains;
      if (toastMsg) showToast(toastMsg);
      render();
    }
  } catch (ex) {
    showToast("保存简报规划失败：" + (ex && ex.message ? ex.message : ex));
  }
}

async function refreshBriefingStateFromServer(snapId = "") {
  try {
    const qs = snapId ? `?snap_id=${encodeURIComponent(snapId)}` : "";
    const resp = await fetch(`http://127.0.0.1:18791/briefing/state${qs}`);
    const data = await resp.json();
    if (data && data.ok) {
      if (data.digest) S.briefingDigest = data.digest;
      if (data.latestId && data.latestMd) {
        S.briefing.id = data.latestId;
        S.briefing.md = data.latestMd;
        S.briefingCache[data.latestId] = data.latestMd;
      }
      if (data.targetId && data.targetMd) {
        S.briefingCache[data.targetId] = data.targetMd;
        if (snapId) UI.selectedBrfId = data.targetId;
      }
      if (!UI.isComposing) render();
    }
  } catch (_) {}
}

function triggerBriefingTask(period = "daily") {
  const chosen = getSessionModelEntry("briefing");
  const isW = period === "weekly";
  showToast(`已将「${isW ? "每周双端深度周报" : "每日双端简报"}」推入后台队列，按你的信源规划与偏好提炼中...`);
  enqueueTaskItems([{
    kind: "briefing",
    period: isW ? "weekly" : "daily",
    engine: chosen.engine || "",
    model: chosen.model || ""
  }], "manual", false);
}

function openBriefingConfigModal() {
  UI.briefingConfigModal = { tab: "prefs", srcSearch: "", srcPlat: "all" };
  loadBriefingConfigFromServer();
  if (!S.taskCenter.policy) pollTaskCenterState(false);
  render();
}

function renderBriefingConfigModal() {
  const modal = UI.briefingConfigModal;
  if (!modal) return null;
  const cfg = S.briefingConfig || {
    granularity: "balanced",
    focusDomains: ["AI Agent 与多模型协同", "视频/漫剧与创作工作流", "开源项目与开发工具", "跨境电商与商业变现"],
    customFocusKeywords: "",
    ignoredKeywords: "拼好饭, 红包接龙, 砍一刀, 游戏开黑",
    inheritSyncRules: true,
    tier2Mode: "selected",
    coreSources: [],
    excludedSources: [],
    dailyAutoEnabled: false,
    dailyAutoTime: "21:30",
    weeklyAutoEnabled: false,
    weeklyAutoWeekday: 6,
    weeklyAutoTime: "21:00"
  };
  const presetDoms = (S.briefingPresetDomains && S.briefingPresetDomains.length)
    ? S.briefingPresetDomains
    : ["AI Agent 与多模型协同", "视频/漫剧与创作工作流", "开源项目与开发工具", "跨境电商与商业变现", "行业人脉与项目机会"];

  const tabs = [
    { id: "prefs", label: "个人偏好与深度" },
    { id: "sources", label: `信源分级出处 (核心 ${(cfg.coreSources || []).length})` },
    { id: "schedule", label: "日报/周报定时" }
  ];

  const body = [];
  if (modal.tab === "prefs") {
    const granOpts = [
      { id: "concise", icon: "svg:tasks", title: "极简速览", desc: "3~4 条最高价值结论 + 核心链接，每点 ≤40 字，30 秒扫完" },
      { id: "balanced", icon: "svg:gauge", title: "标准均衡（推荐）", desc: "5~7 条结构化要点 + 踩坑提示 + 完整链接表 + 待办线索" },
      { id: "deep", icon: "svg:search", title: "深度详实", desc: "8~12 个专题复盘，核心信源完整还原方案参数、观点交锋与实测细节" }
    ];
    body.push(
      el("div", { style: { fontSize: "12.5px", fontWeight: "700", marginBottom: "8px" } }, [el("span", { text: "1. 简报摘取颗粒度" })]),
      el("div", { style: { display: "grid", gridTemplateColumns: "repeat(3, 1fr)", gap: "8px", marginBottom: "14px" } }, granOpts.map(g =>
        el("button", {
          className: "w-block-card",
          style: {
            textAlign: "left",
            cursor: "pointer",
            borderColor: cfg.granularity === g.id ? "var(--accent)" : "var(--border)",
            background: cfg.granularity === g.id ? "var(--accent-soft)" : "var(--bg-main)"
          },
          onClick: () => saveBriefingConfigPatch({ granularity: g.id }, `简报摘取深度已设为「${g.title}」`)
        }, [
          el("div", { style: { fontSize: "13px", fontWeight: "700", color: cfg.granularity === g.id ? "var(--accent)" : "var(--fg)" }, text: `${g.title}` }),
          el("div", { style: { fontSize: "11px", color: "var(--fg-muted)", marginTop: "4px", lineHeight: "1.45" }, text: g.desc })
        ])
      )),
      el("div", { style: { fontSize: "12.5px", fontWeight: "700", marginBottom: "8px" } }, [el("span", { text: "2. 我的重点关注领域（命中内容自动提权优先摘录）" })]),
      el("div", { style: { display: "flex", flexWrap: "wrap", gap: "7px", marginBottom: "14px" } }, presetDoms.map(dom => {
        const on = (cfg.focusDomains || []).includes(dom);
        return el("button", {
          className: `brf-domain-chip${on ? " active" : ""}`,
          text: `${on ? "✓ " : "+ "}${dom}`,
          onClick: () => {
            const cur = Array.isArray(cfg.focusDomains) ? cfg.focusDomains.slice() : [];
            const next = on ? cur.filter(x => x !== dom) : [...cur, dom];
            saveBriefingConfigPatch({ focusDomains: next });
          }
        });
      })),
      el("div", { style: { fontSize: "12.5px", fontWeight: "700", marginBottom: "6px" } }, [el("span", { text: "3. 自定义重点关注关键词（逗号分隔，例如：MCP, Blender, 机器人, 独立站）" })]),
      (() => {
        const inp = el("input", {
          className: "field-input",
          style: { width: "100%", marginBottom: "12px", boxSizing: "border-box" },
          placeholder: "输入你近期盯防的技术词、项目名或客户关键词...",
          value: cfg.customFocusKeywords || "",
          onChange: e => saveBriefingConfigPatch({ customFocusKeywords: e.target.value }, "已保存自定义关注词")
        });
        inp.value = cfg.customFocusKeywords || "";
        return inp;
      })(),
      el("div", { style: { fontSize: "12.5px", fontWeight: "700", marginBottom: "6px" } }, [el("span", { text: "4. 主动屏蔽与降噪话题词（逗号分隔，命中水群闲聊直接剔除）" })]),
      (() => {
        const inp2 = el("input", {
          className: "field-input",
          style: { width: "100%", boxSizing: "border-box" },
          placeholder: "例如：拼好饭, 红包接龙, 游戏开黑, 砍一刀...",
          value: cfg.ignoredKeywords || "",
          onChange: e => saveBriefingConfigPatch({ ignoredKeywords: e.target.value }, "已保存降噪屏蔽词")
        });
        inp2.value = cfg.ignoredKeywords || "";
        return inp2;
      })()
    );
  } else if (modal.tab === "sources") {
    const coreArr = Array.isArray(cfg.coreSources) ? cfg.coreSources : [];
    const exclArr = Array.isArray(cfg.excludedSources) ? cfg.excludedSources : [];
    const coreKeys = new Set(coreArr.flatMap(x => [x.key, x.title]).filter(Boolean));
    const exclKeys = new Set(exclArr.flatMap(x => [x.key, x.title]).filter(Boolean));

    const sq = (modal.srcSearch || "").trim().toLowerCase();
    const sessions = (S.wxSessions || []).filter(s => {
      const isQ = String(s.username || "").startsWith("qq_") || /^\[QQ\]/i.test(s.title);
      if (modal.srcPlat === "wechat" && isQ) return false;
      if (modal.srcPlat === "qq" && !isQ) return false;
      if (sq && !String(s.title || s.name || "").toLowerCase().includes(sq)) return false;
      return true;
    });

    const setSourceTier = (sess, tier) => {
      const key = sess.username || sess.title;
      const title = sess.title;
      const isQ = String(sess.username || "").startsWith("qq_") || /^\[QQ\]/i.test(title);
      let nextCore = coreArr.filter(x => x && x.key !== key && x.title !== title);
      let nextExcl = exclArr.filter(x => x && x.key !== key && x.title !== title);
      if (tier === "core") {
        nextCore.unshift({ key, title, platform: isQ ? "qq" : "wechat", chatType: sess.chat_type || "group" });
      } else if (tier === "excl") {
        nextExcl.unshift({ key, title, platform: isQ ? "qq" : "wechat", chatType: sess.chat_type || "group" });
      }
      saveBriefingConfigPatch({ coreSources: nextCore, excludedSources: nextExcl });
    };

    const srcSearchEl = el("input", {
      id: "brf-src-search",
      className: "field-input",
      style: { width: "210px", padding: "4px 9px", fontSize: "12px" },
      placeholder: "搜索微信/QQ群或联系人...",
      value: modal.srcSearch || "",
      onCompositionstart: () => { UI.isComposing = true; },
      onCompositionend: e => { UI.isComposing = false; modal.srcSearch = e.target.value; render(); },
      onInput: e => { modal.srcSearch = e.target.value; if (!UI.isComposing && !e.isComposing) render(); }
    });
    srcSearchEl.value = modal.srcSearch || "";

    body.push(
      el("div", { className: "w-block-card", style: { marginBottom: "10px", display: "flex", flexDirection: "column", gap: "8px" } }, [
        el("div", { style: { display: "flex", alignItems: "center", justifyContent: "space-between" } }, [
          el("span", { style: { fontSize: "12.5px", fontWeight: "700" }, text: "联动「任务进度 -> 黑白名单」（重点优先自动作为核心必读，黑名单自动排除）" }),
          (() => {
            const cb = el("input", { type: "checkbox", onChange: e => saveBriefingConfigPatch({ inheritSyncRules: !!e.target.checked }) });
            cb.checked = cfg.inheritSyncRules !== false;
            return cb;
          })()
        ]),
        el("div", { style: { display: "flex", alignItems: "center", justifyContent: "space-between", gap: "8px" } }, [
          el("span", { style: { fontSize: "12.5px", fontWeight: "700" }, text: "常规群聊（未标星也未排除）的摘取范围：" }),
          el("select", {
            className: "field-input",
            style: { width: "250px", padding: "4px 8px", fontSize: "12px" },
            onChange: e => saveBriefingConfigPatch({ tier2Mode: e.target.value }, "已更新常规群采样策略")
          }, [
            { k: "selected", t: "精选硬核干货与链接（过滤闲聊）" },
            { k: "core_only", t: "仅采集核心必读群 + 私聊（极致聚焦）" }
          ].map(o => {
            const opt = el("option", { value: o.k, text: o.t });
            if ((cfg.tier2Mode || "selected") === o.k) opt.selected = true;
            return opt;
          }))
        ])
      ]),
      el("div", { style: { display: "flex", alignItems: "center", justifyContent: "space-between", marginBottom: "8px", gap: "8px" } }, [
        el("div", { style: { display: "flex", gap: "5px" } }, [
          { k: "all", t: "全部" }, { k: "wechat", t: "微信" }, { k: "qq", t: "QQ" }
        ].map(pf => el("button", {
          className: `btn btn-xs${modal.srcPlat === pf.k ? " btn-primary" : ""}`,
          text: pf.t,
          onClick: () => { modal.srcPlat = pf.k; render(); }
        }))),
        srcSearchEl
      ]),
      el("div", { style: { maxHeight: "290px", overflowY: "auto", border: "1px solid var(--border)", borderRadius: "10px" } },
        sessions.slice(0, 100).map(s => {
          const key = s.username || s.title;
          const isCore = coreKeys.has(key) || coreKeys.has(s.title);
          const isExcl = exclKeys.has(key) || exclKeys.has(s.title);
          const cleanT = String(s.title || "").replace(/^\[QQ\]\s*/, "");
          const isQ = String(s.username || "").startsWith("qq_") || /^\[QQ\]/i.test(s.title);
          return el("div", { className: "tc-cand-row" }, [
            makeWxAvatar(s.title, s.chat_type === "group", true, s.username || ""),
            el("div", { style: { flex: 1, minWidth: 0 } }, [
              el("div", { style: { fontSize: "12.5px", fontWeight: "700", display: "flex", alignItems: "center", gap: "5px" } }, [
                el("span", { className: `tc-pill ${isQ ? "qq" : "wx"}`, text: isQ ? "QQ" : "微信" }),
                el("span", { style: { overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }, text: cleanT })
              ]),
              el("div", { style: { fontSize: "11px", color: "var(--fg-muted)" }, text: `${s.chat_type === "group" ? "群聊" : "私聊"} · 共 ${s.message_count || 0} 条` })
            ]),
            el("div", { style: { display: "flex", gap: "4px", flexShrink: 0 } }, [
              el("button", {
                className: `btn btn-xs${isCore ? " btn-primary" : ""}`,
                text: isCore ? "核心必读" : "设为核心",
                onClick: () => setSourceTier(s, isCore ? "normal" : "core")
              }),
              el("button", {
                className: `btn btn-xs${isExcl ? " btn-danger" : ""}`,
                text: isExcl ? "已排除" : "排除",
                onClick: () => setSourceTier(s, isExcl ? "normal" : "excl")
              })
            ])
          ]);
        })
      )
    );
  } else {
    const weekdays = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"];
    body.push(
      el("div", { className: "tc-policy-row" }, [
        el("div", { className: "tc-policy-info" }, [
          el("div", { className: "tc-policy-title", text: "每日简报定时自动生成" }),
          el("div", { className: "tc-policy-desc", text: "每天到达指定时间后，后台自动先执行一次双端消息增量同步，再按你的信源规划生成今日简报。" })
        ]),
        el("div", { style: { display: "flex", alignItems: "center", gap: "8px" } }, [
          (() => {
            const ti = el("input", {
              type: "time",
              className: "field-input",
              style: { width: "110px", padding: "4px 8px" },
              value: cfg.dailyAutoTime || "21:30",
              onChange: e => saveBriefingConfigPatch({ dailyAutoTime: e.target.value || "21:30" }, `每日简报定时时间已设为 ${e.target.value}`)
            });
            ti.value = cfg.dailyAutoTime || "21:30";
            return ti;
          })(),
          (() => {
            const cb = el("input", {
              type: "checkbox",
              style: { width: "17px", height: "17px" },
              onChange: e => saveBriefingConfigPatch({ dailyAutoEnabled: !!e.target.checked }, e.target.checked ? "已开启每日简报定时生成" : "已关闭每日简报定时生成")
            });
            cb.checked = !!cfg.dailyAutoEnabled;
            return cb;
          })()
        ])
      ]),
      el("div", { className: "tc-policy-row" }, [
        el("div", { className: "tc-policy-info" }, [
          el("div", { className: "tc-policy-title", text: "每周深度周报定时自动生成" }),
          el("div", { className: "tc-policy-desc", text: "每周固定时间自动汇总过去 7 天的核心主线演进、人物高价值观点与完整开源工具表。" })
        ]),
        el("div", { style: { display: "flex", alignItems: "center", gap: "8px" } }, [
          el("select", {
            className: "field-input",
            style: { width: "86px", padding: "4px 8px" },
            onChange: e => saveBriefingConfigPatch({ weeklyAutoWeekday: parseInt(e.target.value, 10) }, "已更新每周周报生成日")
          }, weekdays.map((wd, idx) => {
            const o = el("option", { value: String(idx), text: wd });
            if (Number(cfg.weeklyAutoWeekday ?? 6) === idx) o.selected = true;
            return o;
          })),
          (() => {
            const ti2 = el("input", {
              type: "time",
              className: "field-input",
              style: { width: "110px", padding: "4px 8px" },
              value: cfg.weeklyAutoTime || "21:00",
              onChange: e => saveBriefingConfigPatch({ weeklyAutoTime: e.target.value || "21:00" }, `每周周报定时时间已设为 ${e.target.value}`)
            });
            ti2.value = cfg.weeklyAutoTime || "21:00";
            return ti2;
          })(),
          (() => {
            const cb2 = el("input", {
              type: "checkbox",
              style: { width: "17px", height: "17px" },
              onChange: e => saveBriefingConfigPatch({ weeklyAutoEnabled: !!e.target.checked }, e.target.checked ? "已开启每周周报定时生成" : "已关闭每周周报定时生成")
            });
            cb2.checked = !!cfg.weeklyAutoEnabled;
            return cb2;
          })()
        ])
      ])
    );
  }

  return el("div", {
    className: "props-modal-mask",
    onClick: e => { if (e.target.classList.contains("props-modal-mask")) { UI.briefingConfigModal = null; render(); } }
  }, [
    el("div", { className: "props-modal-card", style: { width: "680px", maxWidth: "94vw" } }, [
      el("div", { className: "props-modal-head" }, [
        el("div", { style: { fontWeight: "800", fontSize: "15px" }, text: "每日 / 每周简报偏好与信源出处规划" }),
        el("button", { className: "btn btn-xs", text: "✕ 关闭", onClick: () => { UI.briefingConfigModal = null; render(); } })
      ]),
      el("div", { style: { display: "flex", gap: "6px", padding: "10px 16px 0 16px", borderBottom: "1px solid var(--border)", paddingBottom: "10px" } },
        tabs.map(tb => el("button", {
          className: `btn btn-sm${modal.tab === tb.id ? " btn-primary" : " btn-soft"}`,
          text: tb.label,
          onClick: () => { modal.tab = tb.id; render(); }
        }))
      ),
      el("div", { className: "props-modal-body", style: { padding: "14px 16px", maxHeight: "68vh", overflowY: "auto" } }, body)
    ])
  ]);
}

/* ==================== Topic Live Extension Widgets & 0600 Secret Vault ==================== */

async function ensureTopicWidgetLoaded(topicId, force = false) {
  if (!topicId || topicId === "today" || topicId === "briefing" || topicId === "promises" || topicId === "todos_copilot") return;
  const cur = S.topicWidgets[topicId];
  if (!force && cur && (cur.loading || cur.loaded)) return;
  S.topicWidgets[topicId] = { ...(cur || {}), loading: true, loaded: true };
  try {
    const resp = await fetch("http://127.0.0.1:18791/widgets/get", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ topicId })
    });
    const data = await resp.json();
    if (data && data.ok) {
      S.topicWidgets[topicId] = { ...data, loading: false, loaded: true, lastRefreshMs: Date.now() };
      if (data.exists && UI.topicWidgetOpen[topicId] === undefined && !UI.topicWidgetViewMode[topicId]) {
        UI.topicWidgetOpen[topicId] = true;
        UI.topicWidgetViewMode[topicId] = "split";
      }
      if (UI.module === "assistant" && UI.activeTopic === topicId && !UI.isComposing) render();
    }
  } catch (_) {
    S.topicWidgets[topicId].loading = false;
  }
}

async function refreshTopicWidget(topicId, actionId = "", silent = false) {
  if (!topicId) return;
  const cur = S.topicWidgets[topicId] || {};
  if (cur.refreshing) return;
  cur.refreshing = true;
  if (!silent && !UI.isComposing) render();
  try {
    const resp = await fetch("http://127.0.0.1:18791/widgets/refresh", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ topicId, actionId })
    });
    const data = await resp.json();
    if (data && data.ok) {
      S.topicWidgets[topicId] = { ...data, loading: false, loaded: true, refreshing: false, lastRefreshMs: Date.now() };
      if (!UI.isComposing) render();
      return;
    }
  } catch (_) {}
  cur.refreshing = false;
  if (!silent && !UI.isComposing) render();
}

async function installTopicWidgetTemplate(topicId, templateId) {
  showToast("正在安装并首次运行扩展状态面板...");
  try {
    const resp = await fetch("http://127.0.0.1:18791/widgets/install_template", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ topicId, templateId })
    });
    const data = await resp.json();
    if (data && data.ok) {
      S.topicWidgets[topicId] = { ...data, loading: false, loaded: true, refreshing: false, lastRefreshMs: Date.now() };
      UI.topicWidgetOpen[topicId] = true;
      UI.topicWidgetViewMode[topicId] = "split";
      showToast(`已启用「${(data.manifest && data.manifest.title) || "扩展面板"}」`);
      render();
    }
  } catch (ex) {
    showToast("面板安装失败：" + (ex && ex.message ? ex.message : ex));
  }
}

async function deleteTopicWidget(topicId) {
  try {
    const resp = await fetch("http://127.0.0.1:18791/widgets/delete", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ topicId })
    });
    const data = await resp.json();
    if (data && data.ok) {
      S.topicWidgets[topicId] = { ...data, loading: false, loaded: true, refreshing: false };
      UI.topicWidgetOpen[topicId] = false;
      UI.topicWidgetViewMode[topicId] = "chat";
      showToast("已卸载当前话题的扩展面板，并切回纯对话视图");
      render();
    }
  } catch (_) {}
}

setInterval(() => {
  if (UI.module !== "assistant") return;
  const tid = UI.activeTopic;
  if (!tid || tid === "today" || tid === "briefing" || tid === "promises" || tid === "todos_copilot") return;
  const w = S.topicWidgets[tid];
  if (!w || !w.exists || w.refreshing) return;
  if (getTopicWidgetViewMode(tid, w) === "chat") return;
  const sec = Number((w.manifest && w.manifest.refreshIntervalSec) || 0);
  if (sec >= 10 && Date.now() - (w.lastRefreshMs || 0) >= sec * 1000) {
    refreshTopicWidget(tid, "", true);
  }
}, 4000);

function openSecretVaultModal(topicId = "", preset = null) {
  const w = (topicId && S.topicWidgets[topicId]) || {};
  UI.secretVaultModal = {
    topicId,
    secrets: Array.isArray(w.secrets) ? w.secrets : [],
    alias: (preset && preset.alias) || "server_ssh",
    label: (preset && preset.label) || "远程服务器 SSH",
    kind: (preset && preset.kind) || "ssh",
    host: "",
    port: "22",
    user: "root",
    keyPath: "~/.ssh/id_ed25519",
    privateKey: "",
    password: "",
    endpoint: "",
    value: ""
  };
  fetch("http://127.0.0.1:18791/widgets/secrets")
    .then(r => r.json())
    .then(d => {
      if (d && d.ok && UI.secretVaultModal) {
        UI.secretVaultModal.secrets = d.secrets || [];
        const match = (d.secrets || []).find(s => s.alias === UI.secretVaultModal.alias);
        if (match) {
          UI.secretVaultModal.label = match.label || match.alias;
          UI.secretVaultModal.kind = match.kind || "ssh";
          UI.secretVaultModal.user = match.user || "root";
          UI.secretVaultModal.port = String(match.port || 22);
          UI.secretVaultModal.keyPath = match.keyPath || "";
          UI.secretVaultModal.endpoint = match.endpoint || "";
        }
        if (!UI.isComposing) render();
      }
    }).catch(() => {});
  render();
}

function renderSecretVaultModal() {
  const m = UI.secretVaultModal;
  if (!m) return null;
  const savedList = Array.isArray(m.secrets) ? m.secrets : [];

  const bindInput = (key, ph, type = "text") => {
    const inp = el("input", {
      type,
      className: "field-input",
      style: { width: "100%", boxSizing: "border-box" },
      placeholder: ph,
      value: m[key] || "",
      onInput: e => { m[key] = e.target.value; }
    });
    inp.value = m[key] || "";
    return inp;
  };

  return el("div", {
    className: "props-modal-mask",
    onClick: e => { if (e.target.classList.contains("props-modal-mask")) { UI.secretVaultModal = null; render(); } }
  }, [
    el("div", { className: "props-modal-card", style: { width: "600px", maxWidth: "94vw" } }, [
      el("div", { className: "props-modal-head" }, [
        el("div", { style: { fontWeight: "800", fontSize: "15px" }, text: "扩展面板凭据保险箱（本机 0600 隔离存储）" }),
        el("button", { className: "btn btn-xs", text: "✕ 关闭", onClick: () => { UI.secretVaultModal = null; render(); } })
      ]),
      el("div", { className: "props-modal-body", style: { padding: "14px 16px", maxHeight: "72vh", overflowY: "auto", display: "flex", flexDirection: "column", gap: "10px" } }, [
        el("div", { style: { fontSize: "12px", color: "var(--fg-2)", background: "var(--accent-soft)", padding: "8px 11px", borderRadius: "8px", lineHeight: "1.5" }, text: "安全承诺：此处保存的 SSH 私钥、密码与 Token 仅加密级权限（chmod 0600）保存在本机 ~/.quadrant_workbench/widget_secrets.json，绝不写入 Obsidian Markdown，也绝不发送给 AI 模型。" }),
        savedList.length ? el("div", { className: "w-block-card" }, [
          el("div", { className: "w-block-title", text: `已保存凭据别名 (${savedList.length}) — 点击可载入编辑` }),
          ...savedList.map(s => el("div", { style: { display: "flex", alignItems: "center", justifyContent: "space-between", padding: "5px 0", borderBottom: "1px solid var(--border)", fontSize: "12px" } }, [
            el("div", { style: { cursor: "pointer" }, onClick: () => {
              m.alias = s.alias; m.label = s.label; m.kind = s.kind; m.user = s.user || ""; m.port = String(s.port || 22); m.keyPath = s.keyPath || ""; m.endpoint = s.endpoint || "";
              render();
            } }, [
              el("strong", { text: `${s.alias}` }),
              el("span", { style: { color: "var(--fg-muted)", marginLeft: "6px" }, text: `${s.label} · ${s.kind === "ssh" ? `${s.user || "root"}@${s.hostMasked || "未设IP"}:${s.port}` : (s.endpoint || "API Token")} ${s.hasPrivateKey ? "· [已存私钥]" : ""} ${s.hasValue ? "· [已存密钥]" : ""}` })
            ]),
            el("button", {
              className: "btn btn-xs btn-danger",
              text: "删除",
              onClick: async () => {
                const r = await fetch("http://127.0.0.1:18791/widgets/secrets/delete", {
                  method: "POST",
                  headers: { "Content-Type": "application/json" },
                  body: JSON.stringify({ alias: s.alias })
                }).then(x => x.json());
                if (r && r.ok) {
                  m.secrets = r.secrets || [];
                  showToast(`已删除凭据 ${s.alias}`);
                  render();
                }
              }
            })
          ]))
        ]) : null,

        el("div", { style: { display: "grid", gridTemplateColumns: "1fr 1fr 130px", gap: "8px" } }, [
          el("div", {}, [el("div", { style: { fontSize: "11.5px", fontWeight: "700", marginBottom: "4px" }, text: "凭据别名（英文/下划线）" }), bindInput("alias", "如 server_ssh")]),
          el("div", {}, [el("div", { style: { fontSize: "11.5px", fontWeight: "700", marginBottom: "4px" }, text: "显示备注" }), bindInput("label", "如 生产服务器")]),
          el("div", {}, [
            el("div", { style: { fontSize: "11.5px", fontWeight: "700", marginBottom: "4px" }, text: "类型" }),
            el("select", {
              className: "field-input",
              style: { width: "100%" },
              onChange: e => { m.kind = e.target.value; render(); }
            }, [
              { k: "ssh", t: "SSH 服务器" },
              { k: "token", t: "API Token" }
            ].map(o => { const opt = el("option", { value: o.k, text: o.t }); if (m.kind === o.k) opt.selected = true; return opt; }))
          ])
        ]),

        ...(m.kind === "ssh" ? [
          el("div", { style: { display: "grid", gridTemplateColumns: "1fr 90px 130px", gap: "8px" } }, [
            el("div", {}, [el("div", { style: { fontSize: "11.5px", fontWeight: "700", marginBottom: "4px" }, text: "服务器 IP / 域名" }), bindInput("host", "如 47.98.x.x")]),
            el("div", {}, [el("div", { style: { fontSize: "11.5px", fontWeight: "700", marginBottom: "4px" }, text: "SSH 端口" }), bindInput("port", "22")]),
            el("div", {}, [el("div", { style: { fontSize: "11.5px", fontWeight: "700", marginBottom: "4px" }, text: "登录用户名" }), bindInput("user", "root")])
          ]),
          el("div", {}, [el("div", { style: { fontSize: "11.5px", fontWeight: "700", marginBottom: "4px" }, text: "方式一：本机 SSH 私钥路径（推荐，免复制）" }), bindInput("keyPath", "~/.ssh/id_ed25519 或 ~/.ssh/id_rsa")]),
          el("div", {}, [
            el("div", { style: { fontSize: "11.5px", fontWeight: "700", marginBottom: "4px" }, text: "方式二：或直接粘贴 PEM 私钥内容（留空则保持原已存私钥不变）" }),
            (() => {
              const ta = el("textarea", {
                className: "field-input",
                rows: "3",
                style: { width: "100%", boxSizing: "border-box", fontFamily: "monospace", fontSize: "11.5px" },
                placeholder: "-----BEGIN OPENSSH PRIVATE KEY----- ...",
                onInput: e => { m.privateKey = e.target.value; }
              });
              ta.value = m.privateKey || "";
              return ta;
            })()
          ])
        ] : [
          el("div", {}, [el("div", { style: { fontSize: "11.5px", fontWeight: "700", marginBottom: "4px" }, text: "接口 Endpoint（选填）" }), bindInput("endpoint", "https://api.example.com")]),
          el("div", {}, [el("div", { style: { fontSize: "11.5px", fontWeight: "700", marginBottom: "4px" }, text: "Token / 密钥内容（留空保持已存值不变）" }), bindInput("value", "输入 Token...", "password")])
        ]),

        el("div", { style: { display: "flex", justifyContent: "flex-end", gap: "8px", marginTop: "6px" } }, [
          el("button", { className: "btn btn-sm", text: "取消", onClick: () => { UI.secretVaultModal = null; render(); } }),
          el("button", {
            className: "btn btn-sm btn-primary",
            text: "安全保存并刷新面板",
            onClick: async () => {
              const resp = await fetch("http://127.0.0.1:18791/widgets/secrets/save", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({
                  alias: m.alias, label: m.label, kind: m.kind,
                  host: m.host, port: parseInt(m.port || "22", 10) || 22, user: m.user,
                  keyPath: m.keyPath, privateKey: m.privateKey, password: m.password,
                  endpoint: m.endpoint, value: m.value
                })
              }).then(r => r.json()).catch(() => null);
              if (resp && resp.ok) {
                const tid = m.topicId;
                UI.secretVaultModal = null;
                showToast(`凭据「${resp.alias}」已以 0600 权限安全保存`);
                if (tid) refreshTopicWidget(tid);
                else render();
              } else {
                showToast("保存失败：" + ((resp && resp.error) || "请检查别名"));
              }
            }
          })
        ])
      ])
    ])
  ]);
}

function renderWidgetSectionNode(sec) {
  if (!sec || typeof sec !== "object") return null;
  const wrapCard = (cardNode, titleTxt, bodySummary) => bindCardLongPressDrag(cardNode, {
    kind: "widget_card",
    label: `面板 · ${titleTxt || "状态卡片"}`,
    source: `自定义拓展面板 · ${titleTxt || sec.type}`,
    text: `${titleTxt ? titleTxt + "\n" : ""}${bodySummary}`
  });
  if (sec.type === "metrics" && Array.isArray(sec.items)) {
    return el("div", { className: "w-metrics-grid" }, sec.items.map(it =>
      bindCardLongPressDrag(el("div", { className: `w-metric-card ${it.tone || "ok"}` }, [
        el("div", { className: "w-metric-lbl", text: it.label || "" }),
        el("div", { className: "w-metric-val", text: String(it.value ?? "—") }),
        it.sub ? el("div", { className: "w-metric-sub", text: it.sub }) : null
      ]), {
        kind: "widget_card",
        label: `指标 · ${it.label || ""}: ${it.value ?? "—"}`,
        source: `自定义拓展面板 · 指标卡`,
        text: `${it.label || "指标"}：${it.value ?? "—"}${it.sub ? ` (${it.sub})` : ""}`
      })
    ));
  }
  if (sec.type === "gauges" && Array.isArray(sec.items)) {
    const gText = sec.items.map(g => `${g.label || ""}: ${g.rightText || `${Number(g.percent || 0)}%`}`).join("\n");
    return wrapCard(el("div", { className: "w-block-card" }, [
      sec.title ? el("div", { className: "w-block-title", text: sec.title }) : null,
      ...sec.items.map(g => {
        const pct = Math.max(0, Math.min(100, Number(g.percent || 0)));
        return el("div", { className: "w-gauge-item" }, [
          el("div", { className: "w-gauge-top" }, [
            el("span", { text: g.label || "" }),
            el("span", { text: g.rightText || `${pct}%` })
          ]),
          el("div", { className: "w-gauge-track" }, [
            el("div", { className: `w-gauge-fill ${g.tone || ""}`, style: { width: `${pct}%` } })
          ])
        ]);
      })
    ]), sec.title || "资源水位", gText);
  }
  if (sec.type === "table") {
    const cols = Array.isArray(sec.columns) ? sec.columns : [];
    const rows = Array.isArray(sec.rows) ? sec.rows : [];
    const tblTxt = [cols.join(" | "), ...rows.slice(0, 15).map(r => (Array.isArray(r) ? r : []).join(" | "))].filter(Boolean).join("\n");
    return wrapCard(el("div", { className: "w-block-card" }, [
      sec.title ? el("div", { className: "w-block-title", text: sec.title }) : null,
      el("div", { style: { overflowX: "auto" } }, [
        el("table", { className: "w-table" }, [
          cols.length ? el("thead", {}, [el("tr", {}, cols.map(c => el("th", { text: String(c) })))]) : null,
          el("tbody", {}, rows.map(r => el("tr", {}, (Array.isArray(r) ? r : []).map(cell => el("td", { text: String(cell ?? "") })))))
        ])
      ])
    ]), sec.title || "数据表", tblTxt);
  }
  if (sec.type === "kv" && Array.isArray(sec.items)) {
    const kvTxt = sec.items.map(kv => `${kv.k || ""}: ${kv.v ?? ""}`).join("\n");
    return wrapCard(el("div", { className: "w-block-card" }, [
      sec.title ? el("div", { className: "w-block-title", text: sec.title }) : null,
      ...sec.items.map(kv => el("div", { style: { display: "flex", justifyContent: "space-between", fontSize: "12px", padding: "4px 0", borderBottom: "1px solid var(--border)" } }, [
        el("span", { style: { color: "var(--fg-muted)" }, text: kv.k || "" }),
        el("span", { style: { fontWeight: "600" }, text: String(kv.v ?? "") })
      ]))
    ]), sec.title || "关键属性", kvTxt);
  }
  if (sec.type === "logs") {
    const txt = sec.text || (Array.isArray(sec.lines) ? sec.lines.join("\n") : "");
    return wrapCard(el("div", { className: "w-block-card" }, [
      sec.title ? el("div", { className: "w-block-title", text: sec.title }) : null,
      el("pre", { className: "w-log-pre", text: txt || "（无输出）" })
    ]), sec.title || "实时日志", txt.slice(0, 1200));
  }
  if (sec.type === "markdown") {
    return wrapCard(el("div", { className: "w-block-card" }, [
      sec.title ? el("div", { className: "w-block-title", text: sec.title }) : null,
      renderMarkdownDoc(sec.content || "")
    ]), sec.title || "自定义卡片", String(sec.content || "").slice(0, 1200));
  }
  return null;
}

function renderTopicExtensionPanel(topicId, wData, isMain) {
  const railStyle = isMain ? {} : { width: `${UI.rightPanelWidth}px` };

  if (wData.loading && !wData.exists) {
    return el("aside", { className: `widget-rail${isMain ? " is-main" : ""}`, style: railStyle }, [
      el("div", { className: "widget-scroll" }, [makeLoadingSpinnerNode("正在加载扩展状态面板...")])
    ]);
  }

  if (!wData.exists) {
    const tpls = (wData.templates && wData.templates.length) ? wData.templates : [
      { id: "server_ssh_monitor", icon: "svg:server", title: "服务器 SSH / 本机状态实时监控", subtitle: "支持 0600 隔离保存 SSH 密钥定时巡检远程服务器，未绑定时展示本机实时负载" },
      { id: "ai_gateway_health", icon: "svg:globe", title: "AI 网关与本地服务连通性探针", subtitle: "实时探测本地流式服务、CC Switch 与 Codex++ 端口毫秒级延迟" },
      { id: "project_sprint_board", icon: "svg:chart", title: "四象限冲刺与双端信息驾驶舱", subtitle: "汇总紧急待办闭环率、人脉群卡规模与历史简报统计" }
    ];
    return el("aside", { className: `widget-rail${isMain ? " is-main" : ""}`, style: railStyle }, [
      el("div", { className: "widget-head" }, [
        el("div", { style: { fontWeight: "800", fontSize: "13.5px" }, text: "可编程扩展状态面板画布" }),
        el("button", { className: "btn btn-xs", text: "隐藏面板 ✕", onClick: () => setTopicWidgetViewMode(topicId, "chat") })
      ]),
      el("div", { className: "widget-scroll" }, [
        el("div", { className: "w-block-card", style: { background: "var(--accent-soft)", borderColor: "var(--accent)" } }, [
          el("div", { style: { fontSize: "13px", fontWeight: "700", color: "var(--accent)", marginBottom: "5px" }, text: "在打包后的客户端内零编译扩展你的专属工具" }),
          el("div", { style: { fontSize: "12px", color: "var(--fg-2)", lineHeight: "1.55" }, text: "直接对旁边的 AI 说出你想监控或定制的面板（例如服务器 SSH 巡检、接口测速、项目看板、定时脚本），AI 会自动编写采集逻辑并装修此面板；所有 SSH 私钥与 Token 均保存在本机 0600 凭据保险箱。" })
        ]),
        el("div", { style: { fontSize: "12px", fontWeight: "700", color: "var(--fg-muted)", marginTop: "4px" }, text: "一键启用预设实时面板模板（也可启用后再让 AI 随意改版）：" }),
        ...tpls.map(tp => el("div", { className: "w-tpl-card" }, [
          el("div", { style: { flex: 1, minWidth: 0 } }, [
            el("div", { style: { fontSize: "13px", fontWeight: "700" }, text: `${tp.title}` }),
            el("div", { style: { fontSize: "11.5px", color: "var(--fg-muted)", marginTop: "3px", lineHeight: "1.4" }, text: tp.subtitle })
          ]),
          el("button", {
            className: "btn btn-xs btn-primary",
            text: "一键启用",
            onClick: () => installTopicWidgetTemplate(topicId, tp.id)
          })
        ]))
      ])
    ]);
  }

  const mf = wData.manifest || {};
  const st = wData.state || {};
  const missingSecs = wData.missingSecrets || [];
  const actions = Array.isArray(mf.actions) ? mf.actions : [];
  const sections = Array.isArray(st.sections) ? st.sections : [];
  const badgeCls = st.status === "err" ? "err" : (st.status === "warn" ? "vip" : "done");

  return el("aside", { className: `widget-rail${isMain ? " is-main" : ""}`, style: railStyle }, [
    el("div", { className: "widget-head" }, [
      el("div", { style: { minWidth: 0, flex: 1 } }, [
        el("div", { style: { display: "flex", alignItems: "center", gap: "6px", flexWrap: "wrap" } }, [
          el("span", { style: { fontSize: "14px", fontWeight: "800" }, text: `${mf.title || "扩展状态面板"}` }),
          st.badge ? el("span", { className: `tc-pill ${badgeCls}`, text: st.badge }) : null
        ]),
        mf.subtitle ? el("div", { style: { fontSize: "11px", color: "var(--fg-muted)", marginTop: "2px", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }, text: mf.subtitle }) : null
      ]),
      el("div", { style: { display: "flex", alignItems: "center", gap: "5px", flexShrink: 0 } }, [
        el("button", {
          className: "btn btn-xs btn-soft",
          disabled: !!wData.refreshing,
          text: wData.refreshing ? "刷新中" : "刷新",
          onClick: () => refreshTopicWidget(topicId)
        }),
        el("button", {
          className: "btn btn-xs",
          text: "凭据",
          title: "打开本机 0600 凭据保险箱",
          onClick: () => openSecretVaultModal(topicId, missingSecs[0] || (mf.requiredSecrets && mf.requiredSecrets[0]) || null)
        }),
        el("button", {
          className: "btn btn-xs",
          text: isMain ? "分屏" : "隐藏 ✕",
          title: isMain ? "切回对话+面板双栏分屏" : "取消展示面板（切回纯对话视图，面板数据保留不丢失）",
          onClick: () => setTopicWidgetViewMode(topicId, isMain ? "split" : "chat")
        }),
        el("button", {
          className: "btn btn-xs btn-danger",
          text: "卸载",
          title: "彻底移除当前话题面板（可重新选择模板或让 AI 重做）",
          onClick: () => deleteTopicWidget(topicId)
        })
      ])
    ]),
    el("div", { className: "widget-scroll" }, [
      ...missingSecs.map(ms => el("div", {
        className: "w-block-card",
        style: { borderColor: "#f59e0b", background: "rgba(245, 158, 11, 0.09)", display: "flex", alignItems: "center", justifyContent: "space-between", gap: "8px" }
      }, [
        el("div", { style: { fontSize: "12px" } }, [
          el("div", { style: { fontWeight: "700", color: "#d97706" }, text: `待配置凭据：「${ms.label || ms.alias}」(${ms.alias})` }),
          el("div", { style: { fontSize: "11px", color: "var(--fg-muted)", marginTop: "2px" }, text: ms.description || "配置后即可连通远程目标自动刷新" })
        ]),
        el("button", {
          className: "btn btn-xs btn-primary",
          text: "去配置",
          onClick: () => openSecretVaultModal(topicId, ms)
        })
      ])),
      actions.length ? el("div", { style: { display: "flex", gap: "6px", flexWrap: "wrap" } }, actions.map(act =>
        el("button", {
          className: "btn btn-xs btn-soft",
          disabled: !!wData.refreshing,
          text: act.label || act.id,
          onClick: () => refreshTopicWidget(topicId, act.id)
        })
      )) : null,
      ...sections.map(renderWidgetSectionNode).filter(Boolean),
      el("div", { style: { fontSize: "11px", color: "var(--fg-muted)", textAlign: "right", marginTop: "4px" }, text: `自动刷新周期：${mf.refreshIntervalSec ? `每 ${mf.refreshIntervalSec}s` : "仅手动"} · 最近更新 ${st.refreshedAt || "刚刚"}${st.durationMs ? ` (${st.durationMs}ms)` : ""} · 已无敏同步至 Obsidian` })
    ])
  ]);
}

render();
post("ready");
if (window.setSplashStatus) window.setSplashStatus("正在连接本地记忆引擎与 Obsidian 知识库…", 48);
setTimeout(() => hydrateAvatarsFromServer(true), 350);
setTimeout(() => hydrateWxEmojisFromServer(true), 420);
setTimeout(() => hydrateVaultNotesFromServer(true), 520);
setInterval(() => hydrateVaultNotesFromServer(true), 5000);
setTimeout(() => pollTodosFromVault(true), 600);
setInterval(() => pollTodosFromVault(false), 2500);
setTimeout(() => pollTaskCenterState(false), 600);
setTimeout(() => loadBriefingConfigFromServer(), 950);
setTimeout(() => loadModuleModelsFromServer(), 500);
setTimeout(() => { if (typeof loadMainlinesFromServer === "function") loadMainlinesFromServer(true); }, 700);
window.addEventListener("resize", () => {
  if (UI.module === "mainlines" && typeof scheduleDrawMainlineVeins === "function") scheduleDrawMainlineVeins();
});
setTimeout(async () => {
  if (window.setSplashStatus) window.setSplashStatus("正在校验环境与授权状态…", 82);
  if (typeof fetchOnboardingStatus === "function") {
    await fetchOnboardingStatus(true);
  }
  if (window.dismissSplash) window.dismissSplash();
}, 750);
// 停留在微信 / QQ 页面时，每 2 分钟自动触发一次低磨损增量快刷，无需切出再切回（阅读文档或输入中自动延后，绝不打断阅读）
setInterval(() => {
  if (UI.module !== "wechat" && UI.module !== "qq") return;
  if (document.hidden || S.isSyncingChat || UI.isComposing) return;
  if (typeof isFocusedReadingActive === "function" && isFocusedReadingActive()) return;
  const nowMs = Date.now();
  if (nowMs - (UI.lastOnDemandChatSyncMs || 0) >= 120000) {
    UI.lastOnDemandChatSyncMs = nowMs;
    UI._autoQuickSyncUntil = nowMs + 25000;
    post("syncChats", { quick: true });
  }
}, 30000);
