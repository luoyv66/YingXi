let _onboardingLoading = false;
async function ensureOnboardingOverviewLoaded(force = false) {
  if (_onboardingLoading) return;
  if (!force && S.taskCenter && S.taskCenter.onboardingOverview) return;
  _onboardingLoading = true;
  try {
    const r = await fetch(`${STREAM_API_BASE}/tasks/onboarding_overview`, { cache: "no-store" });
    const d = await r.json();
    if (d && d.ok) {
      if (!S.taskCenter) S.taskCenter = {};
      S.taskCenter.onboardingOverview = d;
      render();
    }
  } catch (_) {}
  finally { _onboardingLoading = false; }
}

async function triggerOnboardingTier(tier, dailyQuota = 0) {
  try {
    const chosen = getSessionModelEntry("batch_tasks");
    const r = await fetch(`${STREAM_API_BASE}/tasks/onboarding_enqueue`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        tier,
        dailyQuota,
        engine: chosen.engine || "",
        model: chosen.model || ""
      })
    });
    const d = await r.json();
    if (d && d.ok) {
      showToast(d.addedCount > 0 ? `已一键推入 ${d.addedCount} 个建档任务到后台队列` : (d.message || "该层级均已建档完成"));
      if (d.addedCount > 0) UI.tasksTab = "queue";
      pollTaskCenterState(true);
      ensureOnboardingOverviewLoaded(true);
      render();
    } else {
      showToast("入队失败：" + ((d && d.error) || "未知错误"));
    }
  } catch (ex) {
    showToast("入队请求失败：" + ex.message);
  }
}

let _idLinksLoading = false;
async function ensureIdentityLinksLoaded(force = false) {
  if (_idLinksLoading) return;
  if (!force && S.taskCenter && Array.isArray(S.taskCenter.identityLinks)) return;
  _idLinksLoading = true;
  try {
    const r = await fetch(`${STREAM_API_BASE}/identities/list`, { cache: "no-store" });
    const d = await r.json();
    if (d && d.ok) {
      if (!S.taskCenter) S.taskCenter = {};
      S.taskCenter.identityLinks = d.groups || [];
      render();
    }
  } catch (_) {}
  finally { _idLinksLoading = false; }
}

let _crossPeopleLoading = false;
async function loadCrossScenePeople(query = "", platform = "all") {
  if (_crossPeopleLoading) return;
  _crossPeopleLoading = true;
  try {
    const r = await fetch(`${STREAM_API_BASE}/identities/cross_people`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ query, platform, minScenes: 2, minMsgs: 12, limit: 100 })
    });
    const d = await r.json();
    if (d && d.ok) {
      if (!S.taskCenter) S.taskCenter = {};
      S.taskCenter.crossPeople = d.items || [];
      S.taskCenter.crossPeopleMeta = { total: d.total || 0, manualCount: d.manualCount || 0, autoCount: d.autoCount || 0 };
      render();
    }
  } catch (_) {}
  finally { _crossPeopleLoading = false; }
}

async function loadLinkableAccounts(query = "", platform = "all") {
  try {
    const r = await fetch(`${STREAM_API_BASE}/identities/accounts`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ query, platform, limit: 120 })
    });
    const d = await r.json();
    if (d && d.ok) {
      if (!S.taskCenter) S.taskCenter = {};
      S.taskCenter.linkableAccounts = d.accounts || [];
      render();
    }
  } catch (_) {}
}

async function saveIdentityLinkGroup() {
  const picked = Array.isArray(UI.idLinkDraftMembers) ? UI.idLinkDraftMembers : [];
  if (picked.length < 2) {
    showToast("请至少选择 2 个要关联的账号（如 QQ 主号 + 小号 或 QQ + 微信）");
    return;
  }
  const cname = (UI.idLinkDraftName || "").trim() || picked[0].label;
  try {
    const r = await fetch(`${STREAM_API_BASE}/identities/save`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        canonicalName: cname,
        note: (UI.idLinkDraftNote || "").trim(),
        members: picked
      })
    });
    const d = await r.json();
    if (d && d.ok) {
      S.taskCenter.identityLinks = d.groups || [];
      UI.idLinkDraftMembers = [];
      UI.idLinkDraftName = "";
      UI.idLinkDraftNote = "";
      showToast(`已保存跨账号关联「${cname}」（${picked.length} 个账号）`);
      render();
    } else {
      showToast("保存失败：" + ((d && d.error) || "未知错误"));
    }
  } catch (ex) {
    showToast("保存失败：" + ex.message);
  }
}

async function deleteIdentityLinkGroup(gid) {
  try {
    const r = await fetch(`${STREAM_API_BASE}/identities/delete`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ id: gid })
    });
    const d = await r.json();
    if (d && d.ok) {
      S.taskCenter.identityLinks = d.groups || [];
      showToast("已解除该跨账号关联");
      render();
    }
  } catch (_) {}
}

function renderTasksMain(overrideTab = null, bodyOnly = false) {
  const tc = S.taskCenter || {};
  const activeTab = overrideTab || ((UI.tasksTab === "batch") ? "batch" : "queue");
  const pol = tc.policy || {
    concurrency: 2, skipZeroNew: true, minNewMsgsForUpdate: 15, minTotalMsgsForNew: 25,
    newUserPolicy: "threshold", autoSkipOfficialAndSystem: true, blacklist: [], whitelist: [],
    autoSyncEnabled: false, autoSyncIntervalMin: 20, autoProfileScheduleEnabled: false,
    autoProfileTime: "23:00", autoProfileMaxPerRun: 15, autoProfileIncludeGroups: true, autoProfileIncludePrivate: true
  };
  if (!tc.policy && !_taskPollInFlight) {
    setTimeout(() => pollTaskCenterState(true), 10);
  }

  const tabTitles = {
    queue: ["实时任务执行进度", "统一监控并调控 AI 流式提问、群/个人档案批量剖析与双端增量同步，支持实时百分比进度跟踪"],
    batch: ["批量剖析工作台", "支持群聊生态、跨群聚合/单群成员、私聊联系人三类批量筛选与限流排队建档，无新增自动零消耗跳过"],
    identities: ["跨账号身份关联图谱", "同账号在多个群聊中的发言已自动关联；此处由你手动指定 QQ 主/小号或 QQ+微信跨平台绑定，剖析时综合分析"],
    policy: ["同步与增量自动调度策略", "精细设定无新增跳过、增量条数门槛、新用户纳入规则及每日后台自动执行计划"],
    rules: ["信源与黑白名单调控", "统一管理简报采集与自动剖析的排除/核心名单，支持一键筛选旧工作群或广告群批量屏蔽"]
  };
  const [hTitle, hSub] = tabTitles[activeTab] || tabTitles.queue;
  const header = renderMainHeader(hTitle, hSub, [
    el("button", {
      className: "btn btn-sm btn-soft",
      text: "立即双端增量同步",
      onClick: () => enqueueTaskItems([{ kind: "chat_sync", syncTarget: "both", quick: true }], "manual")
    }),
    el("button", {
      className: "btn btn-sm btn-primary",
      text: "按策略一键智能增量入队",
      title: "自动扫描所有达增量门槛且不在黑名单内的会话（重点白名单优先，单轮上限保护），推入后台队列",
      onClick: () => enqueueTaskItems([], "batch", true)
    })
  ]);

  const bodyNodes = [];

  // ==================== TAB 1: 实时任务队列 ====================
  if (activeTab === "queue") {
    const liveStreams = Object.values(S.activeStreams || {});
    const runList = tc.running || [];
    const queueList = tc.queued || [];
    const histList = tc.history || [];
    const runTotal = liveStreams.length + runList.length + (S.isSyncingChat ? 1 : 0) + (S.isGeneratingBriefing ? 1 : 0);

    bodyNodes.push(el("div", { className: "tc-kpi-grid" }, [
      el("div", { className: "tc-kpi-card" }, [
        el("div", { className: "tc-kpi-label", text: "正在后台执行" }),
        el("div", { className: "tc-kpi-val", style: { color: runTotal ? "var(--accent)" : "var(--fg)" }, text: String(runTotal) }),
        el("div", { className: "tc-kpi-sub", text: `AI流式 ${liveStreams.length} · 队列工作线程 ${runList.length}` })
      ]),
      el("div", { className: "tc-kpi-card" }, [
        el("div", { className: "tc-kpi-label", text: "排队等待执行" }),
        el("div", { className: "tc-kpi-val", text: String(queueList.length) }),
        el("div", { className: "tc-kpi-sub", text: tc.paused ? "队列已暂停" : `限流并发上限：${pol.concurrency || 2} 路` })
      ]),
      el("div", { className: "tc-kpi-card" }, [
        el("div", { className: "tc-kpi-label", text: "今日已完成" }),
        el("div", { className: "tc-kpi-val", style: { color: "#059669" }, text: String((tc.stats && tc.stats.doneToday) || 0) }),
        el("div", { className: "tc-kpi-sub", text: "结果已自动写入 Obsidian" })
      ]),
      el("div", { className: "tc-kpi-card" }, [
        el("div", { className: "tc-kpi-label", text: "今日零消耗跳过" }),
        el("div", { className: "tc-kpi-val", text: String((tc.stats && tc.stats.skippedToday) || 0) }),
        el("div", { className: "tc-kpi-sub", text: "无新增或未达门槛自动省流" })
      ])
    ]));

    // Global Queue Control Bar
    bodyNodes.push(el("div", { className: "tc-toolbar-card" }, [
      el("div", { style: { display: "flex", alignItems: "center", gap: "8px", flexWrap: "wrap" } }, [
        el("button", {
          className: `btn btn-sm${tc.paused ? " btn-primary" : ""}`,
          text: tc.paused ? "▶ 恢复队列执行" : "暂停排队派发",
          onClick: () => controlTaskQueue(tc.paused ? "resume" : "pause")
        }),
        el("div", { style: { display: "inline-flex", alignItems: "center", gap: "5px", fontSize: "12px", color: "var(--fg-2)", marginLeft: "4px" } }, [
          el("span", { text: "并发度：" }),
          ...[1, 2, 3, 4].map(n => el("button", {
            className: `btn btn-xs${(pol.concurrency || 2) === n ? " btn-primary" : ""}`,
            text: `${n}路`,
            onClick: () => saveSyncPolicyPatch({ concurrency: n }, `已将后台并发上限设为 ${n} 路`)
          }))
        ])
      ]),
      el("div", { style: { display: "flex", alignItems: "center", gap: "8px" } }, [
        queueList.length ? el("button", {
          className: "btn btn-xs btn-danger",
          text: `清空排队 (${queueList.length})`,
          onClick: () => controlTaskQueue("clear_queue")
        }) : null,
        histList.length ? el("button", {
          className: "btn btn-xs",
          text: "清理历史记录",
          onClick: () => controlTaskQueue("clear_history")
        }) : null
      ])
    ]));

    // 1. Running Tasks Section (Streams + Swift Sync + Backend Workers)
    const runningRows = [];
    liveStreams.forEach(st => {
      const sec = Math.max(1, Math.round((Date.now() - (st.startedAt || Date.now())) / 1000));
      const platCls = st.platform === "qq" ? "qq" : (st.platform === "wechat" ? "wx" : "stream");
      const platTxt = st.platform === "qq" ? "QQ副驾驶" : (st.platform === "wechat" ? "微信副驾驶" : "工作台对话");
      runningRows.push(el("div", { className: "tc-task-row running" }, [
        el("span", { className: "qw-spinner sm" }),
        el("div", { className: "tc-task-main" }, [
          el("div", { className: "tc-task-title" }, [
            el("span", { className: `tc-pill ${platCls}`, text: `${platTxt}` }),
            el("span", { text: st.title || "AI 流式生成中" })
          ]),
          el("div", {
            id: "stream-task-sub-" + st.msgId,
            className: "tc-task-sub",
            text: `后台流式传输中 · 已实时输出 ${st.chars || 0} 字 · 耗时 ${sec}s（切换任意界面绝不断流）`
          })
        ]),
        el("div", { style: { display: "flex", gap: "6px", flexShrink: 0 } }, [
          el("button", { className: "btn btn-xs btn-soft", text: "↗ 跳转查看", onClick: () => jumpToStreamTask(st) }),
          el("button", { className: "btn btn-xs btn-stop", text: "■ 终止", onClick: () => stopActiveChat(st.threadKey) })
        ])
      ]));
    });

    if (S.isSyncingChat) {
      runningRows.push(el("div", { className: "tc-task-row running" }, [
        el("span", { className: "qw-spinner sm" }),
        el("div", { className: "tc-task-main" }, [
          el("div", { className: "tc-task-title" }, [
            el("span", { className: "tc-pill stream", text: "本地只读同步" }),
            el("span", { text: "微信与 QQ 本地消息库实时增量同步中..." })
          ]),
          el("div", { className: "tc-task-sub", text: "完成后将自动刷新会话列表与未读红点" })
        ])
      ]));
    }
    if (S.isGeneratingBriefing) {
      runningRows.push(el("div", { className: "tc-task-row running" }, [
        el("span", { className: "qw-spinner sm" }),
        el("div", { className: "tc-task-main" }, [
          el("div", { className: "tc-task-title" }, [
            el("span", { className: "tc-pill stream", text: "每日双端简报" }),
            el("span", { text: "正在提炼微信+QQ核心动态与资源清单..." })
          ])
        ]),
        el("button", { className: "btn btn-xs btn-soft", text: "↗ 跳转简报", onClick: () => { UI.module = "assistant"; UI.activeTopic = "briefing"; render(); } })
      ]));
    }

    runList.forEach(t => {
      const sec = t.startedAt ? Math.max(1, Math.round(Date.now() / 1000 - t.startedAt)) : 1;
      const pCls = t.platform === "qq" ? "qq" : (t.platform === "wechat" ? "wx" : "stream");
      const pLbl = t.platform === "qq" ? "QQ" : (t.platform === "wechat" ? "微信" : "系统");
      const pct = typeof t.progressPct === "number" ? Math.max(0, Math.min(100, Math.round(t.progressPct))) : null;
      runningRows.push(el("div", { className: "tc-task-row running" }, [
        el("span", { className: "qw-spinner sm" }),
        el("div", { className: "tc-task-main" }, [
          el("div", { className: "tc-task-title" }, [
            el("span", { className: `tc-pill ${pCls}`, text: pLbl }),
            el("span", { text: t.title }),
            pct !== null ? el("span", { className: "tc-pill stream", style: { marginLeft: "auto", fontVariantNumeric: "tabular-nums" }, text: `${pct}%` }) : null
          ]),
          el("div", { className: "tc-task-sub", text: `${t.progressText || "执行中..."} · 已运行 ${sec}s` }),
          pct !== null ? el("div", { style: { height: "5px", borderRadius: "999px", background: "rgba(148,163,184,0.22)", overflow: "hidden", marginTop: "5px" } }, [
            el("div", { style: { height: "100%", width: `${Math.max(3, pct)}%`, background: "linear-gradient(90deg, #2563eb, #10b981)", transition: "width .35s ease" } })
          ]) : null
        ]),
        el("div", { style: { display: "flex", gap: "6px", flexShrink: 0 } }, [
          t.chatName ? el("button", { className: "btn btn-xs btn-soft", text: "↗ 查看档案", onClick: () => jumpToProfileTask(t) }) : null,
          el("button", { className: "btn btn-xs btn-danger", text: "取消", onClick: () => controlTaskQueue("cancel", t.id) })
        ])
      ]));
    });

    bodyNodes.push(el("div", { className: "tc-section" }, [
      el("div", { className: "tc-sec-head" }, [
        el("span", { text: `正在执行中 (${runningRows.length})` }),
        el("span", { style: { fontSize: "11.5px", fontWeight: "500", color: "var(--fg-muted)" }, text: "任意切换页面均在后台持续运行" })
      ]),
      ...(runningRows.length ? runningRows : [
        el("div", { style: { padding: "18px 10px", textAlign: "center", fontSize: "12.5px", color: "var(--fg-muted)" }, text: "当前无正在运行的任务。发起 AI 提问、单点剖析或点击「批量剖析工作台」入队后将在此实时显示。" })
      ])
    ]));

    // 2. Queued Tasks Section
    if (queueList.length) {
      bodyNodes.push(el("div", { className: "tc-section" }, [
        el("div", { className: "tc-sec-head" }, [
          el("span", { text: `排队等待队列 (${queueList.length})` }),
          el("span", { style: { fontSize: "11.5px", fontWeight: "500", color: "var(--fg-muted)" }, text: `按并发上限 (${pol.concurrency || 2} 路) 自动顺序调度，避免高并发报错` })
        ]),
        ...queueList.slice(0, 80).map((t, idx) => {
          const pCls = t.platform === "qq" ? "qq" : (t.platform === "wechat" ? "wx" : "stream");
          const pLbl = t.platform === "qq" ? "QQ" : (t.platform === "wechat" ? "微信" : "系统");
          return el("div", { className: "tc-task-row" }, [
            el("span", { className: "tc-pill", text: `#${idx + 1}` }),
            el("div", { className: "tc-task-main" }, [
              el("div", { className: "tc-task-title" }, [
                el("span", { className: `tc-pill ${pCls}`, text: pLbl }),
                el("span", { text: t.title }),
                t.source === "scheduled" ? el("span", { className: "tc-pill", text: "定时触发" }) : null
              ]),
              el("div", { className: "tc-task-sub", text: t.force ? "全库强制重扫" : "智能增量更新（无新增自动跳过）" })
            ]),
            el("button", { className: "btn btn-xs", text: "✕ 移出队列", onClick: () => controlTaskQueue("cancel", t.id) })
          ]);
        })
      ]));
    }

    // 3. Recent History Section
    bodyNodes.push(el("div", { className: "tc-section" }, [
      el("div", { className: "tc-sec-head" }, [
        el("span", { text: `最近完成与零消耗跳过记录 (${histList.length})` })
      ]),
      ...(histList.length ? histList.slice(0, 50).map(h => {
        const stMap = {
          done: { cls: "done", txt: "已完成" },
          skipped: { cls: "skip", txt: "零消耗跳过" },
          failed: { cls: "err", txt: "失败" },
          cancelled: { cls: "skip", txt: "已取消" }
        };
        const badge = stMap[h.status] || stMap.done;
        const tStr = h.finishedAt ? new Date(h.finishedAt * 1000).toTimeString().slice(0, 8) : "";
        const dur = (h.finishedAt && h.startedAt) ? ` · 耗时 ${Math.max(1, Math.round(h.finishedAt - h.startedAt))}s` : "";
        return el("div", { className: "tc-task-row" }, [
          el("span", { className: `tc-pill ${badge.cls}`, text: badge.txt }),
          el("div", { className: "tc-task-main" }, [
            el("div", { className: "tc-task-title" }, [
              el("span", { text: h.title }),
              tStr ? el("span", { style: { fontSize: "11px", fontWeight: "500", color: "var(--fg-muted)" }, text: `${tStr}${dur}` }) : null
            ]),
            el("div", { className: "tc-task-sub", text: h.progressText || h.error || "" })
          ]),
          el("div", { style: { display: "flex", gap: "6px", flexShrink: 0 } }, [
            h.chatName ? el("button", { className: "btn btn-xs btn-soft", text: "↗ 查看档案", onClick: () => jumpToProfileTask(h) }) : null,
            (h.status === "failed" || h.status === "cancelled") ? el("button", { className: "btn btn-xs", text: "重试", onClick: () => controlTaskQueue("retry", h.id) }) : null
          ])
        ]);
      }) : [
        el("div", { style: { padding: "16px 10px", textAlign: "center", fontSize: "12.5px", color: "var(--fg-muted)" }, text: "暂无历史执行记录" })
      ])
    ]));
  }

  // ==================== TAB 2: 批量剖析工作台 ====================
  else if (activeTab === "batch") {
    const allGroupSessions = (S.wxSessions || []).filter(s => s.chat_type === "group");
    if (UI.batchMode === "group_members" && !UI.batchGroupTarget && allGroupSessions.length) {
      UI.batchGroupTarget = allGroupSessions[0].title;
    }
    const expectedKey = `${UI.batchMode}::${UI.batchMode === "group_members" ? (UI.batchGroupTarget || "") : ""}`;
    if (tc.candidatesKey !== expectedKey && !tc.candidatesLoading) {
      setTimeout(() => ensureTaskCandidatesLoaded(true), 0);
    }

    if (!tc.onboardingOverview && !_onboardingLoading) {
      setTimeout(() => ensureOnboardingOverviewLoaded(false), 0);
    }

    // Combined Cold-Start Onboarding Control Card (Mode 1 One-Click Tiers + Mode 2 Backlog Progress & Daily Quota)
    const ov = tc.onboardingOverview;
    if (ov && ov.ok) {
      const grp = ov.groups || { total: 0, done: 0, pending: 0, estTokensK: 0 };
      const prv = ov.private || { total: 0, done: 0, pending: 0, estTokensK: 0 };
      const mem = ov.priorityMembers || { total: 0, done: 0, pending: 0, estTokensK: 0, groupCount: 0, minMsgs: 30 };
      const allOv = ov.overall || { total: 0, done: 0, pending: 0, estTokensK: 0, pct: 100 };
      const quotaVal = pol.onboardingDailyQuota || 30;
      bodyNodes.push(el("div", { className: "tc-section", style: { background: "linear-gradient(135deg, rgba(37,99,235,0.05), rgba(16,185,129,0.04))", border: "1px solid rgba(37,99,235,0.22)" } }, [
        el("div", { style: { display: "flex", alignItems: "center", justifyContent: "space-between", gap: "10px", flexWrap: "wrap", marginBottom: "8px" } }, [
          el("div", {}, [
            el("div", { style: { fontSize: "13.5px", fontWeight: "700", color: "var(--fg)" }, text: `首次全库建档总控 · 已完成 ${allOv.done} / ${allOv.total}（${allOv.pct}%）` }),
            el("div", { style: { fontSize: "11.5px", color: "var(--fg-muted)", marginTop: "2px" }, text: allOv.pending > 0 ? `剩余 ${allOv.pending} 个达标对象待首次 AI 建档（粗估 ~${allOv.estTokensK}k Tokens）；建档后自动转入低消耗每日增量更新` : "所有达标群聊、私聊与核心成员均已建档完成，后续仅做增量更新" })
          ]),
          el("div", { style: { display: "flex", alignItems: "center", gap: "6px", flexWrap: "wrap" } }, [
            el("button", {
              className: "btn btn-xs btn-primary",
              disabled: allOv.pending <= 0,
              text: `按配额消化一批 (${Math.min(quotaVal, allOv.pending)})`,
              onClick: () => triggerOnboardingTier("all_quota", quotaVal)
            }),
            el("button", {
              className: "btn btn-xs",
              text: "刷新进度",
              onClick: () => ensureOnboardingOverviewLoaded(true)
            })
          ])
        ]),
        el("div", { style: { height: "6px", borderRadius: "999px", background: "rgba(148,163,184,0.22)", overflow: "hidden", marginBottom: "10px" } }, [
          el("div", { style: { height: "100%", width: `${Math.max(2, Math.min(100, allOv.pct))}%`, background: "linear-gradient(90deg, #2563eb, #10b981)", transition: "width .3s" } })
        ]),
        el("div", { style: { display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(200px, 1fr))", gap: "8px" } }, [
          el("div", { style: { padding: "8px 10px", borderRadius: "10px", background: "var(--card-bg)", border: "1px solid var(--border)" } }, [
            el("div", { style: { fontSize: "12px", fontWeight: "700" }, text: `活跃群聊 (${grp.done}/${grp.total})` }),
            el("div", { style: { fontSize: "11px", color: "var(--fg-muted)", margin: "2px 0 6px" }, text: grp.pending > 0 ? `待建 ${grp.pending} 个 · 约 ~${grp.estTokensK}k Tokens` : "已全部建档" }),
            el("button", { className: "btn btn-xs btn-soft", disabled: grp.pending <= 0, text: grp.pending > 0 ? `一键托管全部待建群 (${grp.pending})` : "已完成", onClick: () => triggerOnboardingTier("groups") })
          ]),
          el("div", { style: { padding: "8px 10px", borderRadius: "10px", background: "var(--card-bg)", border: "1px solid var(--border)" } }, [
            el("div", { style: { fontSize: "12px", fontWeight: "700" }, text: `活跃私聊 (${prv.done}/${prv.total})` }),
            el("div", { style: { fontSize: "11px", color: "var(--fg-muted)", margin: "2px 0 6px" }, text: prv.pending > 0 ? `待建 ${prv.pending} 个 · 约 ~${prv.estTokensK}k Tokens` : "已全部建档" }),
            el("button", { className: "btn btn-xs btn-soft", disabled: prv.pending <= 0, text: prv.pending > 0 ? `一键托管全部私聊 (${prv.pending})` : "已完成", onClick: () => triggerOnboardingTier("private") })
          ]),
          el("div", { style: { padding: "8px 10px", borderRadius: "10px", background: "var(--card-bg)", border: "1px solid var(--border)" } }, [
            el("div", { style: { fontSize: "12px", fontWeight: "700" }, text: `重点群核心成员 (${mem.done}/${mem.total})` }),
            el("div", { style: { fontSize: "11px", color: "var(--fg-muted)", margin: "2px 0 6px" }, text: `覆盖 ${mem.groupCount} 个重点群 · 发言≥${mem.minMsgs}条 · 待建 ${mem.pending} 人` }),
            el("button", { className: "btn btn-xs btn-soft", disabled: mem.pending <= 0, text: mem.pending > 0 ? `一键建档核心成员 (${mem.pending})` : "已完成", onClick: () => triggerOnboardingTier("priority_members") })
          ])
        ])
      ]));
    }

    // Sub-mode switcher
    const modeDefs = [
      { id: "groups", label: "批量群聊生态分析" },
      { id: "group_members", label: "群成员跨群批量剖析" },
      { id: "private", label: "批量私聊联系人建档" }
    ];
    bodyNodes.push(el("div", { className: "tc-toolbar-card" }, [
      el("div", { style: { display: "flex", gap: "6px", flexWrap: "wrap" } }, modeDefs.map(md =>
        el("button", {
          className: `btn btn-sm${UI.batchMode === md.id ? " btn-primary" : " btn-soft"}`,
          text: md.label,
          onClick: () => {
            UI.batchMode = md.id;
            UI.batchSelected = {};
            UI.batchLimit = 60;
            if (md.id === "group_members" && !UI.batchGroupTarget) {
              UI.batchGroupTarget = "__ALL_GROUPS__";
            }
            ensureTaskCandidatesLoaded(true);
            render();
          }
        })
      )),
      el("div", { style: { display: "flex", alignItems: "center", gap: "8px" } }, [
        ...buildModelPickerControl("batch_tasks", "down", true),
        el("button", {
          className: "btn btn-xs",
          text: "刷新列表",
          onClick: () => ensureTaskCandidatesLoaded(true)
        })
      ])
    ]));

    // Group selector when in group_members mode (supports All Groups cross-group aggregation + single group)
    if (UI.batchMode === "group_members") {
      if (!UI.batchGroupTarget) UI.batchGroupTarget = "__ALL_GROUPS__";
      const allOpt = el("option", { value: "__ALL_GROUPS__", text: "全部活跃群聊（跨群自动去重聚合 · 推荐批量建档）" });
      if (UI.batchGroupTarget === "__ALL_GROUPS__") allOpt.selected = true;
      const grpSelect = el("select", {
        className: "field-input",
        style: { maxWidth: "400px", padding: "6px 10px", fontSize: "13px", fontWeight: "600" },
        onChange: e => {
          UI.batchGroupTarget = e.target.value;
          UI.batchSelected = {};
          UI.batchLimit = 60;
          ensureTaskCandidatesLoaded(true);
        }
      }, [allOpt, ...allGroupSessions.map(gs => {
        const isQ = String(gs.username || "").startsWith("qq_") || /^\[QQ\]/i.test(gs.title);
        const opt = el("option", {
          value: gs.title,
          text: `[${isQ ? "QQ群" : "微信群"}] ${String(gs.title).replace(/^\[QQ\]\s*/, "")}（${gs.message_count || 0} 条记录）`
        });
        if (gs.title === UI.batchGroupTarget) opt.selected = true;
        return opt;
      })]);
      bodyNodes.push(el("div", { className: "tc-toolbar-card" }, [
        el("div", { style: { display: "flex", alignItems: "center", gap: "10px", flexWrap: "wrap", width: "100%" } }, [
          el("span", { style: { fontSize: "13px", fontWeight: "700" }, text: "群成员范围：" }),
          grpSelect,
          el("span", { style: { fontSize: "12px", color: "var(--fg-muted)" }, text: UI.batchGroupTarget === "__ALL_GROUPS__" ? `跨群去重共 ${(tc.candidates || []).length} 位活跃成员（剖析时自动关联该账号在所有群的发言 + 手动绑定账号）` : `共识别 ${(tc.candidates || []).length} 位群内成员（剖析时自动关联跨群发言）` })
        ])
      ]));
    }

    // Filter & Search & Batch Enqueue Bar
    const rawCands = tc.candidates || [];
    const qLow = (UI.batchSearch || "").trim().toLowerCase();
    const filteredCands = rawCands.filter(it => {
      if (UI.batchMode !== "group_members" && UI.batchPlatform !== "all" && it.platform !== UI.batchPlatform) return false;
      if (UI.batchStatusFilter === "recommended") {
        if (!(it.recommend === "ready_update" || it.recommend === "ready_create")) return false;
      } else if (UI.batchStatusFilter === "unbuilt") {
        if (it.hasCard || it.isBlacklisted) return false;
      } else if (UI.batchStatusFilter === "has_new") {
        if (it.newMsgs <= 0 || it.isBlacklisted) return false;
      }
      if (qLow && !`${it.title} ${it.subtitle || ""} ${it.chatName || ""}`.toLowerCase().includes(qLow)) return false;
      return true;
    });

    const batchSearchEl = el("input", {
      id: "tc-batch-search",
      className: "field-input",
      style: { width: "200px", padding: "5px 10px", fontSize: "12.5px" },
      placeholder: "搜索名称/关键词...",
      value: UI.batchSearch,
      onCompositionstart: () => { UI.isComposing = true; },
      onCompositionend: e => { UI.isComposing = false; UI.batchSearch = e.target.value; UI.batchLimit = 60; render(); },
      onInput: e => { UI.batchSearch = e.target.value; UI.batchLimit = 60; if (!UI.isComposing && !e.isComposing) render(); }
    });
    batchSearchEl.value = UI.batchSearch;

    const selectedList = Object.values(UI.batchSelected || {});
    const chosenBatchModel = getSessionModelEntry("batch_tasks");

    bodyNodes.push(el("div", { className: "tc-section" }, [
      el("div", { style: { display: "flex", alignItems: "center", justifyContent: "space-between", gap: "10px", flexWrap: "wrap", paddingBottom: "10px", borderBottom: "1px solid var(--border)", marginBottom: "10px" } }, [
        el("div", { style: { display: "flex", alignItems: "center", gap: "6px", flexWrap: "wrap" } }, [
          ...(UI.batchMode !== "group_members" ? [
            { id: "all", t: "全部平台" },
            { id: "wechat", t: "微信" },
            { id: "qq", t: "QQ" }
          ].map(pf => el("button", {
            className: `btn btn-xs${UI.batchPlatform === pf.id ? " btn-primary" : ""}`,
            text: pf.t,
            onClick: () => { UI.batchPlatform = pf.id; UI.batchLimit = 60; render(); }
          })) : []),
          ...[
            { id: "recommended", t: `达标推荐` },
            { id: "has_new", t: "有新增消息" },
            { id: "unbuilt", t: "尚未建档" },
            { id: "all", t: `全部 (${rawCands.length})` }
          ].map(sf => el("button", {
            className: `btn btn-xs${UI.batchStatusFilter === sf.id ? " btn-primary" : " btn-soft"}`,
            text: sf.t,
            onClick: () => { UI.batchStatusFilter = sf.id; UI.batchLimit = 60; render(); }
          })),
          batchSearchEl
        ]),
        el("div", { style: { display: "flex", alignItems: "center", gap: "8px", flexWrap: "wrap" } }, [
          el("label", {
            title: "勾选后将忽略已有档案与增量水位线，强制重新全库剖析；日常建档/增量更新请保持取消勾选",
            style: { display: "inline-flex", alignItems: "center", gap: "4px", fontSize: "12px", cursor: "pointer", color: UI.batchForce ? "#dc2626" : "var(--fg-2)", fontWeight: UI.batchForce ? "600" : "400" }
          }, [
            (() => {
              const cb = el("input", {
                type: "checkbox",
                onChange: e => { UI.batchForce = !!e.target.checked; render(); }
              });
              cb.checked = !!UI.batchForce;
              return cb;
            })(),
            el("span", { text: "强制全库重扫" })
          ]),
          el("button", {
            className: "btn btn-xs",
            text: `全选当前 (${filteredCands.length})`,
            onClick: () => {
              filteredCands.forEach(it => { if (!it.isBlacklisted) UI.batchSelected[it.key] = it; });
              render();
            }
          }),
          selectedList.length ? el("button", {
            className: "btn btn-xs",
            text: "清空勾选",
            onClick: () => { UI.batchSelected = {}; render(); }
          }) : null,
          el("button", {
            className: "btn btn-sm btn-primary",
            disabled: !selectedList.length,
            text: `推入后台队列 (${selectedList.length})`,
            onClick: () => {
              const kindMap = { groups: "group_profile", group_members: "member_profile", private: "private_profile" };
              const kType = kindMap[UI.batchMode] || "private_profile";
              const tasks = selectedList.map(it => ({
                kind: kType,
                username: it.username || "",
                chatName: it.chatName,
                memberName: it.memberName || "",
                platform: it.platform,
                force: !!UI.batchForce,
                respectThresholds: false,
                engine: chosenBatchModel.engine || "",
                model: chosenBatchModel.model || ""
              }));
              UI.batchSelected = {};
              UI.batchForce = false;
              UI.tasksTab = "queue";
              enqueueTaskItems(tasks, "batch", false);
            }
          })
        ])
      ]),

      tc.candidatesLoading
        ? makeLoadingSpinnerNode("正在毫秒级扫描候选会话与增量条数...")
        : (filteredCands.length
            ? el("div", {}, [
                ...filteredCands.slice(0, UI.batchLimit || 60).map(it => {
                  const checked = !!UI.batchSelected[it.key];
                  const cb = el("input", {
                    type: "checkbox",
                    disabled: it.isBlacklisted && !UI.batchForce,
                    onChange: e => {
                      if (e.target.checked) UI.batchSelected[it.key] = it;
                      else delete UI.batchSelected[it.key];
                      render();
                    }
                  });
                  cb.checked = checked;
                  const recBadges = {
                    ready_update: { cls: "stream", txt: `待增量更新 (+${it.newMsgs}条)` },
                    ready_create: { cls: "done", txt: `建议首次建档 (${it.totalMsgs}条)` },
                    up_to_date: { cls: "skip", txt: "已是最新 (0新增)" },
                    below_update_threshold: { cls: "skip", txt: `新增+${it.newMsgs}条 (未满${pol.minNewMsgsForUpdate}条)` },
                    below_new_threshold: { cls: "skip", txt: `共${it.totalMsgs}条 (未满${pol.minTotalMsgsForNew}条)` },
                    excluded: { cls: "err", txt: "已在排除名单" },
                    official_noise: { cls: "skip", txt: "公众号/系统通知" }
                  };
                  const rb = recBadges[it.recommend] || recBadges.ready_create;
                  return el("div", { className: "tc-cand-row" }, [
                    cb,
                    makeWxAvatar(it.memberName || it.chatName, it.chatType === "group", true, it.username || "", 0, it.avatar || ""),
                    el("div", { style: { flex: 1, minWidth: 0 } }, [
                      el("div", { style: { display: "flex", alignItems: "center", gap: "6px", flexWrap: "wrap" } }, [
                        el("span", { className: `tc-pill ${it.platform === "qq" ? "qq" : "wx"}`, text: it.platform === "qq" ? "QQ" : "微信" }),
                        el("span", { style: { fontSize: "13px", fontWeight: "700" }, text: it.title }),
                        it.isWhitelisted ? el("span", { className: "tc-pill vip", text: "重点优先" }) : null,
                        el("span", { className: `tc-pill ${rb.cls}`, text: rb.txt })
                      ]),
                      el("div", { style: { fontSize: "11.5px", color: "var(--fg-muted)", marginTop: "2px" }, text: `${it.subtitle ? it.subtitle + " · " : ""}全库共 ${it.totalMsgs} 条记录${it.lastUpdated ? " · 上次剖析 " + it.lastUpdated : (it.hasCard ? " · 已建档" : " · 尚未生成档案")}${it.lastTime ? " · 最近活跃 " + it.lastTime : ""}` })
                    ]),
                    el("button", {
                      className: "btn btn-xs btn-soft",
                      text: "单点入队",
                      onClick: () => {
                        const kindMap = { groups: "group_profile", group_members: "member_profile", private: "private_profile" };
                        enqueueTaskItems([{
                          kind: kindMap[UI.batchMode] || "private_profile",
                          username: it.username || "",
                          chatName: it.chatName,
                          memberName: it.memberName || "",
                          platform: it.platform,
                          force: !!UI.batchForce,
                          respectThresholds: false,
                          engine: chosenBatchModel.engine || "",
                          model: chosenBatchModel.model || ""
                        }], "manual", false);
                      }
                    })
                  ]);
                }),
                filteredCands.length > (UI.batchLimit || 60) ? el("div", { style: { textAlign: "center", paddingTop: "10px" } }, [
                  el("button", {
                    className: "btn btn-xs btn-soft",
                    text: `加载更多（已显示 ${UI.batchLimit || 60} / ${filteredCands.length} 项）`,
                    onClick: () => { UI.batchLimit = (UI.batchLimit || 60) + 60; render(); }
                  })
                ]) : null
              ])
            : el("div", { style: { padding: "22px", textAlign: "center", fontSize: "12.5px", color: "var(--fg-muted)" }, text: "当前筛选条件下没有匹配项（可切换上方「全部」或调低「同步与自动调度」中的门槛条数）" }))
    ]));
  }

  // ==================== TAB 3: 同步与增量策略 ====================
  else if (activeTab === "policy") {
    const bCfg = S.briefingConfig || { dailyAutoEnabled: true, dailyAutoTime: "21:30", weeklyAutoEnabled: true, weeklyAutoWeekday: 6, weeklyAutoTime: "21:00" };
    bodyNodes.push(el("div", { className: "tc-section" }, [
      el("div", { className: "tc-sec-head" }, [el("span", { text: "每日简报 / 每周周报定时自动生成（带自动待办入四象限）" })]),
      el("div", { className: "tc-policy-row" }, [
        el("div", { className: "tc-policy-info" }, [
          el("div", { className: "tc-policy-title", text: "每日双端简报定时触发（自动同步 → 多轮提炼 → 同步待办）" }),
          el("div", { className: "tc-policy-desc", text: "到点后自动拉取最新微信+QQ增量、生成日报并把跟进事项智能分流写入四象限（休眠唤醒自动补跑）。" })
        ]),
        el("div", { style: { display: "flex", alignItems: "center", gap: "8px" } }, [
          (() => {
            const ti = el("input", {
              type: "time",
              className: "field-input",
              style: { width: "110px", padding: "4px 8px", fontSize: "12.5px" },
              value: bCfg.dailyAutoTime || "21:30",
              onChange: e => saveBriefingConfigPatch({ dailyAutoTime: e.target.value || "21:30" }, `每日简报时间已设为 ${e.target.value}`)
            });
            ti.value = bCfg.dailyAutoTime || "21:30";
            return ti;
          })(),
          el("button", {
            className: `btn btn-xs${bCfg.dailyAutoEnabled ? " btn-primary" : ""}`,
            text: bCfg.dailyAutoEnabled ? "已开启" : "已关闭",
            onClick: () => saveBriefingConfigPatch({ dailyAutoEnabled: !bCfg.dailyAutoEnabled }, !bCfg.dailyAutoEnabled ? "已开启每日定时简报" : "已关闭每日定时简报")
          })
        ])
      ]),
      el("div", { className: "tc-policy-row" }, [
        el("div", { className: "tc-policy-info" }, [
          el("div", { className: "tc-policy-title", text: "每周双端深度周报定时触发（每周日）" }),
          el("div", { className: "tc-policy-desc", text: "按 7 天跨度聚合核心信源与跨群讨论主线，沉淀深度周报到知识库。" })
        ]),
        el("div", { style: { display: "flex", alignItems: "center", gap: "8px" } }, [
          (() => {
            const ti = el("input", {
              type: "time",
              className: "field-input",
              style: { width: "110px", padding: "4px 8px", fontSize: "12.5px" },
              value: bCfg.weeklyAutoTime || "21:00",
              onChange: e => saveBriefingConfigPatch({ weeklyAutoTime: e.target.value || "21:00" }, `每周周报时间已设为 ${e.target.value}`)
            });
            ti.value = bCfg.weeklyAutoTime || "21:00";
            return ti;
          })(),
          el("button", {
            className: `btn btn-xs${bCfg.weeklyAutoEnabled ? " btn-primary" : ""}`,
            text: bCfg.weeklyAutoEnabled ? "已开启" : "已关闭",
            onClick: () => saveBriefingConfigPatch({ weeklyAutoEnabled: !bCfg.weeklyAutoEnabled }, !bCfg.weeklyAutoEnabled ? "已开启每周定时周报" : "已关闭每周定时周报")
          })
        ])
      ])
    ]));
    const mkToggle = (val, onToggle) => {
      const cb = el("input", {
        type: "checkbox",
        style: { width: "17px", height: "17px", cursor: "pointer" },
        onChange: e => onToggle(!!e.target.checked)
      });
      cb.checked = !!val;
      return cb;
    };
    const mkNumSelect = (curVal, choices, unit, onPick) => el("select", {
      className: "field-input",
      style: { width: "130px", padding: "5px 8px", fontSize: "12.5px", fontWeight: "600" },
      onChange: e => onPick(parseInt(e.target.value, 10))
    }, choices.map(v => {
      const o = el("option", { value: String(v), text: `${v} ${unit}` });
      if (Number(curVal) === v) o.selected = true;
      return o;
    }));

    bodyNodes.push(el("div", { className: "tc-section" }, [
      el("div", { className: "tc-sec-head" }, [el("span", { text: "增量过滤与新用户同步阀门（防百千会话混乱耗额）" })]),
      el("div", { className: "tc-policy-row" }, [
        el("div", { className: "tc-policy-info" }, [
          el("div", { className: "tc-policy-title", text: "无新增内容自动跳过（0 Token 消耗保护）" }),
          el("div", { className: "tc-policy-desc", text: "开启后，没有新消息的用户与群聊在批量或定时任务中一律自动排除跳过，绝不重复消耗模型额度。" })
        ]),
        mkToggle(pol.skipZeroNew !== false, v => saveSyncPolicyPatch({ skipZeroNew: v }, "已更新「无新增跳过」策略"))
      ]),
      el("div", { className: "tc-policy-row" }, [
        el("div", { className: "tc-policy-info" }, [
          el("div", { className: "tc-policy-title", text: "已有档案的增量更新触发门槛" }),
          el("div", { className: "tc-policy-desc", text: "自上次剖析后，累计新增消息达到该条数才纳入智能增量更新（重点白名单不受此限制）。" })
        ]),
        mkNumSelect(pol.minNewMsgsForUpdate || 15, [1, 5, 10, 15, 30, 50, 100, 200], "条新消息", v => saveSyncPolicyPatch({ minNewMsgsForUpdate: v }, `增量更新门槛已设为 ≥ ${v} 条`))
      ]),
      el("div", { className: "tc-policy-row" }, [
        el("div", { className: "tc-policy-info" }, [
          el("div", { className: "tc-policy-title", text: "新用户 / 新群聊的自动纳入机制" }),
          el("div", { className: "tc-policy-desc", text: "决定微信与 QQ 中尚未建档的新增联系人/新群如何参与自动同步剖析。" })
        ]),
        el("select", {
          className: "field-input",
          style: { width: "235px", padding: "5px 8px", fontSize: "12.5px", fontWeight: "600" },
          onChange: e => saveSyncPolicyPatch({ newUserPolicy: e.target.value }, "已更新新用户自动纳入机制")
        }, [
          { k: "threshold", t: "达总消息门槛自动纳入建档" },
          { k: "existing_only", t: "仅增量更新已建档对象（新号手动）" },
          { k: "whitelist_only", t: "仅自动同步重点优先白名单" }
        ].map(opt => {
          const o = el("option", { value: opt.k, text: opt.t });
          if ((pol.newUserPolicy || "threshold") === opt.k) o.selected = true;
          return o;
        }))
      ]),
      el("div", { className: "tc-policy-row" }, [
        el("div", { className: "tc-policy-info" }, [
          el("div", { className: "tc-policy-title", text: "新用户 / 新群首次建档最低消息门槛" }),
          el("div", { className: "tc-policy-desc", text: "过滤临时加好友只说一两句话的过客，总互动消息达到该门槛才建议建档。" })
        ]),
        mkNumSelect(pol.minTotalMsgsForNew || 25, [5, 10, 20, 25, 50, 100, 200], "条总消息", v => saveSyncPolicyPatch({ minTotalMsgsForNew: v }, `新会话首次建档门槛已设为 ≥ ${v} 条`))
      ]),
      el("div", { className: "tc-policy-row" }, [
        el("div", { className: "tc-policy-info" }, [
          el("div", { className: "tc-policy-title", text: "自动排除公众号、服务号、支付与系统通知" }),
          el("div", { className: "tc-policy-desc", text: "自动识别微信服务号、订阅号及系统营销通知，避免混入人物关系剖析。" })
        ]),
        mkToggle(pol.autoSkipOfficialAndSystem !== false, v => saveSyncPolicyPatch({ autoSkipOfficialAndSystem: v }, "已更新公众号/系统通知过滤开关"))
      ])
    ]));

    bodyNodes.push(el("div", { className: "tc-section" }, [
      el("div", { className: "tc-sec-head" }, [el("span", { text: "定时后台同步与每日自动剖析调度" })]),
      el("div", { className: "tc-policy-row" }, [
        el("div", { className: "tc-policy-info" }, [
          el("div", { className: "tc-policy-title", text: "后台周期性增量拉取微信 + QQ 最新消息" }),
          el("div", { className: "tc-policy-desc", text: "开启后，后台守护进程按设定间隔静默只读刷新微信与 QQ 消息归档，作为任务入队跟踪。" })
        ]),
        el("div", { style: { display: "flex", alignItems: "center", gap: "8px" } }, [
          mkNumSelect(pol.autoSyncIntervalMin || 20, [10, 15, 20, 30, 60, 120], "分钟/次", v => saveSyncPolicyPatch({ autoSyncIntervalMin: v }, `后台同步间隔已设为每 ${v} 分钟`)),
          mkToggle(!!pol.autoSyncEnabled, v => saveSyncPolicyPatch({ autoSyncEnabled: v }, v ? "已开启后台定时双端同步" : "已关闭后台定时同步"))
        ])
      ]),
      el("div", { className: "tc-policy-row" }, [
        el("div", { className: "tc-policy-info" }, [
          el("div", { className: "tc-policy-title", text: "每日定时自动启动增量档案剖析" }),
          el("div", { className: "tc-policy-desc", text: "每天到达指定时间后，自动按上方规则与黑白名单把达标会话推入限流队列，空闲时段静默沉淀 Obsidian。" })
        ]),
        el("div", { style: { display: "flex", alignItems: "center", gap: "8px" } }, [
          (() => {
            const ti = el("input", {
              type: "time",
              className: "field-input",
              style: { width: "110px", padding: "4px 8px", fontSize: "12.5px" },
              value: pol.autoProfileTime || "23:00",
              onChange: e => saveSyncPolicyPatch({ autoProfileTime: e.target.value || "23:00" }, `每日自动剖析时间已设为 ${e.target.value}`)
            });
            ti.value = pol.autoProfileTime || "23:00";
            return ti;
          })(),
          mkToggle(!!pol.autoProfileScheduleEnabled, v => saveSyncPolicyPatch({ autoProfileScheduleEnabled: v }, v ? "已开启每日定时自动剖析" : "已关闭每日定时自动剖析"))
        ])
      ]),
      el("div", { className: "tc-policy-row" }, [
        el("div", { className: "tc-policy-info" }, [
          el("div", { className: "tc-policy-title", text: "单轮自动入队上限保护 & 覆盖类型" }),
          el("div", { className: "tc-policy-desc", text: "即使当天有上百个活跃群聊，单轮最多只挑重点白名单及增量最高的 N 个排入队列，彻底杜绝额度失控。" })
        ]),
        el("div", { style: { display: "flex", alignItems: "center", gap: "10px", flexWrap: "wrap" } }, [
          el("label", { style: { display: "inline-flex", alignItems: "center", gap: "4px", fontSize: "12px", cursor: "pointer" } }, [
            mkToggle(pol.autoProfileIncludeGroups !== false, v => saveSyncPolicyPatch({ autoProfileIncludeGroups: v })),
            el("span", { text: "含群聊生态" })
          ]),
          el("label", { style: { display: "inline-flex", alignItems: "center", gap: "4px", fontSize: "12px", cursor: "pointer" } }, [
            mkToggle(pol.autoProfileIncludePrivate !== false, v => saveSyncPolicyPatch({ autoProfileIncludePrivate: v })),
            el("span", { text: "含私聊人物" })
          ]),
          mkNumSelect(pol.autoProfileMaxPerRun || 15, [5, 10, 15, 25, 40, 60, 100], "个/轮", v => saveSyncPolicyPatch({ autoProfileMaxPerRun: v }, `单轮自动入队上限已设为 ${v} 个`))
        ])
      ]),
      el("div", { className: "tc-policy-row" }, [
        el("div", { className: "tc-policy-info" }, [
          el("div", { className: "tc-policy-title", text: "冷启动全库积压 · 每晚自动配额消化" }),
          el("div", { className: "tc-policy-desc", text: "开启后，每晚到达上方剖析时间时，自动按「群聊 → 私聊 → 重点群核心成员」优先级静默消化 N 个未建档对象，直至全库建完并自动转入增量更新。" })
        ]),
        el("div", { style: { display: "flex", alignItems: "center", gap: "8px" } }, [
          mkNumSelect(pol.onboardingDailyQuota || 30, [10, 20, 30, 50, 80, 100], "个/晚", v => saveSyncPolicyPatch({ onboardingDailyQuota: v }, `每晚冷启动消化配额已设为 ${v} 个`)),
          mkToggle(!!pol.onboardingDailyQuotaEnabled, v => saveSyncPolicyPatch({ onboardingDailyQuotaEnabled: v }, v ? "已开启每晚自动配额消化全库积压" : "已关闭每晚自动配额消化"))
        ])
      ])
    ]));
  }

  // ==================== TAB 4: 黑白名单调控 ====================
  else if (activeTab === "rules") {
    if (tc.candidatesKey !== "all_sessions::" && !tc.candidatesLoading) {
      setTimeout(() => ensureTaskCandidatesLoaded(true), 0);
    }
    const blList = Array.isArray(pol.blacklist) ? pol.blacklist : [];
    const wlList = Array.isArray(pol.whitelist) ? pol.whitelist : [];
    const rawAll = tc.candidates || [];
    const rq = (UI.rulesSearch || "").trim().toLowerCase();
    const filteredRules = rawAll.filter(it => {
      if (UI.rulesPlatform !== "all" && it.platform !== UI.rulesPlatform) return false;
      if (UI.rulesFilter === "blacklist" && !it.isBlacklisted) return false;
      if (UI.rulesFilter === "whitelist" && !it.isWhitelisted) return false;
      if (rq && !`${it.title} ${it.rawTitle || ""} ${it.username || ""}`.toLowerCase().includes(rq)) return false;
      return true;
    });

    const toggleBlacklist = (it, excludeSync = false) => {
      let nextBl = blList.slice();
      const idx = nextBl.findIndex(x => x && (x.key === it.key || x.title === it.chatName));
      if (idx >= 0 && !excludeSync && nextBl[idx].excludeSync === false) {
        nextBl.splice(idx, 1);
        saveSyncPolicyPatch({ blacklist: nextBl }, `已将「${it.title}」移出排除名单`);
      } else if (idx >= 0) {
        nextBl[idx] = { ...nextBl[idx], excludeSync: !!excludeSync };
        saveSyncPolicyPatch({ blacklist: nextBl }, excludeSync ? `已设为连同消息同步一并忽略：「${it.title}」` : `已设为仅排除 AI 分析：「${it.title}」`);
      } else {
        const nextWl = wlList.filter(x => !(x && (x.key === it.key || x.title === it.chatName)));
        nextBl.unshift({
          key: it.key,
          title: it.chatName,
          platform: it.platform,
          chatType: it.chatType,
          excludeSync: !!excludeSync,
          addedAt: new Date().toISOString().slice(0, 10)
        });
        saveSyncPolicyPatch({ blacklist: nextBl, whitelist: nextWl }, `已排除「${it.title}」（不再消耗任何 AI 分析额度）`);
      }
    };

    const toggleWhitelist = (it) => {
      let nextWl = wlList.slice();
      const idx = nextWl.findIndex(x => x && (x.key === it.key || x.title === it.chatName));
      if (idx >= 0) {
        nextWl.splice(idx, 1);
        saveSyncPolicyPatch({ whitelist: nextWl }, `已取消「${it.title}」的重点优先标记`);
      } else {
        const nextBl = blList.filter(x => !(x && (x.key === it.key || x.title === it.chatName)));
        nextWl.unshift({
          key: it.key,
          title: it.chatName,
          platform: it.platform,
          chatType: it.chatType,
          addedAt: new Date().toISOString().slice(0, 10)
        });
        saveSyncPolicyPatch({ whitelist: nextWl, blacklist: nextBl }, `已将「${it.title}」设为重点优先跟进对象`);
      }
    };

    const ruleSearchEl = el("input", {
      id: "tc-rules-search",
      className: "field-input",
      style: { width: "220px", padding: "5px 10px", fontSize: "12.5px" },
      placeholder: "搜索群名或联系人快速排除/置顶...",
      value: UI.rulesSearch,
      onCompositionstart: () => { UI.isComposing = true; },
      onCompositionend: e => { UI.isComposing = false; UI.rulesSearch = e.target.value; UI.rulesLimit = 60; render(); },
      onInput: e => { UI.rulesSearch = e.target.value; UI.rulesLimit = 60; if (!UI.isComposing && !e.isComposing) render(); }
    });
    ruleSearchEl.value = UI.rulesSearch;

    bodyNodes.push(el("div", { className: "tc-section" }, [
      el("div", { style: { display: "flex", alignItems: "center", justifyContent: "space-between", gap: "10px", flexWrap: "wrap", paddingBottom: "10px", borderBottom: "1px solid var(--border)", marginBottom: "10px" } }, [
        el("div", { style: { display: "flex", alignItems: "center", gap: "6px", flexWrap: "wrap" } }, [
          ...[
            { id: "all", t: `全部会话 (${rawAll.length})` },
            { id: "blacklist", t: `已排除黑名单 (${blList.length})` },
            { id: "whitelist", t: `重点优先白名单 (${wlList.length})` }
          ].map(rf => el("button", {
            className: `btn btn-xs${UI.rulesFilter === rf.id ? " btn-primary" : " btn-soft"}`,
            text: rf.t,
            onClick: () => { UI.rulesFilter = rf.id; UI.rulesLimit = 60; render(); }
          })),
          ...[
            { id: "all", t: "全部端" },
            { id: "wechat", t: "微信" },
            { id: "qq", t: "QQ" }
          ].map(pf => el("button", {
            className: `btn btn-xs${UI.rulesPlatform === pf.id ? " btn-primary" : ""}`,
            text: pf.t,
            onClick: () => { UI.rulesPlatform = pf.id; UI.rulesLimit = 60; render(); }
          }))
        ]),
        el("div", { style: { display: "flex", alignItems: "center", gap: "6px", flexWrap: "wrap" } }, [
          el("span", { style: { fontSize: "11.5px", color: "var(--fg-muted)" }, text: "快捷筛噪声：" }),
          ...[
            { label: "旧工作/发货", q: "发货" },
            { label: "闲鱼/广告/羊毛", q: "闲鱼" },
            { label: "清空筛选", q: "" }
          ].map(p => el("button", {
            className: "btn btn-xs btn-soft",
            text: p.label,
            onClick: () => { UI.rulesSearch = p.q; UI.rulesLimit = 60; render(); }
          })),
          filteredRules.filter(x => !x.isBlacklisted).length > 0 && (UI.rulesSearch || "").trim() ? el("button", {
            className: "btn btn-xs btn-danger",
            text: `一键批量屏蔽这 ${filteredRules.filter(x => !x.isBlacklisted).length} 个会话`,
            onClick: () => {
              const targets = filteredRules.filter(x => !x.isBlacklisted);
              const curBl = blList.slice();
              const curWl = wlList.slice();
              const bCfg0 = S.briefingConfig || {};
              const curExcl = (Array.isArray(bCfg0.excludedSources) ? bCfg0.excludedSources : []).slice();
              targets.forEach(it => {
                const ent = { key: it.key, title: it.chatName, platform: it.platform, chatType: it.chatType, excludeSync: false, addedAt: new Date().toISOString().slice(0, 10) };
                if (!curBl.some(x => x.key === it.key || x.title === it.chatName)) curBl.unshift(ent);
                if (!curExcl.some(x => x.key === it.key || x.title === it.chatName)) curExcl.unshift(ent);
              });
              const targetKeys = new Set(targets.map(t => t.key));
              const nextWl = curWl.filter(x => !targetKeys.has(x.key));
              if (typeof saveBriefingConfigPatch === "function") saveBriefingConfigPatch({ excludedSources: curExcl }, "");
              saveSyncPolicyPatch({ blacklist: curBl, whitelist: nextWl }, `已批量屏蔽 ${targets.length} 个会话（简报与自动剖析均不再采集）`);
            }
          }) : null,
          ruleSearchEl
        ])
      ]),

      tc.candidatesLoading
        ? makeLoadingSpinnerNode("正在加载双端全部会话名单...")
        : el("div", {}, [
            ...filteredRules.slice(0, UI.rulesLimit || 60).map(it => el("div", { className: "tc-cand-row" }, [
              makeWxAvatar(it.chatName, it.chatType === "group", true, it.username || ""),
              el("div", { style: { flex: 1, minWidth: 0 } }, [
                el("div", { style: { display: "flex", alignItems: "center", gap: "6px", flexWrap: "wrap" } }, [
                  el("span", { className: `tc-pill ${it.platform === "qq" ? "qq" : "wx"}`, text: `${it.platform === "qq" ? "QQ" : "微信"}${it.chatType === "group" ? "群" : "私聊"}` }),
                  el("span", { style: { fontSize: "13px", fontWeight: "700" }, text: it.title }),
                  it.isWhitelisted ? el("span", { className: "tc-pill vip", text: "重点优先" }) : null,
                  it.isBlacklisted ? el("span", { className: "tc-pill err", text: it.excludeSync ? "排除同步+分析" : "已排除 AI 分析" }) : null
                ]),
                el("div", { style: { fontSize: "11.5px", color: "var(--fg-muted)", marginTop: "2px" }, text: `共 ${it.totalMsgs} 条消息${it.hasCard ? " · 已建档" : " · 未建档"}` })
              ]),
              el("div", { style: { display: "flex", alignItems: "center", gap: "6px", flexShrink: 0 } }, [
                el("button", {
                  className: `btn btn-xs${it.isWhitelisted ? " btn-primary" : ""}`,
                  text: it.isWhitelisted ? "已置顶优先" : "重点优先",
                  onClick: () => toggleWhitelist(it)
                }),
                el("button", {
                  className: `btn btn-xs${it.isBlacklisted ? " btn-danger" : ""}`,
                  text: it.isBlacklisted ? "恢复正常" : "排除分析",
                  onClick: () => {
                    if (it.isBlacklisted) {
                      const nextBl = blList.filter(x => !(x && (x.key === it.key || x.title === it.chatName)));
                      saveSyncPolicyPatch({ blacklist: nextBl }, `已将「${it.title}」移出排除名单`);
                    } else {
                      toggleBlacklist(it, false);
                    }
                  }
                }),
                it.isBlacklisted ? el("label", {
                  style: { display: "inline-flex", alignItems: "center", gap: "3px", fontSize: "11px", color: "var(--fg-muted)", cursor: "pointer" },
                  title: "勾选后，微信/QQ同步脚本也将直接跳过拉取该会话"
                }, [
                  (() => {
                    const cb = el("input", {
                      type: "checkbox",
                      onChange: e => toggleBlacklist(it, !!e.target.checked)
                    });
                    cb.checked = !!it.excludeSync;
                    return cb;
                  })(),
                  el("span", { text: "连同步忽略" })
                ]) : null
              ])
            ])),
            filteredRules.length > (UI.rulesLimit || 60) ? el("div", { style: { textAlign: "center", paddingTop: "10px" } }, [
              el("button", {
                className: "btn btn-xs btn-soft",
                text: `展开更多（已显示 ${UI.rulesLimit || 60} / ${filteredRules.length} 个会话）`,
                onClick: () => { UI.rulesLimit = (UI.rulesLimit || 60) + 60; render(); }
              })
            ]) : null,
            !filteredRules.length ? el("div", { style: { padding: "20px", textAlign: "center", fontSize: "12.5px", color: "var(--fg-muted)" }, text: "当前列表为空" }) : null
          ])
    ]));
  }

  // ==================== TAB 5: 跨群人物综合剖析 & 跨账号身份关联 ====================
  else if (activeTab === "identities") {
    if (!Array.isArray(tc.identityLinks) && !_idLinksLoading) {
      setTimeout(() => ensureIdentityLinksLoaded(false), 0);
    }
    if (!Array.isArray(tc.crossPeople) && !_crossPeopleLoading) {
      setTimeout(() => loadCrossScenePeople(UI.crossPeopleQuery || "", UI.crossPeoplePlat || "all"), 0);
    }
    if (!Array.isArray(tc.linkableAccounts)) {
      setTimeout(() => loadLinkableAccounts(UI.idSearchQuery || "", UI.idSearchPlat || "all"), 0);
    }
    const groups = Array.isArray(tc.identityLinks) ? tc.identityLinks : [];
    const crossPeople = Array.isArray(tc.crossPeople) ? tc.crossPeople : [];
    const cpMeta = tc.crossPeopleMeta || {};
    const accounts = Array.isArray(tc.linkableAccounts) ? tc.linkableAccounts : [];
    const draftMembers = Array.isArray(UI.idLinkDraftMembers) ? UI.idLinkDraftMembers : [];

    // Section 1: 跨群/跨账号人物综合分析总入口（自动聚合所有 ≥2 场域活跃人物 + 已绑定多账号）
    const cpSearchInput = el("input", {
      className: "field-input",
      style: { flex: 1, minWidth: "200px", padding: "6px 10px", fontSize: "12.5px" },
      placeholder: "搜索跨群人物或所在群聊名称...",
      value: UI.crossPeopleQuery || "",
      onInput: e => {
        UI.crossPeopleQuery = e.target.value;
        loadCrossScenePeople(UI.crossPeopleQuery, UI.crossPeoplePlat || "all");
      }
    });
    cpSearchInput.value = UI.crossPeopleQuery || "";

    bodyNodes.push(el("div", { className: "tc-section" }, [
      el("div", { className: "tc-sec-head" }, [
        el("span", { text: `跨群 / 跨账号人物综合分析台（${cpMeta.total || crossPeople.length} 人）` }),
        el("span", { style: { fontSize: "11.5px", color: "var(--fg-muted)" }, text: "自动汇聚同号跨多群 + 私聊 + 手动绑定小号，横向对比多场域角色并沉淀综合档案" })
      ]),
      el("div", { style: { display: "flex", gap: "8px", flexWrap: "wrap", alignItems: "center", marginBottom: "10px" } }, [
        cpSearchInput,
        ...[{ id: "all", t: "全部平台" }, { id: "wechat", t: "微信" }, { id: "qq", t: "QQ" }].map(pf =>
          el("button", {
            className: `btn btn-xs${(UI.crossPeoplePlat || "all") === pf.id ? " btn-primary" : " btn-soft"}`,
            text: pf.t,
            onClick: () => {
              UI.crossPeoplePlat = pf.id;
              loadCrossScenePeople(UI.crossPeopleQuery || "", pf.id);
            }
          })
        ),
        el("button", {
          className: "btn btn-xs btn-soft",
          text: "刷新人物列表",
          onClick: () => loadCrossScenePeople(UI.crossPeopleQuery || "", UI.crossPeoplePlat || "all")
        })
      ]),
      crossPeople.length
        ? el("div", { style: { maxHeight: "340px", overflowY: "auto", display: "flex", flexDirection: "column", gap: "8px" } }, crossPeople.slice(0, 60).map(cp => {
            const isRunningCp = ((tc.running || []).some(t => t && t.kind === "cross_person_synthesis" && t.canonicalName === cp.canonicalName));
            return el("div", { className: "tc-cand-row", style: { justifyContent: "space-between", alignItems: "flex-start" } }, [
              el("div", { style: { flex: 1, minWidth: 0 } }, [
                el("div", { style: { display: "flex", alignItems: "center", gap: "6px", flexWrap: "wrap" } }, [
                  el("span", { style: { fontSize: "13.5px", fontWeight: "700" }, text: cp.canonicalName }),
                  cp.isManualLink
                    ? el("span", { className: "tc-pill stream", text: `跨账号绑定 · ${(cp.linkedAccounts || []).length} 号` })
                    : el("span", { className: `tc-pill ${cp.platform === "qq" ? "qq" : "wx"}`, text: cp.platform === "qq" ? "QQ 同号跨群" : "微信同号跨群" }),
                  el("span", { style: { fontSize: "11.5px", color: "var(--fg-muted)" }, text: `跨 ${cp.sceneCount} 场域（${cp.groupCount} 群${cp.privateCount ? ` + ${cp.privateCount} 私聊` : ""}）· 累计 ${cp.totalMsgs} 条` }),
                  cp.hasCrossSynthesis
                    ? el("span", { className: "tc-pill ok", text: `已综合研判 · ${cp.crossUpdatedAt || ""}` })
                    : null
                ]),
                el("div", { style: { display: "flex", flexWrap: "wrap", gap: "4px", marginTop: "6px" } }, (cp.scenes || []).slice(0, 6).map(sc =>
                  el("button", {
                    className: "btn btn-xs btn-soft",
                    style: { fontSize: "11px", padding: "2px 6px" },
                    text: `${sc.chatType === "group" ? "群" : "私聊"}·${sc.cleanTitle} (${sc.msgs})`,
                    onClick: () => jumpToSourceChat(sc.chatName)
                  })
                ))
              ]),
              el("div", { style: { display: "flex", gap: "6px", flexShrink: 0, flexWrap: "wrap" } }, [
                el("button", {
                  className: "btn btn-xs btn-primary",
                  disabled: isRunningCp,
                  text: isRunningCp ? "剖析中..." : (cp.hasCrossSynthesis ? "重算综合画像" : "跨群综合剖析"),
                  onClick: () => {
                    if (typeof triggerCrossPersonSynthesis === "function") {
                      triggerCrossPersonSynthesis({
                        canonicalName: cp.canonicalName,
                        groupId: cp.isManualLink ? cp.id : "",
                        platform: cp.isManualLink ? "all" : cp.platform,
                        chatName: cp.primaryChat || "",
                        memberName: cp.canonicalName,
                        switchToQueue: true
                      });
                    }
                  }
                }),
                cp.relPath ? el("button", {
                  className: "btn btn-xs btn-soft",
                  text: "查看综合档案",
                  onClick: () => openVaultNotePreviewModal(cp.relPath, `${cp.canonicalName} · 综合人物档案`)
                }) : null
              ])
            ]);
          }))
        : el("div", { style: { padding: "18px", textAlign: "center", fontSize: "12.5px", color: "var(--fg-muted)" }, text: _crossPeopleLoading ? "正在聚合跨群活跃人物..." : "暂无跨 ≥2 个场域的活跃人物（可尝试切换平台或在下方手动绑定跨账号）" })
    ]));

    // Builder card
    const nameInput = el("input", {
      className: "field-input",
      style: { width: "200px", padding: "6px 10px", fontSize: "12.5px" },
      placeholder: "统一称呼（如：张三-产品）",
      value: UI.idLinkDraftName || "",
      onInput: e => { UI.idLinkDraftName = e.target.value; }
    });
    nameInput.value = UI.idLinkDraftName || "";

    const searchInput = el("input", {
      className: "field-input",
      style: { flex: 1, minWidth: "180px", padding: "6px 10px", fontSize: "12.5px" },
      placeholder: "搜索要关联的微信/QQ 联系人或群成员...",
      value: UI.idSearchQuery || "",
      onInput: e => {
        UI.idSearchQuery = e.target.value;
        loadLinkableAccounts(UI.idSearchQuery, UI.idSearchPlat || "all");
      }
    });
    searchInput.value = UI.idSearchQuery || "";

    bodyNodes.push(el("div", { className: "tc-section" }, [
      el("div", { className: "tc-sec-head" }, [
        el("span", { text: "手动绑定跨账号 / 跨平台身份（QQ主号+小号 / QQ+微信）" }),
        el("span", { style: { fontSize: "11.5px", color: "var(--fg-muted)" }, text: "同账号在不同群的发言已自动关联，无需手动绑定" })
      ]),
      el("div", { style: { display: "flex", gap: "8px", flexWrap: "wrap", alignItems: "center", marginBottom: "10px" } }, [
        nameInput,
        searchInput,
        ...[{ id: "all", t: "全部" }, { id: "wechat", t: "微信" }, { id: "qq", t: "QQ" }].map(pf =>
          el("button", {
            className: `btn btn-xs${(UI.idSearchPlat || "all") === pf.id ? " btn-primary" : " btn-soft"}`,
            text: pf.t,
            onClick: () => {
              UI.idSearchPlat = pf.id;
              loadLinkableAccounts(UI.idSearchQuery || "", pf.id);
            }
          })
        ),
        el("button", {
          className: "btn btn-sm btn-primary",
          disabled: draftMembers.length < 2,
          text: `保存关联 (${draftMembers.length} 个账号)`,
          onClick: () => saveIdentityLinkGroup()
        })
      ]),
      draftMembers.length ? el("div", { style: { display: "flex", gap: "6px", flexWrap: "wrap", marginBottom: "10px", padding: "8px 10px", borderRadius: "10px", background: "rgba(37,99,235,0.06)", border: "1px dashed rgba(37,99,235,0.3)" } }, [
        el("span", { style: { fontSize: "12px", fontWeight: "700", color: "var(--accent)", marginRight: "4px" }, text: "已选待合并：" }),
        ...draftMembers.map((dm, idx) => el("span", { className: `tc-pill ${dm.platform === "qq" ? "qq" : "wx"}`, style: { cursor: "pointer" }, title: "点击移除", text: `${dm.platform === "qq" ? "QQ" : "微信"}·${dm.label} ✕`, onClick: () => {
          UI.idLinkDraftMembers = draftMembers.filter((_, i) => i !== idx);
          render();
        } }))
      ]) : null,
      el("div", { style: { maxHeight: "220px", overflowY: "auto", display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(220px, 1fr))", gap: "6px" } },
        accounts.slice(0, 60).map(acc => {
          const isPicked = draftMembers.some(d => d.platform === acc.platform && d.label === acc.label);
          return el("button", {
            className: `btn btn-xs${isPicked ? " btn-primary" : " btn-soft"}`,
            style: { justifyContent: "space-between", textAlign: "left", padding: "6px 9px" },
            onClick: () => {
              if (isPicked) {
                UI.idLinkDraftMembers = draftMembers.filter(d => !(d.platform === acc.platform && d.label === acc.label));
              } else {
                UI.idLinkDraftMembers = [...draftMembers, { platform: acc.platform, accountId: acc.accountId, label: acc.label, chatHint: acc.chatHint || "" }];
              }
              render();
            }
          }, [
            el("span", { style: { overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }, text: acc.label }),
            el("span", { style: { fontSize: "10.5px", opacity: 0.75, marginLeft: "6px" }, text: `${acc.msgs || 0}条` })
          ]);
        })
      )
    ]));

    // Saved links list
    bodyNodes.push(el("div", { className: "tc-section" }, [
      el("div", { className: "tc-sec-head" }, [
        el("span", { text: `已绑定的跨账号身份组（${groups.length}）` })
      ]),
      groups.length
        ? el("div", {}, groups.map(g => el("div", { className: "tc-cand-row", style: { justifyContent: "space-between" } }, [
            el("div", { style: { flex: 1, minWidth: 0 } }, [
              el("div", { style: { display: "flex", alignItems: "center", gap: "6px", flexWrap: "wrap" } }, [
                el("span", { style: { fontSize: "13.5px", fontWeight: "700" }, text: g.canonicalName }),
                ...(g.members || []).map(m => el("span", { className: `tc-pill ${m.platform === "qq" ? "qq" : "wx"}`, text: `${m.platform === "qq" ? "QQ" : "微信"} · ${m.label}` }))
              ]),
              el("div", { style: { fontSize: "11.5px", color: "var(--fg-muted)", marginTop: "3px" }, text: `剖析其中任意一个账号时，将自动合并这 ${(g.members || []).length} 个账号及全部跨群发言做综合研判 · 更新于 ${g.updatedAt || ""}` })
            ]),
            el("div", { style: { display: "flex", gap: "6px", flexShrink: 0 } }, [
              el("button", {
                className: "btn btn-xs btn-primary",
                text: "跨群综合剖析",
                onClick: () => {
                  const m0 = (g.members && g.members[0]) || {};
                  if (typeof triggerCrossPersonSynthesis === "function") {
                    triggerCrossPersonSynthesis({
                      canonicalName: g.canonicalName || m0.label || "",
                      groupId: g.id,
                      platform: "all",
                      chatName: m0.chatHint || "",
                      memberName: g.canonicalName || m0.label || "",
                      switchToQueue: true
                    });
                  }
                }
              }),
              el("button", {
                className: "btn btn-xs btn-danger",
                text: "解除关联",
                onClick: () => deleteIdentityLinkGroup(g.id)
              })
            ])
          ])))
        : el("div", { style: { padding: "20px", textAlign: "center", fontSize: "12.5px", color: "var(--fg-muted)" }, text: "暂无手动跨账号关联；可在上方搜索并勾选 2 个以上账号（如 QQ 主号+小号 或 QQ+微信）进行绑定" })
    ]));
  }

  if (bodyOnly) return bodyNodes;
  return el("section", { className: "main-pane" }, [
    header,
    el("div", { className: "workspace-scroll" }, bodyNodes)
  ]);
}

