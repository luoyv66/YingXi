/* Column 3: Assistant Module Views (Focused per Topic!) */
function renderAssistantMain() {
  const topic = UI.activeTopic;

  // Topic A: Today's Focused Priorities (左侧纯净待办 + 右侧可折叠 AI 协作栏，零遮挡零堆积)
  if (topic === "today") {
    const urgent = (S.lists["重要紧急"] || []).map(it => ({ ...it, list: "重要紧急" }));
    const other = allActiveTodos().filter(it => it.list !== "重要紧急");
    const todayMsgCnt = (S.chatThreads["today"] || []).length;
    const collabOpen = UI.topicCollabOpen.today !== false;

    const header = renderMainHeader("今日优先待办", "左侧专注处理待办 · 右侧可展开 AI 协作并 @ 待办自动溯源原始聊天", [
      el("button", {
        className: `btn btn-sm${collabOpen ? " btn-primary" : " btn-soft"}`,
        text: `AI 协作${todayMsgCnt ? ` (${todayMsgCnt})` : ""}`,
        onClick: () => { UI.topicCollabOpen.today = !collabOpen; render(); }
      })
    ]);

    const banner = el("div", { className: "summary-banner" }, [
      el("div", { className: "summary-banner-text" }, [
        el("strong", { text: "今日双端简报已就绪" }),
        document.createTextNode(` · 已同步微信 + QQ 共 ${S.wxChatCount} 个会话，干货与链接已整理在「每日双端简报」频道`)
      ]),
      el("button", { className: "btn btn-soft btn-xs", text: "去阅读简报 →", onClick: () => { UI.activeTopic = "briefing"; render(); } })
    ]);

    const urgentCard = el("div", { className: "rich-card" }, [
      el("div", { className: "rich-card-head" }, [
        el("div", { className: "rich-card-title", text: `重要且紧急 · 优先处理（${urgent.length}）` }),
        el("button", { className: "btn btn-xs", text: "四象限视图 →", onClick: () => { UI.module = "todos"; UI.todoFilter = "quadrant"; render(); } })
      ]),
      el("div", { className: "rich-card-body" },
        urgent.length ? urgent.map(it => renderTodoRow(it, { hideQuadPill: true })) : [el("div", { className: "quad-empty", text: "太棒了，目前没有紧急待办 " })]
      )
    ]);

    const otherCard = el("div", { className: "rich-card" }, [
      el("div", { className: "rich-card-head" }, [
        el("div", { className: "rich-card-title", text: `其他待办与灵感（${other.length}）` }),
        el("button", {
          className: "btn btn-xs",
          text: UI.showOtherQuadsInToday ? "收起" : `展开全部 (${other.length})`,
          onClick: () => { UI.showOtherQuadsInToday = !UI.showOtherQuadsInToday; render(); }
        })
      ]),
      UI.showOtherQuadsInToday ? el("div", { className: "rich-card-body" },
        other.length ? other.map(it => renderTodoRow(it)) : [el("div", { className: "quad-empty", text: "暂无其他待办" })]
      ) : null
    ]);

    const rightCollab = collabOpen ? el("aside", { className: "collab-rail", style: { width: `${UI.rightPanelWidth}px` } }, [
      el("div", { className: "brf-archive-head" }, [
        el("div", { style: { fontSize: "13px", fontWeight: "700" }, text: "待办 AI 协作" }),
        el("button", { className: "btn btn-xs", text: "收起 ✕", onClick: () => { UI.topicCollabOpen.today = false; render(); } })
      ]),
      ...renderTopicCollabBody(
        "today",
        "输入 @ 引用具体待办（自动溯源原聊天上下 15 条），或让 AI 拆解任务、增改待办、记灵感…",
        "待办协作助手（支持自动溯源原文）",
        "点左侧任意待办上的「讨论」或直接输入 @ 引用待办，AI 会自动找回原始微信/QQ对话背景再与你协作。",
        [
          { label: "帮我建待办", fill: "帮我建一个待办：" },
          { label: "记一条灵感", fill: "帮我记入灵感备忘：" },
          { label: "扫承诺", send: "扫承诺" }
        ]
      )
    ]) : null;

    return el("section", { className: "main-pane" }, [
      header,
      el("div", { className: "brf-split-layout" }, [
        el("div", { className: "brf-reader-col" }, [
          el("div", { className: "chat-stream" }, [
            el("div", { className: "center-col", style: { maxWidth: "none" } }, [banner, urgentCard, otherCard])
          ])
        ]),
        rightCollab ? makeRightPanelResizer(".collab-rail") : null,
        rightCollab
      ])
    ]);
  }

  // Topic B: Daily Briefing (Left Focused Reader + Right Daily Archive Rail — auto-folds previous day, zero bottom pile-up!)
  if (topic === "briefing") {
    const dig = S.briefingDigest || { totalBriefings: 0, unreadCount: 0, tiles: [], resources: [], followups: [], unreadMerge: { count: 0 } };
    const subSeg = el("div", { className: "segmented" }, [
      el("button", { className: `seg-btn${UI.brfSubTab === "tiles" ? " active" : ""}`, text: "每日简报", onClick: () => { UI.brfSubTab = "tiles"; render(); } }),
      el("button", { className: `seg-btn${UI.brfSubTab === "resources" ? " active" : ""}`, text: `资源库 (${(dig.resources || []).length})`, onClick: () => { UI.brfSubTab = "resources"; render(); } }),
      el("button", { className: `seg-btn${UI.brfSubTab === "followups" ? " active" : ""}`, text: `未处理跟进 (${(dig.followups || []).length})`, onClick: () => { UI.brfSubTab = "followups"; render(); } }),
    ]);

    const isDailyRunning = S.isGeneratingBriefing || ((S.taskCenter.running || []).some(t => t.kind === "briefing" && t.period !== "weekly")) || ((S.taskCenter.queued || []).some(t => t.kind === "briefing" && t.period !== "weekly"));
    const isWeeklyRunning = ((S.taskCenter.running || []).some(t => t.kind === "briefing" && t.period === "weekly")) || ((S.taskCenter.queued || []).some(t => t.kind === "briefing" && t.period === "weekly"));

    const header = renderMainHeader("每日 / 每周双端简报", "支持三级信源出处规划与个人关注偏好 · 左侧专注阅读 · 右侧收纳一键切换", [
      subSeg,
      el("button", {
        className: "btn btn-sm btn-soft",
        text: "偏好与出处规划",
        title: "配置个人关注领域、摘取深度、三级信源（核心必读/常规/排除）及日报/周报定时计划",
        onClick: () => openBriefingConfigModal()
      }),
      el("button", {
        className: "btn btn-sm",
        text: isWeeklyRunning ? "周报生成中..." : "生成本周周报",
        disabled: isWeeklyRunning,
        title: "按 7 天跨度聚合核心信源与高价值共识，生成深度周报（后台队列运行，切页不断）",
        onClick: () => triggerBriefingTask("weekly")
      }),
      el("button", {
        className: "btn btn-primary btn-sm",
        text: isDailyRunning ? "日报生成中..." : "生成今日简报",
        disabled: isDailyRunning,
        onClick: () => triggerBriefingTask("daily")
      })
    ]);

    if (UI.brfSubTab === "tiles") {
      const rawTiles = dig.tiles || [];
      const pFilter = UI.brfPeriodFilter || "all";
      const allTiles = pFilter === "all"
        ? rawTiles
        : rawTiles.filter(t => {
            const isW = t.period === "weekly" || String(t.id || "").endsWith("_weekly");
            return pFilter === "weekly" ? isW : !isW;
          });
      const latestId = (rawTiles[0] && rawTiles[0].id) || S.briefing.id || "";
      const activeId = UI.selectedBrfId || ((allTiles[0] && allTiles[0].id) || latestId);
      const activeTile = rawTiles.find(t => t.id === activeId) || allTiles[0] || null;

      const selectBriefingDay = (targetId) => {
        UI.selectedBrfId = targetId;
        const isLatest = targetId === latestId && !!S.briefing.md;
        if (targetId !== "__unread_merge__" && !isLatest && !S.briefingCache[targetId]) {
          refreshBriefingStateFromServer(targetId);
          post("loadBriefingDrawer", { snapId: targetId });
        }
        render();
        const sc = document.getElementById("brf-reader-scroll");
        if (sc) sc.scrollTop = 0;
      };

      // Left Main Reading Pane (ONLY ONE active briefing at a time — previous one auto-folds into right rail!)
      const readerBlocks = [];
      const bCfgLive = S.briefingConfig || {};
      const polLive = (S.taskCenter && S.taskCenter.policy) || {};
      const curTier2 = bCfgLive.tier2Mode || "selected";
      const coreCnt = Math.max((bCfgLive.coreSources || []).length, (polLive.whitelist || []).length);
      const exclCnt = Math.max((bCfgLive.excludedSources || []).length, (polLive.blacklist || []).length);
      readerBlocks.push(el("div", {
        style: {
          display: "flex", alignItems: "center", justifyContent: "space-between", gap: "8px", flexWrap: "wrap",
          padding: "8px 12px", borderRadius: "12px", background: "var(--card-bg)", border: "1px solid var(--border)"
        }
      }, [
        el("div", { style: { display: "flex", alignItems: "center", gap: "6px", flexWrap: "wrap" } }, [
          el("span", { style: { fontSize: "12px", fontWeight: "700", color: "var(--fg-2)" }, text: "简报采集范围：" }),
          el("button", {
            className: `btn btn-xs${curTier2 === "core_only" ? " btn-primary" : " btn-soft"}`,
            text: "仅采核心信源 + 私聊（最干净）",
            title: "只采集你标星的核心必读群与私聊，彻底杜绝旧工作群/广告群混入",
            onClick: () => saveBriefingConfigPatch({ tier2Mode: "core_only" }, "已切换为「仅采核心信源 + 私聊」模式")
          }),
          el("button", {
            className: `btn btn-xs${curTier2 !== "core_only" ? " btn-primary" : " btn-soft"}`,
            text: "全部未排除会话",
            title: "采集所有未屏蔽的活跃群聊与私聊；看到无关群可直接在下方卡片点「屏蔽此群」",
            onClick: () => saveBriefingConfigPatch({ tier2Mode: "selected" }, "已切换为「全部未排除会话」模式")
          })
        ]),
        el("div", { style: { display: "flex", alignItems: "center", gap: "8px" } }, [
          el("span", { style: { fontSize: "11.5px", color: "var(--fg-muted)" }, text: `核心 ${coreCnt} · 已屏蔽 ${exclCnt}` }),
          el("button", {
            className: "btn btn-xs btn-soft",
            text: "管理信源与屏蔽",
            onClick: () => {
              UI.module = "settings";
              UI.settingsTab = "rules";
              ensureTaskCandidatesLoaded(true);
              render();
            }
          })
        ])
      ]));
      if (activeId === "__unread_merge__") {
        const um = dig.unreadMerge || { count: 0, dates: [], highlights: [], resources: [], followups: [] };
        readerBlocks.push(el("div", { className: "rich-card" }, [
          el("div", { className: "rich-card-head" }, [
            el("div", { className: "rich-card-title" }, [
              el("span", { text: `未读简报合并速览（共 ${um.count || dig.unreadCount} 份）` })
            ]),
            el("div", { style: { display: "flex", gap: "6px" } }, [
              el("button", {
                className: "btn btn-xs btn-primary",
                text: "✓ 全部标为已读",
                onClick: () => { post("markAllBriefingsRead"); UI.selectedBrfId = latestId; render(); }
              }),
              el("button", {
                className: "btn btn-xs",
                text: "返回最新简报",
                onClick: () => selectBriefingDay(latestId)
              })
            ])
          ]),
          el("div", { className: "rich-card-body", style: { display: "flex", flexDirection: "column", gap: "14px" } }, [
            el("div", { style: { fontSize: "12px", color: "var(--fg-muted)" }, text: `涵盖日期：${(um.dates || []).join(" · ") || "最近未读"}` }),
            (um.highlights || []).length ? el("div", {}, [
              el("div", { style: { fontSize: "13px", fontWeight: "700", marginBottom: "8px" }, text: `核心干货精选（${um.highlights.length}）` }),
              el("div", { className: "brf-grid" }, um.highlights.map(h => el("div", { className: "brf-card" }, [
                el("div", { className: "brf-card-title", text: h.title }),
                el("div", { style: { fontSize: "11.5px", color: "var(--fg-muted)", marginBottom: "4px" }, text: h.date }),
                el("div", { style: { fontSize: "12px", color: "var(--fg-2)" }, text: h.body })
              ])))
            ]) : null,
            (um.resources || []).length ? el("div", {}, [
              el("div", { style: { fontSize: "13px", fontWeight: "700", marginBottom: "8px" }, text: `沉淀链接（${um.resources.length}）` }),
              el("div", { style: { display: "flex", flexDirection: "column", gap: "6px" } }, um.resources.map(r => el("div", { className: "todo-row" }, [
                el("div", { className: "todo-main" }, [
                  el("div", { className: "todo-title", text: r.name }),
                  el("button", { className: "link-btn", text: r.url, onClick: () => post("openUrl", { url: r.url }) })
                ])
              ])))
            ]) : null
          ])
        ]));
      } else {
        const isViewingLatest = !activeId || activeId === latestId;
        const activeMd = S.briefingCache[activeId] || (isViewingLatest ? S.briefing.md : "");
        const activeIsWeekly = (activeTile && activeTile.period === "weekly") || String(activeId || "").endsWith("_weekly");
        if (!activeMd && isViewingLatest && !rawTiles.length) {
          readerBlocks.push(el("div", { className: "empty-box" }, [
            el("div", { className: "empty-icon" }, [uiSvgNode("briefing", 34)]),
            el("div", { className: "empty-title", text: "还没有生成简报" }),
            el("div", { className: "empty-desc", text: "可先点右上角「偏好与出处规划」设定核心必读群与关注方向，再点「生成今日简报」或「生成本周周报」。" })
          ]));
        } else {
          const cleanDispId = String(activeId || S.briefing.id || "").replace(/_weekly$/, "").replace("_", " ");
          const titleLabel = activeIsWeekly
            ? `每周深度周报 · ${activeTile ? activeTile.displayTime : cleanDispId}`
            : (isViewingLatest
                ? `最新简报 · ${cleanDispId}`
                : `历史简报 · ${(activeTile ? activeTile.displayTime : cleanDispId)}`);
          readerBlocks.push(el("div", { className: "rich-card" }, [
            el("div", { className: "rich-card-head" }, [
              el("div", { className: "rich-card-title" }, [
                el("span", { text: titleLabel }),
                activeIsWeekly ? el("span", { className: "brf-weekly-badge", text: "7天周报" }) : null,
                isViewingLatest ? el("span", { className: "pill pill-q3", text: "最新" }) : el("span", { className: "pill pill-due", text: "历史" })
              ]),
              el("div", { style: { display: "flex", gap: "6px" } }, [
                activeId ? el("button", {
                  className: "btn btn-xs btn-primary",
                  text: "讨论这篇",
                  title: "在右侧「简报协作」中引用这篇简报全文并自动溯源原聊天记录",
                  onClick: () => openTopicCollabWithRef("briefing", {
                    kind: "briefing",
                    id: activeId,
                    label: activeTile ? activeTile.displayTime : activeId.replace("_", " "),
                    icon: "svg:briefing"
                  })
                }) : null,
                activeTile && !activeTile.isRead ? el("button", {
                  className: "btn btn-xs btn-soft",
                  text: "✓ 标为已读",
                  onClick: () => post("markBriefingRead", { snapId: activeTile.id })
                }) : null,
                !isViewingLatest && latestId ? el("button", {
                  className: "btn btn-xs",
                  text: "回到最新",
                  onClick: () => selectBriefingDay(latestId)
                }) : null
              ])
            ]),
            activeMd
              ? el("div", { className: "rich-card-body", style: { display: "flex", flexDirection: "column", gap: "14px" } }, renderBriefingSections(activeMd))
              : el("div", { className: "rich-card-body", style: { padding: "32px 16px", textAlign: "center", color: "var(--fg-muted)", fontSize: "13px" }, text: "正在加载该日简报正文..." })
          ]));
        }
      }

      // Right Daily Archive Rail (compact cards; clicking any day opens it on the left & auto-folds previous day!)
      const recentTiles = allTiles.filter(t => !t.isArchivedWeek);
      const archivedTiles = allTiles.filter(t => t.isArchivedWeek);

      function makeArchiveTile(t, idx) {
        const isActive = t.id === activeId;
        const isLatest = t.id === latestId;
        const isWeeklyTile = t.period === "weekly" || String(t.id || "").endsWith("_weekly");
        const tileBtn = el("button", {
          className: `brf-archive-item${isActive ? " active" : ""}`,
          onClick: () => selectBriefingDay(t.id)
        }, [
          el("div", { style: { display: "flex", alignItems: "center", justifyContent: "space-between", gap: "6px" } }, [
            el("span", { style: { fontSize: "12px", fontWeight: "700", display: "flex", alignItems: "center", gap: "5px", flexWrap: "wrap" } }, [
              !t.isRead ? el("span", { className: "unread-dot" }) : null,
              isWeeklyTile ? el("span", { className: "brf-weekly-badge", text: "周报" }) : null,
              el("span", { text: t.displayTime })
            ]),
            isActive
              ? el("span", { className: "model-status-tag", text: "正在阅读" })
              : el("span", { className: `pill ${isLatest ? "pill-q3" : "pill-due"}`, text: isLatest ? "最新" : (t.isRead ? "已读" : "未读") })
          ]),
          el("div", { className: "brf-archive-summary", text: t.summary || "点击在左侧大栏展开阅读" }),
          el("div", { style: { display: "flex", alignItems: "center", gap: "10px", fontSize: "11px", color: "var(--fg-muted)" } }, [
            el("span", { text: `${t.resourceCount}` }),
            el("span", { text: `${t.followupCount}` }),
            el("span", { style: { marginLeft: "auto", color: isActive ? "var(--accent)" : "var(--fg-muted)", fontWeight: isActive ? "600" : "400" }, text: isActive ? "已展开" : "已折叠" })
          ])
        ]);
        return bindCardLongPressDrag(tileBtn, {
          kind: "briefing_snap",
          id: t.id,
          label: `${isWeeklyTile ? "周报" : "简报"} · ${t.displayTime}`,
          source: `每日简报 · ${t.displayTime}`,
          text: t.summary || t.displayTime
        }, { allowTextHold: true });
      }

      const railNodes = [];
      if (dig.unreadCount >= 2) {
        const mergeActive = activeId === "__unread_merge__";
        railNodes.push(el("button", {
          className: `brf-archive-item${mergeActive ? " active" : ""}`,
          style: { borderStyle: "dashed" },
          onClick: () => selectBriefingDay("__unread_merge__")
        }, [
          el("div", { style: { display: "flex", alignItems: "center", justifyContent: "space-between" } }, [
            el("span", { style: { fontSize: "12.5px", fontWeight: "700", color: "var(--accent)" }, text: `合并速览未读（${dig.unreadCount} 份）` }),
            mergeActive ? el("span", { className: "model-status-tag", text: "正在阅读" }) : null
          ]),
          el("div", { className: "brf-archive-summary", text: "把多天漏看的简报合并成一页，免去逐篇翻阅" })
        ]));
      }

      recentTiles.forEach((t, i) => railNodes.push(makeArchiveTile(t, i)));

      if (archivedTiles.length) {
        const byWeek = {};
        archivedTiles.forEach(t => {
          if (!byWeek[t.weekKey]) byWeek[t.weekKey] = [];
          byWeek[t.weekKey].push(t);
        });
        Object.entries(byWeek).forEach(([wk, arr]) => {
          const isOpen = !!UI.expandedWeeks[wk];
          railNodes.push(el("div", { className: "brf-archive-week" }, [
            el("button", {
              className: "brf-archive-week-head",
              onClick: () => { UI.expandedWeeks[wk] = !isOpen; render(); }
            }, [
              el("span", { text: `${wk}（${arr.length} 份）` }),
              el("span", { style: { fontSize: "11px", color: "var(--fg-muted)" }, text: isOpen ? "收起 ▴" : "展开 ▾" })
            ]),
            isOpen ? el("div", { style: { padding: "0 6px 6px 6px", display: "flex", flexDirection: "column", gap: "6px" } }, arr.map((t, i) => makeArchiveTile(t, i))) : null
          ]));
        });
      }

      if (!railNodes.length) {
        railNodes.push(el("div", { style: { padding: "24px 10px", textAlign: "center", fontSize: "12px", color: "var(--fg-muted)" }, text: "后续每天生成的简报会自动收纳在这里，点击即在左侧展开，前一份自动折叠。" }));
      }

      const brfMsgCnt = (S.chatThreads["briefing"] || []).length;
      const rightTab = UI.brfRightTab || "archive";
      const rightTabsBar = el("div", { className: "collab-rail-tabs" }, [
        el("button", {
          className: `collab-rail-tab${rightTab === "archive" ? " active" : ""}`,
          text: `每日收纳 (${allTiles.length})`,
          onClick: () => { UI.brfRightTab = "archive"; render(); }
        }),
        el("button", {
          className: `collab-rail-tab${rightTab === "collab" ? " active" : ""}`,
          text: `简报协作${brfMsgCnt ? ` (${brfMsgCnt})` : ""}`,
          onClick: () => { UI.brfRightTab = "collab"; render(); }
        })
      ]);

      const rightArchiveRail = el("aside", {
        className: rightTab === "collab" ? "collab-rail" : "brf-archive-rail",
        style: rightTab === "collab" ? { width: `${UI.rightPanelWidth}px` } : { width: `${Math.min(460, Math.max(260, UI.rightPanelWidth))}px` }
      }, [
        rightTabsBar,
        ...(rightTab === "collab"
          ? renderTopicCollabBody(
              "briefing",
              "输入 @ 引用某日简报或周报（自动加载全文并溯源原群聊记录），可分析趋势、提炼待办、记灵感…",
              "简报协作助手（自动溯源原聊天）",
              "点左侧简报右上角「讨论这篇」或输入 @ 选择任意日期/周报，AI 会读取全文并溯源出处群聊，不靠片段瞎猜。",
              [
                { label: "提炼今日最值得做的事", fill: "结合这篇简报，帮我提炼最值得立刻跟进的 3 件事并生成待办建议" },
                { label: "深挖原群聊讨论", fill: "帮我回溯原群聊上下文，详细讲讲这里提到的核心方案" }
              ]
            )
          : [
              el("div", { style: { padding: "7px 10px 2px 10px", display: "flex", alignItems: "center", justifyContent: "space-between", gap: "4px" } }, [
                el("div", { style: { display: "flex", gap: "4px" } }, [
                  { k: "all", t: `全部 (${rawTiles.length})` },
                  { k: "daily", t: "日报" },
                  { k: "weekly", t: "周报" }
                ].map(fp => el("button", {
                  className: `btn btn-xs${(UI.brfPeriodFilter || "all") === fp.k ? " btn-primary" : ""}`,
                  text: fp.t,
                  onClick: () => { UI.brfPeriodFilter = fp.k; UI.selectedBrfId = ""; render(); }
                }))),
                dig.unreadCount >= 1 ? el("button", { className: "btn btn-xs btn-soft", text: "全部已读", onClick: () => post("markAllBriefingsRead") }) : null
              ]),
              el("div", { className: "brf-archive-list" }, railNodes)
            ])
      ]);

      return el("section", { className: "main-pane" }, [
        header,
        el("div", { className: "brf-split-layout" }, [
          el("div", { className: "brf-reader-col" }, [
            el("div", { id: "brf-reader-scroll", className: "chat-stream" }, [
              el("div", { className: "center-col", style: { maxWidth: "none" } }, readerBlocks)
            ])
          ]),
          makeRightPanelResizer(rightTab === "collab" ? ".collab-rail" : ".brf-archive-rail"),
          rightArchiveRail
        ])
      ]);
    }

    const mainBlocks = [];
    if (UI.brfSubTab === "resources") {
      // Permanent Deduplicated Resource Library
      const cats = ["全部", "开源项目", "AI / 模型", "创作 / 视频", "工具资源"];
      let resList = dig.resources || [];
      if (UI.resCat !== "全部") resList = resList.filter(r => r.category === UI.resCat);
      if (UI.resSearch.trim()) {
        const q = UI.resSearch.trim().toLowerCase();
        resList = resList.filter(r => `${r.name} ${r.source} ${r.desc} ${r.url}`.toLowerCase().includes(q));
      }

      const searchEl = el("input", {
        id: "res-lib-search",
        className: "field-input",
        placeholder: "搜索沉淀下来的开源项目、工具或链接（再也不用翻 30 天前简报）...",
        value: UI.resSearch,
        onCompositionstart: () => { UI.isComposing = true; },
        onCompositionend: e => { UI.isComposing = false; UI.resSearch = e.target.value; render(); },
        onInput: e => { UI.resSearch = e.target.value; if (!UI.isComposing && !e.isComposing) render(); }
      });
      searchEl.value = UI.resSearch;

      mainBlocks.push(el("div", { className: "rich-card" }, [
        el("div", { className: "rich-card-head", style: { flexWrap: "wrap" } }, [
          el("div", { style: { flex: 1, minWidth: "220px" } }, [searchEl]),
          el("div", { style: { display: "flex", gap: "5px", flexWrap: "wrap" } }, cats.map(c =>
            el("button", { className: `btn btn-xs${UI.resCat === c ? " btn-primary" : ""}`, text: c, onClick: () => { UI.resCat = c; render(); } })
          ))
        ]),
        el("div", { className: "rich-card-body" },
          resList.length ? [el("table", { className: "brf-table" }, [
            el("thead", {}, [el("tr", {}, [el("th", { text: "资源名称" }), el("th", { text: "分类" }), el("th", { text: "链接" }), el("th", { text: "价值说明" }), el("th", { text: "日期", style: { width: "86px" } })])]),
            el("tbody", {}, resList.map(r => bindCardLongPressDrag(el("tr", {}, [
              el("td", { style: { fontWeight: "600" }, text: r.name }),
              el("td", {}, [el("span", { className: "pill pill-due", text: r.category || "工具资源" })]),
              el("td", {}, [el("button", { className: "link-btn", text: r.url, onClick: () => post("openUrl", { url: r.url }) })]),
              el("td", { text: r.desc || r.source }),
              el("td", { style: { color: "var(--fg-muted)", fontSize: "11.5px" }, text: r.date })
            ]), {
              kind: "briefing_card",
              label: `资源 · ${r.name}`,
              source: `简报资源库 · ${r.date || ""}`,
              text: `[${r.category || "工具资源"}] ${r.name}\n链接：${r.url || ""}\n说明：${r.desc || r.source || ""}`
            })))
          ])] : [el("div", { className: "quad-empty", text: "暂无匹配的资源记录" })]
        )
      ]));
    } else {
      // Open Follow-ups Pool (never lost even if you skipped yesterday's briefing!)
      const fus = dig.followups || [];
      mainBlocks.push(el("div", { className: "rich-card" }, [
        el("div", { className: "rich-card-head" }, [
          el("div", { className: "rich-card-title", text: `跨天未处理跟进池（${fus.length} 条 · 转待办或忽略后才会消失）` })
        ]),
        el("div", { className: "rich-card-body" },
          fus.length ? fus.map(fu => bindCardLongPressDrag(el("div", { className: "todo-row" }, [
            el("div", { className: "todo-main" }, [
              el("div", { className: "todo-title", text: `${fu.who} · ${fu.action}` }),
              el("div", { className: "todo-note", text: fu.what }),
              el("div", { className: "todo-tags" }, [
                el("span", { className: "pill pill-due", text: `来自 ${fu.date} 简报` })
              ])
            ]),
            el("div", { className: "todo-actions" }, [
              el("button", {
                className: "btn btn-xs btn-primary",
                text: "＋转待办",
                onClick: () => {
                  addTodoQuick("重要紧急", `${fu.who}：${fu.action}`, fu.what);
                  post("dismissFollowup", { followupId: fu.id });
                }
              }),
              el("button", {
                className: "btn btn-xs",
                text: "忽略",
                onClick: () => post("dismissFollowup", { followupId: fu.id })
              })
            ])
          ]), {
            kind: "briefing_card",
            label: `跟进 · ${fu.who}`,
            source: `简报跟进池 · ${fu.date || ""}`,
            text: `${fu.who} · ${fu.action}\n详情：${fu.what || ""}`
          })) : [el("div", { className: "quad-empty", text: "所有历史简报里的私聊跟进都已清零 " })]
        )
      ]));
    }

    return el("section", { className: "main-pane" }, [
      header,
      el("div", { className: "chat-stream" }, [
        el("div", { className: "center-col" }, mainBlocks),
        ...renderMessageBubbles("briefing")
      ]),
      renderComposer("briefing", "针对简报或历史资源提问（按需精准检索，绝不撑爆上下文），例如「上周群里那个画布开源项目是什么？」…", [])
    ]);
  }

  // Topic C: Promises Follow-up (左侧纯净线索 + 右侧可折叠 AI 协作栏，支持自动溯源原聊天±15条)
  if (topic === "promises") {
    const hits = S.wxHits || [];
    const pMsgCnt = (S.chatThreads["promises"] || []).length;
    const collabOpen = !!UI.topicCollabOpen.promises;
    const header = renderMainHeader("承诺线索跟进", "自动扫描最近 14 天私聊中「答应过别人 / 需要跟进」的记录 · 点「讨论」自动溯源原对话", [
      el("button", { className: "btn btn-sm", text: "重新扫描", onClick: () => post("scanWxPromises") }),
      el("button", {
        className: `btn btn-sm${collabOpen ? " btn-primary" : " btn-soft"}`,
        text: `AI 协作${pMsgCnt ? ` (${pMsgCnt})` : ""}`,
        onClick: () => { UI.topicCollabOpen.promises = !collabOpen; render(); }
      })
    ]);

    const rightCollab = collabOpen ? el("aside", { className: "collab-rail", style: { width: `${UI.rightPanelWidth}px` } }, [
      el("div", { className: "brf-archive-head" }, [
        el("div", { style: { fontSize: "13px", fontWeight: "700" }, text: "承诺溯源协作" }),
        el("button", { className: "btn btn-xs", text: "收起 ✕", onClick: () => { UI.topicCollabOpen.promises = false; render(); } })
      ]),
      ...renderTopicCollabBody(
        "promises",
        "输入 @ 引用任意承诺线索（自动扩展原聊天前后 15 条 + 对方档案），让 AI 帮你判断要不要跟进或起草回复…",
        "承诺线索溯源助手",
        "点左侧任意线索的「讨论」即可自动拉取完整原对话上下文，不再只靠一句话盲猜。",
        [
          { label: "帮我起草跟进回复", fill: "结合原始聊天上下文，帮我拟一条自然得体的跟进回复" },
          { label: "判断是否需要建待办", fill: "根据原对话背景，帮我判断这件事是否已解决，没解决就生成待办" }
        ]
      )
    ]) : null;

    return el("section", { className: "main-pane" }, [
      header,
      el("div", { className: "brf-split-layout" }, [
        el("div", { className: "brf-reader-col" }, [
          el("div", { className: "chat-stream" }, [
            el("div", { className: "center-col", style: { maxWidth: "none" } }, [
              el("div", { className: "rich-card" }, [
                el("div", { className: "rich-card-head" }, [el("div", { className: "rich-card-title", text: `待核对的承诺线索（${hits.length} 条）` })]),
                el("div", { className: "rich-card-body" },
                  hits.length ? hits.map((p, idx) => {
                    const isQqHit = /^\[QQ\]/i.test(String(p.chat_name || ""));
                    const cleanChatNm = String(p.chat_name || "").replace(/^\[QQ\]\s*/i, "");
                    return bindCardLongPressDrag(el("div", { className: "todo-row" }, [
                      el("div", { className: "todo-main" }, [
                        el("div", { className: "todo-title", text: `${cleanChatNm} · ${p.sender}` }),
                        el("div", { className: "todo-note", text: String(p.content || "").slice(0, 220) }),
                        el("div", { className: "todo-tags" }, [
                          makeSourceBadge(isQqHit ? "QQ" : "微信", cleanChatNm, true),
                          el("span", { className: "pill pill-due", text: String(p.time || "").slice(0, 16) }),
                          ...(p.keywords || []).map(k => el("span", { className: "pill pill-q2", text: k }))
                        ])
                      ]),
                    el("div", { className: "todo-actions" }, [
                      el("button", {
                        className: "btn btn-xs btn-soft",
                        text: "讨论",
                        title: "在右侧协作栏引用并自动溯源原聊天前后 15 条",
                        onClick: () => openTopicCollabWithRef("promises", {
                          kind: "promise",
                          id: `p_${idx}_${p.time || ""}`,
                          label: `${p.chat_name} · ${p.sender}`,
                          chat: p.chat_name,
                          sender: p.sender,
                          time: p.time,
                          snippet: p.content,
                          icon: "svg:pin"
                        })
                      }),
                      el("button", { className: "btn btn-xs btn-primary", text: "＋加入待办", onClick: () => addTodoFromChat("重要紧急", p.chat_name, p.sender, p.time, p.content) })
                    ])
                  ]), {
                    kind: "promise",
                    label: `承诺 · ${cleanChatNm}`,
                    source: `${isQqHit ? "QQ" : "微信"}·${cleanChatNm} ${String(p.time || "").slice(0, 16)}`,
                    text: `[${p.sender}] ${p.content || ""}`
                  }); }) : [el("div", { className: "quad-empty", text: "正在扫描最近 14 天微信/QQ 私聊承诺线索..." })]
                )
              ])
            ])
          ])
        ]),
        rightCollab ? makeRightPanelResizer(".collab-rail") : null,
        rightCollab
      ])
    ]);
  }

  // Topic D: General Local Agent Session + Multi-Artifact Main Panel
  const tm = S.topicsMeta.find(t => t.id === topic) || { id: topic, title: "对话话题" };
  const msgs = S.chatThreads[topic] || [];
  const m = getSessionModelEntry(topic);
  ensureTopicWidgetLoaded(topic);
  ensureTopicArtifactsLoaded(topic);
  const wData = S.topicWidgets[topic] || { loading: false, exists: false };
  const artStore = S.topicArtifacts[topic] || { items: [], byId: {} };
  const hasArtifacts = Array.isArray(artStore.items) && artStore.items.length > 0;
  const activePanelData = hasArtifacts ? { exists: true } : wData;
  const viewMode = getTopicWidgetViewMode(topic, activePanelData); // "chat" | "split" | "panel"
  const panelOpen = viewMode !== "chat";
  const panelOnly = viewMode === "panel";
  const panelSwapped = !!(viewMode === "split" && (UI.topicWidgetSwapped[topic] !== undefined ? UI.topicWidgetSwapped[topic] : hasArtifacts));

  const viewModeSwitcher = el("div", { className: "segmented", title: "随时自由切换纯对话、分屏预览或全屏预览（不删除任何产物）" }, [
    { k: "chat", t: "纯对话" },
    { k: "split", t: hasArtifacts ? `产物 (${artStore.items.length})` : (wData.exists ? "分屏协作" : "分屏画布") },
    { k: "panel", t: "全屏预览" }
  ].map(vm => el("button", {
    className: `seg-btn${viewMode === vm.k ? " active" : ""}`,
    text: vm.t,
    onClick: () => setTopicWidgetViewMode(topic, vm.k)
  })));

  const header = renderMainHeader(
    `${tm.title}`,
    hasArtifacts
      ? `本地 Agent 工作台 · 本会话已收录 ${artStore.items.length} 个产物（可在左侧自由切换或随时收起）`
      : `本地 Agent 与多产物工作台 · 支持生成小程序、文档/报告、PPT/简历、调用受控本地工具`,
    [
      viewModeSwitcher,
      el("button", {
        className: "btn btn-sm btn-soft",
        text: "能力中心",
        title: "查看全部本地产物、导入/分享小程序与 Agent 工具能力",
        onClick: () => openCapabilitiesHubModal()
      }),
      el("button", {
        className: "btn btn-sm btn-soft",
        text: `开放范围 · ${getTopicScopeBadge(topic)}`,
        title: "配置本会话与 Agent 可访问的数据范围（默认纯净模式：不注入无关待办/简报/聊天）",
        onClick: () => openTopicScopeModal(topic)
      }),
      viewMode === "split" ? el("button", {
        className: `btn btn-sm${panelSwapped ? " btn-primary" : " btn-soft"}`,
        text: panelSwapped ? "⇄ 切回原位" : "⇄ 主副切换",
        title: "对调对话区与主面板产物预览的位置",
        onClick: () => {
          UI.topicWidgetSwapped[topic] = !panelSwapped;
          render();
        }
      }) : null
    ]
  );

  const miniAppStarters = [
    { icon: "svg:brush", title: "涂鸦画板", desc: "多色画笔、粗细、橡皮擦、撤销、导出 PNG", prompt: "帮我做一个简约好看的涂鸦画板小程序：支持自由绘画、颜色选择、画笔粗细、橡皮擦、清空、撤销，以及一键下载保存为 PNG 图片。" },
    { icon: "svg:weather", title: "本地实时天气", desc: "支持切换城市、实时气温与未来 5 天预报", prompt: "帮我做一个精致的本地天气小程序：使用 WorkbenchSDK.httpFetch 调用 Open-Meteo 免费天气接口，支持搜索切换城市（并用 WorkbenchSDK.storage 记住默认城市），展示当前气温、天气图标、湿度风速和未来 5 天预报。" },
    { icon: "svg:slides", title: "交互式 HTML PPT", desc: "键盘翻页、精致排版、可打印导出 PDF", prompt: "帮我做一个精致的交互式 HTML PPT 演示文稿模板（kind: slides），支持左右方向键翻页、页码进度条和打印导出 PDF，主题是「个人 AI 工作台年度汇报」。" },
    { icon: "svg:doc", title: "分析报告 / 方案书", desc: "结构化 Markdown 产物，左侧直接预览与导出", prompt: "帮我写一份结构化的 Markdown 项目规划方案书产物（kind: markdown），包含目标拆解、里程碑与风险清单，挂载到主面板供我预览和继续迭代。" }
  ];

  const chatColNode = el("div", {
    className: `topic-chat-col${panelSwapped ? " is-side" : ""}`,
    style: panelSwapped ? { width: `${Math.max(420, Number(UI.rightPanelWidth || 420))}px` } : {}
  }, [
    el("div", { className: "chat-stream" },
      msgs.length
        ? renderMessageBubbles(topic)
        : [el("div", { className: "empty-box" }, [
            el("div", { style: { display: "flex", justifyContent: "center", marginBottom: "10px" } }, [modelIconNode(m.icon, 38)]),
            el("div", { className: "empty-title", text: tm.title }),
            el("div", { className: "empty-desc", text: "这是一个通用的本地 Agent 协作空间：思考过程与代码编写自动折叠，所有产出的小程序、文档、幻灯片或代码都会收录进「产物集合」并可在左侧主面板自由切换预览或关闭。" }),
            el("div", { className: "miniapp-starter-grid" }, miniAppStarters.map(st =>
              el("button", {
                className: "miniapp-starter-card",
                onClick: () => sendTopicMessage(topic, st.prompt)
              }, [
                el("div", { style: { fontSize: "13px", fontWeight: "700" }, text: `${st.title}` }),
                el("div", { style: { fontSize: "11px", color: "var(--fg-muted)", lineHeight: "1.45" }, text: st.desc })
              ])
            )),
            el("div", { style: { marginTop: "12px", display: "flex", gap: "8px", justifyContent: "center", flexWrap: "wrap" } }, [
              el("button", { className: "btn btn-sm btn-soft", text: "导入分享的小程序", onClick: () => openMiniAppImportModal() }),
              el("button", { className: "btn btn-sm btn-soft", text: "打开能力与产物中心", onClick: () => openCapabilitiesHubModal() })
            ])
          ])]
    ),
    renderComposer(
      topic,
      hasArtifacts ? "继续对话修改当前产物，或让 Agent 在本会话中产出新的文档/PPT/小程序…" : "输入任何任务，Agent 可思考、调用工具并产出可预览的小程序/文档/幻灯片…",
      hasArtifacts ? [] : [
        { label: "涂鸦画板", fill: miniAppStarters[0].prompt },
        { label: "本地天气", fill: miniAppStarters[1].prompt },
        { label: "交互 PPT", fill: miniAppStarters[2].prompt },
        { label: "方案文档", fill: miniAppStarters[3].prompt }
      ]
    )
  ]);

  if (!panelOpen) {
    return el("section", { className: "main-pane" }, [header, chatColNode]);
  }

  const renderRightOrMainPanel = (asMain) => hasArtifacts
    ? renderTopicArtifactsPanel(topic, asMain)
    : renderTopicExtensionPanel(topic, wData, asMain);

  if (panelOnly) {
    return el("section", { className: "main-pane" }, [
      header,
      el("div", { className: "brf-split-layout" }, [renderRightOrMainPanel(true)])
    ]);
  }

  const panelColNode = renderRightOrMainPanel(panelSwapped);
  return el("section", { className: "main-pane" }, [
    header,
    el("div", { className: "brf-split-layout" }, panelSwapped
      ? [panelColNode, makeRightPanelResizer(".topic-chat-col.is-side"), chatColNode]
      : [chatColNode, makeRightPanelResizer(hasArtifacts ? ".miniapp-stage.is-side" : ".widget-rail"), panelColNode]
    )
  ]);
}

