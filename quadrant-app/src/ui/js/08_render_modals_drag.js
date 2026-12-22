function render() {
  UI._deferredBgRender = false;
  // Preserve active input focus & cursor position (so search bars never lose focus!)
  const activeEl = document.activeElement;
  const savedFocusId = (activeEl && activeEl.id && (activeEl.tagName === "INPUT" || activeEl.tagName === "TEXTAREA")) ? activeEl.id : "";
  const savedSelStart = savedFocusId ? activeEl.selectionStart : null;
  const savedSelEnd = savedFocusId ? activeEl.selectionEnd : null;

  // Preserve scroll positions of active scrollable panels across re-renders
  const savedScrolls = {};
  ["wx-chat-canvas", "copilot-stream", "collab-stream"].forEach(id => {
    const node = document.getElementById(id);
    if (node) savedScrolls[id] = node.scrollTop;
  });
  const savedSelectors = {};
  [
    ".wx-session-list", ".chat-stream", ".workspace-scroll", ".profile-scroll",
    ".drawer-body", ".model-menu-left", ".model-menu-right", ".provider-list-col",
    ".brf-archive-list", ".fs-doc-scroll", ".artifact-md-stage", ".props-modal-body",
    ".miniapp-modal-body"
  ].forEach(sel => {
    const node = document.querySelector(sel);
    if (node) savedSelectors[sel] = node.scrollTop;
  });
  const savedQuadBodies = {};
  document.querySelectorAll(".quad-body[data-quad-key]").forEach(node => {
    const k = node.getAttribute("data-quad-key");
    if (k) savedQuadBodies[k] = node.scrollTop;
  });

  document.body.className = S.local.theme === "dark" ? "theme-dark" : "";
  const root = document.getElementById("app");
  root.innerHTML = "";
  try {
    root.appendChild(renderIconRail());
  } catch (eRail) {
    console.error("renderIconRail failed:", eRail);
  }
  const bodyWrap = el("div", { className: "app-body" });
  try {
    const mid = renderTopicSidebar();
    if (mid) {
      if (UI.leftSidebarCollapsed) mid.classList.add("collapsed");
      bodyWrap.appendChild(mid);
    }
  } catch (eSide) {
    console.error("renderTopicSidebar failed:", eSide);
  }

  try {
    if (UI.module === "assistant") bodyWrap.appendChild(renderAssistantMain());
    else if (UI.module === "todos") bodyWrap.appendChild(renderTodosMain());
    else if (UI.module === "mainlines" && typeof renderMainlineMain === "function") bodyWrap.appendChild(renderMainlineMain());
    else if (UI.module === "wechat") bodyWrap.appendChild(renderChatSourceMain(false));
    else if (UI.module === "qq") bodyWrap.appendChild(renderChatSourceMain(true));
    else if (UI.module === "tasks") bodyWrap.appendChild(renderTasksMain());
    else bodyWrap.appendChild(renderSettingsMain());
  } catch (eMain) {
    console.error("renderMain failed:", eMain);
    bodyWrap.appendChild(el("section", { className: "main-pane" }, [
      el("div", { className: "empty-box", style: { marginTop: "60px" } }, [
        el("div", { className: "empty-title", text: "当前视图渲染遇到临时异常（已拦截防白屏）" }),
        el("div", { className: "empty-desc", text: `异常信息：${eMain && eMain.message ? eMain.message : String(eMain)}` }),
        el("button", {
          className: "btn btn-primary btn-sm",
          text: "重置并恢复视图",
          onClick: () => {
            UI.topicMentionMenu = null;
            UI.mentionMenu = null;
            UI.loadingTimelineChat = "";
            if (UI.module === "qq") UI.selectedQqChat = "";
            if (UI.module === "wechat") UI.selectedWxChat = "";
            render();
          }
        })
      ])
    ]));
  }
  root.appendChild(bodyWrap);

  try {
    const drawer = renderBriefingDrawer();
    if (drawer) root.appendChild(drawer);
    const propsModal = renderProfilePropsModal();
    if (propsModal) root.appendChild(propsModal);
    const attModal = renderAttachmentAuthModal();
    if (attModal) root.appendChild(attModal);
    const brfCfgModal = renderBriefingConfigModal();
    if (brfCfgModal) root.appendChild(brfCfgModal);
    const secModal = renderSecretVaultModal();
    if (secModal) root.appendChild(secModal);
    const fsDoc = renderFullscreenDocModal();
    if (fsDoc) root.appendChild(fsDoc);
    const tutModal = typeof renderTutorialModal === "function" ? renderTutorialModal() : null;
    if (tutModal) root.appendChild(tutModal);
    const obBanner = typeof renderOnboardingReturnBanner === "function" ? renderOnboardingReturnBanner() : null;
    if (obBanner) root.appendChild(obBanner);
    const obModal = typeof renderOnboardingWizardModal === "function" ? renderOnboardingWizardModal() : null;
    if (obModal) root.appendChild(obModal);
    const mlEditModal = typeof renderMainlineEditorModal === "function" ? renderMainlineEditorModal() : null;
    if (mlEditModal) root.appendChild(mlEditModal);
    const mlMetaModal = typeof renderMainlineMetaModal === "function" ? renderMainlineMetaModal() : null;
    if (mlMetaModal) root.appendChild(mlMetaModal);
    const mlMountModal = typeof renderMountToMainlineModal === "function" ? renderMountToMainlineModal() : null;
    if (mlMountModal) root.appendChild(mlMountModal);
  } catch (eMod) {
    console.error("renderModal failed:", eMod);
  }

  // Restore scroll positions seamlessly (both sync and after layout/image paint via rAF)
  const pendingAnchor = UI._pendingWxAnchorRestore || null;
  if (pendingAnchor) UI._pendingWxAnchorRestore = null;
  const applySavedScrolls = () => {
    Object.entries(savedScrolls).forEach(([id, top]) => {
      if (id === "wx-chat-canvas" && pendingAnchor) return;
      const node = document.getElementById(id);
      if (node && typeof top === "number") node.scrollTop = top;
    });
    if (pendingAnchor) {
      const cv = document.getElementById("wx-chat-canvas");
      if (cv) {
        const delta = Math.max(0, cv.scrollHeight - (pendingAnchor.prevScrollHeight || 0));
        cv.scrollTop = Math.max(88, (pendingAnchor.prevScrollTop || 0) + delta);
      }
    }
    Object.entries(savedSelectors).forEach(([sel, top]) => {
      const node = document.querySelector(sel);
      if (node && typeof top === "number") node.scrollTop = top;
    });
    Object.entries(savedQuadBodies).forEach(([k, top]) => {
      const esc = (typeof CSS !== "undefined" && CSS.escape) ? CSS.escape(k) : k.replace(/"/g, '\\"');
      const qb = document.querySelector(`.quad-body[data-quad-key="${esc}"]`);
      if (qb && typeof top === "number") qb.scrollTop = top;
    });
  };
  applySavedScrolls();
  requestAnimationFrame(applySavedScrolls);
  if (savedFocusId) {
    const fNode = document.getElementById(savedFocusId);
    if (fNode) {
      fNode.focus();
      if (typeof savedSelStart === "number" && typeof fNode.setSelectionRange === "function") {
        try { fNode.setSelectionRange(savedSelStart, savedSelEnd ?? savedSelStart); } catch (_) {}
      }
    }
  }
}

document.addEventListener("click", () => {
  let dirty = false;
  if (UI.showModelMenu) { UI.showModelMenu = false; dirty = true; }
  if (UI.showEffortMenu) { UI.showEffortMenu = false; dirty = true; }
  if (UI.topicMentionMenu) { UI.topicMentionMenu = null; dirty = true; }
  if (dirty) render();
});
function renderProfilePropsModal() {
  const m = UI.profilePropsModal;
  if (!m) return null;
  const p = m.props || {};
  const isGrp = m.kind === "group";
  const rows = isGrp
    ? [
        ["群名称", m.title],
        ["渠道来源", p.source || "群聊"],
        ["关注状态", p.status || "常关注"],
        ["场域定位", p.friction_stage || "群聊场域"],
        ["最近活跃", p.last_contact || "—"],
        ["下一步建议", p.next_step || "—"],
        ["标签", (p.tags || []).map(t => `#${t}`).join("  ") || "—"],
        ["Obsidian 路径", m.relPath || "—"]
      ]
    : [
        ["姓名 / 昵称", m.title],
        ["微信/QQ备注", p.wechat_remark || "—"],
        ["称呼 / 别名", (p.aliases || []).join(" / ") || "—"],
        ["关系阶段", p.friction_stage || "仅认识"],
        ["关系状态", p.status || "自然保留"],
        ["渠道来源", p.source || "—"],
        ["公司 / 组织", p.company || "—"],
        ["职务 / 角色", p.role || "—"],
        ["常驻城市", p.city || "—"],
        ["联系方式", p.phone || "—"],
        ["最近联系", p.last_contact || "—"],
        ["下一步动作", p.next_step || "—"],
        ["标签", (p.tags || []).map(t => `#${t}`).join("  ") || "—"],
        ["Obsidian 路径", m.relPath || "—"]
      ];

  return el("div", {
    className: "props-modal-mask",
    onClick: (e) => { if (e.target === e.currentTarget) { UI.profilePropsModal = null; render(); } }
  }, [
    el("div", { className: "props-modal-card", onClick: e => e.stopPropagation() }, [
      el("div", { className: "props-modal-head" }, [
        el("div", { style: { fontSize: "14.5px", fontWeight: "700" }, text: `${m.title} · 多维属性面板` }),
        el("button", { className: "btn btn-xs", text: "✕", onClick: () => { UI.profilePropsModal = null; render(); } })
      ]),
      el("div", { className: "props-modal-body" }, rows.map(([k, v]) =>
        el("div", { className: "profile-prop-row", style: { padding: "5px 0", borderBottom: "1px solid rgba(128,128,128,0.08)" } }, [
          el("div", { className: "profile-prop-k", style: { width: "92px", flexShrink: 0 }, text: k }),
          el("div", { className: "profile-prop-v", text: String(v || "—") })
        ])
      )),
      el("div", { className: "props-modal-foot" }, [
        m.exists && m.relPath ? el("button", {
          className: "btn btn-sm btn-soft",
          text: "在 Obsidian 打开",
          onClick: () => post("openUrl", { url: `obsidian://open?vault=${encodeURIComponent(m.vaultName || "应汐记忆库")}&file=${encodeURIComponent(m.relPath)}` })
        }) : null,
        !isGrp ? el("button", {
          className: "btn btn-sm btn-primary",
          text: "修正属性",
          onClick: () => {
            const ev = m.ev || {};
            UI.profilePropsModal = null;
            UI.editingProfileChat = m.cacheKey;
            UI.profileDraft = {
              aliasesStr: (p.aliases || []).join(", "),
              wechat_remark: p.wechat_remark || "",
              gender: p.gender || "",
              age: p.age || "",
              city: p.city || "",
              phone: p.phone || "",
              company: p.company || "",
              role: p.role || "",
              source: p.source || "",
              friction_stage: p.friction_stage || "仅认识",
              tagsStr: (p.tags || []).join(", "),
              status: p.status || "自然保留",
              last_contact: p.last_contact || "",
              next_step: p.next_step || "",
              eval_summary: ev.summary || "",
              eval_personality: ev.personality || "",
              eval_desires: ev.desires || "",
              eval_likes: ev.likes || "",
              eval_dislikes: ev.dislikes || "",
              eval_prediction: ev.prediction || "",
              eval_verification: ev.verification || "",
              eval_friction_hook: ev.friction_hook || ""
            };
            render();
          }
        }) : null,
        el("button", { className: "btn btn-sm", text: "关闭", onClick: () => { UI.profilePropsModal = null; render(); } })
      ])
    ])
  ]);
}

function findMentionEndingAtCursor(text, pos, labels) {
  if (!text || pos <= 0 || !labels || !labels.length) return null;
  const sorted = labels.filter(Boolean).sort((a, b) => b.length - a.length);
  const before = text.slice(0, pos);
  for (const lbl of sorted) {
    const tok = "@" + lbl;
    if (before.endsWith(tok)) {
      return { label: lbl, start: pos - tok.length, end: pos };
    }
    if (before.endsWith(tok + "  ")) {
      return { label: lbl, start: pos - tok.length - 2, end: pos };
    }
    if (before.endsWith(tok + " ")) {
      return { label: lbl, start: pos - tok.length - 1, end: pos };
    }
  }
  return null;
}

function handleAtomicMentionBackspace(e, scope, labels, backdropId, onDelete) {
  const ta = e.target;
  if (!ta || ta.selectionStart !== ta.selectionEnd) return false;
  const hit = findMentionEndingAtCursor(ta.value, ta.selectionStart, labels);
  if (!hit) return false;
  e.preventDefault();
  const armed = UI.armedMention;
  if (armed && armed.scope === scope && armed.start === hit.start && armed.end === hit.end) {
    // 2nd Backspace: atomically delete the entire @mention token + its reference state
    const nextVal = ta.value.slice(0, hit.start) + ta.value.slice(hit.end);
    UI.armedMention = null;
    ta.value = nextVal;
    onDelete(nextVal);
    ta.setSelectionRange(hit.start, hit.start);
    const bd = document.getElementById(backdropId);
    const remainLabels = labels.filter(l => nextVal.includes("@" + l));
    syncComposerBackdrop(ta, bd, nextVal, remainLabels, null);
  } else {
    // 1st Backspace: arm/highlight the whole @mention block without deleting any char
    UI.armedMention = { scope, label: hit.label, start: hit.start, end: hit.end };
    const bd = document.getElementById(backdropId);
    syncComposerBackdrop(ta, bd, ta.value, labels, UI.armedMention);
  }
  return true;
}

function hasActiveMentionHighlight(text, refNames = []) {
  const raw = String(text || "");
  if (!raw || !Array.isArray(refNames) || !refNames.length) return false;
  return refNames.some(n => n && raw.includes("@" + n));
}

function syncComposerBackdrop(ta, bd, text, refNames = [], armed = null) {
  const raw = String(text || "");
  const active = hasActiveMentionHighlight(raw, refNames);
  if (ta) {
    ta.classList.toggle("has-hl", active);
  }
  if (!bd) return active;
  if (!active) {
    bd.classList.remove("is-active");
    if (bd.innerHTML) bd.innerHTML = "";
    bd.scrollTop = 0;
    return false;
  }
  bd.classList.add("is-active");
  bd.innerHTML = buildMentionBackdropHtml(raw, refNames, armed);
  if (ta) {
    bd.scrollTop = ta.scrollTop;
    bd.scrollLeft = ta.scrollLeft;
    requestAnimationFrame(() => {
      if (bd && ta) {
        bd.scrollTop = ta.scrollTop;
        bd.scrollLeft = ta.scrollLeft;
      }
    });
  }
  return true;
}

function buildMentionBackdropHtml(text, refNames = [], armed = null) {
  const esc = (s) => String(s || "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
  let raw = String(text || "");
  if (!raw) return "";
  const names = (refNames || []).filter(Boolean).sort((a, b) => b.length - a.length);
  if (!names.length) return esc(raw) + "\u200b";
  const escapedPats = names.map(n => "@" + n.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"));
  const re = new RegExp(`(${escapedPats.join("|")})`, "g");
  let html = "";
  let lastIdx = 0;
  let m;
  while ((m = re.exec(raw)) !== null) {
    if (m.index > lastIdx) html += esc(raw.slice(lastIdx, m.index));
    const isArmed = !!(armed && armed.start === m.index);
    html += `<mark class="inline-mention-hl${isArmed ? " armed" : ""}">${esc(m[0])}</mark>`;
    lastIdx = m.index + m[0].length;
  }
  if (lastIdx < raw.length) html += esc(raw.slice(lastIdx));
  return html + (raw.endsWith("\n") ? "\u200b" : "");
}

function kindIcon(kind) {
  if (kind === "img") return "";
  if (kind === "video") return "";
  if (kind === "audio") return "";
  return "";
}

async function pickUploadFiles(composerKey) {
  const callPick = () => fetch("http://127.0.0.1:18791/pick_files", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: "{}"
  });
  try {
    let resp;
    try { resp = await callPick(); } catch (_) { await new Promise(r => setTimeout(r, 220)); resp = await callPick(); }
    const data = await resp.json();
    if (!data || data.cancelled) return;
    if (!data.ok || !Array.isArray(data.files)) {
      showToast(`选择文件失败：${(data && data.error) || "未知错误"}`);
      return;
    }
    if (!UI.pendingUploads[composerKey]) UI.pendingUploads[composerKey] = [];
    const cur = UI.pendingUploads[composerKey];
    let added = 0;
    data.files.forEach(f => {
      if (cur.length >= 8) return;
      if (cur.some(x => x.path && x.path === f.path)) return;
      cur.push({ id: "up_" + Date.now() + "_" + Math.random().toString(36).slice(2, 5), ...f });
      added++;
    });
    if (added > 0) showToast(`已添加 ${added} 个附件，随本条消息一并发送给 AI`);
    render();
  } catch (err) {
    showToast(`无法打开文件选择器：${err && err.message ? err.message : String(err)}`);
  }
}

function handleComposerPaste(e, composerKey) {
  const dt = e.clipboardData;
  if (!dt || !dt.items) return;
  for (let i = 0; i < dt.items.length; i++) {
    const it = dt.items[i];
    if (it && it.type && it.type.startsWith("image/")) {
      const file = it.getAsFile();
      if (!file) continue;
      e.preventDefault();
      const reader = new FileReader();
      reader.onload = () => {
        if (!UI.pendingUploads[composerKey]) UI.pendingUploads[composerKey] = [];
        if (UI.pendingUploads[composerKey].length >= 8) {
          showToast("单次最多附带 8 个文件");
          return;
        }
        const ts = new Date().toTimeString().slice(0, 8).replace(/:/g, "");
        const kb = Math.max(1, Math.round((file.size || 0) / 1024));
        UI.pendingUploads[composerKey].push({
          id: "paste_" + Date.now(),
          name: `粘贴截图_${ts}.png`,
          kind: "img",
          mime: file.type || "image/png",
          sizeLabel: kb >= 1024 ? `${(kb / 1024).toFixed(1)} MB` : `${kb} KB`,
          dataUrl: String(reader.result || "")
        });
        showToast("已粘贴截图作为本条附件");
        render();
      };
      reader.readAsDataURL(file);
      return;
    }
  }
}

function renderPendingUploadsTray(composerKey) {
  const list = UI.pendingUploads[composerKey] || [];
  if (!list.length) return null;
  return el("div", { className: "upload-tray" }, list.map((f, idx) =>
    el("span", { className: "upload-chip", title: `${f.name}${f.sizeLabel ? " · " + f.sizeLabel : ""}` }, [
      el("span", { style: { display: "inline-flex" } }, [uiSvgNode(fileKindIconKey(f.kind), 14)]),
      el("span", { className: "upload-chip-name", text: f.name }),
      f.sizeLabel ? el("span", { style: { color: "var(--fg-muted)", fontSize: "10px", flexShrink: "0" }, text: f.sizeLabel }) : null,
      el("button", {
        className: "upload-chip-x",
        text: "×",
        title: "移除附件",
        onClick: () => {
          UI.pendingUploads[composerKey].splice(idx, 1);
          render();
        }
      })
    ])
  ));
}

/* Unified Drag-to-Copilot & Global Text-Selection Quote Engine */
function getActiveCopilotTarget() {
  if (UI.module === "todos") {
    return {
      threadKey: "todos_copilot",
      isOpen: UI.topicCollabOpen.todos_copilot !== false,
      open: () => { UI.topicCollabOpen.todos_copilot = true; },
      focusId: "collab-input-todos_copilot"
    };
  }
  if (UI.module === "mainlines") {
    const tk = UI.activeMainlineId ? ("mainline::" + UI.activeMainlineId) : "mainline_copilot";
    return {
      threadKey: tk,
      isOpen: UI.topicCollabOpen.mainline_copilot !== false,
      open: () => { UI.topicCollabOpen.mainline_copilot = true; },
      focusId: `collab-input-${tk}`
    };
  }
  if (UI.module === "wechat" && UI.selectedWxChat) {
    return {
      threadKey: "copilot::" + UI.selectedWxChat,
      chatName: UI.selectedWxChat,
      isOpen: !!UI.copilotOpen && UI.rightPanelTab === "copilot",
      open: () => { UI.copilotOpen = true; UI.rightPanelTab = "copilot"; },
      focusId: "copilot-input"
    };
  }
  if (UI.module === "qq" && UI.selectedQqChat) {
    return {
      threadKey: "copilot::" + UI.selectedQqChat,
      chatName: UI.selectedQqChat,
      isOpen: !!UI.copilotOpen && UI.rightPanelTab === "copilot",
      open: () => { UI.copilotOpen = true; UI.rightPanelTab = "copilot"; },
      focusId: "copilot-input"
    };
  }
  if (UI.module === "assistant") {
    const t = UI.activeTopic || "today";
    if (t === "today") {
      return { threadKey: "today", isOpen: !!UI.topicCollabOpen.today, open: () => { UI.topicCollabOpen.today = true; }, focusId: "collab-input-today" };
    }
    if (t === "briefing") {
      return {
        threadKey: "briefing",
        isOpen: UI.brfSubTab !== "tiles" || UI.brfRightTab === "collab",
        open: () => { if (UI.brfSubTab === "tiles") UI.brfRightTab = "collab"; },
        focusId: UI.brfSubTab === "tiles" ? "collab-input-briefing" : "main-composer-input"
      };
    }
    if (t === "promises") {
      return { threadKey: "promises", isOpen: !!UI.topicCollabOpen.promises, open: () => { UI.topicCollabOpen.promises = true; }, focusId: "collab-input-promises" };
    }
    return {
      threadKey: t,
      isOpen: getTopicWidgetViewMode(t, S.topicWidgets[t] || {}) !== "panel",
      open: () => { if (getTopicWidgetViewMode(t, S.topicWidgets[t] || {}) === "panel") setTopicWidgetViewMode(t, "split"); },
      focusId: "main-composer-input"
    };
  }
  return null;
}

const QW_DRAG_REGISTRY = new WeakMap();
let QW_SUPPRESS_CLICK_UNTIL = 0;

function bindCardLongPressDrag(node, payload, opts = {}) {
  if (!node || !payload) return node;
  node.classList.add("qw-draggable-card");
  node.setAttribute("data-qw-draggable", "1");
  QW_DRAG_REGISTRY.set(node, { payload, allowTextHold: !!opts.allowTextHold });
  return node;
}

function _isPointDirectlyOnTextGlyph(x, y, cardEl) {
  if (!document.caretRangeFromPoint) return false;
  try {
    const range = document.caretRangeFromPoint(x, y);
    if (!range || !range.startContainer || range.startContainer.nodeType !== 3) return false;
    const txtNode = range.startContainer;
    if (!cardEl.contains(txtNode)) return false;
    const raw = String(txtNode.textContent || "");
    if (!raw.trim()) return false;
    const parentEl = txtNode.parentElement;
    // 图标、徽章、时间戳等非正文区允许直接长按拖动
    if (parentEl && parentEl.closest && parentEl.closest(".pill, .wx-avatar, .brf-weekly-badge, .model-status-tag, .w-metric-lbl, .w-block-title, .source-badge")) {
      return false;
    }
    const r = document.createRange();
    const len = raw.length;
    const off = Math.min(Math.max(0, range.startOffset), Math.max(0, len - 1));
    r.setStart(txtNode, off);
    r.setEnd(txtNode, Math.min(len, off + 1));
    const rect = r.getBoundingClientRect();
    if (!rect || (rect.width === 0 && rect.height === 0)) return false;
    return x >= rect.left - 3 && x <= rect.right + 3 && y >= rect.top - 3 && y <= rect.bottom + 3;
  } catch (_) {
    return false;
  }
}

function deliverPayloadToCopilot(payload) {
  if (!payload) return;
  const tgt = getActiveCopilotTarget();
  if (!tgt) {
    showToast("请先打开包含副驾驶的模块（四象限 / AI 助理 / 微信 / QQ）");
    return;
  }
  tgt.open();
  const tk = tgt.threadKey;

  if (payload.kind === "member" && tk.startsWith("copilot::")) {
    const mName = String(payload.name || payload.label || "").trim();
    if (mName) {
      if (!UI.copilotMentionsMap[tk]) UI.copilotMentionsMap[tk] = [];
      if (!UI.copilotMentionsMap[tk].some(x => x.name === mName)) {
        UI.copilotMentionsMap[tk].push({ name: mName, hasCard: !!payload.hasCard });
      }
      const cur = String((UI.copilotDrafts && UI.copilotDrafts[tk]) || "");
      if (!cur.includes(`@${mName}`)) {
        if (!UI.copilotDrafts) UI.copilotDrafts = {};
        UI.copilotDrafts[tk] = cur ? `${cur.trimEnd()}  @${mName}  ` : `@${mName}  `;
      }
      showToast(`已将「${mName}」档案引用到副驾驶`);
    }
  } else if (payload.kind === "quadrant" && !tk.startsWith("copilot::")) {
    const refObj = { kind: "quadrant", id: payload.id || payload.label, label: payload.label, icon: "svg:grid" };
    if (!UI.topicMentions[tk]) UI.topicMentions[tk] = [];
    if (!UI.topicMentions[tk].some(r => r.kind === "quadrant" && r.label === refObj.label)) {
      UI.topicMentions[tk].push(refObj);
    }
    const cur = String(UI.topicDrafts[tk] || "");
    if (!cur.includes(`@${refObj.label}`)) {
      UI.topicDrafts[tk] = cur ? `${cur.trimEnd()}  @${refObj.label}  ` : `@${refObj.label}  `;
    }
    showToast(`已将整个类别「${refObj.label}」拖入副驾驶（自动加载该类别全部待办）`);
  } else if (payload.kind === "todo" && !tk.startsWith("copilot::")) {
    const refObj = { kind: "todo", id: payload.id || ("t_" + Date.now()), label: payload.label, list: payload.list || "", icon: "svg:promises" };
    if (!UI.topicMentions[tk]) UI.topicMentions[tk] = [];
    if (!UI.topicMentions[tk].some(r => r.kind === "todo" && r.id === refObj.id)) {
      UI.topicMentions[tk].push(refObj);
    }
    const cur = String(UI.topicDrafts[tk] || "");
    if (!cur.includes(`@${refObj.label}`)) {
      UI.topicDrafts[tk] = cur ? `${cur.trimEnd()}  @${refObj.label}  ` : `@${refObj.label}  `;
    }
    showToast(`已将待办「${refObj.label.slice(0, 18)}」拖入副驾驶（自动溯源原聊天±15条）`);
  } else if (payload.kind === "briefing_snap" && tk === "briefing") {
    const refObj = { kind: "briefing", id: payload.id, label: payload.label, icon: "svg:briefing" };
    if (!UI.topicMentions[tk]) UI.topicMentions[tk] = [];
    if (!UI.topicMentions[tk].some(r => r.kind === "briefing" && r.id === refObj.id)) {
      UI.topicMentions[tk].push(refObj);
    }
    const cur = String(UI.topicDrafts[tk] || "");
    if (!cur.includes(`@${refObj.label}`)) {
      UI.topicDrafts[tk] = cur ? `${cur.trimEnd()}  @${refObj.label}  ` : `@${refObj.label}  `;
    }
    showToast(`已将简报「${refObj.label}」拖入副驾驶（自动读取全文）`);
  } else {
    if (!UI.pendingQuotes[tk]) UI.pendingQuotes[tk] = [];
    const rawLbl = String(payload.label || payload.source || (payload.text || "").slice(0, 20))
      .replace(/^消息\s*·\s*/, "")
      .replace(/^摘录:\s*/, "摘录:")
      .replace(/[@\r\n]+/g, "")
      .replace(/\s+/g, " ")
      .trim();
    const compactTok = rawLbl.replace(/\s+/g, "·").slice(0, 22) || "引用片段";
    const qItem = {
      id: payload.id || ("q_" + Date.now() + "_" + Math.random().toString(36).slice(2, 5)),
      kind: payload.kind || "selection",
      label: rawLbl.slice(0, 40),
      tokenLabel: compactTok,
      source: String(payload.source || "").trim(),
      text: String(payload.text || "").trim().slice(0, 2400),
      sender: payload.sender || "",
      time: payload.time || "",
      chatName: payload.chatName || tgt.chatName || ""
    };
    const dup = UI.pendingQuotes[tk].some(x => x.kind === qItem.kind && x.text === qItem.text);
    if (!dup && UI.pendingQuotes[tk].length < 10) {
      UI.pendingQuotes[tk].push(qItem);
    }
    const inlineToken = `@${qItem.tokenLabel}  `;
    if (tk.startsWith("copilot::")) {
      const cur = String((UI.copilotDrafts && UI.copilotDrafts[tk]) || "");
      if (!cur.includes(`@${qItem.tokenLabel}`)) {
        if (!UI.copilotDrafts) UI.copilotDrafts = {};
        UI.copilotDrafts[tk] = cur ? `${cur.trimEnd()}  ${inlineToken}` : inlineToken;
      }
    } else if (tgt.focusId === "main-composer-input") {
      const cur = String(UI.composerText || "");
      if (!cur.includes(`@${qItem.tokenLabel}`)) {
        UI.composerText = cur ? `${cur.trimEnd()}  ${inlineToken}` : inlineToken;
      }
    } else {
      const cur = String(UI.topicDrafts[tk] || "");
      if (!cur.includes(`@${qItem.tokenLabel}`)) {
        UI.topicDrafts[tk] = cur ? `${cur.trimEnd()}  ${inlineToken}` : inlineToken;
      }
    }
    if (payload.attachment && tgt.chatName) {
      if (!UI.authorizedAttachments[tgt.chatName]) UI.authorizedAttachments[tgt.chatName] = [];
      if (!UI.authorizedAttachments[tgt.chatName].some(a => a.path === payload.attachment.path)) {
        UI.authorizedAttachments[tgt.chatName].push(payload.attachment);
      }
    }
    const hintPrefix = qItem.kind === "chat_msg"
      ? "已嵌入消息引用（自动带前后 ±10 条上下文）"
      : (qItem.kind === "widget_card" ? "已嵌入拓展面板数据" : "已嵌入划词引用");
    showToast(`${hintPrefix}：@${qItem.tokenLabel}`);
  }

  render();
  setTimeout(() => {
    const ta = document.getElementById(tgt.focusId) || document.querySelector(".composer-input");
    if (ta) {
      ta.focus();
      try { ta.setSelectionRange(ta.value.length, ta.value.length); } catch (_) {}
    }
  }, 30);
}

(function initGlobalDragAndSelectionEngine() {
  // 1) Collapsed Copilot Edge Drop Zone
  let edgeDz = document.getElementById("qw-edge-dropzone");
  if (!edgeDz) {
    edgeDz = document.createElement("div");
    edgeDz.id = "qw-edge-dropzone";
    edgeDz.className = "qw-edge-dropzone";
    edgeDz.textContent = "拖到这里展开副驾驶并引用";
    document.body.appendChild(edgeDz);
  }

  const dropSelector = ".collab-rail, .copilot-col, .topic-chat-col, .brf-archive-rail, #qw-edge-dropzone";
  const kindEmoji = (k) => ({
    todo: "",
    member: "",
    briefing_snap: "",
    briefing_card: "",
    chat_msg: "",
    widget_card: "",
    promise: "",
    selection: ""
  }[k] || "");

  let holdTimer = null;
  let armEl = null;
  let activeDrag = null; // { payload, originEl, originRect, ghostEl, ghostW, ghostH, lastOverEl }

  const cancelHold = () => {
    if (holdTimer) { clearTimeout(holdTimer); holdTimer = null; }
    if (armEl) { armEl.classList.remove("qw-hold-arming"); armEl = null; }
  };

  const cleanupDragVisuals = () => {
    document.body.classList.remove("qw-dragging", "qw-dragging-collapsed");
    document.querySelectorAll(".qw-drag-over").forEach(n => n.classList.remove("qw-drag-over"));
  };

  const findDropTargetAt = (x, y) => {
    const stack = document.elementsFromPoint ? document.elementsFromPoint(x, y) : [document.elementFromPoint(x, y)];
    for (const node of (stack || [])) {
      if (!node || !node.closest) continue;
      if (node.closest(".qw-drag-ghost")) continue;
      const hit = node.closest(dropSelector);
      if (hit) return hit;
    }
    return null;
  };

  const startFloatingDrag = (cardEl, payload, clientX, clientY) => {
    try { window.getSelection().removeAllRanges(); } catch (_) {}
    const rect = cardEl.getBoundingClientRect();
    const initW = Math.min(Math.max(rect.width, 180), 420);
    const initH = Math.min(Math.max(rect.height, 48), 116);
    const compactW = 228;
    const compactH = 54;

    const ghost = document.createElement("div");
    ghost.className = "qw-drag-ghost";
    ghost.style.width = `${initW}px`;
    ghost.style.height = `${initH}px`;
    ghost.style.transform = `translate3d(${rect.left}px, ${rect.top}px, 0) scale(1)`;
    const titleStr = String(payload.label || payload.name || payload.source || "引用卡片").slice(0, 34);
    const subStr = String(payload.source || payload.text || "拖到副驾驶松手即可引用").replace(/\s+/g, " ").slice(0, 40);
    const iconBox = document.createElement("div");
    iconBox.className = "qw-ghost-icon";
    iconBox.style.position = "relative";
    if ((payload.kind === "chat_msg" || payload.kind === "member") && (payload.platform === "wechat" || payload.platform === "qq")) {
      iconBox.style.background = "transparent";
      iconBox.style.padding = "0";
      const avEl = makeWxAvatar(payload.sender || payload.name || payload.chatName || "", false, true, payload.peerUser || "", 0, payload.avatar || "");
      avEl.style.width = "30px";
      avEl.style.height = "30px";
      avEl.style.borderRadius = "8px";
      avEl.style.fontSize = "12px";
      iconBox.appendChild(avEl);
      const badge = socialIconNode(payload.platform, 13);
      badge.style.position = "absolute";
      badge.style.right = "-3px";
      badge.style.bottom = "-3px";
      badge.style.borderRadius = "4px";
      badge.style.boxShadow = "0 1px 4px rgba(0,0,0,0.28)";
      iconBox.appendChild(badge);
    } else if (payload.kind === "promise" && payload.source && (payload.source.startsWith("微信") || payload.source.startsWith("QQ"))) {
      iconBox.style.background = "transparent";
      iconBox.appendChild(socialIconNode(payload.source.startsWith("QQ") ? "qq" : "wechat", 26));
    } else {
      iconBox.textContent = kindEmoji(payload.kind);
    }
    const bodyBox = document.createElement("div");
    bodyBox.className = "qw-ghost-body";
    const tDiv = document.createElement("div");
    tDiv.className = "qw-ghost-title";
    tDiv.textContent = titleStr;
    const sDiv = document.createElement("div");
    sDiv.className = "qw-ghost-sub";
    sDiv.textContent = subStr;
    bodyBox.appendChild(tDiv);
    bodyBox.appendChild(sDiv);
    ghost.appendChild(iconBox);
    ghost.appendChild(bodyBox);
    document.body.appendChild(ghost);

    cardEl.classList.remove("qw-hold-arming");
    cardEl.classList.add("qw-drag-origin");
    UI.draggingPayload = payload;
    const tgt = getActiveCopilotTarget();
    document.body.classList.add("qw-dragging");
    if (tgt && !tgt.isOpen) document.body.classList.add("qw-dragging-collapsed");

    activeDrag = {
      payload,
      originEl: cardEl,
      originRect: rect,
      ghostEl: ghost,
      ghostW: compactW,
      ghostH: compactH,
      lastOverEl: null
    };

    // 下一帧：卡片平滑离位并缩小为跟随鼠标的浮空缩略卡
    requestAnimationFrame(() => {
      if (!activeDrag || activeDrag.ghostEl !== ghost) return;
      ghost.classList.add("compact");
      ghost.style.width = `${compactW}px`;
      ghost.style.height = `${compactH}px`;
      const tx = clientX - compactW * 0.5;
      const ty = clientY - compactH * 0.5;
      ghost.style.transform = `translate3d(${tx}px, ${ty}px, 0) rotate(-1.5deg)`;
    });
  };

  let downX = 0;
  let downY = 0;

  document.addEventListener("pointerdown", (e) => {
    if (e.button !== 0 || activeDrag) return;
    cancelHold();
    const rawTarget = e.target;
    if (!rawTarget || !rawTarget.closest) return;
    // 绝不拦截输入框、下拉菜单、复选框、尺寸拖拽手柄及实际按钮（允许点击待办底部操作栏左侧空白处长按拖动）
    if (rawTarget.closest("input, textarea, select, a, .todo-check, .wx-row-actions, .model-menu, .effort-popover, #qw-sel-toolbar, .quad-resize-handle")) return;
    const cardEl = rawTarget.closest("[data-qw-draggable='1']");
    if (!cardEl) return;
    // 若点在卡片内部普通操作按钮上（非整卡自身按钮如 brf-archive-item），不拦截
    const innerBtn = rawTarget.closest("button");
    if (innerBtn && innerBtn !== cardEl) return;

    const reg = QW_DRAG_REGISTRY.get(cardEl);
    if (!reg || !reg.payload) return;

    // 严格避开正文字形点击，确保鼠标划选文字 100% 原生顺畅
    if (!reg.allowTextHold && _isPointDirectlyOnTextGlyph(e.clientX, e.clientY, cardEl)) {
      return;
    }

    downX = e.clientX;
    downY = e.clientY;
    armEl = cardEl;
    cardEl.classList.add("qw-hold-arming");
    holdTimer = setTimeout(() => {
      holdTimer = null;
      const elToLift = armEl;
      armEl = null;
      if (!elToLift || !document.body.contains(elToLift)) return;
      startFloatingDrag(elToLift, reg.payload, downX, downY);
    }, 230);
  }, true);

  document.addEventListener("pointermove", (e) => {
    if (holdTimer) {
      if (Math.hypot(e.clientX - downX, e.clientY - downY) > 6) {
        cancelHold();
      }
      return;
    }
    if (!activeDrag) return;
    const { ghostEl, ghostW, ghostH } = activeDrag;
    const tx = e.clientX - ghostW * 0.5;
    const ty = e.clientY - ghostH * 0.5;
    const hit = findDropTargetAt(e.clientX, e.clientY);
    if (activeDrag.lastOverEl && activeDrag.lastOverEl !== hit) {
      activeDrag.lastOverEl.classList.remove("qw-drag-over");
    }
    if (hit) {
      hit.classList.add("qw-drag-over");
      ghostEl.classList.add("over-target");
      ghostEl.style.transform = `translate3d(${tx}px, ${ty}px, 0) scale(0.94)`;
    } else {
      ghostEl.classList.remove("over-target");
      ghostEl.style.transform = `translate3d(${tx}px, ${ty}px, 0) rotate(-1.5deg)`;
    }
    activeDrag.lastOverEl = hit;
  }, true);

  const finishPointerDrag = (e, cancelled = false) => {
    cancelHold();
    if (!activeDrag) return;
    const drag = activeDrag;
    activeDrag = null;
    UI.draggingPayload = null;
    QW_SUPPRESS_CLICK_UNTIL = Date.now() + 360;

    const hit = (!cancelled && e) ? findDropTargetAt(e.clientX, e.clientY) : null;
    cleanupDragVisuals();

    if (hit) {
      const tx = e.clientX - drag.ghostW * 0.5;
      const ty = e.clientY - drag.ghostH * 0.5;
      drag.ghostEl.classList.add("dropping");
      drag.ghostEl.style.transform = `translate3d(${tx}px, ${ty}px, 0) scale(0.58)`;
      setTimeout(() => { try { drag.ghostEl.remove(); } catch (_) {} }, 190);
      if (drag.originEl) drag.originEl.classList.remove("qw-drag-origin");
      deliverPayloadToCopilot(drag.payload);
    } else {
      const r = drag.originRect;
      drag.ghostEl.classList.add("returning");
      drag.ghostEl.style.width = `${Math.min(Math.max(r.width, 180), 420)}px`;
      drag.ghostEl.style.height = `${Math.min(Math.max(r.height, 48), 116)}px`;
      drag.ghostEl.style.transform = `translate3d(${r.left}px, ${r.top}px, 0) scale(1)`;
      setTimeout(() => {
        try { drag.ghostEl.remove(); } catch (_) {}
        if (drag.originEl) drag.originEl.classList.remove("qw-drag-origin");
      }, 240);
    }
  };

  document.addEventListener("pointerup", (e) => finishPointerDrag(e, false), true);
  document.addEventListener("pointercancel", (e) => finishPointerDrag(e, true), true);
  document.addEventListener("click", (e) => {
    if (Date.now() < QW_SUPPRESS_CLICK_UNTIL) {
      e.preventDefault();
      e.stopPropagation();
    }
  }, true);

  // 2) Global Text Selection Floating Toolbar (划词引用到副驾驶 / 记入灵感池)
  let selBar = document.getElementById("qw-sel-toolbar");
  if (!selBar) {
    selBar = document.createElement("div");
    selBar.id = "qw-sel-toolbar";
    selBar.className = "qw-sel-toolbar";
    selBar.innerHTML = `<button class="qw-sel-btn primary" data-act="quote">引用到副驾驶</button><button class="qw-sel-btn" data-act="idea">记入灵感池</button>`;
    document.body.appendChild(selBar);
  }
  let cachedSelText = "";
  let cachedSelSource = "";

  const hideSelBar = () => selBar.classList.remove("show");

  const inferSelectionSource = (anchorNode) => {
    const elNode = anchorNode && anchorNode.nodeType === 1 ? anchorNode : (anchorNode ? anchorNode.parentElement : null);
    if (elNode && elNode.closest && elNode.closest(".widget-rail")) {
      const wData = S.topicWidgets[UI.activeTopic] || {};
      return `拓展面板·${(wData.manifest && wData.manifest.title) || "自定义状态"}`;
    }
    if (UI.module === "wechat" && UI.selectedWxChat) return `微信·${UI.selectedWxChat}`;
    if (UI.module === "qq" && UI.selectedQqChat) return `QQ·${String(UI.selectedQqChat).replace(/^\[QQ\]\s*/, "")}`;
    if (UI.module === "todos") return "四象限待办";
    if (UI.module === "assistant") {
      if (UI.activeTopic === "briefing") return "每日简报";
      if (UI.activeTopic === "today") return "今日优先待办";
      if (UI.activeTopic === "promises") return "承诺线索";
      const tm = (S.topicsMeta || []).find(t => t.id === UI.activeTopic);
      return `话题·${(tm && tm.title) || "对话"}`;
    }
    return "工作台摘录";
  };

  selBar.addEventListener("mousedown", (e) => {
    e.preventDefault();
    e.stopPropagation();
    const btn = e.target && e.target.closest ? e.target.closest("button[data-act]") : null;
    if (!btn || !cachedSelText) return;
    const act = btn.getAttribute("data-act");
    const txt = cachedSelText;
    const src = cachedSelSource;
    hideSelBar();
    try { window.getSelection().removeAllRanges(); } catch (_) {}
    if (act === "quote") {
      deliverPayloadToCopilot({
        kind: "selection",
        label: `摘录: ${txt.replace(/\s+/g, " ").slice(0, 22)}`,
        source: src,
        text: txt
      });
    } else if (act === "idea") {
      addTodoQuick("灵感池", txt.replace(/\s+/g, " ").slice(0, 42), `[摘自 ${src}]\n${txt}`);
    }
  });

  const maybeShowSelBar = (ev) => {
    if (ev && ev.target && ev.target.closest && ev.target.closest("#qw-sel-toolbar, input, textarea, select, .model-menu, .effort-popover")) return;
    setTimeout(() => {
      const sel = window.getSelection ? window.getSelection() : null;
      if (!sel || sel.isCollapsed || !sel.rangeCount) { hideSelBar(); return; }
      const raw = String(sel.toString() || "").trim();
      if (raw.length < 2) { hideSelBar(); return; }
      const aNode = sel.anchorNode;
      const aEl = aNode && aNode.nodeType === 1 ? aNode : (aNode ? aNode.parentElement : null);
      if (aEl && aEl.closest && aEl.closest("input, textarea, select, button, .composer-box")) { hideSelBar(); return; }
      const rect = sel.getRangeAt(0).getBoundingClientRect();
      if (!rect || (rect.width === 0 && rect.height === 0)) { hideSelBar(); return; }
      cachedSelText = raw.slice(0, 2200);
      cachedSelSource = inferSelectionSource(aNode);
      const left = Math.max(120, Math.min(window.innerWidth - 120, rect.left + rect.width / 2));
      const top = Math.max(48, rect.top - 8);
      selBar.style.left = `${left}px`;
      selBar.style.top = `${top}px`;
      selBar.classList.add("show");
    }, 10);
  };

  document.addEventListener("mouseup", maybeShowSelBar);
  document.addEventListener("mousedown", (e) => {
    if (!e.target || !e.target.closest || !e.target.closest("#qw-sel-toolbar")) hideSelBar();
  });
  document.addEventListener("scroll", hideSelBar, true);
})();

async function openAttachmentAuthModal(chatName, cleanName) {
  UI.attachAuthModal = { chatName, cleanName: cleanName || chatName, loading: true, items: [], tab: "all" };
  render();
  const callScan = () => fetch("http://127.0.0.1:18791/chat_attachments", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ chatName })
  });
  try {
    let resp;
    try { resp = await callScan(); } catch (_) { await new Promise(r => setTimeout(r, 220)); resp = await callScan(); }
    const data = await resp.json();
    if (UI.attachAuthModal && UI.attachAuthModal.chatName === chatName) {
      UI.attachAuthModal.loading = false;
      UI.attachAuthModal.items = Array.isArray(data && data.items) ? data.items : [];
      render();
    }
  } catch (err) {
    if (UI.attachAuthModal && UI.attachAuthModal.chatName === chatName) {
      UI.attachAuthModal.loading = false;
      UI.attachAuthModal.error = err && err.message ? err.message : String(err);
      render();
    }
  }
}

function toggleAuthorizedAttachment(chatName, item) {
  if (!item || !item.available) {
    showToast("该文件尚未在微信/QQ内点击下载到本地，暂无法授权读取");
    return;
  }
  if (!UI.authorizedAttachments[chatName]) UI.authorizedAttachments[chatName] = [];
  const arr = UI.authorizedAttachments[chatName];
  const key = item.path || item.name;
  const idx = arr.findIndex(x => (x.path || x.name) === key);
  if (idx >= 0) {
    arr.splice(idx, 1);
  } else {
    arr.push({ path: item.path, name: item.name, kind: item.kind, sizeLabel: item.sizeLabel, mime: item.mime || "" });
  }
  render();
}

function renderAttachmentAuthModal() {
  const m = UI.attachAuthModal;
  if (!m) return null;
  const authList = UI.authorizedAttachments[m.chatName] || [];
  const isAuth = (it) => authList.some(x => (x.path || x.name) === (it.path || it.name));
  const counts = { all: m.items.length, img: 0, video: 0, audio: 0, file: 0 };
  m.items.forEach(it => { if (counts[it.kind] !== undefined) counts[it.kind]++; else counts.file++; });
  const visible = m.tab === "all" ? m.items : m.items.filter(it => it.kind === m.tab);

  const tabs = [
    { key: "all", label: `全部 (${counts.all})` },
    { key: "img", label: `图片 (${counts.img})` },
    { key: "video", label: `视频 (${counts.video})` },
    { key: "audio", label: `音频 (${counts.audio})` },
    { key: "file", label: `文件 (${counts.file})` }
  ];

  return el("div", {
    className: "props-modal-mask",
    onClick: e => { if (e.target === e.currentTarget) { UI.attachAuthModal = null; render(); } }
  }, [
    el("div", { className: "props-modal-card", style: { width: "580px", maxWidth: "calc(100vw - 44px)" }, onClick: e => e.stopPropagation() }, [
      el("div", { className: "props-modal-head" }, [
        el("div", { style: { display: "flex", alignItems: "center", gap: "8px", minWidth: "0" } }, [
          el("span", { style: { fontSize: "15px", fontWeight: "700", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }, text: `会话附件授权 · ${m.cleanName}` })
        ]),
        el("button", { className: "btn btn-sm", text: "✕", onClick: () => { UI.attachAuthModal = null; render(); } })
      ]),
      el("div", { className: "att-tabs" }, tabs.map(t =>
        el("button", {
          className: `att-tab${m.tab === t.key ? " active" : ""}`,
          text: t.label,
          onClick: () => { m.tab = t.key; render(); }
        })
      )),
      el("div", { className: "att-list" },
        m.loading
          ? [el("div", { style: { textAlign: "center", padding: "32px 0", color: "var(--fg-muted)", fontSize: "13px" }, text: "正在扫描本会话的图片、视频、音频与文件..." })]
          : (m.error
            ? [el("div", { style: { textAlign: "center", padding: "28px 0", color: "#ef4444", fontSize: "13px" }, text: `扫描失败：${m.error}` })]
            : (visible.length
              ? visible.map(it => {
                  const checked = isAuth(it);
                  return el("div", {
                    className: `att-row${checked ? " checked" : ""}${!it.available ? " disabled" : ""}`,
                    onClick: () => toggleAuthorizedAttachment(m.chatName, it)
                  }, [
                    el("input", {
                      type: "checkbox",
                      checked,
                      disabled: !it.available,
                      style: { width: "16px", height: "16px", accentColor: "var(--accent)", cursor: it.available ? "pointer" : "not-allowed", flexShrink: "0" },
                      onClick: e => e.stopPropagation(),
                      onChange: () => toggleAuthorizedAttachment(m.chatName, it)
                    }),
                    el("span", { style: { display: "inline-flex", flexShrink: "0", color: "var(--fg-2)" } }, [uiSvgNode(fileKindIconKey(it.kind), 18)]),
                    el("div", { style: { flex: 1, minWidth: "0" } }, [
                      el("div", { style: { fontSize: "13px", fontWeight: "600", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }, text: it.name }),
                      el("div", { className: "att-meta" }, [
                        it.sizeLabel ? el("span", { text: it.sizeLabel }) : null,
                        it.riskLabel ? el("span", { text: it.riskLabel }) : null,
                        it.sender ? el("span", { text: it.sender }) : null,
                        it.time ? el("span", { text: it.time }) : null,
                        !it.available ? el("span", { style: { color: "#d97706" }, text: "未下载到本地" }) : null
                      ])
                    ]),
                    it.available ? el("button", {
                      className: "btn btn-xs",
                      text: "打开",
                      onClick: e => {
                        e.stopPropagation();
                        const fp = String(it.path || "");
                        if (fp) post("openUrl", { url: fp.startsWith("file://") ? fp : ("file://" + encodeURI(fp)) });
                      }
                    }) : null
                  ]);
                })
              : [el("div", { style: { textAlign: "center", padding: "32px 0", color: "var(--fg-muted)", fontSize: "13px" }, text: "该分类下暂无聊天附件" })]))
      ),
      el("div", { className: "props-modal-foot", style: { justifyContent: "space-between" } }, [
        el("span", { style: { fontSize: "12px", color: "var(--fg-muted)" }, text: `已授权 AI 读取：${authList.length} 项（仅在本会话生效，随时可取消）` }),
        el("div", { style: { display: "flex", gap: "8px" } }, [
          authList.length ? el("button", {
            className: "btn btn-sm",
            text: "清空全部",
            onClick: () => { UI.authorizedAttachments[m.chatName] = []; render(); }
          }) : null,
          el("button", { className: "btn btn-primary btn-sm", text: "完成", onClick: () => { UI.attachAuthModal = null; render(); } })
        ])
      ])
    ])
  ]);
}

function renderUserTextWithMentions(text) {
  const frag = document.createDocumentFragment();
  const s = String(text || "");
  const re = /(@[^\s@，。！？、：；,;:()（）\[\]【】]{1,64})/g;
  let last = 0, m;
  while ((m = re.exec(s)) !== null) {
    if (m.index > last) frag.appendChild(document.createTextNode(s.slice(last, m.index)));
    frag.appendChild(el("span", { className: "bubble-mention-pill", text: m[0] }));
    last = m.index + m[0].length;
  }
  if (last < s.length) frag.appendChild(document.createTextNode(s.slice(last)));
  return frag;
}

function openFullscreenDoc(content, fallbackTitle = "AI 分析文档", source = "AI分析", chatName = "", kind = "topic") {
  let docTitle = fallbackTitle || "AI 分析文档";
  const lines = String(content || "").split("\n");
  for (const ln of lines) {
    const t = ln.trim();
    if (t.startsWith("#")) {
      docTitle = t.replace(/^#+\s*/, "").trim() || docTitle;
      break;
    }
  }
  UI.fullscreenDoc = { title: docTitle, content: String(content || ""), source, chatName: chatName || docTitle, kind };
  render();
}

async function exportDocToFolder(content, title = "") {
  if (!String(content || "").trim()) { showToast("没有可保存的内容"); return; }
  showToast("正在打开文件夹选择器，请选择保存位置...");
  try {
    const resp = await fetch("http://127.0.0.1:18791/export_doc", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ content: String(content), title: String(title || ""), reveal: true })
    });
    const res = await resp.json();
    if (res && res.ok) {
      showToast(`已保存文档：${res.filename}（已在 Finder 中定位）`);
    } else if (res && res.cancelled) {
      showToast("已取消保存");
    } else {
      showToast(`保存失败：${(res && res.error) || "请重试"}`);
    }
  } catch (ex) {
    showToast(`本地导出服务未就绪：${ex && ex.message ? ex.message : ex}`);
  }
}

function renderInlineMd(text) {
  const frag = document.createDocumentFragment();
  const re = /(\*\*[^*]+\*\*|`[^`]+`)/g;
  let last = 0, m;
  const s = String(text || "");
  while ((m = re.exec(s)) !== null) {
    if (m.index > last) frag.appendChild(document.createTextNode(s.slice(last, m.index)));
    const tok = m[0];
    if (tok.startsWith("**") && tok.endsWith("**")) {
      const b = document.createElement("strong");
      b.textContent = tok.slice(2, -2);
      frag.appendChild(b);
    } else if (tok.startsWith("`") && tok.endsWith("`")) {
      const c = document.createElement("code");
      c.textContent = tok.slice(1, -1);
      frag.appendChild(c);
    }
    last = m.index + tok.length;
  }
  if (last < s.length) frag.appendChild(document.createTextNode(s.slice(last)));
  return frag;
}

function renderMarkdownDoc(mdText) {
  const wrap = el("div", { className: "fs-doc-article" });
  const lines = String(mdText || "").replace(/\r\n/g, "\n").split("\n");
  let i = 0;
  while (i < lines.length) {
    const ln = lines[i];
    const t = ln.trim();
    if (!t) { i++; continue; }
    if (t.startsWith("```")) {
      const codeLines = [];
      i++;
      while (i < lines.length && !lines[i].trim().startsWith("```")) {
        codeLines.push(lines[i]);
        i++;
      }
      if (i < lines.length) i++;
      wrap.appendChild(el("pre", {}, [el("code", { text: codeLines.join("\n") })]));
      continue;
    }
    if (/^[-*_]{3,}$/.test(t)) {
      wrap.appendChild(document.createElement("hr"));
      i++; continue;
    }
    const hm = t.match(/^(#{1,4})\s+(.+)$/);
    if (hm) {
      const tag = hm[1].length === 1 ? "h1" : (hm[1].length === 2 ? "h2" : (hm[1].length === 3 ? "h3" : "h4"));
      const h = document.createElement(tag);
      h.appendChild(renderInlineMd(hm[2]));
      wrap.appendChild(h);
      i++; continue;
    }
    // Markdown table
    if (t.startsWith("|") && i + 1 < lines.length && /^\|?[\s:\-|]+\|?$/.test(lines[i + 1].trim()) && lines[i + 1].includes("-")) {
      const splitRow = (row) => row.trim().replace(/^\|/, "").replace(/\|$/, "").split("|").map(c => c.trim());
      const headers = splitRow(t);
      i += 2;
      const bodyRows = [];
      while (i < lines.length && lines[i].trim().startsWith("|")) {
        bodyRows.push(splitRow(lines[i]));
        i++;
      }
      const tbl = document.createElement("table");
      const thead = document.createElement("thead");
      const trH = document.createElement("tr");
      headers.forEach(hc => { const th = document.createElement("th"); th.appendChild(renderInlineMd(hc)); trH.appendChild(th); });
      thead.appendChild(trH);
      tbl.appendChild(thead);
      const tbody = document.createElement("tbody");
      bodyRows.forEach(r => {
        const tr = document.createElement("tr");
        r.forEach(cell => { const td = document.createElement("td"); td.appendChild(renderInlineMd(cell)); tr.appendChild(td); });
        tbody.appendChild(tr);
      });
      tbl.appendChild(tbody);
      wrap.appendChild(tbl);
      continue;
    }
    if (t.startsWith(">")) {
      const bq = document.createElement("blockquote");
      const qLines = [];
      while (i < lines.length && lines[i].trim().startsWith(">")) {
        qLines.push(lines[i].trim().replace(/^>\s?/, ""));
        i++;
      }
      qLines.forEach((ql, qi) => {
        if (qi > 0) bq.appendChild(document.createElement("br"));
        bq.appendChild(renderInlineMd(ql));
      });
      wrap.appendChild(bq);
      continue;
    }
    if (/^[-*•]\s+/.test(t)) {
      const ul = document.createElement("ul");
      while (i < lines.length && /^[-*•]\s+/.test(lines[i].trim())) {
        const li = document.createElement("li");
        li.appendChild(renderInlineMd(lines[i].trim().replace(/^[-*•]\s+/, "")));
        ul.appendChild(li);
        i++;
      }
      wrap.appendChild(ul);
      continue;
    }
    if (/^\d+\.\s+/.test(t)) {
      const ol = document.createElement("ol");
      while (i < lines.length && /^\d+\.\s+/.test(lines[i].trim())) {
        const li = document.createElement("li");
        li.appendChild(renderInlineMd(lines[i].trim().replace(/^\d+\.\s+/, "")));
        ol.appendChild(li);
        i++;
      }
      wrap.appendChild(ol);
      continue;
    }
    const p = document.createElement("p");
    p.appendChild(renderInlineMd(t));
    wrap.appendChild(p);
    i++;
  }
  return wrap;
}

function renderFullscreenDocModal() {
  const doc = UI.fullscreenDoc;
  if (!doc) return null;
  return el("div", { className: "fs-doc-overlay" }, [
    el("div", {
      className: "fs-doc-bar",
      onMousedown: e => { if (e.button === 0 && !e.target.closest("button")) post("startDrag"); }
    }, [
      el("div", { className: "fs-doc-title", text: `${doc.title}` }),
      el("div", { style: { display: "flex", alignItems: "center", gap: "8px", flexShrink: 0 } }, [
        el("button", {
          className: "btn btn-sm",
          text: "复制全文",
          onClick: () => {
            const fallbackCopy = (txt) => {
              try {
                const ta = document.createElement("textarea");
                ta.value = String(txt || "");
                ta.style.position = "fixed";
                ta.style.opacity = "0";
                document.body.appendChild(ta);
                ta.select();
                document.execCommand("copy");
                document.body.removeChild(ta);
                showToast("已复制全文到剪贴板");
              } catch (_) {
                showToast("复制失败，请手动选中复制");
              }
            };
            if (navigator.clipboard && navigator.clipboard.writeText) {
              navigator.clipboard.writeText(doc.content).then(() => showToast("已复制全文到剪贴板")).catch(() => fallbackCopy(doc.content));
            } else {
              fallbackCopy(doc.content);
            }
          }
        }),
        el("button", {
          className: "btn btn-sm btn-primary",
          text: "保存到指定文件夹",
          onClick: () => exportDocToFolder(doc.content, doc.title)
        }),
        el("button", {
          className: "btn btn-sm btn-soft",
          text: "存 Obsidian",
          onClick: () => post("saveNoteToObsidian", { chatName: doc.chatName, content: doc.content, source: doc.source, kind: doc.kind })
        }),
        el("button", {
          className: "btn btn-sm",
          style: { width: "32px", height: "32px", padding: "0", justifyContent: "center", fontSize: "15px" },
          title: "关闭全屏阅读 (Esc)",
          text: "✕",
          onClick: () => { UI.fullscreenDoc = null; render(); }
        })
      ])
    ]),
    el("div", { className: "fs-doc-scroll" }, [renderMarkdownDoc(doc.content)])
  ]);
}

document.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && UI.topicMentionMenu) {
    UI.topicMentionMenu = null;
    render();
    return;
  }
  if (e.key === "Escape" && UI.fullscreenDoc) {
    UI.fullscreenDoc = null;
    render();
    return;
  }
  if (e.key === "Escape" && UI.attachAuthModal) {
    UI.attachAuthModal = null;
    render();
    return;
  }
  if (e.key === "Escape" && UI.profilePropsModal) {
    UI.profilePropsModal = null;
    render();
    return;
  }
  if (e.key === "Escape" && S.drawerBriefing) {
    S.drawerBriefing = null;
    render();
  }
});

