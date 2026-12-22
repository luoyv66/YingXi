/* ==================== M6: 主线脉络（倒置汇流树可视化面板 + 双轨雷达 + AI 副驾驶） ==================== */

let _mlVeinObserver = null;
const _mlIntelCache = {};
let _mlLodZoomTimer = null;
let _mlHoverShowTimer = null;
let _mlHoverHideTimer = null;

function getMainlineLod(zoom) {
  const z = Number(zoom || 1) || 1;
  if (z < 0.72) return { level: 1, short: "L1", label: "全景" };
  if (z < 1.12) return { level: 2, short: "L2", label: "信源聚落" };
  if (z < 1.42) return { level: 3, short: "L3", label: "周期简报" };
  if (z < 1.68) return { level: 4, short: "L4", label: "每日要点" };
  return { level: 5, short: "L5", label: "原文溯源" };
}

function invalidateMainlineIntelCache(mlId = "", brId = "") {
  Object.keys(_mlIntelCache).forEach(k => {
    if (!mlId || k.startsWith(`${mlId}::${brId || ""}`)) delete _mlIntelCache[k];
  });
}

async function fetchMainlineIntelTree(mlId, brId, force = false) {
  if (!mlId || !brId) return null;
  const key = `${mlId}::${brId}`;
  const cached = _mlIntelCache[key];
  if (!force && cached && (cached.loading || (cached.data && Date.now() - cached.ts < 30000))) {
    return cached.data || null;
  }
  _mlIntelCache[key] = { loading: true, data: cached ? cached.data : null, ts: Date.now() };
  try {
    const r = await fetch(`${STREAM_API_BASE}/mainlines/intel/tree?mainlineId=${encodeURIComponent(mlId)}&branchId=${encodeURIComponent(brId)}`);
    if (!r.ok) { _mlIntelCache[key].loading = false; return null; }
    const d = await r.json();
    const brData = (d && d.ok && Array.isArray(d.branches) && d.branches[0]) ? d.branches[0] : null;
    _mlIntelCache[key] = { loading: false, data: brData, ts: Date.now() };
    if (UI.module === "mainlines" && UI.activeMainlineId === mlId) render();
    return brData;
  } catch (_) {
    _mlIntelCache[key].loading = false;
    return null;
  }
}

function _intelTagClass(tag) {
  const t = String(tag || "");
  if (t.includes("决策")) return "tag-decision";
  if (t.includes("卡点") || t.includes("风险")) return "tag-blocker";
  if (t.includes("待办") || t.includes("建议")) return "tag-todo";
  if (t.includes("线索") || t.includes("助力")) return "tag-clue";
  return "";
}

function _detectCenterBranchId() {
  const vp = document.getElementById("ml-canvas-viewport");
  const stage = document.getElementById("ml-canvas-stage");
  if (!vp || !stage) return "";
  const vr = vp.getBoundingClientRect();
  const cx = vr.left + vr.width * 0.5;
  const cy = vr.top + vr.height * 0.5;
  let bestId = "";
  let bestDist = Infinity;
  stage.querySelectorAll("[data-ml-branch-id]").forEach(elNode => {
    const r = elNode.getBoundingClientRect();
    const dx = (r.left + r.width * 0.5) - cx;
    const dy = (r.top + r.height * 0.5) - cy;
    const d = Math.hypot(dx * 0.6, dy);
    if (d < bestDist) {
      bestDist = d;
      bestId = elNode.getAttribute("data-ml-branch-id") || "";
    }
  });
  return bestId;
}

function _scheduleMainlineLodSync(mlId) {
  if (_mlLodZoomTimer) clearTimeout(_mlLodZoomTimer);
  _mlLodZoomTimer = setTimeout(() => {
    const cam = _getMlCam(mlId);
    const lod = getMainlineLod(cam.zoom);
    if (cam.lastLod !== lod.level) {
      cam.lastLod = lod.level;
      if (lod.level >= 3) {
        const focusBr = _detectCenterBranchId() || UI.mlAutoLodFocusBranchId || "";
        if (focusBr) {
          UI.mlAutoLodFocusBranchId = focusBr;
          fetchMainlineIntelTree(mlId, focusBr, false);
        }
      }
      if (UI.module === "mainlines") render();
    }
  }, 150);
}

function _removeMainlineHoverPop() {
  const old = document.getElementById("ml-intel-hover-pop");
  if (old) old.remove();
}

function _scheduleHideMainlineHoverPop(delay = 220) {
  if (_mlHoverShowTimer) { clearTimeout(_mlHoverShowTimer); _mlHoverShowTimer = null; }
  if (_mlHoverHideTimer) clearTimeout(_mlHoverHideTimer);
  _mlHoverHideTimer = setTimeout(() => {
    _removeMainlineHoverPop();
  }, delay);
}

function _showMainlineIntelHoverPop(anchorEl, ml, br, srcSummary) {
  if (_mlHoverHideTimer) { clearTimeout(_mlHoverHideTimer); _mlHoverHideTimer = null; }
  if (_mlHoverShowTimer) clearTimeout(_mlHoverShowTimer);
  _mlHoverShowTimer = setTimeout(() => {
    const vp = document.getElementById("ml-canvas-viewport");
    if (!vp || !anchorEl || !document.body.contains(anchorEl)) return;
    _removeMainlineHoverPop();

    const vpRect = vp.getBoundingClientRect();
    const aRect = anchorEl.getBoundingClientRect();
    const popW = 318;
    const popH = 330;
    let left = aRect.right - vpRect.left + 10;
    if (left + popW > vpRect.width - 14) {
      left = Math.max(12, aRect.left - vpRect.left - popW - 10);
    }
    let top = aRect.top - vpRect.top - 14;
    if (top + popH > vpRect.height - 54) {
      top = Math.max(12, vpRect.height - popH - 54);
    }
    if (top < 12) top = 12;

    const expKey = `${br.id}::${srcSummary.sourceKey}`;
    const isExp = !!(UI.mlExpandedSources && UI.mlExpandedSources[expKey]);
    const isQ = srcSummary.platform === "qq";
    const preview = srcSummary.preview || [];

    const pop = el("div", {
      id: "ml-intel-hover-pop",
      className: "ml-intel-hover-pop",
      style: { left: `${Math.round(left)}px`, top: `${Math.round(top)}px` },
      onMousedown: e => e.stopPropagation(),
      onMouseenter: () => { if (_mlHoverHideTimer) { clearTimeout(_mlHoverHideTimer); _mlHoverHideTimer = null; } },
      onMouseleave: () => _scheduleHideMainlineHoverPop(180)
    }, [
      el("div", { className: "ml-hover-head" }, [
        el("div", { style: { display: "flex", alignItems: "center", gap: "6px", minWidth: 0 } }, [
          el("span", { className: `ml-intel-src-dot${isQ ? " qq" : ""}` }),
          el("strong", { style: { fontSize: "12.5px", color: "var(--fg)", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }, text: `${isQ ? "QQ" : "微信"} · ${srcSummary.sourceName}` })
        ]),
        el("div", { className: "ml-intel-src-badges" }, [
          el("span", { className: "ml-intel-cnt-pill", text: `${srcSummary.total || 0} 条` }),
          srcSummary.unread > 0 ? el("span", { className: "ml-intel-unread-pill", text: `+${srcSummary.unread} 新` }) : null
        ])
      ]),
      preview.length
        ? el("div", { style: { display: "flex", flexDirection: "column", gap: "6px" } }, preview.map(item =>
            el("div", { className: "ml-hover-entry" }, [
              el("div", { style: { display: "flex", alignItems: "center", justifyContent: "space-between", gap: "6px" } }, [
                el("div", { style: { display: "flex", alignItems: "center", gap: "5px" } }, [
                  el("span", { className: `ml-intel-tag ${_intelTagClass(item.tag)}`, text: item.tag || "进展" }),
                  el("span", { style: { fontSize: "10.5px", color: "var(--fg-muted)" }, text: `${item.date || ""}${item.speaker ? ` · ${item.speaker}` : ""}` })
                ]),
                item.status === "promoted"
                  ? el("span", { style: { fontSize: "10px", fontWeight: "700", color: "var(--accent)" }, text: "已转任务" })
                  : el("button", {
                      className: "btn btn-xs btn-soft",
                      style: { padding: "1px 6px", fontSize: "10px" },
                      text: "转任务",
                      onClick: async () => {
                        const res = await mainlinePost("/mainlines/intel/promote", { mainlineId: ml.id, branchId: br.id, intelId: item.id, addToQuadrant: false });
                        invalidateMainlineIntelCache(ml.id, br.id);
                        _removeMainlineHoverPop();
                        showToast(res && res.ok ? "已正式转化为支流执行任务" : ((res && res.error) || "转化失败"));
                        render();
                      }
                    })
              ]),
              el("div", { style: { fontSize: "11.8px", fontWeight: "700", color: "var(--fg)", lineHeight: "1.35" }, text: item.title }),
              item.summary ? el("div", { style: { fontSize: "10.8px", color: "var(--fg-muted)", lineHeight: "1.45" }, text: item.summary }) : null
            ])
          ))
        : el("div", { style: { fontSize: "11.5px", color: "var(--fg-muted)", lineHeight: "1.6", padding: "6px 2px" }, text: "该群聊已设为本支流的「重点关注信源」（不计入任务进度分母）。运行右上角「目标雷达」后，相关每日定制简报将按周期自动归档于此。" }),
      el("div", { className: "ml-hover-foot" }, [
        el("div", { style: { display: "flex", gap: "5px" } }, [
          el("button", {
            className: "btn btn-xs btn-primary",
            text: isExp ? "收起叶脉" : "展开周期叶脉",
            onClick: () => {
              _removeMainlineHoverPop();
              toggleMainlineIntelSource(ml.id, br.id, srcSummary.sourceKey);
            }
          }),
          srcSummary.unread > 0 ? el("button", {
            className: "btn btn-xs btn-soft",
            text: "全标已读",
            onClick: async () => {
              await mainlinePost("/mainlines/intel/mark", { mainlineId: ml.id, branchId: br.id, sourceKey: srcSummary.sourceKey, status: "read" });
              invalidateMainlineIntelCache(ml.id, br.id);
              _removeMainlineHoverPop();
              render();
            }
          }) : null
        ]),
        el("button", {
          className: "btn btn-xs btn-soft",
          text: "原聊天",
          onClick: () => {
            _removeMainlineHoverPop();
            jumpToSourceChat(srcSummary.chatName || srcSummary.sourceName, "");
          }
        })
      ])
    ]);
    vp.appendChild(pop);
  }, 170);
}

function toggleMainlineIntelSource(mlId, brId, sourceKey) {
  if (!UI.mlExpandedSources) UI.mlExpandedSources = {};
  const k = `${brId}::${sourceKey}`;
  if (UI.mlExpandedSources[k]) {
    delete UI.mlExpandedSources[k];
  } else {
    UI.mlExpandedSources[k] = true;
    UI.mlAutoLodFocusBranchId = brId;
    fetchMainlineIntelTree(mlId, brId, false);
  }
  render();
}

function toggleMainlineIntelPeriod(mlId, brId, sourceKey, periodKey) {
  if (!UI.mlExpandedPeriods) UI.mlExpandedPeriods = {};
  const k = `${brId}::${sourceKey}::${periodKey}`;
  if (UI.mlExpandedPeriods[k]) delete UI.mlExpandedPeriods[k];
  else UI.mlExpandedPeriods[k] = true;
  render();
}

function toggleMainlineIntelRaw(intelId) {
  if (!UI.mlExpandedRaw) UI.mlExpandedRaw = {};
  if (UI.mlExpandedRaw[intelId]) delete UI.mlExpandedRaw[intelId];
  else UI.mlExpandedRaw[intelId] = true;
  render();
}

function sendIntelToMainlineCopilot(ml, br, item) {
  const threadKey = `mainline::${ml.id}`;
  if (!UI.pendingRefsByKey) UI.pendingRefsByKey = {};
  if (!Array.isArray(UI.pendingRefsByKey[threadKey])) UI.pendingRefsByKey[threadKey] = [];
  const list = UI.pendingRefsByKey[threadKey];
  if (!list.some(r => r.id === item.id)) {
    list.push({
      kind: "selection",
      id: item.id,
      label: `[${item.tag || "情报"}] ${item.title}`,
      source: `主线「${ml.title}」· ${br.title} · ${item.sourceName || ""}`,
      text: `[${item.date || ""}][${item.tag || "情报"}] ${item.title}\n摘要：${item.summary || ""}${item.rawExcerpt ? `\n原文：${item.rawExcerpt}` : ""}`
    });
  }
  UI.topicCollabOpen.mainline_copilot = true;
  showToast("已引用至右侧主线 AI 副驾驶");
  render();
}

async function loadMainlinesFromServer(silent = false) {
  try {
    const r = await fetch(`${STREAM_API_BASE}/mainlines/list`);
    if (!r.ok) return;
    const d = await r.json();
    if (d && d.ok && Array.isArray(d.mainlines)) {
      S.mainlines = d.mainlines;
      if (!UI.activeMainlineId || !S.mainlines.some(m => m.id === UI.activeMainlineId)) {
        UI.activeMainlineId = S.mainlines.length ? S.mainlines[0].id : "";
      }
      if (!silent || UI.module === "mainlines") render();
    }
  } catch (_) {}
}

async function mainlinePost(path, body = {}) {
  try {
    const r = await fetch(`${STREAM_API_BASE}${path}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body)
    });
    const d = await r.json();
    if (d && Array.isArray(d.mainlines)) {
      S.mainlines = d.mainlines;
      if (d.mainline && d.mainline.id) UI.activeMainlineId = d.mainline.id;
      else if (!S.mainlines.some(m => m.id === UI.activeMainlineId)) {
        UI.activeMainlineId = S.mainlines.length ? S.mainlines[0].id : "";
      }
    }
    return d;
  } catch (ex) {
    return { ok: false, error: ex.message };
  }
}

function getActiveMainline() {
  const list = S.mainlines || [];
  if (!list.length) return null;
  return list.find(m => m.id === UI.activeMainlineId) || list[0];
}

function totalMainlineInboxCount() {
  return (S.mainlines || []).reduce((acc, m) => acc + ((m.stats && m.stats.inboxCount) || 0) + ((m.stats && m.stats.intelUnread) || 0), 0);
}

function openMountToMainlineModal(presetNode = null, targetMainlineId = "", targetBranchId = "") {
  if (!S.mainlines || !S.mainlines.length) {
    loadMainlinesFromServer(false).then(() => {
      if (!S.mainlines || !S.mainlines.length) {
        showToast("请先在「主线」模块创建一条主线目标");
        UI.module = "mainlines";
        UI.mainlineModal = { mode: "new_mainline", title: "", vision: "", deadline: "", useAi: true };
        render();
        return;
      }
      const ml = S.mainlines.find(m => m.id === targetMainlineId) || S.mainlines[0];
      const br = (ml.branches || []).find(b => b.id === targetBranchId) || (ml.branches || [])[0];
      UI.mountMainlineModal = {
        mainlineId: ml.id,
        branchId: br ? br.id : "",
        tab: presetNode ? "manual" : "todo",
        presetNode: presetNode || null,
        title: presetNode ? (presetNode.title || "") : "",
        snippet: presetNode ? (presetNode.snippet || "") : "",
        sourceLabel: presetNode ? (presetNode.sourceLabel || "") : "",
        kind: presetNode ? (presetNode.kind || "manual") : "manual"
      };
      render();
    });
    return;
  }
  const ml = S.mainlines.find(m => m.id === targetMainlineId) || getActiveMainline() || S.mainlines[0];
  const br = (ml && ml.branches || []).find(b => b.id === targetBranchId) || (ml && ml.branches || [])[0];
  UI.mountMainlineModal = {
    mainlineId: ml ? ml.id : "",
    branchId: br ? br.id : "",
    tab: presetNode ? "manual" : "todo",
    presetNode: presetNode || null,
    title: presetNode ? (presetNode.title || "") : "",
    snippet: presetNode ? (presetNode.snippet || "") : "",
    sourceLabel: presetNode ? (presetNode.sourceLabel || "") : "",
    kind: presetNode ? (presetNode.kind || "manual") : "manual"
  };
  render();
}

/* ==================== 无限画布平移/缩放 + 优先聚焦「下一步」引擎 ==================== */
function _getMlCam(mlId) {
  if (!UI.mlCameraMap) UI.mlCameraMap = {};
  if (!UI.mlCameraMap[mlId]) {
    UI.mlCameraMap[mlId] = { x: 16, y: 12, zoom: 0.94, initialized: false, lastLod: 2 };
  }
  return UI.mlCameraMap[mlId];
}

function applyMainlineCamera(mlId) {
  const stage = document.getElementById("ml-canvas-stage");
  if (!stage) return;
  const cam = _getMlCam(mlId);
  stage.style.transform = `translate3d(${Math.round(cam.x)}px, ${Math.round(cam.y)}px, 0) scale(${cam.zoom.toFixed(3)})`;
  const pctEl = document.getElementById("ml-zoom-pct");
  if (pctEl) pctEl.textContent = `${Math.round(cam.zoom * 100)}%`;
  const lodEl = document.getElementById("ml-lod-label");
  if (lodEl) {
    const lod = getMainlineLod(cam.zoom);
    lodEl.textContent = `${lod.short} · ${lod.label}`;
  }
}

function focusMainlineNextStep(mlId, animate = true) {
  const vp = document.getElementById("ml-canvas-viewport");
  const stage = document.getElementById("ml-canvas-stage");
  if (!vp || !stage) return;
  const cam = _getMlCam(mlId);
  const vpRect = vp.getBoundingClientRect();
  const target = stage.querySelector("[data-ml-next-focus='1']") || stage.querySelector("[data-ml-branch-id]") || stage.querySelector("[data-ml-goal='1']");
  if (target) {
    // 计算目标元素在未缩放 stage 坐标系下的中心
    const stRect = stage.getBoundingClientRect();
    const tRect = target.getBoundingClientRect();
    const z = cam.zoom || 0.94;
    const tx = (tRect.left - stRect.left + tRect.width * 0.5) / z;
    const ty = (tRect.top - stRect.top + tRect.height * 0.5) / z;
    // 将“下一步”节点放在视口偏左中（约 36% X, 44% Y），让用户同时看到细枝、支流与汇流方向
    cam.x = Math.round(vpRect.width * 0.36 - tx * z);
    cam.y = Math.round(vpRect.height * 0.44 - ty * z);
  } else {
    cam.x = 20;
    cam.y = 16;
  }
  cam.initialized = true;
  if (animate) {
    stage.style.transition = "transform 0.26s cubic-bezier(0.22, 1, 0.36, 1)";
    applyMainlineCamera(mlId);
    setTimeout(() => { if (stage) stage.style.transition = ""; drawMainlineVeinsNow(); }, 280);
  } else {
    stage.style.transition = "";
    applyMainlineCamera(mlId);
  }
}

function fitMainlineCanvas(mlId) {
  const vp = document.getElementById("ml-canvas-viewport");
  const stage = document.getElementById("ml-canvas-stage");
  if (!vp || !stage) return;
  const cam = _getMlCam(mlId);
  const vpW = vp.clientWidth || 760;
  const vpH = vp.clientHeight || 480;
  const stW = stage.scrollWidth || 880;
  const stH = stage.scrollHeight || 460;
  const z = Math.max(0.5, Math.min(1.05, Math.min((vpW - 24) / stW, (vpH - 24) / stH)));
  cam.zoom = z;
  cam.x = Math.round((vpW - stW * z) * 0.5);
  cam.y = Math.round((vpH - stH * z) * 0.5);
  cam.initialized = true;
  stage.style.transition = "transform 0.24s ease";
  applyMainlineCamera(mlId);
  setTimeout(() => { if (stage) stage.style.transition = ""; drawMainlineVeinsNow(); }, 260);
}

/* ==================== SVG 倒置汇流树贝塞尔叶脉绘制引擎 ==================== */
function drawMainlineVeinsNow() {
  const stage = document.getElementById("ml-canvas-stage");
  const svg = document.getElementById("ml-vein-svg");
  if (!stage || !svg) return;
  const mlId = stage.getAttribute("data-ml-id") || UI.activeMainlineId || "";
  const cam = _getMlCam(mlId);
  const zoom = Number(cam.zoom || 1) || 1;
  const stRect = stage.getBoundingClientRect();
  const w = Math.max(stage.scrollWidth, Math.round(stRect.width / zoom));
  const h = Math.max(stage.scrollHeight, Math.round(stRect.height / zoom));
  svg.setAttribute("width", String(w));
  svg.setAttribute("height", String(h));
  svg.setAttribute("viewBox", `0 0 ${w} ${h}`);

  const relRect = (node) => {
    const r = node.getBoundingClientRect();
    return {
      left: (r.left - stRect.left) / zoom,
      right: (r.right - stRect.left) / zoom,
      top: (r.top - stRect.top) / zoom,
      bottom: (r.bottom - stRect.top) / zoom,
      cy: (r.top + r.height * 0.5 - stRect.top) / zoom
    };
  };

  const parts = [];
  const goalEl = stage.querySelector("[data-ml-goal='1']");
  const gRect = goalEl ? relRect(goalEl) : null;

  stage.querySelectorAll("[data-ml-branch-id]").forEach(brEl => {
    const bid = brEl.getAttribute("data-ml-branch-id");
    const brSt = brEl.getAttribute("data-ml-branch-status") || "active";
    const brPct = Number(brEl.getAttribute("data-ml-branch-pct") || 0);
    const bRect = relRect(brEl);

    // 1. 支流 → 主线终点锚点
    if (gRect) {
      const x1 = bRect.right;
      const y1 = bRect.cy;
      const x2 = gRect.left;
      const y2 = gRect.cy;
      const dx = Math.max(28, (x2 - x1) * 0.52);
      const stroke = brSt === "blocked"
        ? "#ef4444"
        : (brSt === "done" || brPct >= 100 ? "#2563eb" : "#60a5fa");
      const sw = brSt === "done" || brPct >= 100 ? 2.8 : 2.1;
      const dash = brSt === "blocked" ? ' stroke-dasharray="6 4"' : "";
      parts.push(`<path d="M ${x1.toFixed(1)} ${y1.toFixed(1)} C ${(x1 + dx).toFixed(1)} ${y1.toFixed(1)}, ${(x2 - dx).toFixed(1)} ${y2.toFixed(1)}, ${x2.toFixed(1)} ${y2.toFixed(1)}" fill="none" stroke="${stroke}" stroke-width="${sw}" stroke-linecap="round" opacity="0.88"${dash}/>`);
      parts.push(`<circle cx="${x1.toFixed(1)}" cy="${y1.toFixed(1)}" r="3.2" fill="${stroke}"/>`);
      parts.push(`<circle cx="${x2.toFixed(1)}" cy="${y2.toFixed(1)}" r="3.4" fill="${stroke}"/>`);
    }

    // 2. 上游执行细枝 → 所属支流
    stage.querySelectorAll(`[data-ml-leaf-branch="${CSS.escape(bid)}"]`).forEach(lfEl => {
      const lRect = relRect(lfEl);
      const lSt = lfEl.getAttribute("data-ml-leaf-status") || "pending";
      const x1 = lRect.right;
      const y1 = lRect.cy;
      const x2 = bRect.left;
      const y2 = bRect.cy;
      const dx = Math.max(24, (x2 - x1) * 0.55);
      let stroke = "#94a3b8";
      let dash = ' stroke-dasharray="4 4"';
      let sw = 1.5;
      if (lSt === "done") {
        stroke = "#2563eb";
        dash = "";
        sw = 2.0;
      } else if (lSt === "inbox") {
        stroke = "#f59e0b";
        dash = ' stroke-dasharray="5 3"';
        sw = 1.8;
      }
      parts.push(`<path d="M ${x1.toFixed(1)} ${y1.toFixed(1)} C ${(x1 + dx).toFixed(1)} ${y1.toFixed(1)}, ${(x2 - dx).toFixed(1)} ${y2.toFixed(1)}, ${x2.toFixed(1)} ${y2.toFixed(1)}" fill="none" stroke="${stroke}" stroke-width="${sw}" stroke-linecap="round" opacity="0.78"${dash}/>`);
      parts.push(`<circle cx="${x1.toFixed(1)}" cy="${y1.toFixed(1)}" r="2.5" fill="${stroke}"/>`);
    });
  });

  // 3. 地图式多级情报水系叶脉（L4要点 → L3周期 → L2信源聚落 → 支流）
  const intelNodesById = {};
  stage.querySelectorAll("[data-ml-intel-node-id]").forEach(elN => {
    const nid = elN.getAttribute("data-ml-intel-node-id");
    if (nid) intelNodesById[nid] = elN;
  });
  stage.querySelectorAll("[data-ml-intel-parent]").forEach(childEl => {
    const pKey = childEl.getAttribute("data-ml-intel-parent") || "";
    const level = Number(childEl.getAttribute("data-ml-intel-level") || 2);
    const hasUnread = childEl.getAttribute("data-ml-intel-unread") === "1";
    const isEmpty = childEl.getAttribute("data-ml-intel-empty") === "1";
    let parentEl = null;
    if (pKey.startsWith("br::")) {
      const targetBid = pKey.slice(4);
      parentEl = stage.querySelector(`[data-ml-branch-id="${CSS.escape(targetBid)}"]`);
    } else {
      parentEl = intelNodesById[pKey] || null;
    }
    if (!parentEl) return;
    const cRect = relRect(childEl);
    const pRect = relRect(parentEl);
    const x1 = cRect.right;
    const y1 = cRect.cy;
    const x2 = pRect.left;
    const y2 = pKey.startsWith("br::") ? (pRect.bottom - Math.min(28, pRect.bottom - pRect.cy)) : pRect.cy;
    const dx = Math.max(18, (x2 - x1) * 0.52);
    const stroke = level === 2 ? "#14b8a6" : (level === 3 ? "#0d9488" : "#2dd4bf");
    const sw = level === 2 ? 1.85 : (level === 3 ? 1.55 : 1.3);
    const dash = isEmpty ? ' stroke-dasharray="4 4"' : (level === 4 ? ' stroke-dasharray="3 3"' : "");
    parts.push(`<path d="M ${x1.toFixed(1)} ${y1.toFixed(1)} C ${(x1 + dx).toFixed(1)} ${y1.toFixed(1)}, ${(x2 - dx).toFixed(1)} ${y2.toFixed(1)}, ${x2.toFixed(1)} ${y2.toFixed(1)}" fill="none" stroke="${stroke}" stroke-width="${sw}" stroke-linecap="round" opacity="0.82"${dash}/>`);
    parts.push(`<circle cx="${x1.toFixed(1)}" cy="${y1.toFixed(1)}" r="${hasUnread ? "3.2" : "2.3"}" fill="${hasUnread ? "#f59e0b" : stroke}"/>`);
  });

  svg.innerHTML = parts.join("");
}

function scheduleDrawMainlineVeins() {
  requestAnimationFrame(() => {
    drawMainlineVeinsNow();
    setTimeout(drawMainlineVeinsNow, 80);
    const st = document.getElementById("ml-canvas-stage");
    if (st && typeof ResizeObserver !== "undefined") {
      if (_mlVeinObserver) { try { _mlVeinObserver.disconnect(); } catch (_) {} }
      _mlVeinObserver = new ResizeObserver(() => drawMainlineVeinsNow());
      _mlVeinObserver.observe(st);
    }
  });
}

/* ==================== 左侧主线目录栏 ==================== */
function renderMainlineSidebar() {
  const list = S.mainlines || [];
  const active = getActiveMainline();
  return el("aside", { className: "topic-sidebar" }, [
    el("div", { className: "topic-head" }, [
      el("span", { className: "topic-head-title", text: "主线脉络" }),
      el("button", {
        className: "btn btn-xs btn-primary",
        text: "＋ 新建",
        onClick: () => {
          UI.mainlineModal = { mode: "new_mainline", title: "", vision: "", deadline: "", useAi: true };
          render();
        }
      })
    ]),
    el("div", { className: "topic-list" }, [
      list.length ? el("div", { className: "topic-sec-label", text: `长期主线（${list.length}）` }) : null,
      ...(list.length
        ? list.map(ml => {
            const isAct = active && active.id === ml.id;
            const inbox = ((ml.stats && ml.stats.inboxCount) || 0) + ((ml.stats && ml.stats.intelUnread) || 0);
            const intelTot = (ml.stats && ml.stats.intelTotal) || 0;
            return el("button", {
              className: `ml-sidebar-item${isAct ? " active" : ""}`,
              onClick: () => { UI.activeMainlineId = ml.id; render(); }
            }, [
              el("div", { className: "ml-sidebar-top" }, [
                el("span", { className: "ml-sidebar-title", text: ml.title }),
                inbox > 0
                  ? el("span", { className: "pill pill-q2", style: { fontSize: "10.5px", padding: "0 6px" }, text: `${inbox} 新情报` })
                  : el("span", { style: { fontSize: "11px", fontWeight: "700", color: "var(--accent)" }, text: `${ml.progress || 0}%` })
              ]),
              el("div", { className: "ml-mini-bar" }, [
                el("div", { className: "ml-mini-bar-fill", style: { width: `${ml.progress || 0}%` } })
              ]),
              el("div", { className: "ml-sidebar-meta" }, [
                el("span", { text: `${(ml.branches || []).length} 支流 · ${(ml.stats && ml.stats.doneNodes) || 0}/${(ml.stats && ml.stats.totalNodes) || 0} 进度${intelTot ? ` · ${intelTot}情报` : ""}` }),
                el("span", { text: ml.deadline || (ml.status === "done" ? "已完成" : "推进中") })
              ])
            ]);
          })
        : [el("div", { style: { padding: "18px 10px", fontSize: "12px", color: "var(--fg-muted)", lineHeight: "1.65" }, text: "尚未建立长期主线。点击右上角「＋ 新建」，输入一句话目标即可让 AI 拆解出倒置汇流支流。" })])
    ])
  ]);
}

/* ==================== 地图式 5 级缩放情报水系渲染（L2信源 → L3周期 → L4要点 → L5原文溯源） ==================== */
function renderBranchIntelVein(ml, br, lod, isFocusBranch) {
  const isum = (br.intelSummary && typeof br.intelSummary === "object") ? br.intelSummary : { total: 0, unread: 0, sources: [] };
  const sources = isum.sources || [];
  if (!sources.length) return null;

  const expSrcMap = UI.mlExpandedSources || {};
  const expPerMap = UI.mlExpandedPeriods || {};
  const expRawMap = UI.mlExpandedRaw || {};
  const hasManualExp = sources.some(s => expSrcMap[`${br.id}::${s.sourceKey}`]);
  // L1 全景缩放 (< 72%) 时自动收拢，仅在支流卡上显示紧凑情报徽标（除非用户手动展开了某信源）
  if (lod.level < 2 && !hasManualExp) return null;

  const cacheEntry = _mlIntelCache[`${ml.id}::${br.id}`];
  const treeBranch = cacheEntry && cacheEntry.data ? cacheEntry.data : null;
  const archivePaths = (treeBranch && treeBranch.archivePaths) || (isum.latestRelPath ? [isum.latestRelPath] : []);
  const vName = (S.cfg && S.cfg.vaultName) || "应汐记忆库";

  const srcRows = sources.map((src, sIdx) => {
    const srcNodeId = `src::${br.id}::${src.sourceKey}`;
    const expKey = `${br.id}::${src.sourceKey}`;
    const autoOpenL3 = isFocusBranch && lod.level >= 3 && sIdx === 0 && (src.total > 0);
    const isSrcExpanded = !!expSrcMap[expKey] || autoOpenL3;
    if (isSrcExpanded && !cacheEntry) {
      fetchMainlineIntelTree(ml.id, br.id, false);
    }

    const isQ = src.platform === "qq";
    const srcCard = el("div", {
      className: `ml-intel-source-node plat-${src.platform || "wechat"}${isSrcExpanded ? " expanded" : ""}`,
      "data-ml-intel-node-id": srcNodeId,
      "data-ml-intel-parent": `br::${br.id}`,
      "data-ml-intel-level": "2",
      "data-ml-intel-unread": src.unread > 0 ? "1" : "0",
      "data-ml-intel-empty": src.total > 0 ? "0" : "1",
      title: "悬浮快览最新定制简报 · 点击展开/收起周期叶脉分支",
      onClick: (e) => {
        e.stopPropagation();
        _removeMainlineHoverPop();
        toggleMainlineIntelSource(ml.id, br.id, src.sourceKey);
      },
      onMouseenter: (e) => _showMainlineIntelHoverPop(e.currentTarget, ml, br, src),
      onMouseleave: () => _scheduleHideMainlineHoverPop(220)
    }, [
      el("div", { className: "ml-intel-src-head" }, [
        el("span", { className: "ml-intel-src-name" }, [
          el("span", { className: `ml-intel-src-dot${isQ ? " qq" : ""}` }),
          el("span", { text: `${isQ ? "QQ" : "微信"}·${src.sourceName}` })
        ]),
        el("div", { className: "ml-intel-src-badges" }, [
          src.unread > 0 ? el("span", { className: "ml-intel-unread-pill", text: `+${src.unread}新` }) : null,
          el("span", { className: "ml-intel-cnt-pill", text: src.total > 0 ? `${src.total}条` : "关注中" })
        ])
      ]),
      el("div", {
        className: "ml-intel-src-sub",
        text: src.latestTitle ? `${src.latestDate ? src.latestDate.slice(5) + " · " : ""}${src.latestTitle}` : "重点关注信源 · 悬浮快览 / 点击展开"
      })
    ]);

    if (!isSrcExpanded) {
      return el("div", { className: "ml-intel-source-row" }, [srcCard]);
    }

    // L3 周期简报层（周汇总节点）
    const treeSrc = treeBranch && Array.isArray(treeBranch.sources)
      ? treeBranch.sources.find(x => x.sourceKey === src.sourceKey)
      : null;

    let periodsCol = null;
    if (!treeBranch && cacheEntry && cacheEntry.loading) {
      periodsCol = el("div", { className: "ml-intel-period-node", "data-ml-intel-parent": srcNodeId, "data-ml-intel-level": "3" }, [
        el("div", { className: "ml-intel-period-meta", text: "正在按周期加载情报归档…" })
      ]);
    } else if (!treeSrc || !treeSrc.periods || !treeSrc.periods.length) {
      periodsCol = el("div", {
        className: "ml-intel-period-node",
        "data-ml-intel-parent": srcNodeId,
        "data-ml-intel-level": "3",
        "data-ml-intel-empty": "1",
        onClick: (e) => { e.stopPropagation(); jumpToSourceChat(src.chatName || src.sourceName, ""); }
      }, [
        el("div", { className: "ml-intel-period-title" }, [el("span", { text: "暂无归档情报" }), el("span", { className: "ml-intel-cnt-pill", text: "0条" })]),
        el("div", { className: "ml-intel-period-meta", text: "运行「目标雷达」后自动按周/日切片归档，点击可直达原聊天" })
      ]);
    } else {
      const periodRows = treeSrc.periods.slice(0, 8).map((per, pIdx) => {
        const perNodeId = `per::${br.id}::${src.sourceKey}::${per.periodKey}`;
        const pExpKey = `${br.id}::${src.sourceKey}::${per.periodKey}`;
        const autoOpenL4 = isFocusBranch && lod.level >= 4 && sIdx === 0 && pIdx === 0;
        const isPerExpanded = !!expPerMap[pExpKey] || autoOpenL4;

        const perCard = el("div", {
          className: `ml-intel-period-node${isPerExpanded ? " expanded" : ""}`,
          "data-ml-intel-node-id": perNodeId,
          "data-ml-intel-parent": srcNodeId,
          "data-ml-intel-level": "3",
          "data-ml-intel-unread": per.unread > 0 ? "1" : "0",
          title: "点击展开/收起该周期内的每日定制简报要点（L4）",
          onClick: (e) => {
            e.stopPropagation();
            toggleMainlineIntelPeriod(ml.id, br.id, src.sourceKey, per.periodKey);
          }
        }, [
          el("div", { className: "ml-intel-period-title" }, [
            el("span", { text: per.periodLabel || per.periodKey }),
            el("div", { className: "ml-intel-src-badges" }, [
              per.unread > 0 ? el("span", { className: "ml-intel-unread-pill", text: `+${per.unread}` }) : null,
              el("span", { className: "ml-intel-cnt-pill", text: `${per.total}条` })
            ])
          ]),
          el("div", { className: "ml-intel-period-meta", text: `${per.summary || ""} · ${isPerExpanded ? "点击收起" : "点击展开要点"}` })
        ]);

        if (!isPerExpanded) {
          return el("div", { className: "ml-intel-period-row" }, [perCard]);
        }

        // L4 每日要点层 + L5 原文溯源
        const flatItems = [];
        (per.days || []).forEach(dayObj => {
          (dayObj.items || []).forEach(it => flatItems.push(it));
        });
        const itemsCol = el("div", { className: "ml-intel-items-col" }, flatItems.slice(0, 12).map(it => {
          const showRaw = lod.level >= 5 || !!expRawMap[it.id];
          const isPromoted = it.status === "promoted";
          const isUnread = it.status === "unread";
          return el("div", {
            className: `ml-intel-item-node${isUnread ? " is-unread" : ""}${isPromoted ? " is-promoted" : ""}`,
            "data-ml-intel-parent": perNodeId,
            "data-ml-intel-level": "4",
            "data-ml-intel-unread": isUnread ? "1" : "0",
            onClick: (e) => e.stopPropagation()
          }, [
            el("div", { style: { display: "flex", alignItems: "center", justifyContent: "space-between", gap: "6px" } }, [
              el("div", { style: { display: "flex", alignItems: "center", gap: "5px" } }, [
                el("span", { className: `ml-intel-tag ${_intelTagClass(it.tag)}`, text: it.tag || "进展" }),
                el("span", { style: { fontSize: "10.5px", color: "var(--fg-muted)" }, text: `${(it.date || "").slice(5)}${it.speaker ? ` · ${it.speaker}` : ""}` })
              ]),
              isPromoted ? el("span", { style: { fontSize: "10px", fontWeight: "700", color: "var(--accent)" }, text: "已转执行任务" }) : null
            ]),
            el("div", { className: "ml-intel-item-title", text: it.title }),
            it.summary ? el("div", { className: "ml-intel-item-sum", text: it.summary }) : null,
            it.whyRelevant ? el("div", { style: { fontSize: "10.5px", color: "#0f766e", background: "rgba(13, 148, 136, 0.08)", padding: "3px 6px", borderRadius: "6px", lineHeight: "1.4" }, text: `关联依据：${it.whyRelevant}` }) : null,
            showRaw ? el("div", { className: "ml-intel-raw-box" }, [
              el("div", { style: { fontWeight: "700", marginBottom: "2px", color: "var(--fg-2)" }, text: `L5 原文溯源 · ${it.time || it.date || ""}${it.speaker ? ` · ${it.speaker}` : ""}` }),
              el("div", { text: it.rawExcerpt || it.summary || "（该条情报无额外原始上下文）" }),
              el("div", { style: { display: "flex", gap: "5px", marginTop: "5px" } }, [
                it.chatName ? el("button", {
                  className: "btn btn-xs btn-soft",
                  style: { padding: "1px 6px", fontSize: "10px" },
                  text: "跳原聊天 (±15条)",
                  onClick: () => jumpToSourceChat(it.chatName, it.rawExcerpt || it.title)
                }) : null,
                archivePaths[0] ? el("button", {
                  className: "btn btn-xs btn-soft",
                  style: { padding: "1px 6px", fontSize: "10px" },
                  text: "Obsidian 情报志",
                  onClick: () => post("openUrl", { url: `obsidian://open?vault=${encodeURIComponent(vName)}&file=${encodeURIComponent(archivePaths[0])}` })
                }) : null
              ])
            ]) : null,
            el("div", { className: "ml-intel-item-actions" }, [
              el("div", { style: { display: "flex", gap: "4px", flexWrap: "wrap" } }, [
                !isPromoted ? el("button", {
                  className: "btn btn-xs btn-primary",
                  style: { padding: "1px 6px", fontSize: "10px" },
                  title: "正式将此情报转化为执行轨进度任务（开始计入完成度）",
                  text: "转为任务",
                  onClick: async () => {
                    const res = await mainlinePost("/mainlines/intel/promote", { mainlineId: ml.id, branchId: br.id, intelId: it.id, addToQuadrant: false });
                    invalidateMainlineIntelCache(ml.id, br.id);
                    showToast(res && res.ok ? "已正式转化为支流执行任务" : ((res && res.error) || "转化失败"));
                    render();
                  }
                }) : null,
                el("button", {
                  className: "btn btn-xs btn-soft",
                  style: { padding: "1px 6px", fontSize: "10px" },
                  text: showRaw ? "收起原文" : "溯源",
                  onClick: () => toggleMainlineIntelRaw(it.id)
                }),
                el("button", {
                  className: "btn btn-xs btn-soft",
                  style: { padding: "1px 6px", fontSize: "10px" },
                  text: "问副驾驶",
                  onClick: () => sendIntelToMainlineCopilot(ml, br, it)
                })
              ]),
              el("div", { style: { display: "flex", gap: "3px" } }, [
                isUnread ? el("button", {
                  className: "btn btn-xs",
                  style: { padding: "1px 5px", fontSize: "10px" },
                  text: "已读",
                  onClick: async () => {
                    await mainlinePost("/mainlines/intel/mark", { mainlineId: ml.id, branchId: br.id, intelId: it.id, status: "read" });
                    invalidateMainlineIntelCache(ml.id, br.id);
                    render();
                  }
                }) : null,
                el("button", {
                  className: "btn btn-xs",
                  style: { padding: "1px 5px", fontSize: "10px" },
                  title: "归档隐藏此条情报",
                  text: "×",
                  onClick: async () => {
                    await mainlinePost("/mainlines/intel/mark", { mainlineId: ml.id, branchId: br.id, intelId: it.id, status: "archived" });
                    invalidateMainlineIntelCache(ml.id, br.id);
                    render();
                  }
                })
              ])
            ])
          ]);
        }));

        return el("div", { className: "ml-intel-period-row" }, [itemsCol, perCard]);
      });

      periodsCol = el("div", { className: "ml-intel-periods-col" }, periodRows);
    }

    return el("div", { className: "ml-intel-source-row" }, [periodsCol, srcCard]);
  });

  return el("div", { className: "ml-intel-section" }, [
    el("div", { className: "ml-track-label intel" }, [
      el("span", { className: "ml-lod-dot" }),
      el("span", { text: `情报水系（${isum.total || 0}条 · 不计入进度 · 悬浮快览 / 点击或放大逐级展开）` })
    ]),
    ...srcRows
  ]);
}

/* ==================== 倒置汇流画布渲染（支持拖拽平移、捏合/滚轮缩放、5级地图LOD、自动聚焦下一步） ==================== */
function renderMainlineGraphCanvas(ml) {
  const branches = ml.branches || [];
  const cam = _getMlCam(ml.id);
  const lod = getMainlineLod(cam.zoom);
  const focusBrId = UI.mlAutoLodFocusBranchId || (branches[0] ? branches[0].id : "");
  const pct = Number(ml.progress || 0);
  const circ = 2 * Math.PI * 34;
  const dashOff = circ * (1 - pct / 100);

  // 自动识别当前最优先的“下一步”焦点（优先有卡点支流 > 第一个未点亮节点 > 第一个推进中支流）
  let nextFocusLeafId = "";
  let nextFocusBranchId = "";
  const orderedBranches = [
    ...branches.filter(b => b.status === "blocked"),
    ...branches.filter(b => b.status !== "blocked" && b.status !== "done")
  ];
  for (const b of orderedBranches) {
    const firstPending = (b.nodes || []).find(n => n.status === "pending" || n.status === "inbox");
    if (firstPending) {
      nextFocusLeafId = firstPending.id;
      nextFocusBranchId = b.id;
      break;
    }
    if (!nextFocusBranchId) nextFocusBranchId = b.id;
  }

  const kindMeta = {
    todo: "四象限待办",
    chat: "聊天记录",
    radar: "雷达线索",
    note: "知识库笔记",
    artifact: "AI 产物",
    link: "外部资料",
    manual: "里程碑"
  };
  const brStatusLabel = { active: "推进中", blocked: "有卡点", done: "已汇入" };

  const goalHub = el("div", { className: "ml-goal-hub", "data-ml-goal": "1" }, [
    el("div", { className: "ml-ring-wrap" }, [
      (() => {
        const w = document.createElement("div");
        w.innerHTML = `<svg width="82" height="82" viewBox="0 0 82 82">
          <circle cx="41" cy="41" r="34" fill="none" stroke="rgba(148,163,184,0.22)" stroke-width="6"/>
          <circle cx="41" cy="41" r="34" fill="none" stroke="#2563eb" stroke-width="6" stroke-linecap="round"
            stroke-dasharray="${circ.toFixed(1)}" stroke-dashoffset="${dashOff.toFixed(1)}"
            transform="rotate(-90 41 41)"/>
        </svg>`;
        return w;
      })(),
      el("div", { className: "ml-ring-label", text: `${pct}%` })
    ]),
    el("div", { style: { display: "inline-flex", alignItems: "center", gap: "5px", fontSize: "11px", color: "var(--accent)", fontWeight: "700" } }, [
      typeof yingxiEmblemSvg === "function" ? yingxiEmblemSvg(15) : uiSvgNode("vein", 15),
      el("span", { text: "主线汇流终点" })
    ]),
    el("div", { className: "ml-goal-title", text: ml.title }),
    ml.vision ? el("div", { className: "ml-goal-vision", text: ml.vision }) : null,
    el("div", { className: "ml-goal-stats" }, [
      el("div", { className: "ml-goal-stat-box" }, [el("strong", { text: String(branches.length) }), el("span", { text: "汇流支流" })]),
      el("div", { className: "ml-goal-stat-box" }, [el("strong", { text: `${(ml.stats && ml.stats.doneNodes) || 0}/${(ml.stats && ml.stats.totalNodes) || 0}` }), el("span", { text: "已点亮枝节" })])
    ]),
    ml.deadline ? el("div", { className: "pill pill-due", style: { fontSize: "11px" }, text: `目标日 ${ml.deadline}` }) : null,
    el("button", {
      className: "btn btn-xs btn-soft",
      style: { width: "100%" },
      text: "编辑主线目标",
      onClick: () => {
        UI.mainlineModal = { mode: "edit_mainline", id: ml.id, title: ml.title, vision: ml.vision || "", deadline: ml.deadline || "", status: ml.status || "active" };
        render();
      }
    })
  ]);

  const branchRows = branches.map(br => {
    const nodes = br.nodes || [];
    const leafCol = el("div", { className: "ml-leaf-col" },
      nodes.length
        ? nodes.map(nd => {
            const isDone = nd.status === "done";
            const isInbox = nd.status === "inbox";
            const isNext = nextFocusLeafId && nd.id === nextFocusLeafId;
            const platCls = nd.platform ? ` plat-${nd.platform}` : "";
            const card = el("div", {
              className: `ml-leaf-card kind-${nd.kind || "manual"}${platCls}${isDone ? " is-done" : ""}${isInbox ? " is-inbox" : ""}${isNext ? " is-next-step" : ""}`,
              "data-ml-leaf-branch": br.id,
              "data-ml-leaf-status": nd.status || "pending",
              "data-ml-next-focus": isNext ? "1" : null
            }, [
              el("div", { className: "ml-leaf-head" }, [
                el("button", {
                  className: `ml-leaf-check${isDone ? " done" : ""}`,
                  title: isDone ? "取消点亮" : "点亮此枝节（同步推进主线进度）",
                  text: "✓",
                  onClick: async (e) => {
                    e.stopPropagation();
                    await mainlinePost("/mainlines/node/update", {
                      mainlineId: ml.id,
                      branchId: br.id,
                      nodeId: nd.id,
                      patch: { status: isDone ? "pending" : "done" }
                    });
                    if (nd.kind === "todo" && typeof pollTodosFromVault === "function") pollTodosFromVault(true);
                    render();
                  }
                }),
                el("div", { className: "ml-leaf-title", text: nd.title }),
                isNext ? el("span", { className: "ml-next-badge", text: "下一步" }) : null
              ]),
              nd.snippet ? el("div", { className: "ml-leaf-snip", text: nd.snippet }) : null,
              el("div", { className: "ml-leaf-foot" }, [
                el("span", {
                  className: `ml-leaf-tag${isInbox ? " inbox" : ""}`,
                  text: isInbox ? `待确认 · ${nd.sourceLabel || "雷达"}` : (nd.sourceLabel || kindMeta[nd.kind] || "节点")
                }),
                el("div", { style: { display: "flex", gap: "4px", alignItems: "center" } }, [
                  isInbox ? el("button", {
                    className: "btn btn-xs btn-primary",
                    style: { padding: "1px 6px", fontSize: "10.5px" },
                    text: "采纳",
                    onClick: async (e) => {
                      e.stopPropagation();
                      await mainlinePost("/mainlines/node/update", { mainlineId: ml.id, branchId: br.id, nodeId: nd.id, patch: { status: "pending" } });
                      showToast("已采纳并正式汇入支流");
                      render();
                    }
                  }) : null,
                  nd.chatName ? el("button", {
                    className: "btn btn-xs btn-soft",
                    style: { padding: "1px 6px", fontSize: "10.5px" },
                    text: "原聊天",
                    onClick: (e) => { e.stopPropagation(); jumpToSourceChat(nd.chatName, nd.snippet || nd.title); }
                  }) : null,
                  nd.relPath ? el("button", {
                    className: "btn btn-xs btn-soft",
                    style: { padding: "1px 6px", fontSize: "10.5px" },
                    text: "开笔记",
                    onClick: (e) => {
                      e.stopPropagation();
                      const vName = (S.cfg && S.cfg.vaultName) || "应汐记忆库";
                      post("openUrl", { url: `obsidian://open?vault=${encodeURIComponent(vName)}&file=${encodeURIComponent(nd.relPath)}` });
                    }
                  }) : null,
                  nd.url ? el("button", {
                    className: "btn btn-xs btn-soft",
                    style: { padding: "1px 6px", fontSize: "10.5px" },
                    text: "打开",
                    onClick: (e) => {
                      e.stopPropagation();
                      const u = String(nd.url);
                      post("openUrl", { url: /^[a-z]+:\/\//i.test(u) ? u : ("file://" + encodeURI(u)) });
                    }
                  }) : null,
                  el("button", {
                    className: "btn btn-xs",
                    style: { padding: "1px 5px", fontSize: "10.5px" },
                    text: isInbox ? "忽略" : "×",
                    title: isInbox ? "忽略此线索" : "移除该枝节",
                    onClick: async (e) => {
                      e.stopPropagation();
                      await mainlinePost("/mainlines/node/delete", { mainlineId: ml.id, branchId: br.id, nodeId: nd.id });
                      render();
                    }
                  })
                ])
              ])
            ]);
            return bindCardLongPressDrag(card, {
              kind: "selection",
              id: nd.id,
              label: nd.title,
              source: `主线「${ml.title}」· 支流「${br.title}」`,
              text: `${nd.title}${nd.snippet ? "\n" + nd.snippet : ""}`
            });
          })
        : [el("div", {
            className: "ml-leaf-empty",
            "data-ml-leaf-branch": br.id,
            "data-ml-leaf-status": "pending",
            text: "＋ 点击挂载上游待办、聊天或里程碑",
            onClick: () => openMountToMainlineModal(null, ml.id, br.id)
          })]
    );

    const brCard = el("div", {
      className: `ml-branch-card st-${br.status || "active"}`,
      "data-ml-branch-id": br.id,
      "data-ml-branch-status": br.status || "active",
      "data-ml-branch-pct": String(br.progress || 0)
    }, [
      el("div", { className: "ml-branch-head" }, [
        el("span", { className: "ml-branch-title", text: br.title }),
        el("span", { className: "ml-branch-pct", text: `${br.progress || 0}%` })
      ]),
      el("div", { className: "ml-mini-bar" }, [
        el("div", { className: "ml-mini-bar-fill", style: { width: `${br.progress || 0}%`, background: br.status === "blocked" ? "#ef4444" : undefined } })
      ]),
      el("div", { style: { display: "flex", alignItems: "center", justifyContent: "space-between", fontSize: "11px", color: "var(--fg-muted)" } }, [
        el("span", { text: `${brStatusLabel[br.status] || "推进中"}${br.owner ? ` · ${br.owner}` : ""}` }),
        el("span", { text: `${br.doneCount || 0}/${br.totalCount || 0} 点亮` })
      ]),
      (() => {
        const isum = (br.intelSummary && typeof br.intelSummary === "object") ? br.intelSummary : { total: 0, unread: 0, sourceCount: 0, sources: [] };
        if (lod.level < 2 && (isum.sourceCount > 0 || isum.total > 0)) {
          return el("button", {
            className: "ml-branch-intel-pill",
            title: "当前为 L1 全景视图 · 点击放大聚焦此支流的地图情报水系（不计入进度）",
            onClick: (e) => {
              e.stopPropagation();
              UI.mlAutoLodFocusBranchId = br.id;
              cam.zoom = 1.16;
              cam.lastLod = 3;
              fetchMainlineIntelTree(ml.id, br.id, false);
              render();
            }
          }, [
            el("span", { text: `情报 ${isum.total || 0} 条 · ${isum.sourceCount || 0} 信源` }),
            isum.unread > 0 ? el("span", { className: "ml-intel-unread-pill", text: `+${isum.unread} 新` }) : el("span", { text: "展开 ▸" })
          ]);
        }
        return null;
      })(),
      (br.keywords && br.keywords.length) ? el("div", { className: "ml-branch-kws" }, br.keywords.slice(0, 4).map(k => el("span", { className: "ml-kw-chip", text: `#${k}` }))) : null,
      el("div", { className: "ml-branch-actions" }, [
        el("button", {
          className: "btn btn-xs btn-soft",
          text: "＋ 挂节点",
          onClick: (e) => { e.stopPropagation(); openMountToMainlineModal(null, ml.id, br.id); }
        }),
        el("button", {
          className: "btn btn-xs",
          text: br.status === "blocked" ? "解除卡点" : (br.status === "done" ? "重开" : "标卡点"),
          onClick: async (e) => {
            e.stopPropagation();
            const nextSt = br.status === "blocked" ? "active" : (br.status === "done" ? "active" : "blocked");
            await mainlinePost("/mainlines/branch/save", { mainlineId: ml.id, branch: { id: br.id, status: nextSt } });
            render();
          }
        }),
        el("button", {
          className: "btn btn-xs",
          text: "编辑",
          onClick: (e) => {
            e.stopPropagation();
            UI.mainlineModal = {
              mode: "edit_branch",
              mainlineId: ml.id,
              id: br.id,
              title: br.title,
              owner: br.owner || "",
              status: br.status || "active",
              keywordsStr: (br.keywords || []).join(", "),
              sourcesStr: (br.sources || []).join(", ")
            };
            render();
          }
        })
      ])
    ]);

    const draggableBr = bindCardLongPressDrag(brCard, {
      kind: "selection",
      id: br.id,
      label: `支流·${br.title}`,
      source: `主线「${ml.title}」支流（${br.progress || 0}%）`,
      text: `支流「${br.title}」当前进度 ${br.progress || 0}%（${brStatusLabel[br.status] || "推进中"}），挂载节点：${nodes.map(x => x.title).join("；") || "暂无"}`
    });

    const intelVein = renderBranchIntelVein(ml, br, lod, br.id === focusBrId);
    const upstreamWrap = el("div", { className: "ml-upstream-wrap" }, [
      leafCol,
      intelVein
    ]);

    return el("div", { className: "ml-branch-row" }, [upstreamWrap, draggableBr]);
  });

  const svgNode = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svgNode.setAttribute("id", "ml-vein-svg");
  svgNode.setAttribute("class", "ml-vein-svg");

  const stage = el("div", {
    id: "ml-canvas-stage",
    className: "ml-canvas-stage",
    "data-ml-id": ml.id,
    style: { transform: `translate3d(${Math.round(cam.x)}px, ${Math.round(cam.y)}px, 0) scale(${cam.zoom.toFixed(3)})` }
  }, [
    svgNode,
    el("div", { className: "ml-branches-stack" },
      branchRows.length
        ? branchRows
        : [el("div", { className: "empty-box", style: { margin: "40px auto" } }, [
            el("div", { className: "empty-title", text: "这条主线还没有汇流支流" }),
            el("div", { className: "empty-desc", text: "添加 2~4 条关键推进支流（例如研发、内容、协作），之后把散落的待办与群聊线索挂上去，就能看到它们汇流推进到终点。" }),
            el("button", {
              className: "btn btn-sm btn-primary",
              text: "＋ 添加第一条支流",
              onClick: () => {
                UI.mainlineModal = { mode: "new_branch", mainlineId: ml.id, title: "", owner: "", status: "active", keywordsStr: "", sourcesStr: "" };
                render();
              }
            })
          ])]
    ),
    goalHub
  ]);

  const hud = el("div", { className: "ml-canvas-hud", onMousedown: e => e.stopPropagation() }, [
    el("span", {
      className: "ml-lod-pill",
      title: "地图式语义缩放比例尺：L1全景(<72%) → L2信源聚落 → L3周期简报(≥112%) → L4每日要点(≥142%) → L5原文溯源(≥168%)"
    }, [
      el("span", { className: "ml-lod-dot" }),
      el("span", { id: "ml-lod-label", text: `${lod.short} · ${lod.label}` })
    ]),
    el("button", {
      className: "btn btn-xs btn-soft",
      title: "将视口居中聚焦到当前最优先的下一步进度节点",
      text: "定位下一步",
      onClick: () => focusMainlineNextStep(ml.id, true)
    }),
    el("button", {
      className: "btn btn-xs btn-soft",
      title: "自适应缩放查看整棵汇流树全景",
      text: "全景",
      onClick: () => {
        fitMainlineCanvas(ml.id);
        _scheduleMainlineLodSync(ml.id);
      }
    }),
    el("button", {
      className: "btn btn-xs",
      text: "－",
      onClick: () => {
        cam.zoom = Math.max(0.45, +(cam.zoom - 0.16).toFixed(2));
        applyMainlineCamera(ml.id);
        drawMainlineVeinsNow();
        _scheduleMainlineLodSync(ml.id);
      }
    }),
    el("span", { id: "ml-zoom-pct", style: { fontSize: "11px", fontWeight: "700", minWidth: "38px", textAlign: "center", color: "var(--fg-2)" }, text: `${Math.round(cam.zoom * 100)}%` }),
    el("button", {
      className: "btn btn-xs",
      text: "＋",
      onClick: () => {
        cam.zoom = Math.min(2.1, +(cam.zoom + 0.16).toFixed(2));
        applyMainlineCamera(ml.id);
        drawMainlineVeinsNow();
        _scheduleMainlineLodSync(ml.id);
      }
    })
  ]);

  const viewport = el("div", { id: "ml-canvas-viewport", className: "ml-canvas-viewport" }, [
    stage,
    el("div", { className: "ml-canvas-hint", text: "拖拽空白处平移 · 捏合/⌘+滚轮缩放逐级展开情报（L1全景→L5溯源）· 悬浮信源秒看摘要" }),
    hud
  ]);

  // 空白处拖拽平移（不干扰卡片点击、长按拖拽引用、悬浮窗或按钮）
  viewport.addEventListener("mousedown", (e) => {
    if (e.button !== 0) return;
    if (e.target.closest("button, input, textarea, select, .ml-leaf-card, .ml-branch-card, .ml-goal-hub, .ml-canvas-hud, .ml-intel-source-node, .ml-intel-period-node, .ml-intel-item-node, .ml-intel-hover-pop")) return;
    _removeMainlineHoverPop();
    e.preventDefault();
    const startX = e.clientX;
    const startY = e.clientY;
    const origX = cam.x;
    const origY = cam.y;
    viewport.classList.add("panning");
    const onMove = (ev) => {
      cam.x = origX + (ev.clientX - startX);
      cam.y = origY + (ev.clientY - startY);
      applyMainlineCamera(ml.id);
    };
    const onUp = () => {
      document.removeEventListener("mousemove", onMove);
      document.removeEventListener("mouseup", onUp);
      viewport.classList.remove("panning");
    };
    document.addEventListener("mousemove", onMove);
    document.addEventListener("mouseup", onUp);
  });

  // 触控板双指平移 & 捏合 / ⌘+滚轮以光标为中心缩放（自动联动 L1~L5 地图层级）
  viewport.addEventListener("wheel", (e) => {
    if (e.target.closest(".ml-intel-hover-pop")) return;
    e.preventDefault();
    if (e.ctrlKey || e.metaKey) {
      _removeMainlineHoverPop();
      const rect = viewport.getBoundingClientRect();
      const mx = e.clientX - rect.left;
      const my = e.clientY - rect.top;
      const prevZ = cam.zoom;
      const factor = Math.exp(-e.deltaY * 0.008);
      const nextZ = Math.max(0.45, Math.min(2.1, prevZ * factor));
      const worldX = (mx - cam.x) / prevZ;
      const worldY = (my - cam.y) / prevZ;
      cam.zoom = nextZ;
      cam.x = mx - worldX * nextZ;
      cam.y = my - worldY * nextZ;
      applyMainlineCamera(ml.id);
      drawMainlineVeinsNow();
      _scheduleMainlineLodSync(ml.id);
    } else {
      cam.x -= e.deltaX;
      cam.y -= e.deltaY;
      applyMainlineCamera(ml.id);
    }
  }, { passive: false });

  requestAnimationFrame(() => {
    drawMainlineVeinsNow();
    if (!cam.initialized) {
      focusMainlineNextStep(ml.id, false);
    }
    setTimeout(drawMainlineVeinsNow, 80);
  });
  return viewport;
}

/* ==================== 清单视图渲染 ==================== */
function renderMainlineListView(ml) {
  const branches = ml.branches || [];
  if (!branches.length) {
    return el("div", { className: "quad-empty", style: { padding: "40px" }, text: "暂无支流，请点上方「＋ 新建支流」开始构建主线脉络。" });
  }
  return el("div", { className: "ml-list-wrap" }, branches.map(br =>
    el("div", { className: "ml-list-branch" }, [
      el("div", { className: "ml-branch-head" }, [
        el("div", { style: { display: "flex", alignItems: "center", gap: "8px" } }, [
          el("span", { className: "ml-branch-title", text: br.title }),
          el("span", { className: "pill pill-due", text: `${br.progress || 0}%` }),
          br.owner ? el("span", { style: { fontSize: "12px", color: "var(--fg-muted)" }, text: `协作者：${br.owner}` }) : null
        ]),
        el("div", { style: { display: "flex", gap: "6px" } }, [
          el("button", { className: "btn btn-xs btn-soft", text: "＋ 挂节点", onClick: () => openMountToMainlineModal(null, ml.id, br.id) }),
          el("button", {
            className: "btn btn-xs",
            text: "编辑支流",
            onClick: () => {
              UI.mainlineModal = {
                mode: "edit_branch",
                mainlineId: ml.id,
                id: br.id,
                title: br.title,
                owner: br.owner || "",
                status: br.status || "active",
                keywordsStr: (br.keywords || []).join(", "),
                sourcesStr: (br.sources || []).join(", ")
              };
              render();
            }
          })
        ])
      ]),
      ...(br.nodes && br.nodes.length
        ? br.nodes.map(nd => {
            const isDone = nd.status === "done";
            const isInbox = nd.status === "inbox";
            return el("div", { className: "todo-row" }, [
              el("button", {
                className: `todo-check${isDone ? " checked" : ""}`,
                text: "✓",
                onClick: async () => {
                  await mainlinePost("/mainlines/node/update", { mainlineId: ml.id, branchId: br.id, nodeId: nd.id, patch: { status: isDone ? "pending" : "done" } });
                  render();
                }
              }),
              el("div", { className: "todo-main" }, [
                el("div", { className: "todo-title", text: nd.title }),
                nd.snippet ? el("div", { className: "todo-note", text: nd.snippet }) : null,
                el("div", { className: "todo-tags" }, [
                  el("span", { className: `pill${isInbox ? " pill-q2" : " pill-due"}`, text: isInbox ? "待确认雷达线索" : (nd.sourceLabel || nd.kind) }),
                  nd.time ? el("span", { className: "pill pill-due", text: nd.time }) : null
                ])
              ]),
              el("div", { className: "todo-actions" }, [
                isInbox ? el("button", {
                  className: "btn btn-xs btn-primary",
                  text: "采纳汇入",
                  onClick: async () => {
                    await mainlinePost("/mainlines/node/update", { mainlineId: ml.id, branchId: br.id, nodeId: nd.id, patch: { status: "pending" } });
                    render();
                  }
                }) : null,
                nd.chatName ? el("button", { className: "btn btn-xs btn-soft", text: "原聊天", onClick: () => jumpToSourceChat(nd.chatName, nd.snippet || nd.title) }) : null,
                el("button", {
                  className: "btn btn-xs",
                  text: isInbox ? "忽略" : "移除",
                  onClick: async () => {
                    await mainlinePost("/mainlines/node/delete", { mainlineId: ml.id, branchId: br.id, nodeId: nd.id });
                    render();
                  }
                })
              ])
            ]);
          })
        : [el("div", { className: "quad-empty", text: "该支流暂未挂载执行节点" })]),
      (() => {
        const isum = (br.intelSummary && typeof br.intelSummary === "object") ? br.intelSummary : { total: 0, unread: 0, sources: [] };
        if (!isum.sources || !isum.sources.length) return null;
        const openKey = `list::${br.id}`;
        const isOpen = !!(UI.mlListIntelOpen && UI.mlListIntelOpen[openKey]);
        const cacheEntry = _mlIntelCache[`${ml.id}::${br.id}`];
        const treeBr = cacheEntry && cacheEntry.data ? cacheEntry.data : null;
        const vName = (S.cfg && S.cfg.vaultName) || "应汐记忆库";
        return el("div", { style: { marginTop: "6px", paddingTop: "8px", borderTop: "1px dashed rgba(20, 184, 166, 0.28)", display: "flex", flexDirection: "column", gap: "8px" } }, [
          el("div", { style: { display: "flex", alignItems: "center", justifyContent: "space-between", gap: "8px", flexWrap: "wrap" } }, [
            el("div", { style: { display: "flex", alignItems: "center", gap: "6px", flexWrap: "wrap" } }, [
              el("span", { className: "ml-lod-pill" }, [el("span", { className: "ml-lod-dot" }), el("span", { text: `情报水系 · ${isum.total || 0} 条（不计入进度）` })]),
              ...isum.sources.map(s => el("span", { className: `ml-src-chip${s.platform === "qq" ? " qq" : ""}`, text: `${s.sourceName} (${s.total || 0})`, onClick: () => jumpToSourceChat(s.chatName || s.sourceName, "") }))
            ]),
            el("div", { style: { display: "flex", gap: "5px" } }, [
              isum.latestRelPath ? el("button", {
                className: "btn btn-xs btn-soft",
                text: "Obsidian 情报志",
                onClick: () => post("openUrl", { url: `obsidian://open?vault=${encodeURIComponent(vName)}&file=${encodeURIComponent(isum.latestRelPath)}` })
              }) : null,
              el("button", {
                className: "btn btn-xs btn-soft",
                text: isOpen ? "收起情报归档" : "展开情报归档",
                onClick: () => {
                  if (!UI.mlListIntelOpen) UI.mlListIntelOpen = {};
                  UI.mlListIntelOpen[openKey] = !isOpen;
                  if (!isOpen) fetchMainlineIntelTree(ml.id, br.id, false);
                  render();
                }
              })
            ])
          ]),
          isOpen ? (
            !treeBr
              ? el("div", { style: { fontSize: "11.5px", color: "var(--fg-muted)" }, text: "正在加载冷存情报归档…" })
              : el("div", { style: { display: "flex", flexDirection: "column", gap: "8px" } }, (treeBr.sources || []).map(src =>
                  el("div", { style: { padding: "8px 10px", borderRadius: "9px", background: "var(--bg-subtle)", display: "flex", flexDirection: "column", gap: "6px" } }, [
                    el("div", { style: { display: "flex", alignItems: "center", justifyContent: "space-between", fontSize: "12px", fontWeight: "700" } }, [
                      el("span", { text: `${src.platform === "qq" ? "QQ" : "微信"} · ${src.sourceName}（${src.total} 条）` }),
                      el("button", { className: "btn btn-xs btn-soft", text: "跳原聊天", onClick: () => jumpToSourceChat(src.chatName || src.sourceName, "") })
                    ]),
                    ...(src.periods && src.periods.length
                      ? src.periods.slice(0, 6).map(per =>
                          el("div", { style: { paddingLeft: "8px", borderLeft: "2px solid rgba(20, 184, 166, 0.35)", display: "flex", flexDirection: "column", gap: "4px" } }, [
                            el("div", { style: { fontSize: "11.5px", fontWeight: "700", color: "var(--fg-2)" }, text: `${per.periodLabel} · ${per.summary}` }),
                            ...(per.days || []).flatMap(dy => (dy.items || []).map(it =>
                              el("div", { style: { display: "flex", alignItems: "flex-start", justifyContent: "space-between", gap: "8px", padding: "5px 8px", borderRadius: "7px", background: "var(--bg-card)", border: "1px solid var(--border)" } }, [
                                el("div", { style: { minWidth: 0, flex: 1 } }, [
                                  el("div", { style: { display: "flex", alignItems: "center", gap: "5px", marginBottom: "2px" } }, [
                                    el("span", { className: `ml-intel-tag ${_intelTagClass(it.tag)}`, text: it.tag || "进展" }),
                                    el("strong", { style: { fontSize: "12px" }, text: it.title }),
                                    el("span", { style: { fontSize: "10.5px", color: "var(--fg-muted)" }, text: `${it.date || ""}${it.speaker ? ` · ${it.speaker}` : ""}` })
                                  ]),
                                  it.summary ? el("div", { style: { fontSize: "11px", color: "var(--fg-muted)" }, text: it.summary }) : null
                                ]),
                                it.status === "promoted"
                                  ? el("span", { style: { fontSize: "10.5px", fontWeight: "700", color: "var(--accent)", flexShrink: 0 }, text: "已转任务" })
                                  : el("button", {
                                      className: "btn btn-xs btn-primary",
                                      style: { flexShrink: 0 },
                                      text: "转为任务",
                                      onClick: async () => {
                                        const res = await mainlinePost("/mainlines/intel/promote", { mainlineId: ml.id, branchId: br.id, intelId: it.id, addToQuadrant: false });
                                        invalidateMainlineIntelCache(ml.id, br.id);
                                        showToast(res && res.ok ? "已正式转化为支流执行任务" : "转化失败");
                                        render();
                                      }
                                    })
                              ])
                            ))
                          ])
                        )
                      : [el("div", { style: { fontSize: "11px", color: "var(--fg-muted)" }, text: "暂无归档情报，运行「目标雷达」后自动汇入。" })])
                  ])
                ))
          ) : null
        ]);
      })()
    ])
  ));
}

function openMainlineMetaModal(ml) {
  if (!ml) return;
  const meta = (ml.meta && typeof ml.meta === "object") ? ml.meta : {};
  const rp = (ml.radarProfile && typeof ml.radarProfile === "object") ? ml.radarProfile : {};
  UI.mainlineMetaModal = {
    mainlineId: ml.id,
    title: ml.title,
    background: meta.background || "",
    collaboratorsStr: (meta.collaborators || []).join(", "),
    linkedChats: (meta.linkedChats || []).map(c => ({ ...c })),
    resources: (meta.resources || []).map(r => ({ ...r })),
    strongAnchorsStr: (rp.strongAnchors || []).join(", "),
    weakSignalsStr: (rp.weakSignals || []).join(", "),
    negativeTermsStr: (rp.negativeTerms || []).join(", "),
    lookbackDays: rp.lookbackDays !== undefined ? Number(rp.lookbackDays) : 180,
    calibrating: false,
    chatSearch: "",
    noteSearch: "",
    newLinkTitle: "",
    newLinkTarget: "",
    newLinkKind: "link"
  };
  if (!S.wxSessions || !S.wxSessions.length) post("loadWxSessions");
  if (typeof hydrateVaultNotesFromServer === "function") hydrateVaultNotesFromServer(true);
  render();
}

function renderMainlineMetaBar(ml) {
  const meta = (ml.meta && typeof ml.meta === "object") ? ml.meta : {};
  const lchats = meta.linkedChats || [];
  const collabs = meta.collaborators || [];
  const resources = meta.resources || [];
  const hasAny = !!(meta.background || lchats.length || collabs.length || resources.length);
  const vName = (S.cfg && S.cfg.vaultName) || "应汐记忆库";
  const isExpanded = !!(UI.mlMetaExpanded && UI.mlMetaExpanded[ml.id]);
  const extraCount = (meta.background ? 1 : 0) + collabs.length + resources.length;

  const chips = [];
  if (!hasAny) {
    chips.push(el("span", { style: { fontSize: "12px", color: "var(--fg-muted)", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }, text: "尚未绑定主线直属群与参考资料 — 绑定后点击「全库回溯」即可自动反向衍生项目背景与检索画像" }));
  } else if (!isExpanded) {
    // 默认单行极简态：绝不挤压下方画布与底部控台！
    lchats.slice(0, 2).forEach(c => {
      const isQ = c.platform === "qq";
      chips.push(el("button", {
        className: `ml-meta-pill ${isQ ? "qq" : "wx"}`,
        style: { flexShrink: 0 },
        title: `主线直属群 · 点击跳转到「${c.title || c.chatName}」聊天记录`,
        text: `直属·${isQ ? "QQ" : "微信"}·${c.title || c.chatName}`,
        onClick: () => jumpToSourceChat(c.chatName || c.title, "")
      }));
    });
    if (meta.background) {
      chips.push(el("span", {
        className: "ml-meta-pill",
        style: { maxWidth: "240px" },
        title: meta.background,
        text: `背景：${meta.background}`,
        onClick: () => openMainlineMetaModal(ml)
      }));
    }
    if (collabs.length) {
      chips.push(el("span", {
        className: "ml-meta-pill",
        style: { flexShrink: 0 },
        title: `协作者：${collabs.join("、")}`,
        text: `协作 ${collabs.length} 人`,
        onClick: () => { if (!UI.mlMetaExpanded) UI.mlMetaExpanded = {}; UI.mlMetaExpanded[ml.id] = true; render(); }
      }));
    }
    if (resources.length) {
      chips.push(el("span", {
        className: "ml-meta-pill link",
        style: { flexShrink: 0 },
        title: `点击展开查看 ${resources.length} 项资料与参考链接`,
        text: `资料引用 ${resources.length} 项`,
        onClick: () => { if (!UI.mlMetaExpanded) UI.mlMetaExpanded = {}; UI.mlMetaExpanded[ml.id] = true; render(); }
      }));
    }
  } else {
    if (meta.background) {
      chips.push(el("span", {
        className: "ml-meta-pill",
        style: { maxWidth: "320px" },
        title: meta.background,
        text: `背景：${meta.background}`,
        onClick: () => openMainlineMetaModal(ml)
      }));
    }
    collabs.slice(0, 8).forEach(cb => {
      chips.push(el("span", {
        className: "ml-meta-pill",
        text: `协作 · ${cb}`,
        onClick: () => openMainlineMetaModal(ml)
      }));
    });
    lchats.slice(0, 6).forEach(c => {
      const isQ = c.platform === "qq";
      chips.push(el("button", {
        className: `ml-meta-pill ${isQ ? "qq" : "wx"}`,
        title: `主线直属群 · 点击跳转到「${c.title || c.chatName}」聊天记录`,
        text: `直属·${isQ ? "QQ" : "微信"}·${c.title || c.chatName}`,
        onClick: () => jumpToSourceChat(c.chatName || c.title, "")
      }));
    });
    resources.slice(0, 12).forEach(rs => {
      const isNote = rs.kind === "note";
      chips.push(el("button", {
        className: `ml-meta-pill ${isNote ? "note" : "link"}`,
        title: rs.target || rs.title,
        text: `${isNote ? "笔记" : "资料"} · ${rs.title || rs.target}`,
        onClick: () => {
          if (isNote && rs.target) {
            post("openUrl", { url: `obsidian://open?vault=${encodeURIComponent(vName)}&file=${encodeURIComponent(rs.target)}` });
          } else if (rs.target) {
            const u = String(rs.target);
            post("openUrl", { url: /^[a-z]+:\/\//i.test(u) ? u : ("file://" + encodeURI(u)) });
          }
        }
      }));
    });
  }

  return el("div", { className: `ml-meta-bar${isExpanded ? " expanded" : ""}` }, [
    el("div", { className: "ml-meta-chips" }, chips),
    el("div", { style: { display: "flex", alignItems: "center", gap: "5px", flexShrink: 0 } }, [
      (hasAny && extraCount > 0) ? el("button", {
        className: "btn btn-xs btn-soft",
        text: isExpanded ? "收起 ▴" : "展开资料 ▾",
        onClick: () => {
          if (!UI.mlMetaExpanded) UI.mlMetaExpanded = {};
          UI.mlMetaExpanded[ml.id] = !isExpanded;
          render();
        }
      }) : null,
      el("button", {
        className: "btn btn-xs btn-primary",
        text: hasAny ? "管理资料" : "＋ 绑定直属群 / 资料",
        onClick: () => openMainlineMetaModal(ml)
      })
    ])
  ]);
}

/* ==================== 主面板 + 右侧主线 AI 副驾驶 ==================== */
function renderMainlineMain() {
  const ml = getActiveMainline();
  const threadKey = ml ? `mainline::${ml.id}` : "mainline_copilot";
  const copilotMsgs = S.chatThreads[threadKey] || [];
  const copilotOpen = UI.topicCollabOpen.mainline_copilot !== false;
  const swapped = !!(copilotOpen && UI.mainlineCopilotSwapped);
  const viewMode = UI.mainlineViewMode || "graph";
  const zoom = Number(UI.mainlineZoom || 1) || 1;

  const header = renderMainHeader(
    ml ? `主线 · ${ml.title}` : "主线脉络（倒置汇流树）",
    ml
      ? `由散落细枝汇聚推向终极目标 · 当前总进度 ${ml.progress || 0}% · 双轨雷达独立扫描绝不干扰每日简报`
      : "建立你的长期推进主线，把分散的待办、群聊进度与跨群情报沿叶脉汇聚到最终目标",
    [
      ml ? el("button", {
        className: "btn btn-sm btn-primary",
        text: "增量雷达",
        title: "按单群水位线增量扫查最新聊天（新加入/新建群聊自动触发单群全量回溯），排入后台任务队列绝不阻塞界面",
        onClick: async () => {
          const m = getSessionModelEntry("mainline_copilot");
          const r = await mainlinePost("/mainlines/radar/enqueue", {
            mainlineId: ml.id,
            mainlineTitle: ml.title,
            mode: "incremental",
            engine: m.engine || "",
            model: m.model || ""
          });
          if (typeof pollTaskStateFromServer === "function") pollTaskStateFromServer(true);
          showToast((r && r.message) || (r && r.error) || "已排入增量雷达队列");
        }
      }) : null,
      ml ? el("button", {
        className: "btn btn-sm btn-soft",
        text: "全库回溯",
        title: "阶段A：先通读主线直属群反向衍生背景/资料引用/协作者/检索词典；阶段B：再全库跨群探索（独立于每日简报核心群）",
        onClick: async () => {
          const m = getSessionModelEntry("mainline_copilot");
          const lb = (ml.radarProfile && ml.radarProfile.lookbackDays !== undefined) ? ml.radarProfile.lookbackDays : 180;
          const r = await mainlinePost("/mainlines/radar/enqueue", {
            mainlineId: ml.id,
            mainlineTitle: ml.title,
            mode: "full",
            lookbackDays: lb,
            engine: m.engine || "",
            model: m.model || ""
          });
          if (typeof pollTaskStateFromServer === "function") pollTaskStateFromServer(true);
          showToast((r && r.message) || (r && r.error) || "已排入全库历史回溯队列");
        }
      }) : null,
      ml ? el("button", {
        className: "btn btn-sm btn-soft",
        text: "Obsidian 总览",
        title: "在 Obsidian 中打开自动生成的 Mermaid 汇流图与主线总览",
        onClick: () => {
          const vName = (S.cfg && S.cfg.vaultName) || "应汐记忆库";
          if (ml.relOverviewPath) {
            post("openUrl", { url: `obsidian://open?vault=${encodeURIComponent(vName)}&file=${encodeURIComponent(ml.relOverviewPath)}` });
          } else {
            post("openObsidian");
          }
        }
      }) : null,
      copilotOpen ? el("button", {
        className: `btn btn-sm${swapped ? " btn-primary" : " btn-soft"}`,
        text: swapped ? "⇄ 切回原位" : "⇄ 主副切换",
        onClick: () => { UI.mainlineCopilotSwapped = !UI.mainlineCopilotSwapped; render(); }
      }) : null,
      el("button", {
        className: `btn btn-sm${copilotOpen ? " btn-primary" : " btn-soft"}`,
        text: `${copilotOpen ? "AI 副驾驶" : "展开副驾驶"}${copilotMsgs.length ? ` (${copilotMsgs.length})` : ""}`,
        onClick: () => { UI.topicCollabOpen.mainline_copilot = !copilotOpen; render(); }
      })
    ]
  );

  const bodyNodes = [];
  if (!ml) {
    bodyNodes.push(
      el("div", { className: "empty-box", style: { maxWidth: "560px", marginTop: "48px" } }, [
        el("div", { style: { display: "flex", justifyContent: "center", marginBottom: "14px" } }, [
          typeof yingxiEmblemSvg === "function" ? yingxiEmblemSvg(40) : uiSvgNode("vein", 40)
        ]),
        el("div", { className: "empty-title", text: "建立你的第一条「主线脉络」" }),
        el("div", { className: "empty-desc", text: "输入一个长期推进目标（例如产品研发、带货链路搭建、年度计划），AI 会自动拆解出几条汇流支流与雷达关键词；随后你既可以手动挂接四象限待办和聊天线索，也可以让双轨目标雷达每天自动把相关进度与跨群情报汇入对应分支。" }),
        el("div", { style: { display: "flex", gap: "10px", justifyContent: "center", flexWrap: "wrap" } }, [
          el("button", {
            className: "btn btn-primary",
            text: "＋ AI 一键拆解并创建主线",
            onClick: () => {
              UI.mainlineModal = { mode: "new_mainline", title: "", vision: "", deadline: "", useAi: true };
              render();
            }
          }),
          el("button", {
            className: "btn btn-soft",
            text: "手动创建空白主线",
            onClick: () => {
              UI.mainlineModal = { mode: "new_mainline", title: "", vision: "", deadline: "", useAi: false };
              render();
            }
          })
        ])
      ])
    );
  } else {
    bodyNodes.push(
      renderMainlineMetaBar(ml),
      el("div", { className: "ml-toolbar" }, [
        el("div", { style: { display: "flex", alignItems: "center", gap: "8px", flexWrap: "wrap" } }, [
          el("div", { className: "segmented" }, [
            el("button", {
              className: `seg-btn${viewMode === "graph" ? " active" : ""}`,
              text: "倒置汇流图",
              onClick: () => { UI.mainlineViewMode = "graph"; render(); }
            }),
            el("button", {
              className: `seg-btn${viewMode === "list" ? " active" : ""}`,
              text: "支流清单",
              onClick: () => { UI.mainlineViewMode = "list"; render(); }
            })
          ]),
          el("button", {
            className: "btn btn-xs btn-soft",
            text: "＋ 新建支流",
            onClick: () => {
              UI.mainlineModal = { mode: "new_branch", mainlineId: ml.id, title: "", owner: "", status: "active", keywordsStr: "", sourcesStr: "" };
              render();
            }
          }),
          el("button", {
            className: "btn btn-xs btn-soft",
            text: "＋ 挂载待办 / 资料",
            onClick: () => openMountToMainlineModal(null, ml.id, "")
          })
        ]),
        viewMode === "graph" ? el("div", { style: { display: "flex", alignItems: "center", gap: "6px", fontSize: "11.5px", color: "var(--fg-muted)" } }, [
          (UI.mlExpandedSources && Object.keys(UI.mlExpandedSources).length) ? el("button", {
            className: "btn btn-xs btn-soft",
            text: "收起展开叶脉",
            onClick: () => {
              UI.mlExpandedSources = {};
              UI.mlExpandedPeriods = {};
              UI.mlExpandedRaw = {};
              render();
            }
          }) : null,
          el("button", {
            className: "btn btn-xs btn-soft",
            text: "聚焦下一步",
            onClick: () => focusMainlineNextStep(ml.id, true)
          }),
          el("button", {
            className: "btn btn-xs btn-soft",
            text: "适配全景",
            onClick: () => {
              fitMainlineCanvas(ml.id);
              _scheduleMainlineLodSync(ml.id);
            }
          })
        ]) : null
      ]),
      viewMode === "graph" ? renderMainlineGraphCanvas(ml) : renderMainlineListView(ml)
    );
  }

  const mainCol = el("div", {
    className: `todos-main-col${swapped ? " is-side" : ""}`,
    style: swapped ? { width: `${UI.rightPanelWidth}px` } : {}
  }, [
    el("div", { className: (ml && viewMode === "graph") ? "ml-graph-shell" : "workspace-scroll" }, bodyNodes)
  ]);

  if (!copilotOpen) {
    return el("section", { className: "main-pane" }, [header, mainCol]);
  }

  const copilotModel = getSessionModelEntry(threadKey);
  const rightCopilot = el("aside", {
    className: `collab-rail${swapped ? " is-main" : ""}`,
    style: swapped ? {} : { width: `${UI.rightPanelWidth}px` }
  }, [
    el("div", { className: "brf-archive-head" }, [
      el("div", { style: { display: "flex", alignItems: "center", gap: "7px", fontSize: "13px", fontWeight: "700" } }, [
        modelIconNode(copilotModel.icon, 16),
        el("span", { text: "主线 AI 副驾驶" })
      ]),
      el("div", { style: { display: "flex", gap: "5px", alignItems: "center" } }, [
        el("button", {
          className: "btn btn-xs btn-soft",
          text: "存 Obsidian",
          title: "将最新一条主线推进分析沉淀到 Obsidian 知识库",
          onClick: () => {
            const lastAi = [...copilotMsgs].reverse().find(x => x.role === "assistant" && x.text);
            if (!lastAi) { showToast("请先让主线副驾驶生成分析后再沉淀"); return; }
            post("saveNoteToObsidian", { chatName: `主线复盘·${ml ? ml.title : "主线脉络"}`, content: lastAi.text, source: "主线 AI 副驾驶", kind: "topic" });
          }
        }),
        el("button", { className: "btn btn-xs", text: "收起 ✕", onClick: () => { UI.topicCollabOpen.mainline_copilot = false; render(); } })
      ])
    ]),
    ...renderTopicCollabBody(
      threadKey,
      "直接在这里讨论主线方向、增删支流、校准雷达检索词，或让我启动全库回溯/将情报转为任务（我会生成变更提案卡供你一键应用）…",
      "主线可执行架构副驾驶",
      "支持直接对话修改主线目标与支流、校准雷达语义检索画像、调度全库回溯队列，以及研判雷达情报一键转为执行任务。",
      [
        { label: "校准检索画像并全库回溯", send: "帮我检查并校准当前主线的雷达语义检索画像（强锚点词、弱领域词与负向排除词），生成变更提案卡并顺带准备启动近180天全库历史回溯。" },
        { label: "调整方向与支流结构", send: "结合当前目标和进度，帮我审视现有支流划分是否合理，如果有更清晰的方向或需要拆解的新支流/里程碑，请直接给出可执行变更提案。" },
        { label: "研判情报并转任务", send: "帮我研判当前情报水系中最新未读的跨群线索与讨论要点，挑出最值得立刻推进的项，直接生成转为执行任务（并同步四象限）的提案卡。" },
        { label: "诊断卡点与下一步", send: "审视当前主线脉络的各条支流，指出哪里进展最慢或存在卡点，并给出本周最关键的 3 个推进动作。" }
      ]
    )
  ]);

  return el("section", { className: "main-pane" }, [
    header,
    el("div", { className: "brf-split-layout" },
      swapped
        ? [rightCopilot, makeRightPanelResizer(".todos-main-col.is-side"), mainCol]
        : [mainCol, makeRightPanelResizer(".collab-rail"), rightCopilot]
    )
  ]);
}

/* ==================== 新建/编辑主线与支流弹窗 ==================== */
function renderMainlineEditorModal() {
  const m = UI.mainlineModal;
  if (!m) return null;

  const isMl = m.mode === "new_mainline" || m.mode === "edit_mainline";
  const close = () => { UI.mainlineModal = null; render(); };

  const fields = [];
  if (isMl) {
    const tIn = el("input", { className: "field-input", placeholder: "主线名称（如：应汐 Windows 版发布 / 小红书带货起盘）", value: m.title || "", onInput: e => { m.title = e.target.value; } });
    tIn.value = m.title || "";
    const vIn = el("textarea", { className: "field-input", rows: "3", placeholder: "终极目标与预期成果（越清晰，AI 拆解支流与雷达匹配越精准）", value: m.vision || "", onInput: e => { m.vision = e.target.value; } });
    vIn.value = m.vision || "";
    const dIn = el("input", { className: "field-input", type: "date", value: m.deadline || "", onChange: e => { m.deadline = e.target.value; } });
    dIn.value = m.deadline || "";
    fields.push(
      el("div", {}, [el("div", { style: { fontSize: "12px", fontWeight: "600", marginBottom: "4px" }, text: "主线目标名称" }), tIn]),
      el("div", {}, [el("div", { style: { fontSize: "12px", fontWeight: "600", marginBottom: "4px" }, text: "终极愿景说明" }), vIn]),
      el("div", {}, [el("div", { style: { fontSize: "12px", fontWeight: "600", marginBottom: "4px" }, text: "预期达成日期（可选）" }), dIn])
    );
    if (m.mode === "new_mainline") {
      fields.push(el("label", { style: { display: "flex", alignItems: "center", gap: "7px", fontSize: "12.5px", cursor: "pointer" } }, [
        el("input", { type: "checkbox", checked: !!m.useAi, onChange: e => { m.useAi = e.target.checked; render(); } }),
        el("span", { text: "由 AI 自动拆解 3~4 条汇流支流并生成目标雷达关键词" })
      ]));
    }
  } else {
    const tIn = el("input", { className: "field-input", placeholder: "支流名称（如：前端开发 / 供应链对接 / 内容运营）", value: m.title || "", onInput: e => { m.title = e.target.value; } });
    tIn.value = m.title || "";
    const oIn = el("input", { className: "field-input", placeholder: "关键协作者姓名/昵称（可选，雷达会自动关注其动态）", value: m.owner || "", onInput: e => { m.owner = e.target.value; } });
    oIn.value = m.owner || "";
    const kIn = el("input", { className: "field-input", placeholder: "目标雷达关键词（逗号分隔，如：Windows, WebView2, 打包）", value: m.keywordsStr || "", onInput: e => { m.keywordsStr = e.target.value; } });
    kIn.value = m.keywordsStr || "";
    const sIn = el("input", { className: "field-input", placeholder: "关联微信/QQ 群聊或联系人（逗号分隔，可选）", value: m.sourcesStr || "", onInput: e => { m.sourcesStr = e.target.value; } });
    sIn.value = m.sourcesStr || "";
    fields.push(
      el("div", {}, [el("div", { style: { fontSize: "12px", fontWeight: "600", marginBottom: "4px" }, text: "支流名称" }), tIn]),
      el("div", {}, [el("div", { style: { fontSize: "12px", fontWeight: "600", marginBottom: "4px" }, text: "协作者（可选）" }), oIn]),
      el("div", {}, [el("div", { style: { fontSize: "12px", fontWeight: "600", marginBottom: "4px" }, text: "目标雷达关注关键词" }), kIn]),
      el("div", {}, [el("div", { style: { fontSize: "12px", fontWeight: "600", marginBottom: "4px" }, text: "重点关联群聊 / 联系人" }), sIn])
    );
  }

  return el("div", { className: "yx-modal-backdrop", onClick: close }, [
    el("div", { className: "yx-wizard-card", style: { width: "520px" }, onClick: e => e.stopPropagation() }, [
      el("div", { className: "yx-wizard-head" }, [
        el("div", { style: { fontSize: "15px", fontWeight: "700" }, text: m.mode === "new_mainline" ? "新建长期主线" : (m.mode === "edit_mainline" ? "编辑主线目标" : (m.mode === "new_branch" ? "新建汇流支流" : "编辑支流")) }),
        el("button", { className: "btn btn-xs btn-soft", text: "关闭", onClick: close })
      ]),
      el("div", { className: "yx-wizard-body" }, fields),
      el("div", { className: "yx-wizard-foot" }, [
        el("div", {}, [
          (m.mode === "edit_mainline" || m.mode === "edit_branch") ? el("button", {
            className: "btn btn-sm btn-danger",
            text: m.mode === "edit_mainline" ? "删除此主线" : "删除此支流",
            onClick: async () => {
              if (m.mode === "edit_mainline") await mainlinePost("/mainlines/delete", { id: m.id });
              else await mainlinePost("/mainlines/branch/delete", { mainlineId: m.mainlineId, branchId: m.id });
              close();
            }
          }) : null
        ]),
        el("div", { style: { display: "flex", gap: "8px" } }, [
          el("button", { className: "btn btn-sm btn-soft", text: "取消", onClick: close }),
          el("button", {
            className: "btn btn-sm btn-primary",
            disabled: !!m.busy,
            text: m.busy ? "处理中…" : "保存",
            onClick: async () => {
              if (!String(m.title || "").trim()) { showToast("请填写名称"); return; }
              m.busy = true;
              render();
              if (m.mode === "new_mainline" && m.useAi) {
                const mod = getSessionModelEntry("mainline_copilot");
                const r = await mainlinePost("/mainlines/ai_plan", { title: m.title.trim(), vision: m.vision || "", deadline: m.deadline || "", engine: mod.engine || "", model: mod.model || "" });
                showToast(r && r.ok ? `已创建主线并拆解支流：${m.title.trim()}` : ((r && r.error) || "创建失败"));
              } else if (isMl) {
                await mainlinePost("/mainlines/save", { id: m.id || "", title: m.title.trim(), vision: m.vision || "", deadline: m.deadline || "", status: m.status || "active" });
                showToast("主线已同步至 Obsidian「02_专题库/主线脉络」");
              } else {
                await mainlinePost("/mainlines/branch/save", {
                  mainlineId: m.mainlineId,
                  branch: { id: m.id || "", title: m.title.trim(), owner: m.owner || "", status: m.status || "active", keywords: m.keywordsStr || "", sources: m.sourcesStr || "" }
                });
                showToast("支流已保存");
              }
              close();
            }
          })
        ])
      ])
    ])
  ]);
}

/* ==================== 挂载上游细枝节点弹窗（支持待办 / 聊天 / 手动里程碑） ==================== */
function renderMountToMainlineModal() {
  const mm = UI.mountMainlineModal;
  if (!mm) return null;
  const close = () => { UI.mountMainlineModal = null; render(); };
  const mls = S.mainlines || [];
  const curMl = mls.find(x => x.id === mm.mainlineId) || mls[0];
  const branches = (curMl && curMl.branches) || [];
  if (curMl && !branches.some(b => b.id === mm.branchId)) {
    mm.branchId = branches.length ? branches[0].id : "";
  }

  const targetSelectors = el("div", { style: { display: "grid", gridTemplateColumns: "1fr 1fr", gap: "10px" } }, [
    el("div", {}, [
      el("div", { style: { fontSize: "11.5px", fontWeight: "600", marginBottom: "4px" }, text: "目标主线" }),
      el("select", {
        className: "field-input",
        onChange: e => {
          mm.mainlineId = e.target.value;
          const nextMl = mls.find(x => x.id === mm.mainlineId);
          mm.branchId = (nextMl && nextMl.branches && nextMl.branches[0]) ? nextMl.branches[0].id : "";
          render();
        }
      }, mls.map(x => el("option", { value: x.id, text: x.title, selected: curMl && curMl.id === x.id })))
    ]),
    el("div", {}, [
      el("div", { style: { fontSize: "11.5px", fontWeight: "600", marginBottom: "4px" }, text: "汇入支流" }),
      el("select", {
        className: "field-input",
        onChange: e => { mm.branchId = e.target.value; }
      }, branches.length
        ? branches.map(b => el("option", { value: b.id, text: b.title, selected: mm.branchId === b.id }))
        : [el("option", { value: "", text: "自动创建默认支流" })])
    ])
  ]);

  const tabBar = !mm.presetNode ? el("div", { className: "segmented", style: { flexWrap: "wrap" } }, [
    { k: "todo", t: "四象限待办" },
    { k: "chat", t: "设为关注群聊（信源）" },
    { k: "note", t: "Obsidian 笔记" },
    { k: "link", t: "外链 / 本地资料" },
    { k: "manual", t: "里程碑" }
  ].map(tb => el("button", {
    className: `seg-btn${mm.tab === tb.k ? " active" : ""}`,
    text: tb.t,
    onClick: () => {
      mm.tab = tb.k;
      if (tb.k === "chat" && (!S.wxSessions || !S.wxSessions.length)) post("loadWxSessions");
      if (tb.k === "note" && typeof hydrateVaultNotesFromServer === "function") hydrateVaultNotesFromServer(true);
      render();
    }
  }))) : null;

  const content = [];
  if (mm.tab === "todo" && !mm.presetNode) {
    const todos = allActiveTodos();
    content.push(el("div", { style: { display: "flex", flexDirection: "column", gap: "6px", maxHeight: "280px", overflowY: "auto" } },
      todos.length
        ? todos.map(it => el("div", { className: "yx-check-row", style: { padding: "8px 10px", borderRadius: "9px", border: "1px solid var(--border)", background: "var(--bg-canvas)" } }, [
            el("div", { style: { minWidth: 0, flex: 1 } }, [
              el("div", { style: { fontSize: "12.5px", fontWeight: "600", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }, text: it.name }),
              el("div", { style: { fontSize: "11px", color: "var(--fg-muted)" }, text: it.list || "待办" })
            ]),
            el("button", {
              className: "btn btn-xs btn-primary",
              text: "挂载",
              onClick: async () => {
                const r = await mainlinePost("/mainlines/node/add", {
                  mainlineId: curMl.id,
                  branchId: mm.branchId,
                  node: { kind: "todo", todoId: it.id, title: it.name, snippet: (it.body || "").slice(0, 140), sourceLabel: `四象限·${it.list || ""}`, status: "pending" }
                });
                showToast(r && r.added ? "已挂载到支流（勾选完成将自动点亮）" : "该待办已在这条支流上了");
                close();
              }
            })
          ]))
        : [el("div", { className: "quad-empty", text: "当前没有未完成的四象限待办" })]
    ));
  } else if (mm.tab === "chat" && !mm.presetNode) {
    const q = String(mm.chatQuery || "").trim().toLowerCase();
    const qIn = el("input", {
      id: "ml-mount-chat-q",
      className: "field-input",
      placeholder: "搜索微信/QQ 群聊或联系人名称…",
      value: mm.chatQuery || "",
      onInput: e => { mm.chatQuery = e.target.value; render(); }
    });
    qIn.value = mm.chatQuery || "";
    const sessAll = S.wxSessions || [];
    const sess = (q ? sessAll.filter(s => String(s.title || s.name || "").toLowerCase().includes(q)) : sessAll).slice(0, 60);
    content.push(
      qIn,
      el("div", { style: { display: "flex", flexDirection: "column", gap: "6px", maxHeight: "250px", overflowY: "auto" } },
        sess.length
          ? sess.map(s => {
              const isQ = s.platform === "qq" || /^\[QQ\]/i.test(s.title || s.name || "");
              const clean = String(s.title || s.name || "").replace(/^\[QQ\]\s*/i, "");
              return el("div", { className: "yx-check-row", style: { padding: "8px 10px", borderRadius: "9px", border: "1px solid var(--border)", background: "var(--bg-canvas)" } }, [
                el("div", { style: { minWidth: 0, flex: 1 } }, [
                  el("div", { style: { fontSize: "12.5px", fontWeight: "600", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }, text: `${isQ ? "QQ" : "微信"} · ${clean}` }),
                  el("div", { style: { fontSize: "11px", color: "var(--fg-muted)" }, text: `${s.msg_count || 0} 条消息` })
                ]),
                el("button", {
                  className: "btn btn-xs btn-primary",
                  text: "设为关注信源",
                  title: "将此群聊/联系人设为该主线与支流的重点关注信源（供目标雷达追踪，不占进度事件）",
                  onClick: async () => {
                    const cn = s.title || s.name || clean;
                    const plat = isQ ? "qq" : "wechat";
                    const curMeta = (curMl.meta && typeof curMl.meta === "object") ? { ...curMl.meta } : { background: "", collaborators: [], linkedChats: [], resources: [] };
                    const lc = Array.isArray(curMeta.linkedChats) ? [...curMeta.linkedChats] : [];
                    if (!lc.some(x => x.chatName === cn)) lc.push({ chatName: cn, title: clean, platform: plat });
                    curMeta.linkedChats = lc;
                    await mainlinePost("/mainlines/save", { id: curMl.id, meta: curMeta });
                    const brObj = (curMl.branches || []).find(b => b.id === mm.branchId);
                    if (brObj) {
                      const nextSrcs = Array.from(new Set([...(brObj.sources || []), cn]));
                      await mainlinePost("/mainlines/branch/save", { mainlineId: curMl.id, branch: { id: brObj.id, sources: nextSrcs } });
                    }
                    showToast(`已将「${clean}」设为重点关注信源（不计入进度分母）`);
                    close();
                  }
                })
              ]);
            })
          : [el("div", { className: "quad-empty", text: "未找到匹配的微信/QQ 会话" })]
      )
    );
  } else if (mm.tab === "note" && !mm.presetNode) {
    const q = String(mm.noteQuery || "").trim().toLowerCase();
    const qIn = el("input", {
      id: "ml-mount-note-q",
      className: "field-input",
      placeholder: "搜索 Obsidian 知识库笔记标题或路径…",
      value: mm.noteQuery || "",
      onInput: e => { mm.noteQuery = e.target.value; render(); }
    });
    qIn.value = mm.noteQuery || "";
    const notesAll = S.vaultNotes || [];
    const notes = (q ? notesAll.filter(n => `${n.title || ""} ${n.relPath || ""}`.toLowerCase().includes(q)) : notesAll).slice(0, 60);
    content.push(
      qIn,
      el("div", { style: { display: "flex", flexDirection: "column", gap: "6px", maxHeight: "250px", overflowY: "auto" } },
        notes.length
          ? notes.map(n => el("div", { className: "yx-check-row", style: { padding: "8px 10px", borderRadius: "9px", border: "1px solid var(--border)", background: "var(--bg-canvas)" } }, [
              el("div", { style: { minWidth: 0, flex: 1 } }, [
                el("div", { style: { fontSize: "12.5px", fontWeight: "600", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }, text: n.title || n.relPath }),
                el("div", { style: { fontSize: "11px", color: "var(--fg-muted)", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }, text: n.relPath || "" })
              ]),
              el("button", {
                className: "btn btn-xs btn-primary",
                text: "挂载笔记",
                onClick: async () => {
                  const r = await mainlinePost("/mainlines/node/add", {
                    mainlineId: curMl.id,
                    branchId: mm.branchId,
                    node: {
                      kind: "note",
                      title: n.title || n.relPath,
                      relPath: n.relPath || "",
                      snippet: (n.summary || "").slice(0, 160),
                      sourceLabel: "Obsidian 笔记",
                      status: "pending"
                    }
                  });
                  showToast(r && r.added ? `已挂载笔记「${n.title || n.relPath}」` : "该笔记已存在");
                  close();
                }
              })
            ]))
          : [el("div", { className: "quad-empty", text: "暂无匹配的 Obsidian 笔记" })]
      )
    );
  } else if (mm.tab === "link" && !mm.presetNode) {
    const tIn = el("input", { className: "field-input", placeholder: "资料名称（如：GitHub 仓库 / 接口文档 / 本地工程目录）", value: mm.title || "", onInput: e => { mm.title = e.target.value; } });
    tIn.value = mm.title || "";
    const uIn = el("input", { className: "field-input", placeholder: "网址（https://...）或本机路径（/Users/...）", value: mm.url || "", onInput: e => { mm.url = e.target.value; } });
    uIn.value = mm.url || "";
    const sIn = el("input", { className: "field-input", placeholder: "备注说明（可选）", value: mm.snippet || "", onInput: e => { mm.snippet = e.target.value; } });
    sIn.value = mm.snippet || "";
    content.push(
      el("div", {}, [el("div", { style: { fontSize: "12px", fontWeight: "600", marginBottom: "4px" }, text: "资料名称" }), tIn]),
      el("div", {}, [el("div", { style: { fontSize: "12px", fontWeight: "600", marginBottom: "4px" }, text: "链接或本地文件路径" }), uIn]),
      el("div", {}, [el("div", { style: { fontSize: "12px", fontWeight: "600", marginBottom: "4px" }, text: "说明（可选）" }), sIn])
    );
  } else {
    const tIn = el("input", { className: "field-input", placeholder: "节点标题（如：完成首轮原型评审）", value: mm.title || "", onInput: e => { mm.title = e.target.value; } });
    tIn.value = mm.title || "";
    const sIn = el("textarea", { className: "field-input", rows: "3", placeholder: "补充说明 / 原文摘要（可选）", value: mm.snippet || "", onInput: e => { mm.snippet = e.target.value; } });
    sIn.value = mm.snippet || "";
    content.push(
      el("div", {}, [el("div", { style: { fontSize: "12px", fontWeight: "600", marginBottom: "4px" }, text: "枝节标题" }), tIn]),
      el("div", {}, [el("div", { style: { fontSize: "12px", fontWeight: "600", marginBottom: "4px" }, text: "背景摘要（可选）" }), sIn])
    );
  }

  return el("div", { className: "yx-modal-backdrop", onClick: close }, [
    el("div", { className: "yx-wizard-card", style: { width: "580px" }, onClick: e => e.stopPropagation() }, [
      el("div", { className: "yx-wizard-head" }, [
        el("div", { style: { fontSize: "15px", fontWeight: "700" }, text: mm.presetNode ? "挂入主线脉络" : "挂载上游细枝节点" }),
        el("button", { className: "btn btn-xs btn-soft", text: "关闭", onClick: close })
      ]),
      el("div", { className: "yx-wizard-body" }, [targetSelectors, tabBar, ...content]),
      (mm.tab === "manual" || mm.tab === "link" || mm.presetNode) ? el("div", { className: "yx-wizard-foot" }, [
        el("span", {}),
        el("div", { style: { display: "flex", gap: "8px" } }, [
          el("button", { className: "btn btn-sm btn-soft", text: "取消", onClick: close }),
          el("button", {
            className: "btn btn-sm btn-primary",
            text: (mm.presetNode && mm.presetNode.kind === "chat_source") ? "设为关注信源" : "确认挂载",
            onClick: async () => {
              if (mm.presetNode && mm.presetNode.kind === "chat_source") {
                const cn = mm.presetNode.chatName || mm.title.trim();
                const clean = String(cn).replace(/^\[QQ\]\s*/i, "");
                const plat = mm.presetNode.platform || (/^\[QQ\]/i.test(cn) ? "qq" : "wechat");
                const curMeta = (curMl.meta && typeof curMl.meta === "object") ? { ...curMl.meta } : { background: "", collaborators: [], linkedChats: [], resources: [] };
                const lc = Array.isArray(curMeta.linkedChats) ? [...curMeta.linkedChats] : [];
                if (!lc.some(x => x.chatName === cn)) lc.push({ chatName: cn, title: clean, platform: plat });
                curMeta.linkedChats = lc;
                await mainlinePost("/mainlines/save", { id: curMl.id, meta: curMeta });
                const brObj = (curMl.branches || []).find(b => b.id === mm.branchId);
                if (brObj) {
                  const nextSrcs = Array.from(new Set([...(brObj.sources || []), cn]));
                  await mainlinePost("/mainlines/branch/save", { mainlineId: curMl.id, branch: { id: brObj.id, sources: nextSrcs } });
                }
                showToast(`已将「${clean}」设为该主线与支流的重点关注信源（不计入进度分母）`);
                close();
                return;
              }
              if (!String(mm.title || "").trim()) { showToast("请填写节点标题"); return; }
              const baseNode = mm.presetNode ? { ...mm.presetNode } : { kind: mm.tab === "link" ? "link" : (mm.kind || "manual") };
              baseNode.title = mm.title.trim();
              baseNode.snippet = (mm.snippet || "").trim();
              if (mm.tab === "link") {
                baseNode.url = (mm.url || "").trim();
                baseNode.sourceLabel = "外部资料";
              }
              if (!baseNode.status) baseNode.status = "pending";
              const r = await mainlinePost("/mainlines/node/add", { mainlineId: curMl.id, branchId: mm.branchId, node: baseNode });
              showToast(r && r.added ? "已挂载至主线支流" : "该节点已存在");
              close();
            }
          })
        ])
      ]) : null
    ])
  ]);
}

/* ==================== 项目基本信息与资料弹窗（核心群聊/协作者/Obsidian笔记/外链） ==================== */
function renderMainlineMetaModal() {
  const mm = UI.mainlineMetaModal;
  if (!mm) return null;
  const close = () => { UI.mainlineMetaModal = null; render(); };

  const bgIn = el("textarea", {
    className: "field-input",
    rows: "3",
    placeholder: "填写项目背景、核心约束、技术栈或目标受众（目标雷达与主线 AI 副驾驶会自动读取）",
    value: mm.background || "",
    onInput: e => { mm.background = e.target.value; }
  });
  bgIn.value = mm.background || "";

  const colIn = el("input", {
    className: "field-input",
    placeholder: "核心协作者姓名/昵称（逗号分隔，目标雷达会自动追踪他们的群聊与私聊进展）",
    value: mm.collaboratorsStr || "",
    onInput: e => { mm.collaboratorsStr = e.target.value; }
  });
  colIn.value = mm.collaboratorsStr || "";

  const chatSearchIn = el("input", {
    id: "ml-meta-chat-search",
    className: "field-input",
    placeholder: "搜索微信/QQ 群聊或联系人并点选加入核心关联…",
    value: mm.chatSearch || "",
    onInput: e => { mm.chatSearch = e.target.value; render(); }
  });
  chatSearchIn.value = mm.chatSearch || "";

  const cq = String(mm.chatSearch || "").trim().toLowerCase();
  const sessPool = (S.wxSessions || []).filter(s => !cq || String(s.title || s.name || "").toLowerCase().includes(cq)).slice(0, 18);

  const noteSearchIn = el("input", {
    id: "ml-meta-note-search",
    className: "field-input",
    placeholder: "搜索 Obsidian 笔记一键挂载为项目参考资料…",
    value: mm.noteSearch || "",
    onInput: e => { mm.noteSearch = e.target.value; render(); }
  });
  noteSearchIn.value = mm.noteSearch || "";
  const nq = String(mm.noteSearch || "").trim().toLowerCase();
  const notePool = (S.vaultNotes || []).filter(n => !nq || `${n.title || ""} ${n.relPath || ""}`.toLowerCase().includes(nq)).slice(0, 12);

  const linkTitleIn = el("input", { className: "field-input", style: { flex: "1" }, placeholder: "资料标题（如：设计稿 / GitHub）", value: mm.newLinkTitle || "", onInput: e => { mm.newLinkTitle = e.target.value; } });
  linkTitleIn.value = mm.newLinkTitle || "";
  const linkTargetIn = el("input", { className: "field-input", style: { flex: "1.4" }, placeholder: "https://... 或本地文件路径", value: mm.newLinkTarget || "", onInput: e => { mm.newLinkTarget = e.target.value; } });
  linkTargetIn.value = mm.newLinkTarget || "";

  return el("div", { className: "yx-modal-backdrop", onClick: close }, [
    el("div", { className: "yx-wizard-card", style: { width: "680px", maxHeight: "88vh" }, onClick: e => e.stopPropagation() }, [
      el("div", { className: "yx-wizard-head" }, [
        el("div", {}, [
          el("div", { style: { fontSize: "15.5px", fontWeight: "700" }, text: `项目基本信息与资料 · ${mm.title}` }),
          el("div", { style: { fontSize: "11.5px", color: "var(--fg-muted)" }, text: "保存后自动写入 Obsidian「主线总览.md」，并同步喂给目标雷达与主线 AI 副驾驶" })
        ]),
        el("button", { className: "btn btn-xs btn-soft", text: "关闭", onClick: close })
      ]),
      el("div", { className: "yx-wizard-body" }, [
        el("div", { className: "yx-check-card" }, [
          el("div", { style: { fontSize: "13px", fontWeight: "700" }, text: "1. 项目背景与核心协作者" }),
          bgIn,
          colIn
        ]),
        el("div", { className: "yx-check-card" }, [
          el("div", { style: { fontSize: "13px", fontWeight: "700" }, text: `2. 绑定主线直属微信 / QQ 群聊（已绑 ${mm.linkedChats.length} 个 · 独立于每日简报核心群）` }),
          mm.linkedChats.length ? el("div", { style: { display: "flex", gap: "6px", flexWrap: "wrap" } }, mm.linkedChats.map(c =>
            el("button", {
              className: `ml-meta-pill ${c.platform === "qq" ? "qq" : "wx"}`,
              title: "点击取消关联",
              text: `${c.platform === "qq" ? "QQ" : "微信"} · ${c.title || c.chatName} ×`,
              onClick: () => { mm.linkedChats = mm.linkedChats.filter(x => x.chatName !== c.chatName); render(); }
            })
          )) : null,
          chatSearchIn,
          el("div", { style: { display: "flex", gap: "5px", flexWrap: "wrap", maxHeight: "105px", overflowY: "auto" } }, sessPool.map(s => {
            const cn = s.title || s.name || "";
            const isQ = s.platform === "qq" || /^\[QQ\]/i.test(cn);
            const clean = cn.replace(/^\[QQ\]\s*/i, "");
            const picked = mm.linkedChats.some(x => x.chatName === cn);
            return el("button", {
              className: `chip${picked ? " active" : ""}`,
              style: picked ? { background: "var(--accent-soft)", color: "var(--accent)", borderColor: "var(--accent)" } : {},
              text: `${picked ? "✓ " : "＋ "}${isQ ? "QQ" : "微信"}·${clean.slice(0, 18)}`,
              onClick: () => {
                if (picked) mm.linkedChats = mm.linkedChats.filter(x => x.chatName !== cn);
                else mm.linkedChats.push({ chatName: cn, title: clean, platform: isQ ? "qq" : "wechat" });
                render();
              }
            });
          }))
        ]),
        el("div", { className: "yx-check-card" }, [
          el("div", { style: { fontSize: "13px", fontWeight: "700" }, text: `3. 挂载项目资料（Obsidian 笔记 / 外链 / 本地路径 · ${mm.resources.length} 项）` }),
          mm.resources.length ? el("div", { style: { display: "flex", flexDirection: "column", gap: "5px" } }, mm.resources.map(rs =>
            el("div", { className: "yx-check-row", style: { padding: "6px 9px", borderRadius: "8px", background: "var(--bg-card)", border: "1px solid var(--border)" } }, [
              el("div", { style: { minWidth: 0, flex: 1, fontSize: "12px" } }, [
                el("strong", { text: `[${rs.kind === "note" ? "笔记" : "资料"}] ${rs.title}` }),
                el("div", { style: { fontSize: "11px", color: "var(--fg-muted)", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }, text: rs.target })
              ]),
              el("button", { className: "btn btn-xs", text: "移除", onClick: () => { mm.resources = mm.resources.filter(x => x.id !== rs.id); render(); } })
            ])
          )) : null,
          noteSearchIn,
          notePool.length ? el("div", { style: { display: "flex", gap: "5px", flexWrap: "wrap", maxHeight: "88px", overflowY: "auto" } }, notePool.map(n => {
            const added = mm.resources.some(r => r.kind === "note" && r.target === n.relPath);
            return el("button", {
              className: "chip",
              text: `${added ? "✓ " : "＋ 笔记·"}${String(n.title || n.relPath).slice(0, 20)}`,
              onClick: () => {
                if (!added) mm.resources.push({ id: "res_" + Date.now() + "_" + Math.random().toString(36).slice(2, 5), kind: "note", title: n.title || n.relPath, target: n.relPath });
                render();
              }
            });
          })) : null,
          el("div", { style: { display: "flex", gap: "6px", flexWrap: "wrap", alignItems: "center", marginTop: "4px" } }, [
            linkTitleIn,
            linkTargetIn,
            el("button", {
              className: "btn btn-xs btn-soft",
              text: "＋ 添加外链/路径",
              onClick: () => {
                const tg = String(mm.newLinkTarget || "").trim();
                const tt = String(mm.newLinkTitle || "").trim() || tg;
                if (!tg) { showToast("请填写链接或本地路径"); return; }
                mm.resources.push({ id: "res_" + Date.now(), kind: /^https?:\/\//i.test(tg) ? "link" : "file", title: tt, target: tg });
                mm.newLinkTitle = "";
                mm.newLinkTarget = "";
                render();
              }
            })
          ])
        ]),
        el("div", { className: "yx-check-card" }, [
          el("div", { style: { display: "flex", alignItems: "center", justifyContent: "space-between", gap: "8px" } }, [
            el("div", { style: { fontSize: "13px", fontWeight: "700" }, text: "4. 雷达语义检索画像（P1/P2 跨群精准定位，也可直接在右侧副驾驶对话校准）" }),
            el("button", {
              className: "btn btn-xs btn-soft",
              disabled: !!mm.calibrating,
              text: mm.calibrating ? "AI 校准中…" : "AI 一键生成/校准",
              onClick: async () => {
                mm.calibrating = true;
                render();
                const mod = getSessionModelEntry("mainline_copilot");
                const r = await mainlinePost("/mainlines/radar/profile", {
                  mainlineId: mm.mainlineId,
                  autoGenerate: true,
                  engine: mod.engine || "",
                  model: mod.model || ""
                });
                mm.calibrating = false;
                if (r && r.ok && r.radarProfile) {
                  mm.strongAnchorsStr = (r.radarProfile.strongAnchors || []).join(", ");
                  mm.weakSignalsStr = (r.radarProfile.weakSignals || []).join(", ");
                  mm.negativeTermsStr = (r.radarProfile.negativeTerms || []).join(", ");
                  showToast("已由 AI 自动生成精准语义检索画像");
                }
                render();
              }
            })
          ]),
          (() => {
            const sIn = el("input", { className: "field-input", placeholder: "强锚点词（命中1个即触发，逗号分隔，如：MCP, 世界引擎, ReactFlow）", value: mm.strongAnchorsStr || "", onInput: e => { mm.strongAnchorsStr = e.target.value; } });
            sIn.value = mm.strongAnchorsStr || "";
            const wIn = el("input", { className: "field-input", placeholder: "弱领域词（同段讨论共现≥2个才触发，如：画布, 缩放, 节点, 渲染）", value: mm.weakSignalsStr || "", onInput: e => { mm.weakSignalsStr = e.target.value; } });
            wIn.value = mm.weakSignalsStr || "";
            const nIn = el("input", { className: "field-input", placeholder: "负向排除词（命中且无强锚点时过滤，如：优惠券, 返利, 美工, 油画）", value: mm.negativeTermsStr || "", onInput: e => { mm.negativeTermsStr = e.target.value; } });
            nIn.value = mm.negativeTermsStr || "";
            const lbSel = el("select", {
              className: "field-input",
              style: { width: "170px" },
              onChange: e => { mm.lookbackDays = Number(e.target.value); }
            }, [
              el("option", { value: "90", text: "P1/P2 回溯近 90 天", selected: Number(mm.lookbackDays) === 90 }),
              el("option", { value: "180", text: "P1/P2 回溯近 180 天（推荐）", selected: Number(mm.lookbackDays) === 180 }),
              el("option", { value: "365", text: "P1/P2 回溯近 1 年", selected: Number(mm.lookbackDays) === 365 }),
              el("option", { value: "0", text: "P1/P2 不限时间（全史）", selected: Number(mm.lookbackDays) === 0 })
            ]);
            lbSel.value = String(mm.lookbackDays !== undefined ? mm.lookbackDays : 180);
            return el("div", { style: { display: "flex", flexDirection: "column", gap: "6px" } }, [
              sIn,
              wIn,
              nIn,
              el("div", { style: { display: "flex", alignItems: "center", justifyContent: "space-between", gap: "8px", flexWrap: "wrap" } }, [
                el("span", { style: { fontSize: "11px", color: "var(--fg-muted)" }, text: "注：主线直属群（P0，独立于日报核心群）会优先全史通读并反向衍生背景、资料与检索词" }),
                lbSel
              ])
            ]);
          })()
        ])
      ]),
      el("div", { className: "yx-wizard-foot" }, [
        el("span", { style: { fontSize: "11.5px", color: "var(--fg-muted)" }, text: "所有信息实时保存在 02_专题库/主线脉络/<主线名>/" }),
        el("div", { style: { display: "flex", gap: "8px" } }, [
          el("button", { className: "btn btn-sm btn-soft", text: "取消", onClick: close }),
          el("button", {
            className: "btn btn-sm btn-primary",
            text: "保存基本信息与检索画像",
            onClick: async () => {
              await mainlinePost("/mainlines/save", {
                id: mm.mainlineId,
                meta: {
                  background: mm.background || "",
                  collaborators: mm.collaboratorsStr || "",
                  linkedChats: mm.linkedChats || [],
                  resources: mm.resources || []
                },
                radarProfile: {
                  strongAnchors: mm.strongAnchorsStr || "",
                  weakSignals: mm.weakSignalsStr || "",
                  negativeTerms: mm.negativeTermsStr || "",
                  lookbackDays: Number(mm.lookbackDays !== undefined ? mm.lookbackDays : 180)
                }
              });
              showToast("项目基本信息与雷达检索画像已同步至 Obsidian");
              close();
            }
          })
        ])
      ])
    ])
  ]);
}
