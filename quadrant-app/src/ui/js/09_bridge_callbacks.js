function _wxSessionsSig(arr) {
  if (!Array.isArray(arr)) return "";
  return arr.length + "::" + arr.slice(0, 120).map(s => `${s.username || ""}|${s.title || s.name || ""}|${s.unread || 0}|${s.last || 0}|${s.count || 0}`).join(";");
}
function _wxTimelineSig(tl) {
  if (!tl || typeof tl !== "object") return "";
  const msgs = Array.isArray(tl.messages) ? tl.messages : [];
  const last = msgs.length ? msgs[msgs.length - 1] : null;
  return `${tl.chatName || ""}|${tl.totalCount || 0}|${tl.limit || 0}|${msgs.length}|${last ? (last.time || "") + ":" + String(last.content || "").slice(0, 40) : ""}`;
}

window.__updateState = function(patch) {
  if (!patch || typeof patch !== "object") return;
  const prevSessSig = _wxSessionsSig(S.wxSessions);
  const prevTlSig = _wxTimelineSig(S.wxTimeline);
  const prevTlChat = (S.wxTimeline && S.wxTimeline.chatName) || "";
  const prevTlLimit = (S.wxTimeline && S.wxTimeline.limit) || 0;
  if (patch.cfg) S.cfg = { ...S.cfg, ...patch.cfg };
  if (patch.local) S.local = { ...S.local, ...patch.local };
  if (patch.lists) S.lists = patch.lists;
  if (patch.doneItems) S.doneItems = patch.doneItems;
  if (typeof patch.wxChatCount === "number") S.wxChatCount = patch.wxChatCount;
  if (typeof patch.wxMsgCount === "number") S.wxMsgCount = patch.wxMsgCount;
  if (Array.isArray(patch.wxSessions)) {
    const prevList = Array.isArray(S.wxSessions) ? S.wxSessions : [];
    const nextList = patch.wxSessions;
    const remapRenamedChat = (curTitle) => {
      if (!curTitle || nextList.some(s => (s.title || s.name) === curTitle)) return curTitle;
      const prevHit = prevList.find(s => (s.title || s.name) === curTitle && s.username);
      if (!prevHit) return curTitle;
      const nextHit = nextList.find(s => s.username === prevHit.username);
      return nextHit ? (nextHit.title || nextHit.name || curTitle) : curTitle;
    };
    const nextWx = remapRenamedChat(UI.selectedWxChat);
    if (nextWx !== UI.selectedWxChat) {
      if (UI.loadingTimelineChat === UI.selectedWxChat) UI.loadingTimelineChat = "";
      UI.selectedWxChat = nextWx;
      if (UI.module === "wechat") setTimeout(() => loadWxTimeline(nextWx), 30);
    }
    const nextQq = remapRenamedChat(UI.selectedQqChat);
    if (nextQq !== UI.selectedQqChat) {
      if (UI.loadingTimelineChat === UI.selectedQqChat) UI.loadingTimelineChat = "";
      UI.selectedQqChat = nextQq;
      if (UI.module === "qq") setTimeout(() => loadWxTimeline(nextQq), 30);
    }
    S.wxSessions = nextList;
  }
  if (patch.wxAvatars && typeof patch.wxAvatars === "object" && Object.keys(patch.wxAvatars).length > 0) {
    S.wxAvatars = { ...S.wxAvatars, ...patch.wxAvatars };
  }
  if (Array.isArray(patch.wxHits)) S.wxHits = patch.wxHits;
  if (typeof patch.wxNeedsFda === "boolean") S.wxNeedsFda = patch.wxNeedsFda;
  if (typeof patch.lastWxSyncTime === "string") {
    S.lastWxSyncTime = patch.lastWxSyncTime;
    UI.lastOnDemandChatSyncMs = Date.now();
  }
  if (typeof patch.refiningTodoId === "string") UI.refiningTodoId = patch.refiningTodoId;
  if (patch.wxTimeline) {
    const prevChat = S.wxTimeline.chatName;
    const nextChat = patch.wxTimeline.chatName || "";
    const nextMsgs = Array.isArray(patch.wxTimeline.messages) ? patch.wxTimeline.messages : [];
    S.wxTimeline = patch.wxTimeline;
    if (UI.loadingTimelineChat && (!nextChat || UI.loadingTimelineChat === nextChat)) {
      UI.loadingTimelineChat = "";
    }
    if (nextChat && nextChat !== prevChat) {
      UI._chatEnteredAtMs = Date.now();
      UI._wxLoadAnchor = null;
      UI._pendingWxAnchorRestore = null;
    } else if (UI._wxLoadAnchor && UI._wxLoadAnchor.chatName === nextChat) {
      if (nextMsgs.length > (UI._wxLoadAnchor.prevCount || 0)) {
        UI._pendingWxAnchorRestore = UI._wxLoadAnchor;
      }
      UI._wxLoadAnchor = null;
    }
    setTimeout(() => {
      const target = document.getElementById("wx-jump-target");
      if (target) {
        target.scrollIntoView({ behavior: "smooth", block: "center" });
        setTimeout(() => { UI.highlightSnippet = ""; }, 3500);
      } else if (nextChat && nextChat !== prevChat) {
        const cv = document.getElementById("wx-chat-canvas");
        if (cv) cv.scrollTop = cv.scrollHeight;
      }
    }, 50);
  }
  if (typeof patch.autoStartEnabled === "boolean") S.autoStartEnabled = patch.autoStartEnabled;
  if (typeof patch.isSyncingChat === "boolean") S.isSyncingChat = patch.isSyncingChat;
  if (typeof patch.isGeneratingBriefing === "boolean") S.isGeneratingBriefing = patch.isGeneratingBriefing;
  if (patch.chatThreads && typeof patch.chatThreads === "object") {
    const copy = { ...patch.chatThreads };
    if (Array.isArray(copy.__topicsMeta)) {
      S.topicsMeta = copy.__topicsMeta;
      delete copy.__topicsMeta;
    }
    if (copy.__moduleModels && typeof copy.__moduleModels === "object") {
      S.moduleModels = { ...S.moduleModels, ...copy.__moduleModels };
      delete copy.__moduleModels;
      setTimeout(() => syncModuleModelsToServer(false), 150);
    }
    if (copy.__sessionModels && typeof copy.__sessionModels === "object") {
      S.sessionModels = copy.__sessionModels;
      delete copy.__sessionModels;
    }
    if (copy.__moduleEfforts && typeof copy.__moduleEfforts === "object") {
      S.moduleEfforts = { ...S.moduleEfforts, ...copy.__moduleEfforts };
      delete copy.__moduleEfforts;
    }
    if (copy.__sessionEfforts && typeof copy.__sessionEfforts === "object") {
      S.sessionEfforts = copy.__sessionEfforts;
      delete copy.__sessionEfforts;
    }
    if (copy.__agentModels && typeof copy.__agentModels === "object") {
      S.agentModels = copy.__agentModels;
      delete copy.__agentModels;
    }
    S.chatThreads = copy;
  }
  if (patch.briefingDigest && typeof patch.briefingDigest === "object") {
    S.briefingDigest = patch.briefingDigest;
  }
  if (patch.modelCatalog && typeof patch.modelCatalog === "object") {
    S.modelCatalog = patch.modelCatalog;
  }
  if (patch.drawerBriefing && typeof patch.drawerBriefing === "object") {
    const bid = patch.drawerBriefing.id || "";
    const bmd = patch.drawerBriefing.md || "";
    if (bid && bmd) {
      S.briefingCache[bid] = bmd;
    }
    if (!(UI.module === "assistant" && UI.activeTopic === "briefing" && UI.brfSubTab === "tiles")) {
      S.drawerBriefing = {
        mode: "single",
        id: bid,
        md: bmd
      };
    }
  }
  if (typeof patch.briefingText === "string" || Array.isArray(patch.briefingDates)) {
    const rawMd = typeof patch.briefingText === "string" ? patch.briefingText : S.briefing.md;
    const hasReal = rawMd && !rawMd.startsWith("暂无历史简报");
    S.briefing = {
      id: patch.briefingDate || S.briefing.id,
      md: hasReal ? rawMd : "",
      snaps: Array.isArray(patch.briefingDates) ? patch.briefingDates : S.briefing.snaps,
    };
  }
  if (patch.chatResponse) {
    const r = patch.chatResponse;
    if (r.oauthAction) {
      if (r.provider) delete UI.oauthLoggingMap[r.provider];
      else UI.oauthLoggingMap = {};
      if (r.ok) {
        showToast(`${r.message || "官方账号授权成功"}！正在后台同步真实模型列表...`);
        post("refreshModelCatalog");
        setTimeout(() => post("refreshModelCatalog"), 5500);
      } else {
        showToast(`授权未完成：${r.message || "请重试"}`);
      }
    } else if (r.profileAction) {
      const chKey = String(r.channel || "").replace(/^profile::/, "");
      const pk = (r.profile && r.profile.chatName)
        ? profileCacheKey(r.profile.chatName, r.profile.memberName || "")
        : chKey;
      if (S.profileLoadingKey === pk || S.profileLoadingKey === chKey) {
        S.profileLoadingKey = "";
      }
      if (r.profile && pk) {
        if (Array.isArray(r.profile.members)) {
          r.profile.members.forEach(mb => {
            if (mb && mb.name && mb.avatar && !S.wxAvatars[mb.name]) {
              S.wxAvatars[mb.name] = mb.avatar;
            }
          });
        }
        S.personProfiles[pk] = r.profile;
      }
      if (r.profileAction === "save") {
        showToast("人物属性已保存并同步到 Obsidian 关系库");
      } else if (r.profileAction === "update") {
        const runningTitle = (S.profileUpdatingMap[pk] || S.profileUpdatingMap[chKey] || {}).title || (r.profile && r.profile.title) || "";
        delete S.profileUpdatingMap[pk];
        delete S.profileUpdatingMap[chKey];
        if (r.skipped) {
          showToast(r.reason || "暂无新聊天，已跳过以节省额度");
        } else if (r.ok) {
          const desc = r.mode ? `（${r.mode}）` : (r.analyzedMsgs ? `（已通读 ${r.analyzedMsgs} 条记录）` : "");
          showToast(`「${runningTitle || "档案"}」剖析完成${desc}，已写入 Obsidian`);
        } else {
          showToast(`「${runningTitle || "档案"}」剖析失败：${r.reason || "请检查模型配置"}`);
        }
      }
    } else {
      if (r.reqId && S.abortedReqIds && S.abortedReqIds.has(r.reqId)) {
        S.abortedReqIds.delete(r.reqId);
      } else {
        const ch = r.channel || UI.activeTopic || "today";
        if (!S.chatThreads[ch]) S.chatThreads[ch] = [];
        S.chatThreads[ch].push({
          id: r.reqId || ("a_" + Date.now()),
          role: "assistant",
          text: r.reply || "",
          cards: Array.isArray(r.cards) ? r.cards : [],
          time: new Date().toTimeString().slice(0, 5)
        });
        S.isChatThinking = false;
        S.activeStreamMeta = null;
        persistThreads();
        setTimeout(scrollActiveChatToBottom, 60);
      }
    }
  }
  const isAutoBgSyncWindow = Date.now() < (UI._autoQuickSyncUntil || 0);
  const isSilentSyncToast = !patch.toast || (isAutoBgSyncWindow && /快速同步微信|最新消息与未读数已刷新/.test(String(patch.toast)));
  if (patch.toast && !(isAutoBgSyncWindow && /快速同步微信|最新消息与未读数已刷新/.test(String(patch.toast)))) {
    showToast(patch.toast);
  }

  const patchKeys = Object.keys(patch).filter(k => k !== "toast");
  const isOnlySyncFlagPatch = patchKeys.length > 0 && patchKeys.every(k => k === "isSyncingChat");
  const isPureBgSyncPatch = patchKeys.length > 0 && patchKeys.every(k => (
    k === "isSyncingChat" || k === "wxSessions" || k === "wxTimeline" || k === "wxAvatars"
    || k === "wxChatCount" || k === "wxMsgCount" || k === "lastWxSyncTime" || k === "wxNeedsFda"
  ));
  const sessChanged = Array.isArray(patch.wxSessions) && (_wxSessionsSig(S.wxSessions) !== prevSessSig);
  const tlChanged = !!(patch.wxTimeline && (_wxTimelineSig(S.wxTimeline) !== prevTlSig));
  const isTimelineUserSwitch = !!(patch.wxTimeline && (
    (patch.wxTimeline.chatName && patch.wxTimeline.chatName !== prevTlChat)
    || ((patch.wxTimeline.limit || 0) > prevTlLimit)
  ));

  // Scope background incremental updates: NEVER flash or reset scroll during focused reading or no-op background syncs!
  const isUserInteractivePatch = !!(
    patch.chatResponse || patch.chatReply || patch.chatError || patch.forceRender ||
    patch.local || patch.cfg || patch.modelCatalog || patch.providers ||
    patch.cliLoginStatus || patch.oauthStatus || patch.personProfile ||
    patch.drawerBriefing || patch.wxHits || patch.refiningTodoId ||
    patch.chatThreads || patch.briefingDigest || patch.briefingText ||
    isTimelineUserSwitch
  );

  // 1) Pure isSyncingChat spinner toggle during silent auto-refresh: never wipe the entire DOM
  if (isOnlySyncFlagPatch && isSilentSyncToast && UI.module !== "settings" && UI.module !== "tasks") {
    return;
  }

  // 2) Live Mini-App iframe or Focused Document Reading modal: defer any background render until closed
  if ((isLiveMiniAppIframeActive() || isFocusedReadingActive()) && !isUserInteractivePatch) {
    deferBackgroundRender();
    return;
  }

  // 3) Silent background chat sync: skip full DOM rebuild if nothing visible changed, or user is on another module / actively scrolled up reading
  if (isPureBgSyncPatch && isSilentSyncToast && !isUserInteractivePatch) {
    if (!sessChanged && !tlChanged) {
      return;
    }
    if (UI.module !== "wechat" && UI.module !== "qq") {
      updateTopNavBadgesInPlace();
      return;
    }
    if (!tlChanged && isUserScrolledReadingInChat()) {
      deferBackgroundRender();
      return;
    }
  }

  render();
};

let _taskPollInFlight = false;
let _batchRefreshTimer = null;
function scheduleBatchViewsRefresh() {
  if (_batchRefreshTimer) clearTimeout(_batchRefreshTimer);
  _batchRefreshTimer = setTimeout(() => {
    _batchRefreshTimer = null;
    if (typeof ensureOnboardingOverviewLoaded === "function" && (UI.module === "tasks" || (S.taskCenter && S.taskCenter.onboardingOverview))) {
      ensureOnboardingOverviewLoaded(true);
    }
    if (UI.module === "tasks" && UI.tasksTab === "batch" && !S.taskCenter.candidatesLoading) {
      ensureTaskCandidatesLoaded(true);
    }
  }, 1200);
}
async function pollTaskCenterState(forceRender = false) {
  if (_taskPollInFlight) return;
  _taskPollInFlight = true;
  try {
    const seq = (S.taskCenter && S.taskCenter.eventSeq) || 0;
    const resp = await fetch(`http://127.0.0.1:18791/tasks/state?since_seq=${seq}`);
    const data = await resp.json();
    if (!data || !data.ok) return;
    const prevRun = (S.taskCenter.running || []).length;
    const prevQ = (S.taskCenter.queued || []).length;
    S.taskCenter.paused = !!data.paused;
    S.taskCenter.concurrency = data.concurrency || 2;
    S.taskCenter.running = Array.isArray(data.running) ? data.running : [];
    S.taskCenter.queued = Array.isArray(data.queued) ? data.queued : [];
    S.taskCenter.history = Array.isArray(data.history) ? data.history : [];
    S.taskCenter.stats = data.stats || S.taskCenter.stats;
    if (typeof data.eventSeq === "number") S.taskCenter.eventSeq = data.eventSeq;
    if (data.policy) S.taskCenter.policy = data.policy;

    // Sync active profileUpdatingMap so right-side profile cards reflect queued/running jobs accurately
    const activeKeys = new Set();
    [...S.taskCenter.running, ...S.taskCenter.queued].forEach(t => {
      if (t && t.chatName && (t.kind === "group_profile" || t.kind === "member_profile" || t.kind === "private_profile")) {
        const pk = profileCacheKey(t.chatName, t.memberName || "");
        activeKeys.add(pk);
        if (!S.profileUpdatingMap[pk]) {
          S.profileUpdatingMap[pk] = { title: t.memberName || String(t.chatName).replace(/^\[QQ\]\s*/, ""), startedAt: Math.round((t.startedAt || t.createdAt || Date.now() / 1000) * 1000), fromQueue: true };
        } else {
          S.profileUpdatingMap[pk].fromQueue = true;
        }
      }
    });

    let profileTouched = false;
    if (Array.isArray(data.profileEvents) && data.profileEvents.length) {
      data.profileEvents.forEach(ev => {
        if (ev && ev.profile && ev.profile.__briefingCompleted) {
          S.isGeneratingBriefing = false;
          const isW = ev.profile.period === "weekly";
          showToast(`${isW ? "每周双端深度周报" : "每日双端简报"}已生成完毕！`);
          refreshBriefingStateFromServer(ev.profile.snapId || "");
          return;
        }
        if (ev && ev.profile && ev.profile.__mainlineRadarCompleted) {
          if (typeof invalidateMainlineIntelCache === "function") invalidateMainlineIntelCache(ev.profile.mainlineId || "");
          if (typeof loadMainlinesFromServer === "function") loadMainlinesFromServer(true);
          const cnt = Number(ev.profile.addedCount || 0);
          showToast(cnt > 0 ? `主线目标雷达完成，新归档 ${cnt} 条情报至地图水系！` : "主线目标雷达扫描完成，暂无新增高价值情报");
          return;
        }
        if (!ev || !ev.chatName) return;
        const pk = profileCacheKey(ev.chatName, ev.memberName || "");
        if (!activeKeys.has(pk)) delete S.profileUpdatingMap[pk];
        if (ev.profile) {
          S.personProfiles[pk] = ev.profile;
          if (ev.profile.crossSynthesis && Object.keys(ev.profile.crossSynthesis).length) {
            S.personFootprints = {};
            if (typeof loadCrossScenePeople === "function" && (UI.settingsTab === "identities" || UI.tasksTab === "identities")) {
              setTimeout(() => loadCrossScenePeople(UI.crossPeopleQuery || "", UI.crossPeoplePlat || "all"), 60);
            }
          }
          profileTouched = true;
        }
        const disp = ev.memberName || String(ev.chatName).replace(/^\[QQ\]\s*/, "");
        if (ev.status === "done") {
          showToast(`「${disp}」剖析完成${ev.modeDesc ? "（" + ev.modeDesc + "）" : ""}，已写入 Obsidian`);
        } else if (ev.status === "skipped") {
          showToast(`「${disp}」无新增或未达阈值，已自动零消耗跳过`);
        }
      });
    }

    const nowMs = Date.now();
    Object.keys(S.profileUpdatingMap).forEach(k => {
      const entry = S.profileUpdatingMap[k];
      if (!activeKeys.has(k) && entry && (entry.fromQueue || (nowMs - (entry.startedAt || 0) > 4000))) {
        delete S.profileUpdatingMap[k];
        profileTouched = true;
      }
    });

    const nextRun = S.taskCenter.running.length;
    const nextQ = S.taskCenter.queued.length;
    if (profileTouched || prevRun > nextRun) {
      scheduleBatchViewsRefresh();
    }
    if (forceRender || profileTouched || UI.module === "tasks" || prevRun !== nextRun || prevQ !== nextQ) {
      if (UI.isComposing) return;
      if ((isLiveMiniAppIframeActive() || isFocusedReadingActive()) && UI.module !== "tasks") {
        deferBackgroundRender();
      } else {
        render();
      }
    }
  } catch (_) {
  } finally {
    _taskPollInFlight = false;
  }
}

setInterval(() => {
  const hasActive = Object.keys(S.activeStreams || {}).length > 0
    || ((S.taskCenter.running || []).length > 0)
    || ((S.taskCenter.queued || []).length > 0);
  if (UI.module === "tasks" || hasActive) {
    pollTaskCenterState(false);
  }
}, 1800);
setInterval(() => {
  if (UI.module !== "tasks") pollTaskCenterState(false);
}, 7500);

async function ensureTaskCandidatesLoaded(force = false) {
  const isRules = (UI.module === "settings" && UI.settingsTab === "rules") || UI.tasksTab === "rules";
  const effMode = isRules ? "all_sessions" : (UI.batchMode || "groups");
  const grpTarget = (!isRules && effMode === "group_members") ? (UI.batchGroupTarget || "") : "";
  const reqKey = `${effMode}::${grpTarget}`;
  if (!force && S.taskCenter.candidatesKey === reqKey && !S.taskCenter.candidatesLoading && S.taskCenter.candidates.length) {
    return;
  }
  if (effMode === "group_members" && !grpTarget) {
    S.taskCenter.candidatesKey = reqKey;
    S.taskCenter.candidates = [];
    S.taskCenter.candidatesSummary = {};
    return;
  }
  S.taskCenter.candidatesKey = reqKey;
  S.taskCenter.candidatesLoading = true;
  render();
  try {
    const resp = await fetch("http://127.0.0.1:18791/tasks/candidates", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ mode: effMode, chatName: grpTarget, platform: "all", query: "" })
    });
    const data = await resp.json();
    if (data && data.ok) {
      S.taskCenter.candidates = Array.isArray(data.items) ? data.items : [];
      S.taskCenter.candidatesSummary = data.summary || {};
      S.taskCenter.candidates.forEach(it => {
        if (it && it.memberName && it.avatar && !S.wxAvatars[it.memberName]) {
          S.wxAvatars[it.memberName] = it.avatar;
        }
      });
    }
  } catch (_) {
  } finally {
    S.taskCenter.candidatesLoading = false;
    if (UI.module === "tasks" && !UI.isComposing) render();
  }
}

async function controlTaskQueue(action, taskId = "") {
  try {
    await fetch("http://127.0.0.1:18791/tasks/control", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ action, taskId })
    });
    await pollTaskCenterState(true);
  } catch (ex) {
    showToast("无法连接后台任务服务：" + (ex && ex.message ? ex.message : ex));
  }
}

async function enqueueTaskItems(tasks, source = "batch", autoSmart = false) {
  try {
    const resp = await fetch("http://127.0.0.1:18791/tasks/enqueue", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(autoSmart ? { autoSmart: true, source } : { tasks, source })
    });
    const data = await resp.json();
    if (data && data.ok) {
      if (data.addedCount > 0) {
        showToast(`已将 ${data.addedCount} 项任务推入后台队列${data.dedupedCount ? `（自动去重 ${data.dedupedCount} 项）` : ""}`);
      } else {
        showToast(data.message || (data.dedupedCount ? "所选任务已在执行或排队列表中" : "当前无满足增量门槛的待执行任务（0 消耗）"));
      }
      await pollTaskCenterState(true);
    }
  } catch (ex) {
    showToast("任务入队失败：" + (ex && ex.message ? ex.message : ex));
  }
}

async function saveSyncPolicyPatch(patch, toastMsg = "") {
  try {
    const resp = await fetch("http://127.0.0.1:18791/sync_policy", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(patch)
    });
    const data = await resp.json();
    if (data && data.ok && data.policy) {
      S.taskCenter.policy = data.policy;
      if (toastMsg) showToast(toastMsg);
      if (UI.tasksTab === "batch" || UI.tasksTab === "rules") {
        await ensureTaskCandidatesLoaded(true);
      } else {
        render();
      }
    }
  } catch (ex) {
    showToast("保存策略失败：" + (ex && ex.message ? ex.message : ex));
  }
}

function jumpToStreamTask(st) {
  if (!st) return;
  if (st.threadKey && st.threadKey.startsWith("copilot::")) {
    const rawChat = st.chatName || st.threadKey.slice(9);
    const isQ = /^\[QQ\]/i.test(rawChat);
    UI.module = isQ ? "qq" : "wechat";
    if (isQ) UI.selectedQqChat = rawChat;
    else UI.selectedWxChat = rawChat;
    UI.copilotOpen = true;
    UI.rightPanelTab = "copilot";
    render();
    setTimeout(scrollActiveChatToBottom, 40);
    return;
  }
  UI.module = "assistant";
  UI.activeTopic = st.threadKey || "today";
  if (UI.activeTopic === "today" || UI.activeTopic === "promises") {
    UI.topicCollabOpen[UI.activeTopic] = true;
  } else if (UI.activeTopic === "briefing") {
    UI.brfRightTab = "collab";
  }
  render();
  setTimeout(scrollActiveChatToBottom, 40);
}

function jumpToProfileTask(t) {
  if (!t || !t.chatName) return;
  const isQ = t.platform === "qq" || /^\[QQ\]/i.test(t.chatName) || String(t.username || "").startsWith("qq_");
  UI.module = isQ ? "qq" : "wechat";
  if (isQ) UI.selectedQqChat = t.chatName;
  else UI.selectedWxChat = t.chatName;
  UI.copilotOpen = true;
  UI.rightPanelTab = "profile";
  UI.selectedProfileMember = t.memberName || "";
  loadPersonProfile(t.chatName, t.memberName || "");
  render();
}

