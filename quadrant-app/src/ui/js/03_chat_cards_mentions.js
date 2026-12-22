/* Chat Card & Stream Helpers */
function renderChatCard(card) {
  if (card.type === "artifact_updated") {
    const tid = card.topicId || UI.activeTopic;
    const aid = card.artifactId || "";
    return el("div", { className: "rich-card", style: { marginTop: "8px", borderColor: "var(--accent)" } }, [
      el("div", { className: "rich-card-body", style: { display: "flex", alignItems: "center", justifyContent: "space-between", gap: "10px", padding: "10px 12px", flexWrap: "wrap" } }, [
        el("div", {}, [
          el("div", { style: { fontSize: "13px", fontWeight: "700", color: "var(--accent)" }, text: `已产出并收录：「${card.title || aid}」（${card.kind || "artifact"} · v${card.version || 1}）` }),
          el("div", { style: { fontSize: "11.5px", color: "var(--fg-muted)", marginTop: "2px" }, text: "已加入本会话「产物集合」，可随时在主面板切换预览、切换历史版本、导出或关闭。" })
        ]),
        el("button", {
          className: "btn btn-xs btn-primary",
          text: "在主面板打开",
          onClick: () => {
            if (typeof openTopicArtifactInMain === "function") openTopicArtifactInMain(tid, aid);
          }
        })
      ])
    ]);
  }
  if (card.type === "pending_command") {
    const cid = card.cmdId || "";
    const outBox = el("div", { style: { marginTop: "6px", fontSize: "11.5px", color: "var(--fg-muted)", whiteSpace: "pre-wrap" } });
    const allowBtn = el("button", {
      className: "btn btn-xs btn-primary",
      text: "允许执行",
      onClick: async () => {
        allowBtn.disabled = true;
        allowBtn.textContent = "执行中…";
        try {
          const r = await fetch("http://127.0.0.1:18791/agent/confirm_cmd", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ cmdId: cid })
          });
          const j = await r.json();
          if (j && j.ok) {
            allowBtn.textContent = "已执行";
            outBox.textContent = (j.stdout || "（命令执行成功，无输出）").slice(0, 1200);
          } else {
            allowBtn.textContent = "执行失败";
            outBox.textContent = (j && (j.stderr || j.error)) || "执行失败";
          }
        } catch (err) {
          allowBtn.textContent = "异常";
          outBox.textContent = String(err.message || err);
        }
      }
    });
    return el("div", { className: "rich-card", style: { marginTop: "8px", borderColor: "#f59e0b" } }, [
      el("div", { className: "rich-card-body", style: { padding: "10px 12px" } }, [
        el("div", { style: { fontSize: "12.5px", fontWeight: "700", color: "#d97706" }, text: `Agent 请求执行本机命令（需你确认）` }),
        card.reason ? el("div", { style: { fontSize: "11.5px", color: "var(--fg-muted)", marginTop: "3px" }, text: `用途：${card.reason}` }) : null,
        el("pre", { style: { margin: "6px 0", padding: "7px 9px", borderRadius: "7px", background: "var(--bg-subtle)", fontSize: "11.5px", overflowX: "auto" }, text: card.command || "" }),
        el("div", { style: { display: "flex", gap: "6px" } }, [allowBtn]),
        outBox
      ])
    ]);
  }
  if (card.type === "miniapp_updated") {
    const tid = card.topicId || UI.activeTopic;
    if (card.miniapp && tid && !S.topicMiniApps[tid]) {
      S.topicMiniApps[tid] = { ...card.miniapp, loading: false, loaded: true, runtimeError: "" };
    }
    const curMode = getTopicWidgetViewMode(tid, S.topicMiniApps[tid]);
    const isShowing = curMode !== "chat";
    return el("div", { className: "rich-card", style: { marginTop: "8px", borderColor: "var(--accent)" } }, [
      el("div", { className: "rich-card-body", style: { display: "flex", alignItems: "center", justifyContent: "space-between", gap: "10px", padding: "10px 12px", flexWrap: "wrap" } }, [
        el("div", {}, [
          el("div", { style: { fontSize: "13px", fontWeight: "700", color: "var(--accent)" }, text: `已挂载小程序：「${card.title || "自定义小程序"}」（v${card.version || 1}）` }),
          el("div", { style: { fontSize: "11.5px", color: "var(--fg-muted)", marginTop: "2px" }, text: "已在独立沙箱中运行，继续对话即可随时迭代改版；支持持久化数据、免跨域联网与调用 AI。" })
        ]),
        el("div", { style: { display: "flex", gap: "6px", flexShrink: 0 } }, [
          el("button", { className: "btn btn-xs btn-soft", text: "查看源码", onClick: () => openMiniAppSourceModal(tid) }),
          el("button", {
            className: `btn btn-xs${isShowing ? "" : " btn-primary"}`,
            text: isShowing ? "全屏运行" : "挂载运行",
            onClick: () => {
              if (isShowing) {
                setTopicWidgetViewMode(tid, "panel");
              } else {
                UI.topicWidgetSwapped[tid] = true;
                setTopicWidgetViewMode(tid, "split");
              }
            }
          })
        ])
      ])
    ]);
  }
  if (card.type === "widget_updated") {
    const tid = card.topicId || UI.activeTopic;
    // IMPORTANT: Never mutate UI.topicWidgetOpen / UI.topicWidgetViewMode inside renderChatCard!
    // Otherwise historical widget_updated cards in the message stream would force-reopen the panel on every render()!
    if (card.widget && tid && !S.topicWidgets[tid]) {
      S.topicWidgets[tid] = { ...card.widget, loading: false, loaded: true, refreshing: false, lastRefreshMs: Date.now() };
    }
    const curMode = getTopicWidgetViewMode(tid, S.topicWidgets[tid]);
    const isShowing = curMode !== "chat";
    return el("div", { className: "rich-card", style: { marginTop: "8px", borderColor: "var(--accent)" } }, [
      el("div", { className: "rich-card-body", style: { display: "flex", alignItems: "center", justifyContent: "space-between", gap: "10px", padding: "10px 12px", flexWrap: "wrap" } }, [
        el("div", {}, [
          el("div", { style: { fontSize: "13px", fontWeight: "700", color: "var(--accent)" }, text: `已完成右侧扩展面板装修：「${card.title || "自定义状态面板"}」` }),
          el("div", { style: { fontSize: "11.5px", color: "var(--fg-muted)", marginTop: "2px" }, text: "面板已安装，可随时在顶栏切换「纯对话 / 分屏协作 / 全屏面板」或点右侧按钮展开/收起。" })
        ]),
        el("div", { style: { display: "flex", gap: "6px", flexShrink: 0 } }, [
          el("button", {
            className: "btn btn-xs btn-soft",
            text: "凭据保险箱",
            onClick: () => openSecretVaultModal(tid)
          }),
          el("button", {
            className: `btn btn-xs${isShowing ? "" : " btn-primary"}`,
            text: isShowing ? "隐藏面板（纯对话）" : "打开面板",
            onClick: () => {
              if (isShowing) {
                setTopicWidgetViewMode(tid, "chat");
              } else {
                if (card.widget && tid) {
                  S.topicWidgets[tid] = { ...(S.topicWidgets[tid] || {}), ...card.widget, loading: false, loaded: true, refreshing: false, lastRefreshMs: Date.now() };
                }
                setTopicWidgetViewMode(tid, "split");
                refreshTopicWidget(tid);
              }
            }
          })
        ])
      ])
    ]);
  }
  if (card.type === "widget_error") {
    return el("div", { className: "rich-card", style: { marginTop: "8px", borderColor: "var(--red)" } }, [
      el("div", { className: "rich-card-body", style: { fontSize: "12px", color: "var(--red)", padding: "9px 12px" }, text: `${card.error || "扩展面板解析失败"}` })
    ]);
  }
  if (card.type === "file_consent") {
    const items = card.items || [];
    const cName = card.chatName || UI.selectedWxChat || "";
    const checkedMap = {};
    items.forEach((it, i) => {
      // 默认仅对极轻量的本地文本/文档不自动勾选，全由用户显式勾选，杜绝误读爆费！
      checkedMap[i] = false;
    });
    const listNodes = items.map((it, i) => {
      const cb = el("input", {
        type: "checkbox",
        disabled: !it.available,
        onChange: (e) => { checkedMap[i] = !!e.target.checked; }
      });
      const rCls = it.risk === "high" ? "consent-risk-high" : (it.risk === "medium" ? "consent-risk-medium" : "consent-risk-low");
      const kIconKey = fileKindIconKey(it.kind);
      return el("label", { className: "consent-item", style: { cursor: it.available ? "pointer" : "not-allowed", opacity: it.available ? 1 : 0.65 } }, [
        cb,
        el("div", { style: { minWidth: 0, flex: 1 } }, [
          el("div", { style: { fontWeight: "600", wordBreak: "break-all" }, text: it.name }, []),
          el("div", { style: { fontSize: "11px", color: "var(--fg-muted)", marginTop: "2px" }, text: `${it.sizeLabel || "未知大小"} · ${it.sender || ""} ${it.time || ""}` }),
          el("div", { className: rCls, text: it.available ? (it.riskLabel || "") : "尚未下载到本地" })
        ])
      ]);
    });
    return el("div", { className: "rich-card", style: { marginTop: "6px" } }, [
      el("div", { className: "rich-card-head" }, [
        el("div", { className: "rich-card-title", text: card.compact ? `检测到 ${items.length} 个未读附件（防爆费默认跳过）` : `附件读取授权（共 ${items.length} 项）` })
      ]),
      el("div", { className: "rich-card-body" }, [
        ...listNodes,
        el("div", { style: { display: "flex", gap: "6px", marginTop: "8px", justifyContent: "flex-end" } }, [
          el("button", {
            className: "btn btn-xs btn-primary",
            disabled: S.isChatThinking,
            text: "仅读取已勾选附件并分析",
            onClick: () => {
              const chosen = items.filter((_, i) => checkedMap[i]);
              if (!chosen.length) { showToast("请先勾选要授权给 AI 读取的附件"); return; }
              sendAuthorizedFiles(cName, chosen);
            }
          })
        ])
      ])
    ]);
  }
  if (card.type === "todo_created" && card.todo) {
    return el("div", { className: "rich-card" }, [
      el("div", { className: "rich-card-head" }, [el("div", { className: "rich-card-title", text: "已新增待办" })]),
      el("div", { className: "rich-card-body" }, [renderTodoRow(card.todo)])
    ]);
  }
  if (card.type === "todo_list") {
    const items = allActiveTodos();
    return el("div", { className: "rich-card" }, [
      el("div", { className: "rich-card-head" }, [el("div", { className: "rich-card-title", text: `${card.title || "当前待办"}（${items.length}）` })]),
      el("div", { className: "rich-card-body" }, items.length ? items.map(it => renderTodoRow(it)) : [el("div", { className: "quad-empty", text: "暂无待办 " })])
    ]);
  }
  if (card.type === "promises") {
    const items = card.items || [];
    return el("div", { className: "rich-card" }, [
      el("div", { className: "rich-card-head" }, [el("div", { className: "rich-card-title", text: `${card.title || "承诺线索"}（${items.length}）` })]),
      el("div", { className: "rich-card-body" }, items.map(p => el("div", { className: "todo-row" }, [
        el("div", { className: "todo-main" }, [
          el("div", { className: "todo-title", text: `${p.chat_name} · ${p.sender}` }),
          el("div", { className: "todo-note", text: p.content }),
          el("div", { className: "todo-tags" }, [
            el("span", { className: "pill pill-due", text: String(p.time || "").slice(0, 16) }),
            ...(p.keywords || []).map(k => el("span", { className: "pill pill-q2", text: k }))
          ])
        ]),
        el("button", { className: "btn btn-xs btn-primary", text: "＋加待办", onClick: () => addTodoFromChat("重要紧急", p.chat_name, p.sender, p.time, p.content) })
      ])))
    ]);
  }
  if (card.type === "wx_hits") {
    const hits = card.hits || [];
    return el("div", { className: "rich-card" }, [
      el("div", { className: "rich-card-head" }, [el("div", { className: "rich-card-title", text: `聊天搜索：「${card.query}」（${hits.length} 条）` })]),
      el("div", { className: "rich-card-body" }, hits.map(h => el("div", { className: "todo-row" }, [
        el("div", { className: "todo-main" }, [
          el("div", { className: "todo-title", text: `${h.chat_name} · ${h.sender}` }),
          el("div", { className: "todo-note", text: h.content }),
          el("div", { className: "todo-tags" }, [el("span", { className: "pill pill-due", text: String(h.time || "").slice(0, 16) })])
        ]),
        el("button", { className: "btn btn-xs btn-soft", text: "＋转待办", onClick: () => addTodoFromChat("重要不紧急", h.chat_name, h.sender, h.time, h.content) })
      ])))
    ]);
  }
  if (card.type === "trace_banner" && Array.isArray(card.sources) && card.sources.length) {
    return el("div", { className: "trace-banner-card" }, [
      el("span", { style: { fontWeight: "700", color: "var(--green)" }, text: "已溯源原文：" }),
      ...card.sources.map(s => el("span", { className: "trace-pill", text: s }))
    ]);
  }
  if (card.type === "mainline_actions" && Array.isArray(card.items) && card.items.length) {
    const targetMid = card.mainlineId || UI.activeMainlineId || "";
    const describeMlAct = (a) => {
      const k = String(a.action || "");
      if (k === "update_mainline") return `更新主线目标：${a.title || a.vision || a.deadline || "调整目标参数"}`;
      if (k === "upsert_branch") return `${a.branchId ? "调整" : "新增"}支流「${a.title || a.branchId}」${a.status ? `（${a.status}）` : ""}`;
      if (k === "delete_branch") return `移除支流「${a.branchTitle || a.title || a.branchId}」`;
      if (k === "add_node") return `向「${a.branchTitle || "主线"}」新增进度节点：${a.title || ""}${a.addToQuadrant ? "（同步四象限）" : ""}`;
      if (k === "update_radar_profile") {
        const bits = [];
        if (Array.isArray(a.strongAnchors) && a.strongAnchors.length) bits.push(`强锚点+${a.strongAnchors.length}`);
        if (Array.isArray(a.weakSignals) && a.weakSignals.length) bits.push(`弱领域词+${a.weakSignals.length}`);
        if (Array.isArray(a.negativeTerms) && a.negativeTerms.length) bits.push(`排除词+${a.negativeTerms.length}`);
        if (a.lookbackDays !== undefined) bits.push(`回溯${a.lookbackDays === 0 ? "全史" : a.lookbackDays + "天"}`);
        return `校准雷达语义检索画像（${bits.join(" · ") || "更新词表"}）`;
      }
      if (k === "add_linked_chat") return `绑定主线直属群（P0全史通读）：${a.chatName || a.title || ""}`;
      if (k === "promote_intel") return `将情报 ${a.intelId || ""} 正式转化为执行任务${a.addToQuadrant ? "并同步四象限" : ""}`;
      if (k === "trigger_radar") {
        if (a.mode === "bootstrap") return "启动主线直属群反向建档（提炼背景、资料引用与检索画像）";
        if (a.mode === "full") return `启动两阶段全库历史回溯（直属群建档 → 全库${a.lookbackDays === 0 ? "全史" : (a.lookbackDays || 180) + "天"}）`;
        return "启动水位线增量目标雷达";
      }
      return k;
    };
    const isApplied = !!card._applied;
    const isBusy = !!card._applying;
    return el("div", { className: "collab-action-card", style: { borderColor: "rgba(37, 99, 235, 0.28)", background: "linear-gradient(180deg, rgba(37, 99, 235, 0.04) 0%, var(--bg-card) 100%)" } }, [
      el("div", { style: { display: "flex", alignItems: "center", justifyContent: "space-between", gap: "8px" } }, [
        el("span", { style: { fontSize: "11.5px", fontWeight: "700", color: "var(--accent)" }, text: `主线架构变更提案（共 ${card.items.length} 项）` }),
        el("button", {
          className: `btn btn-xs ${isApplied ? "btn-soft" : "btn-primary"}`,
          disabled: isApplied || isBusy,
          text: isApplied ? "✓ 已应用到主线" : (isBusy ? "正在应用…" : "一键确认应用"),
          onClick: async () => {
            if (!targetMid) { showToast("请先选中一条主线"); return; }
            card._applying = true;
            render();
            const mod = typeof getSessionModelEntry === "function" ? getSessionModelEntry("mainline_copilot") : {};
            const res = await mainlinePost("/mainlines/apply_actions", {
              mainlineId: targetMid,
              actions: card.items,
              engine: mod.engine || "",
              model: mod.model || ""
            });
            card._applying = false;
            if (res && res.ok) {
              card._applied = true;
              if (typeof invalidateMainlineIntelCache === "function") invalidateMainlineIntelCache(targetMid);
              if (res.radarEnqueued && typeof pollTaskStateFromServer === "function") pollTaskStateFromServer(true);
              if (typeof pollTodosFromVault === "function") pollTodosFromVault(true);
              showToast((res.logs && res.logs.length) ? `已生效：${res.logs.slice(0, 2).join("；")}` : "主线变更已应用");
            } else {
              showToast((res && res.error) || "应用主线变更失败");
            }
            render();
          }
        })
      ]),
      ...card.items.map(act =>
        el("div", { className: "collab-action-item", style: { padding: "5px 8px" } }, [
          el("div", { style: { minWidth: 0, flex: 1, fontSize: "12px", color: "var(--fg)" }, text: describeMlAct(act) })
        ])
      )
    ]);
  }
  if (card.type === "collab_actions" && Array.isArray(card.items) && card.items.length) {
    return el("div", { className: "collab-action-card" }, [
      el("div", { style: { fontSize: "11.5px", fontWeight: "700", color: "var(--fg-muted)" }, text: "建议执行的协作动作（点击一键生效）" }),
      ...card.items.map(act => {
        const aType = String(act.action || "");
        if (aType === "add_todo") {
          const qList = act.list || "重要紧急";
          return el("div", { className: "collab-action-item" }, [
            el("div", { style: { minWidth: 0, flex: 1 } }, [
              el("div", { style: { fontWeight: "600" }, text: `${act.name || "新待办"}` }),
              el("div", { style: { fontSize: "11px", color: "var(--fg-muted)" }, text: `象限：${qList}${act.note ? " · " + String(act.note).slice(0, 50) : ""}` })
            ]),
            el("button", {
              className: "btn btn-xs btn-primary",
              text: "＋ 加入待办",
              onClick: () => addTodoQuick(qList, act.name || "新待办", act.note || "")
            })
          ]);
        }
        if (aType === "complete_todo") {
          const kw = String(act.name || "").trim();
          return el("div", { className: "collab-action-item" }, [
            el("div", { style: { minWidth: 0, flex: 1, fontWeight: "600" }, text: `标记已完成：${kw}` }),
            el("button", {
              className: "btn btn-xs btn-soft",
              text: "确认完成",
              onClick: () => {
                const hit = allActiveTodos().find(t => String(t.name || "").includes(kw) || kw.includes(String(t.name || "")));
                if (!hit) { showToast(`未在活跃待办中找到「${kw}」`); return; }
                post("todoAction", { cmd: "complete", args: [hit.id], toast: `已完成：${hit.name.slice(0, 20)}`, reloadDone: true });
              }
            })
          ]);
        }
        if (aType === "move_todo") {
          const kw = String(act.name || "").trim();
          const toList = String(act.toList || "重要不紧急");
          return el("div", { className: "collab-action-item" }, [
            el("div", { style: { minWidth: 0, flex: 1, fontWeight: "600" }, text: `移动「${kw}」→ ${toList}` }),
            el("button", {
              className: "btn btn-xs btn-soft",
              text: "立即移动",
              onClick: () => {
                const hit = allActiveTodos().find(t => String(t.name || "").includes(kw) || kw.includes(String(t.name || "")));
                if (!hit) { showToast(`未在活跃待办中找到「${kw}」`); return; }
                post("todoAction", { cmd: "move", args: [hit.id, toList], toast: `已移至「${toList}」` });
              }
            })
          ]);
        }
        if (aType === "save_obsidian") {
          return el("div", { className: "collab-action-item" }, [
            el("div", { style: { minWidth: 0, flex: 1, fontWeight: "600" }, text: `沉淀笔记：${act.title || "协作摘要"}` }),
            el("button", {
              className: "btn btn-xs btn-soft",
              text: "存 Obsidian",
              onClick: () => post("saveNoteToObsidian", { chatName: act.title || "协作摘要", content: act.content || "", source: "AI协作", kind: "topic" })
            })
          ]);
        }
        return null;
      })
    ]);
  }
  if (card.type === "action_hint" && card.hint === "configure_ai") {
    return el("div", { className: "rich-card" }, [
      el("div", { className: "rich-card-body", style: { display: "flex", alignItems: "center", justifyContent: "space-between", gap: "10px", flexWrap: "wrap" } }, [
        el("div", { style: { fontSize: "12.5px", color: "var(--fg-2)" }, text: "填入 DeepSeek API Key 或开启本地 Claude 代理，即可解锁自由对话与文案改写。" }),
        el("button", { className: "btn btn-primary btn-sm", text: "去设置配置", onClick: () => { UI.module = "settings"; render(); } })
      ])
    ]);
  }
  return null;
}

function openTopicCollabWithRef(topicId, refObj) {
  if (topicId === "briefing") {
    UI.brfRightTab = "collab";
  } else {
    UI.topicCollabOpen[topicId] = true;
  }
  if (refObj) {
    if (!UI.topicMentions[topicId]) UI.topicMentions[topicId] = [];
    const exists = UI.topicMentions[topicId].some(r => r.kind === refObj.kind && (r.id ? r.id === refObj.id : r.label === refObj.label));
    if (!exists && UI.topicMentions[topicId].length < 8) {
      UI.topicMentions[topicId].push(refObj);
    }
    const cur = String(UI.topicDrafts[topicId] || "");
    const tok = `@${refObj.label}`;
    if (refObj.label && !cur.includes(tok)) {
      UI.topicDrafts[topicId] = (cur ? cur.replace(/\s*$/, " ") : "") + tok + " ";
    }
  }
  render();
  setTimeout(() => {
    const ta = document.getElementById(`collab-input-${topicId}`);
    if (ta) { ta.focus(); autoSizeTextarea(ta, 62, 104); ta.setSelectionRange(ta.value.length, ta.value.length); }
  }, 30);
}

function defaultMentionPanelTab(topicId) {
  if (UI.mentionPanelLastTab) return UI.mentionPanelLastTab;
  if (topicId === "briefing" || topicId === "promises") return "assistant";
  if (topicId === "today" || topicId === "todos_copilot") return "todos";
  const hasQq = (S.wxSessions || []).some(s => String(s.username || "").startsWith("qq_") || /^\[QQ\]/i.test(String(s.title || "")));
  const hasWx = (S.wxSessions || []).some(s => !(String(s.username || "").startsWith("qq_") || /^\[QQ\]/i.test(String(s.title || ""))));
  if (hasWx) return "wechat";
  if (hasQq) return "qq";
  return "todos";
}

function openTopicMentionPanel(topicId, initialQuery = "", anchorMode = "rail") {
  const tab = (UI.topicMentionMenu && UI.topicMentionMenu.topicId === topicId && UI.topicMentionMenu.tab)
    ? UI.topicMentionMenu.tab
    : defaultMentionPanelTab(topicId);
  const defaultSub = (tab === "wechat" || tab === "qq")
    ? "group"
    : (tab === "assistant" && topicId === "promises" ? "promises" : "all");
  UI.topicMentionMenu = {
    topicId,
    tab,
    subTab: (UI.topicMentionMenu && UI.topicMentionMenu.tab === tab && UI.topicMentionMenu.subTab) || defaultSub,
    query: initialQuery || "",
    memberQuery: "",
    selectedGroup: (UI.topicMentionMenu && UI.topicMentionMenu.selectedGroup) || "",
    anchorMode
  };
  hydrateVaultNotesFromServer(true);
}

function syncOpenMentionPanelQuery(topicId, q, anchorMode = "rail") {
  if (!UI.topicMentionMenu || UI.topicMentionMenu.topicId !== topicId) {
    openTopicMentionPanel(topicId, q, anchorMode);
    render();
    return;
  }
  UI.topicMentionMenu.query = q || "";
  const l1 = document.getElementById("mmp-l1-search");
  if (l1) {
    l1.value = UI.topicMentionMenu.query;
    l1.dispatchEvent(new Event("input"));
  } else {
    render();
  }
}

async function fetchGroupMembersForMention(chatName, forceRefresh = false) {
  if (!chatName) return;
  const existing = S.groupMembersCache[chatName];
  if (!forceRefresh && existing && (existing.loading || (Array.isArray(existing.members) && existing.loadedAt && (Date.now() - existing.loadedAt < 120000)))) {
    return;
  }
  const prof = !forceRefresh ? S.personProfiles[chatName] : null;
  if (prof && Array.isArray(prof.members) && prof.members.length > 0) {
    S.groupMembersCache[chatName] = {
      loading: false,
      loadedAt: Date.now(),
      hasGroupCard: !!prof.exists,
      isPartial: false,
      totalMsgs: (prof.syncMeta && prof.syncMeta.totalMsgs) || prof.members.reduce((a, b) => a + (b.count || 0), 0),
      members: prof.members
    };
    return;
  }
  S.groupMembersCache[chatName] = { loading: true, hasGroupCard: false, isPartial: false, totalMsgs: 0, members: [] };
  const callApi = () => fetch("http://127.0.0.1:18791/group_members", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ chatName })
  });
  try {
    let resp;
    try { resp = await callApi(); } catch (_) { await new Promise(r => setTimeout(r, 200)); resp = await callApi(); }
    const data = await resp.json();
    const fetchedMems = (data && Array.isArray(data.members)) ? data.members : [];
    fetchedMems.forEach(mb => {
      if (mb && mb.name && mb.avatar && !S.wxAvatars[mb.name]) {
        S.wxAvatars[mb.name] = mb.avatar;
      }
    });
    S.groupMembersCache[chatName] = {
      loading: false,
      loadedAt: Date.now(),
      hasGroupCard: !!(data && data.hasGroupCard),
      isPartial: !!(data && data.isPartial),
      totalMsgs: (data && data.totalMsgs) || 0,
      members: fetchedMems
    };
  } catch (err) {
    S.groupMembersCache[chatName] = {
      loading: false,
      loadedAt: Date.now(),
      error: err && err.message ? err.message : String(err),
      hasGroupCard: false,
      isPartial: false,
      totalMsgs: 0,
      members: []
    };
  }
  if ((UI.topicMentionMenu && UI.topicMentionMenu.selectedGroup === chatName) || UI.mentionMenu) {
    render();
  }
}

let _vaultNotesHydrateInFlight = false;
let _vaultNotesSig = "";
async function hydrateVaultNotesFromServer(force = false) {
  if (_vaultNotesHydrateInFlight) return;
  if (!force && Array.isArray(S.vaultNotes) && S.vaultNotes.length > 0) return;
  _vaultNotesHydrateInFlight = true;
  try {
    const resp = await fetch(`http://127.0.0.1:18791/vault/search?limit=150&_t=${Date.now()}`, { cache: "no-store" });
    const data = await resp.json();
    if (data && data.ok && Array.isArray(data.items)) {
      const nextSig = `${data.items.length}:${data.items[0] ? data.items[0].relPath + "@" + data.items[0].mtime : ""}`;
      const changed = nextSig !== _vaultNotesSig;
      _vaultNotesSig = nextSig;
      S.vaultNotes = data.items;
      if (changed && UI.topicMentionMenu) render();
    }
  } catch (_) {
  } finally {
    _vaultNotesHydrateInFlight = false;
  }
}

function getVaultMentionItems() {
  const iconByCat = {
    "总控台": "",
    "关系库": "",
    "专题库": "",
    "生活与领域": "",
    "灵感与知识": "",
    "归档": "",
    "模板与系统": ""
  };
  return (S.vaultNotes || []).map(n => ({
    subKind: n.category || "专题库",
    kind: "vault",
    id: n.relPath,
    relPath: n.relPath,
    label: n.title || n.relPath,
    icon: iconByCat[n.category] || "",
    title: n.title || n.relPath,
    meta: `${n.category || "知识库"} · ${n.relPath}${n.snippet ? " · " + String(n.snippet).slice(0, 36) : ""}`,
    searchBlob: `${n.title || ""} ${n.relPath || ""} ${n.category || ""} ${(n.tags || []).join(" ")} ${n.snippet || ""}`
  }));
}

function getAssistantMentionItems() {
  const out = [];
  const dig = S.briefingDigest || { tiles: [] };
  const tiles = dig.tiles || [];
  tiles.forEach(t => {
    out.push({
      subKind: "briefing",
      kind: "briefing",
      id: t.id,
      label: `简报·${t.displayTime || t.id}`,
      icon: "svg:briefing",
      title: `双端简报 · ${t.displayTime || t.id}`,
      meta: `${t.resourceCount || 0} 资源 · ${t.followupCount || 0} 跟进${t.summary ? " · " + String(t.summary).slice(0, 28) : ""}`,
      searchBlob: `简报 ${t.displayTime || ""} ${t.id} ${t.summary || ""}`
    });
  });
  const byWeek = {};
  tiles.forEach(t => {
    if (!t.weekKey) return;
    if (!byWeek[t.weekKey]) byWeek[t.weekKey] = [];
    byWeek[t.weekKey].push(t.id);
  });
  Object.entries(byWeek).forEach(([wk, ids]) => {
    out.push({
      subKind: "week",
      kind: "week",
      id: wk,
      label: `${wk}周报`,
      snapIds: ids,
      icon: "svg:calendar",
      title: `${wk} 周报汇总`,
      meta: `自动合并本周期 ${ids.length} 篇双端简报`,
      searchBlob: `${wk} 周报 汇总`
    });
  });
  (S.wxHits || []).forEach((p, idx) => {
    const cleanC = String(p.chat_name || "").replace(/^\[QQ\]\s*/i, "");
    const isQq = /^\[QQ\]/i.test(String(p.chat_name || ""));
    out.push({
      subKind: "promises",
      kind: "promise",
      id: `p_${idx}_${p.time || ""}`,
      label: `承诺·${cleanC}·${p.sender}`,
      chat: p.chat_name,
      sender: p.sender,
      time: p.time,
      snippet: p.content,
      icon: "svg:pin",
      title: `[${isQq ? "QQ" : "微信"}] ${cleanC} · ${p.sender}`,
      meta: String(p.content || "").slice(0, 42),
      searchBlob: `承诺 ${cleanC} ${p.sender} ${p.content}`
    });
  });
  return out;
}

function getQuadrantMentionItems() {
  const out = [];
  QUADS.forEach(qd => {
    const cnt = (S.lists[qd.key] || []).length;
    out.push({
      subKind: "quad_whole",
      kind: "quadrant",
      id: `q_${qd.key}`,
      label: qd.key,
      icon: qd.icon,
      title: `整象限引用：${qd.label || qd.key}`,
      meta: `一次性引用该象限全部 ${cnt} 项活跃条目`,
      searchBlob: `象限 ${qd.key} ${qd.label || ""}`
    });
  });
  allActiveTodos().forEach(it => {
    const src = extractTodoSource(it);
    const qd = QUAD_MAP[it.list] || QUADS[0];
    out.push({
      subKind: it.list || "重要紧急",
      kind: "todo",
      id: it.id,
      label: it.name,
      list: it.list || "",
      due: it.due ? String(it.due).slice(0, 10) : "",
      note: it.body || "",
      sourceChat: src.chatName || "",
      icon: qd ? qd.icon : "svg:promises",
      title: it.name,
      meta: `${it.list || "待办"}${it.due ? " · 截止 " + String(it.due).slice(0, 10) : ""}${src.chatName ? " · 来源:" + String(src.chatName).replace(/^\[QQ\]\s*/i, "") : ""}`,
      searchBlob: `${it.name} ${it.list || ""} ${it.body || ""} ${src.chatName || ""}`
    });
  });
  return out;
}

function renderTopicMentionMegaPanel(topicId, applyPickFn) {
  const menu = UI.topicMentionMenu;
  if (!menu || menu.topicId !== topicId) return null;

  const allSessions = S.wxSessions || [];
  const wxSessions = allSessions.filter(s => !(String(s.username || "").startsWith("qq_") || /^\[QQ\]/i.test(String(s.title || ""))));
  const qqSessions = allSessions.filter(s => (String(s.username || "").startsWith("qq_") || /^\[QQ\]/i.test(String(s.title || ""))));
  const assistantItems = getAssistantMentionItems();
  const quadItems = getQuadrantMentionItems();
  const vaultItems = getVaultMentionItems();

  const curTab = menu.tab || "todos";
  const topTabs = [
    { k: "assistant", icon: "svg:models", label: "AI 助理", cnt: assistantItems.length },
    { k: "todos", icon: "svg:grid", label: "四象限", cnt: allActiveTodos().length },
    { k: "vault", icon: "svg:book", label: "知识库", cnt: vaultItems.length },
    { k: "wechat", icon: "svg:chat", label: "微信", cnt: wxSessions.length },
    { k: "qq", icon: "svg:chat", label: "QQ", cnt: qqSessions.length }
  ];

  const switchTab = (nextTab) => {
    menu.tab = nextTab;
    UI.mentionPanelLastTab = nextTab;
    menu.subTab = (nextTab === "wechat" || nextTab === "qq") ? "group" : "all";
    menu.selectedGroup = "";
    menu.memberQuery = "";
    if (nextTab === "vault") hydrateVaultNotesFromServer(true);
    render();
  };

  const headNode = el("div", { className: "mmp-head" }, [
    el("div", { className: "mmp-title-row" }, [
      el("div", { className: "mmp-title" }, [
        el("span", { text: "全域多级 @ 引用面板" }),
        el("span", { style: { fontSize: "11px", fontWeight: "500", color: "var(--fg-muted)" }, text: "支持跨模块组合引用 · 群聊可深入指定成员" })
      ]),
      el("button", {
        className: "btn btn-xs",
        text: "✕ 关闭",
        onClick: (e) => { e.stopPropagation(); UI.topicMentionMenu = null; render(); }
      })
    ]),
    el("div", { className: "mmp-tabs" }, topTabs.map(tb =>
      el("button", {
        className: `mmp-tab${curTab === tb.k ? " active" : ""}`,
        onClick: (e) => { e.stopPropagation(); switchTab(tb.k); }
      }, [
        iconNode(tb.icon, 15),
        el("span", { text: tb.label }),
        el("span", { className: "mmp-tab-cnt", text: String(tb.cnt) })
      ])
    ))
  ]);

  // Mode A: AI Assistant, Four Quadrants, OR Obsidian Vault Knowledge Base
  if (curTab === "assistant" || curTab === "todos" || curTab === "vault") {
    const subDefs = curTab === "assistant"
      ? [
          { k: "all", label: "全部" },
          { k: "briefing", label: "每日简报" },
          { k: "week", label: "周报" },
          { k: "promises", label: "承诺线索" }
        ]
      : curTab === "vault"
      ? [
          { k: "all", label: "全部" },
          { k: "关系库", label: "关系库" },
          { k: "专题库", label: "专题库" },
          { k: "总控台", label: "总控台" },
          { k: "生活与领域", label: "生活与领域" },
          { k: "灵感与知识", label: "灵感与知识" },
          { k: "归档", label: "归档" }
        ]
      : [
          { k: "all", label: "全部" },
          { k: "重要紧急", label: "重要紧急" },
          { k: "重要不紧急", label: "重要不紧急" },
          { k: "紧急不重要", label: "紧急不重要" },
          { k: "灵感备忘", label: "灵感池" },
          { k: "quad_whole", label: "整象限" }
        ];
    const pool = curTab === "assistant" ? assistantItems : (curTab === "vault" ? vaultItems : quadItems);
    const curSub = subDefs.some(d => d.k === menu.subTab) ? menu.subTab : "all";

    const buildFlatRows = (kwRaw) => {
      const kw = String(kwRaw || "").trim().toLowerCase();
      const filtered = pool.filter(it => {
        if (curSub !== "all" && it.subKind !== curSub) return false;
        if (kw && !String(it.searchBlob || it.label || "").toLowerCase().includes(kw)) return false;
        return true;
      });
      if (!filtered.length) {
        return [el("div", { className: "mmp-empty", text: kw ? `未找到匹配「${kwRaw}」的条目` : "当前分类下暂无可引用内容" })];
      }
      return filtered.slice(0, 80).map(cand =>
        el("button", {
          className: "mmp-row",
          onMousedown: e => { e.preventDefault(); e.stopPropagation(); applyPickFn(cand); }
        }, [
          el("span", { style: { display: "inline-flex", flexShrink: "0", color: "var(--fg-2)" } }, [iconNode(cand.icon, 16, "pin")]),
          el("div", { className: "mmp-row-main" }, [
            el("div", { className: "mmp-row-title", text: cand.title || cand.label }),
            el("div", { className: "mmp-row-sub", text: cand.meta || "" })
          ]),
          el("span", { style: { fontSize: "11px", color: "var(--accent)", fontWeight: "600", flexShrink: "0" }, text: "+ 引用" })
        ])
      );
    };

    const listContainer = el("div", { id: "mmp-l1-list", className: "mmp-scroll" }, buildFlatRows(menu.query));
    const searchInput = el("input", {
      id: "mmp-l1-search",
      className: "mmp-search",
      type: "text",
      placeholder: curTab === "assistant"
        ? "搜索简报日期、关键词或承诺线索..."
        : curTab === "vault"
        ? "搜索 Obsidian 知识库笔记标题、标签、路径或正文..."
        : "搜索待办标题、备注或灵感池...",
      value: menu.query || "",
      onClick: e => e.stopPropagation(),
      onInput: e => {
        menu.query = e.target.value;
        listContainer.innerHTML = "";
        buildFlatRows(menu.query).forEach(n => listContainer.appendChild(n));
      }
    });
    searchInput.value = menu.query || "";

    return el("div", {
      className: `mention-megapanel${menu.anchorMode === "center" ? " anchor-center" : ""}`,
      onClick: e => e.stopPropagation()
    }, [
      headNode,
      el("div", { className: "mmp-subbar" }, [
        el("div", { className: "mmp-subpills" }, subDefs.map(sd =>
          el("button", {
            className: `mmp-subpill${curSub === sd.k ? " active" : ""}`,
            text: sd.label,
            onClick: e => { e.stopPropagation(); menu.subTab = sd.k; render(); }
          })
        )),
        searchInput
      ]),
      el("div", { className: "mmp-body" }, [
        el("div", { className: "mmp-col-full" }, [listContainer])
      ])
    ]);
  }

  // Mode B: WeChat OR QQ (Group vs Private sub-tabs + Level-1 Chat Search + Right-Column Group Member Drill-Down & Level-2 Search!)
  const isQqTab = curTab === "qq";
  const platLabel = isQqTab ? "QQ" : "微信";
  const sessPool = isQqTab ? qqSessions : wxSessions;
  const groupPool = sessPool.filter(s => s.chat_type === "group");
  const privPool = sessPool.filter(s => s.chat_type !== "group");
  const curSub = (menu.subTab === "group" || menu.subTab === "private" || menu.subTab === "all")
    ? menu.subTab
    : (groupPool.length ? "group" : "private");

  const subDefs = [
    { k: "group", label: `群聊 (${groupPool.length})` },
    { k: "private", label: `私聊 (${privPool.length})` },
    { k: "all", label: `全部 (${sessPool.length})` }
  ];

  const activePool = curSub === "group" ? groupPool : (curSub === "private" ? privPool : sessPool);
  const showGroupDrill = curSub !== "private";

  // Ensure a valid selected group when in group drill-down mode
  let selGrpRaw = menu.selectedGroup || "";
  if (showGroupDrill) {
    const stillValid = groupPool.some(s => String(s.title || s.name || "") === selGrpRaw);
    if (!stillValid && groupPool.length > 0) {
      const kw0 = String(menu.query || "").trim().toLowerCase();
      const firstMatch = kw0
        ? groupPool.find(s => String(s.title || s.name || "").toLowerCase().includes(kw0))
        : groupPool[0];
      selGrpRaw = firstMatch ? String(firstMatch.title || firstMatch.name || "") : String(groupPool[0].title || groupPool[0].name || "");
      menu.selectedGroup = selGrpRaw;
    }
    if (selGrpRaw) {
      fetchGroupMembersForMention(selGrpRaw);
    }
  }

  const buildChatRows = (kwRaw) => {
    const kw = String(kwRaw || "").trim().toLowerCase();
    const filtered = activePool.filter(s => {
      const rawT = String(s.title || s.name || "");
      const cleanT = rawT.replace(/^\[QQ\]\s*/i, "");
      if (!kw) return true;
      return cleanT.toLowerCase().includes(kw) || String(s.summary || s.preview || "").toLowerCase().includes(kw);
    });
    if (!filtered.length) {
      return [el("div", { className: "mmp-empty", text: kw ? `未找到匹配「${kwRaw}」的${platLabel}会话` : `暂无已同步的${platLabel}${curSub === "group" ? "群聊" : "私聊"}` })];
    }
    return filtered.slice(0, 120).map(s => {
      const rawT = String(s.title || s.name || "");
      const cleanT = rawT.replace(/^\[QQ\]\s*/i, "");
      const isGrp = s.chat_type === "group";
      const isSelected = showGroupDrill && isGrp && selGrpRaw === rawT;
      const msgCnt = s.message_count || s.msg_count || 0;
      const hasPrivCard = !isGrp && !!(S.personProfiles[rawT] && S.personProfiles[rawT].exists);
      return el("button", {
        className: `mmp-row${isSelected ? " active" : ""}`,
        onMousedown: e => {
          e.preventDefault();
          e.stopPropagation();
          if (!isGrp) {
            // Private chat: 1-click directly cites this contact!
            applyPickFn({
              kind: "chat",
              id: `chat_${s.username || rawT}`,
              label: `${platLabel}·${cleanT}`,
              chat: rawT,
              icon: isQqTab ? "" : "",
              meta: `${platLabel}私聊`
            });
          } else {
            // Group chat: drill down into right column for whole-group or specific member!
            menu.selectedGroup = rawT;
            menu.memberQuery = "";
            fetchGroupMembersForMention(rawT);
            render();
          }
        }
      }, [
        makeWxAvatar(cleanT, isGrp, true, s.username || ""),
        el("div", { className: "mmp-row-main" }, [
          el("div", { className: "mmp-row-title", text: cleanT }),
          el("div", {
            className: "mmp-row-sub",
            text: isGrp
              ? `群聊 · ${msgCnt} 条同步记录${s.last_time ? " · " + String(s.last_time).slice(5, 16) : ""}`
              : `${hasPrivCard ? "已建档" : "未建档·直读原消息"} · ${msgCnt} 条${s.last_time ? " · " + String(s.last_time).slice(5, 16) : ""}`
          })
        ]),
        el("span", {
          style: { fontSize: "11px", fontWeight: "600", color: isGrp ? (isSelected ? "var(--accent)" : "var(--fg-muted)") : "var(--accent)", flexShrink: "0" },
          text: isGrp ? "选成员 ▸" : "+ 引用"
        })
      ]);
    });
  };

  const l1ListContainer = el("div", { id: "mmp-l1-list", className: "mmp-scroll" }, buildChatRows(menu.query));
  const l1SearchInput = el("input", {
    id: "mmp-l1-search",
    className: "mmp-search",
    type: "text",
    placeholder: curSub === "group"
      ? `一级检索：搜${platLabel}群聊名称...`
      : (curSub === "private" ? `检索${platLabel}私聊好友/联系人（点击直接引用）...` : `检索${platLabel}群聊或好友...`),
    value: menu.query || "",
    onClick: e => e.stopPropagation(),
    onInput: e => {
      menu.query = e.target.value;
      l1ListContainer.innerHTML = "";
      buildChatRows(menu.query).forEach(n => l1ListContainer.appendChild(n));
    }
  });
  l1SearchInput.value = menu.query || "";

  let rightDrillPane = null;
  if (showGroupDrill) {
    const cleanSelGrp = String(selGrpRaw || "").replace(/^\[QQ\]\s*/i, "");
    const gCache = selGrpRaw ? S.groupMembersCache[selGrpRaw] : null;
    const members = (gCache && Array.isArray(gCache.members)) ? gCache.members : [];
    const isLoadingGrp = !!(gCache && gCache.loading);

    const buildMemberRows = (mkwRaw) => {
      if (!selGrpRaw) {
        return [el("div", { className: "mmp-empty", text: `请在左侧点击选择一个${platLabel}群聊` })];
      }
      if (isLoadingGrp) {
        return [makeLoadingSpinnerNode(`正在读取「${cleanSelGrp}」群成员列表...`)];
      }
      const mkw = String(mkwRaw || "").trim().toLowerCase();
      const filteredM = mkw
        ? members.filter(mb => String(mb.name || "").toLowerCase().includes(mkw))
        : members;
      if (!filteredM.length) {
        return [el("div", { className: "mmp-empty", text: mkw ? `「${cleanSelGrp}」内未找到包含「${mkwRaw}」的成员` : "该群暂无成员发言，你仍可直接点击上方「引用整个群聊」" })];
      }
      return filteredM.slice(0, 120).map(mb =>
        el("button", {
          className: "mmp-row",
          title: mb.hasCard
            ? `引用「${mb.name}」的已建个人档案 + 群内发言语境`
            : `「${mb.name}」尚未建档，引用时将自动直读其在群内的真实原始发言与前后互动语境`,
          onMousedown: e => {
            e.preventDefault();
            e.stopPropagation();
            applyPickFn({
              kind: "chat_member",
              id: `cm_${selGrpRaw}::${mb.name}`,
              label: `${platLabel}·${cleanSelGrp}/${mb.name}`,
              chat: selGrpRaw,
              member: mb.name,
              icon: mb.hasCard ? "" : "",
              meta: `${mb.count || 0} 条发言`
            });
          }
        }, [
          makeWxAvatar(mb.name, false, true, "", 0, mb.avatar || ""),
          el("div", { className: "mmp-row-main" }, [
            el("div", { className: "mmp-row-title", text: mb.name }),
            el("div", {
              className: "mmp-row-sub",
              text: `${mb.hasCard ? "已建个人档案" : "未建档·自动直读原消息"} · ${mb.count || 0} 条发言${mb.lastDate ? " · 最近 " + mb.lastDate : ""}`
            })
          ]),
          el("span", { style: { fontSize: "11px", color: "var(--accent)", fontWeight: "600", flexShrink: "0" }, text: "+ 引用成员" })
        ])
      );
    };

    const l2ListContainer = el("div", { id: "mmp-l2-list", className: "mmp-scroll" }, buildMemberRows(menu.memberQuery));
    const l2SearchInput = el("input", {
      id: "mmp-l2-search",
      className: "mmp-search",
      style: { width: "100%" },
      type: "text",
      placeholder: selGrpRaw ? `二级检索：在「${cleanSelGrp.slice(0, 12)}」内搜成员 (${members.length}人)...` : "搜索群成员...",
      value: menu.memberQuery || "",
      disabled: !selGrpRaw,
      onClick: e => e.stopPropagation(),
      onInput: e => {
        menu.memberQuery = e.target.value;
        l2ListContainer.innerHTML = "";
        buildMemberRows(menu.memberQuery).forEach(n => l2ListContainer.appendChild(n));
      }
    });
    l2SearchInput.value = menu.memberQuery || "";

    rightDrillPane = el("div", { className: "mmp-col-right" }, [
      selGrpRaw ? el("button", {
        className: "mmp-whole-group-btn",
        title: `直接引用整个群聊「${cleanSelGrp}」的群生态档案与近期讨论`,
        onMousedown: e => {
          e.preventDefault();
          e.stopPropagation();
          applyPickFn({
            kind: "chat",
            id: `chat_${selGrpRaw}`,
            label: `${platLabel}·${cleanSelGrp}`,
            chat: selGrpRaw,
            icon: "svg:globe",
            meta: `${platLabel}整群`
          });
        }
      }, [
        el("span", { style: { overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }, text: `引用整个群聊「${cleanSelGrp}」` }),
        el("span", {
          style: { fontSize: "11px", fontWeight: "600", flexShrink: "0", opacity: "0.88" },
          text: `${gCache && gCache.hasGroupCard ? "已建群档" : "未建档·直读原消息"} · 引用整群 →`
        })
      ]) : null,
      (gCache && gCache.isPartial && selGrpRaw) ? el("div", {
        style: { padding: "2px 10px 4px 10px", fontSize: "11px", color: "var(--fg-muted)", display: "flex", alignItems: "center", justifyContent: "space-between", gap: "6px" }
      }, [
        el("span", { text: "已秒加载近期活跃成员（后台正静默索引全史成员）" }),
        el("button", {
          className: "link-btn",
          style: { fontSize: "11px", textDecoration: "none" },
          text: "↻ 刷新全群",
          onClick: (e) => { e.stopPropagation(); fetchGroupMembersForMention(selGrpRaw, true); render(); }
        })
      ]) : null,
      el("div", { className: "mmp-member-search-wrap" }, [l2SearchInput]),
      l2ListContainer
    ]);
  }

  return el("div", {
    className: `mention-megapanel${menu.anchorMode === "center" ? " anchor-center" : ""}`,
    onClick: e => e.stopPropagation()
  }, [
    headNode,
    el("div", { className: "mmp-subbar" }, [
      el("div", { className: "mmp-subpills" }, subDefs.map(sd =>
        el("button", {
          className: `mmp-subpill${curSub === sd.k ? " active" : ""}`,
          text: sd.label,
          onClick: e => { e.stopPropagation(); menu.subTab = sd.k; render(); }
        })
      )),
      l1SearchInput
    ]),
    el("div", { className: "mmp-body" }, showGroupDrill
      ? [
          el("div", { className: "mmp-col-left" }, [l1ListContainer]),
          rightDrillPane
        ]
      : [
          el("div", { className: "mmp-col-full" }, [l1ListContainer])
        ]
    )
  ]);
}

function getTopicMentionCandidates(topicId, query = "") {
  const q = String(query || "").trim().toLowerCase();
  const out = [];
  if (topicId === "briefing") {
    const dig = S.briefingDigest || { tiles: [] };
    const tiles = dig.tiles || [];
    tiles.forEach(t => {
      out.push({
        kind: "briefing",
        id: t.id,
        label: t.displayTime || t.id,
        icon: "svg:briefing",
        meta: `${t.resourceCount || 0} 资源 · ${t.followupCount || 0} 跟进`,
        searchBlob: `${t.displayTime} ${t.id} ${t.summary || ""}`
      });
    });
    const byWeek = {};
    tiles.forEach(t => {
      if (!t.weekKey) return;
      if (!byWeek[t.weekKey]) byWeek[t.weekKey] = [];
      byWeek[t.weekKey].push(t.id);
    });
    Object.entries(byWeek).forEach(([wk, ids]) => {
      out.push({
        kind: "week",
        id: wk,
        label: `${wk} 周报`,
        snapIds: ids,
        icon: "svg:calendar",
        meta: `合并 ${ids.length} 篇日报`,
        searchBlob: `${wk} 周报`
      });
    });
  } else if (topicId === "promises") {
    (S.wxHits || []).forEach((p, idx) => {
      out.push({
        kind: "promise",
        id: `p_${idx}_${p.time || ""}`,
        label: `${p.chat_name} · ${p.sender}`,
        chat: p.chat_name,
        sender: p.sender,
        time: p.time,
        snippet: p.content,
        icon: "svg:pin",
        meta: String(p.content || "").slice(0, 26),
        searchBlob: `${p.chat_name} ${p.sender} ${p.content}`
      });
    });
  } else {
    allActiveTodos().forEach(it => {
      const src = extractTodoSource(it);
      out.push({
        kind: "todo",
        id: it.id,
        label: it.name,
        list: it.list || "",
        due: it.due ? String(it.due).slice(0, 10) : "",
        note: it.body || "",
        sourceChat: src.chatName || "",
        icon: "svg:promises",
        meta: `${it.list || "待办"}${src.chatName ? " · 溯源:" + src.chatName : ""}`,
        searchBlob: `${it.name} ${it.list || ""} ${it.body || ""} ${src.chatName || ""}`
      });
    });
    QUADS.forEach(qd => {
      out.push({
        kind: "quadrant",
        id: `q_${qd.key}`,
        label: qd.key,
        icon: qd.icon,
        meta: `象限全部 ${(S.lists[qd.key] || []).length} 项`,
        searchBlob: `${qd.key} ${qd.label}`
      });
    });
    // Also allow @-citing recent WeChat & QQ sessions and latest briefings in custom topics & Today!
    (S.wxSessions || []).slice(0, 40).forEach(s => {
      const rawTitle = String(s.title || s.name || "").trim();
      if (!rawTitle) return;
      const isQq = String(s.username || "").startsWith("qq_") || /^\[QQ\]/i.test(rawTitle);
      const cleanT = rawTitle.replace(/^\[QQ\]\s*/i, "");
      out.push({
        kind: "chat",
        id: `chat_${s.username || rawTitle}`,
        label: `${isQq ? "QQ" : "微信"}·${cleanT}`,
        chat: rawTitle,
        icon: isQq ? "" : "",
        meta: `${isQq ? "QQ" : "微信"}${s.chat_type === "group" ? "群聊" : "私聊"} · ${s.msg_count || 0}条`,
        searchBlob: `${isQq ? "qq" : "微信"} ${cleanT} ${rawTitle}`
      });
    });
    ((S.briefingDigest && S.briefingDigest.tiles) || []).slice(0, 6).forEach(t => {
      out.push({
        kind: "briefing",
        id: t.id,
        label: `简报·${t.displayTime || t.id}`,
        icon: "svg:briefing",
        meta: `${t.resourceCount || 0} 资源`,
        searchBlob: `简报 ${t.displayTime || ""} ${t.id} ${t.summary || ""}`
      });
    });
  }
  return (q ? out.filter(x => x.searchBlob.toLowerCase().includes(q)) : out).slice(0, 14);
}

function scrollActiveChatToBottom() {
  ["collab-stream", "copilot-stream"].forEach(id => {
    const elNode = document.getElementById(id);
    if (elNode) elNode.scrollTop = elNode.scrollHeight;
  });
  const cs = document.querySelector(".chat-stream");
  if (cs) cs.scrollTop = cs.scrollHeight;
}

function stripPartialActionBlock(txt) {
  let out = String(txt || "");
  // 0. Strip <think>...</think> (completed or in-progress) so deep thinking NEVER leaks into chat prose
  out = out.replace(/<(?:think|thinking|reasoning)>[\s\S]*?<\/(?:think|thinking|reasoning)>/gi, "");
  const mThinkOpen = out.match(/<(?:think|thinking|reasoning)>/i);
  if (mThinkOpen && mThinkOpen.index >= 0) {
    out = out.slice(0, mThinkOpen.index).trimEnd() + "\n\n> 正在深度思考中（思考过程已折叠）...";
  }
  // 1. Fold completed ```artifact, ```tool_call, ```miniapp, or full ```html blocks cleanly
  out = out.replace(/```tool_call[\s\S]*?```/gi, "");
  out = out.replace(/```artifact[\s\S]*?```/gi, (m) => {
    const lc = m.split(/\r?\n/).length;
    return `\n\n> 产物内容已生成（共 ${lc} 行，代码已折叠，完成后自动收录到主面板产物集合）\n\n`;
  });
  out = out.replace(/```miniapp[\s\S]*?```/gi, (m) => {
    const lc = m.split(/\r?\n/).length;
    return `\n\n> 小程序代码已编写完成（共 ${lc} 行，已自动折叠；完成后挂载到左侧运行）\n\n`;
  });
  out = out.replace(/```html\s*\r?\n(?=\s*(?:<!doctype|<html))[\s\S]*?```/gi, (m) => {
    const lc = m.split(/\r?\n/).length;
    return `\n\n> 网页产物代码已编写完成（共 ${lc} 行，已自动折叠；完成后挂载到左侧运行）\n\n`;
  });
  // 2. Fold in-progress streaming ```artifact / ```tool_call / ```miniapp / ```html blocks live
  const mLive = out.match(/```(?:artifact|miniapp|html|tool_call)\b/i);
  if (mLive && mLive.index >= 0) {
    const tail = out.slice(mLive.index);
    const closed = tail.indexOf("```", 3) >= 0;
    if (!closed) {
      const tagKind = mLive[0].slice(3).toLowerCase();
      const codeBody = tail.replace(/^```(?:artifact|miniapp|html|tool_call)\s*/i, "");
      const lc = codeBody ? codeBody.split(/\r?\n/).length : 0;
      const chars = codeBody.length;
      const label = tagKind === "tool_call"
        ? "正在准备调用本地工具..."
        : `正在后台生成产物内容（已编写 ${lc} 行 · ${chars} 字符，代码已折叠，完成后自动在主面板预览）...`;
      out = out.slice(0, mLive.index).trimEnd() + `\n\n> ${label}`;
    }
  }
  const markers = ["<<<WIDGET_SPEC", "<<<WIDGET_CODE", "```widget_spec", "```widget_code"];
  let cutW = -1;
  markers.forEach(mk => {
    const pos = out.indexOf(mk);
    if (pos >= 0 && (cutW < 0 || pos < cutW)) cutW = pos;
  });
  if (cutW >= 0) {
    out = out.slice(0, cutW).trimEnd() + "\n\n> 正在实时编译并装修扩展状态面板...";
  }
  const idxMl = out.indexOf("```mainline_actions");
  if (idxMl >= 0) {
    out = out.slice(0, idxMl).trimEnd() + "\n\n> 正在生成主线可执行变更提案卡...";
  }
  const idx = out.indexOf("```quadrant_actions");
  return idx >= 0 ? out.slice(0, idx).trimEnd() : out;
}

const GHOST_RECOMMENDATIONS = {
  copilot_group: [
    { tag: "讨论复盘", scene: "review", text: "帮我做一次讨论复盘（核心议题、各方观点与行动建议）" },
    { tag: "意图与回复", scene: "client", text: "分析当前群聊里谁的诉求最明确，给我 2 条自然切入的回复草稿" },
    { tag: "干货提炼", scene: "free", text: "提炼本群近期最有价值的干货、工具与可执行机会" }
  ],
  copilot_private: [
    { tag: "意图与回复", scene: "client", text: "分析对方真实意图与潜在顾虑，给我 2 版高情商回复草稿" },
    { tag: "讨论复盘", scene: "review", text: "帮我做一次讨论复盘（我的问题、对方方向与下一步建议）" },
    { tag: "共识梳理", scene: "free", text: "梳理我和对方最近的核心共识、关键承诺与未决事项" }
  ],
  today: [
    { tag: "今日排期", text: "帮我按紧急度和投入产出比排一下今日待办的执行顺序" },
    { tag: "防拖延拆解", text: "找出今日待办里最容易拖延的一项，拆成 3 个 15 分钟微步骤" },
    { tag: "跟进排查", text: "检查今天的待办里有哪些关联聊天需要尽快回复跟进" }
  ],
  todos_copilot: [
    { tag: "象限排优", text: "审视我当前的四象限待办与灵感池，指出哪些放错了象限并帮我排好今天先做的 3 件事" },
    { tag: "微步骤拆解", text: "挑出当前最复杂或最易拖延的一项待办，拆解为 3 个可立刻动手的执行步骤" },
    { tag: "灵感转化", text: "盘点我的灵感池，结合最近微信/QQ聊天动态找出最值得落地的 1 项转为正式待办" }
  ],
  briefing: [
    { tag: "机会提炼", text: "提炼这份简报里最值得我马上跟进的 3 个机会与行动项" },
    { tag: "工具排序", text: "把简报里的工具和开源项目按实用度排序，给出试玩优先级" },
    { tag: "待办联动", text: "这份简报里有哪些内容和我当前的四象限待办直接相关？" }
  ],
  promises: [
    { tag: "逾期预警", text: "筛出最可能超时或违约的承诺线索，帮我拟好礼貌跟进话术" },
    { tag: "优先级排序", text: "按重要程度给这些承诺排个兑现/催办优先级清单" }
  ],
  custom: [
    { tag: "方案拆解", text: "帮我把当前想法拆解成可执行方案和今天就能做的第一步" },
    { tag: "反方审视", text: "给我一个犀利的反方视角，找出这个思路里最容易踩坑的地方" },
    { tag: "全局复盘", text: "结合我最近的微信/QQ简报和待办，给我一份今天的工作复盘建议" }
  ]
};

function getActiveGhost(areaKey) {
  const list = GHOST_RECOMMENDATIONS[areaKey] || GHOST_RECOMMENDATIONS.custom;
  const idx = (UI.ghostIndexMap[areaKey] || 0) % list.length;
  return list[idx];
}

function cycleGhost(areaKey) {
  const list = GHOST_RECOMMENDATIONS[areaKey] || GHOST_RECOMMENDATIONS.custom;
  UI.ghostIndexMap[areaKey] = ((UI.ghostIndexMap[areaKey] || 0) + 1) % list.length;
  render();
}

function buildGhostOverlayNode(id, ghost, hasVal) {
  return el("div", {
    id,
    className: "composer-ghost-overlay",
    style: { display: hasVal ? "none" : "flex" }
  }, [
    el("span", { className: "composer-ghost-tag", text: `${ghost.tag || "推荐"}` }),
    el("span", { className: "composer-ghost-text", text: ghost.text })
  ]);
}

function isThreadStreaming(threadKey = "") {
  if (threadKey) {
    if (S.activeStreams && S.activeStreams[threadKey]) return true;
    return !!(S.isChatThinking && S.activeStreamMeta && S.activeStreamMeta.threadKey === threadKey);
  }
  return Object.keys(S.activeStreams || {}).length > 0 || !!S.isChatThinking;
}

function resolveStreamTaskLabel(threadKey, chatName = "") {
  if (threadKey && threadKey.startsWith("copilot::")) {
    const rawC = chatName || threadKey.slice(9);
    const cleanC = String(rawC || "").replace(/^\[QQ\]\s*/i, "");
    const isQ = /^\[QQ\]/i.test(rawC);
    return {
      title: `AI 副驾驶提问 · ${cleanC}`,
      platform: isQ ? "qq" : "wechat",
      chatName: rawC,
      module: isQ ? "qq" : "wechat"
    };
  }
  const mapNames = { today: "今日优先待办协作", briefing: "每日双端简报问答", promises: "承诺线索跟进协作", todos_copilot: "四象限 AI 副驾驶" };
  if (mapNames[threadKey]) {
    return { title: `${threadKey === "todos_copilot" ? "四象限副驾驶" : "AI 助理流式对话"} · ${mapNames[threadKey]}`, platform: "system", chatName: "", module: threadKey === "todos_copilot" ? "todos" : "assistant" };
  }
  const tm = (S.topicsMeta || []).find(t => t.id === threadKey);
  return {
    title: `AI 话题流式对话 · ${(tm && tm.title) || threadKey || "当前话题"}`,
    platform: "system",
    chatName: chatName || "",
    module: "assistant"
  };
}

function stopActiveChat(targetThreadKey = "") {
  const keys = targetThreadKey
    ? [targetThreadKey]
    : (S.activeStreamMeta && S.activeStreamMeta.threadKey
        ? [S.activeStreamMeta.threadKey]
        : Object.keys(S.activeStreams || {}));
  let touched = false;
  const finalizeMsg = (m) => {
    if (!m || !m.streaming) return;
    m.streaming = false;
    m.isError = false;
    const partial = stripPartialActionBlock(m.text || "").trim();
    m.text = partial ? `${partial}\n\n> 已手动停止生成` : "已手动停止生成";
    touched = true;
  };

  keys.forEach(tk => {
    const st = S.activeStreams && S.activeStreams[tk];
    if (st) {
      st.aborted = true;
      if (st.reqId) S.abortedReqIds.add(st.reqId);
      if (st.ctrl) {
        try { st.ctrl.abort(); } catch (_) {}
      }
      if (Array.isArray(S.chatThreads[tk])) {
        const arr = S.chatThreads[tk];
        const target = st.msgId ? arr.find(x => x.id === st.msgId) : [...arr].reverse().find(x => x.streaming);
        finalizeMsg(target);
      }
      delete S.activeStreams[tk];
    }
  });

  if (S.activeStreamMeta && (!targetThreadKey || S.activeStreamMeta.threadKey === targetThreadKey)) {
    S.activeStreamMeta.aborted = true;
    if (S.activeStreamMeta.reqId) S.abortedReqIds.add(S.activeStreamMeta.reqId);
    if (S.activeStreamCtrl) {
      try { S.activeStreamCtrl.abort(); } catch (_) {}
      S.activeStreamCtrl = null;
    }
    const tk2 = S.activeStreamMeta.threadKey;
    if (tk2 && Array.isArray(S.chatThreads[tk2])) {
      const target2 = [...S.chatThreads[tk2]].reverse().find(x => x.streaming);
      finalizeMsg(target2);
    }
    S.activeStreamMeta = null;
  }

  if (!touched && !targetThreadKey) {
    Object.values(S.chatThreads || {}).forEach(arr => {
      if (Array.isArray(arr)) arr.forEach(finalizeMsg);
    });
  }
  S.isChatThinking = Object.keys(S.activeStreams || {}).length > 0;
  persistThreads();
  showToast("已终止该流式任务，不影响其他会话");
  render();
}

function buildSendOrStopBtn(onSend, threadKey = "") {
  if (isThreadStreaming(threadKey)) {
    return el("button", {
      className: "btn btn-stop btn-sm",
      text: "■ 停止",
      title: "立即断开当前会话的流式连接并停止生成",
      onClick: () => stopActiveChat(threadKey)
    });
  }
  return el("button", {
    className: "btn btn-primary btn-sm",
    text: "发送",
    onClick: onSend
  });
}

async function runStreamingChat(threadKey, reqPayload, fallbackFn) {
  const msgId = "s_" + Date.now() + "_" + Math.random().toString(36).slice(2, 6);
  const msgObj = {
    id: msgId,
    role: "assistant",
    text: "",
    streaming: true,
    isError: false,
    cards: [],
    time: new Date().toTimeString().slice(0, 5)
  };
  if (!S.chatThreads[threadKey]) S.chatThreads[threadKey] = [];
  S.chatThreads[threadKey].push(msgObj);
  const ctrl = new AbortController();
  const labelInfo = resolveStreamTaskLabel(threadKey, reqPayload.chatName || "");
  const meta = {
    threadKey,
    msgId,
    reqId: reqPayload.reqId || "",
    ctrl,
    aborted: false,
    startedAt: Date.now(),
    title: labelInfo.title,
    platform: labelInfo.platform,
    chatName: labelInfo.chatName,
    module: labelInfo.module,
    chars: 0
  };
  S.activeStreams[threadKey] = meta;
  S.activeStreamCtrl = ctrl;
  S.activeStreamMeta = meta;
  S.isChatThinking = true;
  render();
  setTimeout(scrollActiveChatToBottom, 20);

  let receivedAny = false;
  let finished = false;
  let lastTaskUiTick = 0;
  try {
    const resp = await fetch("http://127.0.0.1:18791/stream", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(reqPayload),
      signal: ctrl.signal
    });
    if (!resp.ok || !resp.body) {
      throw new Error(`HTTP ${resp.status}`);
    }
    const reader = resp.body.getReader();
    const decoder = new TextDecoder("utf-8");
    let buf = "";
    let curEvent = "message";

    while (true) {
      if (meta.aborted) break;
      const { value, done } = await reader.read();
      if (done || meta.aborted) break;
      buf += decoder.decode(value, { stream: true });
      const lines = buf.split("\n");
      buf = lines.pop() || "";

      for (const rawLine of lines) {
        if (meta.aborted) break;
        const line = rawLine.trimEnd();
        if (line.startsWith("event:")) {
          curEvent = line.slice(6).trim();
        } else if (line.startsWith("data:")) {
          const dataStr = line.slice(5).trim();
          if (!dataStr) continue;
          let obj = null;
          try { obj = JSON.parse(dataStr); } catch (_) { continue; }
          receivedAny = true;

          if (curEvent === "reasoning" && typeof obj.text === "string") {
            msgObj.reasoning = obj.text;
            render();
            scrollActiveChatToBottom();
          } else if (curEvent === "step" && obj && obj.id) {
            if (!Array.isArray(msgObj.steps)) msgObj.steps = [];
            const si = msgObj.steps.findIndex(x => x && x.id === obj.id);
            if (si >= 0) msgObj.steps[si] = obj;
            else msgObj.steps.push(obj);
            render();
            scrollActiveChatToBottom();
          } else if (curEvent === "trace" && Array.isArray(obj.sources) && obj.sources.length) {
            msgObj.cards = [{ type: "trace_banner", sources: obj.sources }];
            render();
            scrollActiveChatToBottom();
          } else if (curEvent === "delta" && typeof obj.text === "string") {
            msgObj.text += obj.text;
            meta.chars = msgObj.text.length;
            const liveEl = document.getElementById("stream-text-" + msgId);
            if (liveEl) {
              liveEl.textContent = stripPartialActionBlock(msgObj.text);
              scrollActiveChatToBottom();
            } else if (UI.module === "tasks" && Date.now() - lastTaskUiTick > 450) {
              lastTaskUiTick = Date.now();
              const subEl = document.getElementById("stream-task-sub-" + msgId);
              if (subEl) {
                const sec = Math.max(1, Math.round((Date.now() - meta.startedAt) / 1000));
                subEl.textContent = `后台流式传输中 · 已实时输出 ${meta.chars} 字 · 耗时 ${sec}s`;
              } else {
                render();
              }
            }
          } else if (curEvent === "done") {
            finished = true;
            msgObj.streaming = false;
            msgObj.isError = false;
            msgObj.text = (obj.reply !== undefined && obj.reply !== null) ? String(obj.reply) : stripPartialActionBlock(msgObj.text);
            msgObj.cards = Array.isArray(obj.cards) ? obj.cards : msgObj.cards;
            if (typeof obj.reasoning === "string" && obj.reasoning) msgObj.reasoning = obj.reasoning;
            if (Array.isArray(obj.steps) && obj.steps.length) msgObj.steps = obj.steps;
            if (Array.isArray(msgObj.cards)) {
              msgObj.cards.forEach(cd => {
                if (cd && cd.type === "artifact_updated") {
                  const aTid = cd.topicId || threadKey;
                  if (aTid && typeof handleArtifactUpdatedFromStream === "function") {
                    handleArtifactUpdatedFromStream(aTid, cd.artifact);
                  }
                } else if (cd && cd.type === "miniapp_updated") {
                  const mTid = cd.topicId || threadKey;
                  if (cd.miniapp && mTid) {
                    S.topicMiniApps[mTid] = { ...cd.miniapp, loading: false, loaded: true, runtimeError: "" };
                    UI.miniAppReloadNonce[mTid] = (UI.miniAppReloadNonce[mTid] || 0) + 1;
                  }
                  if (mTid) {
                    UI.topicWidgetViewMode[mTid] = "split";
                    UI.topicWidgetOpen[mTid] = true;
                    UI.topicWidgetSwapped[mTid] = true;
                  }
                } else if (cd && cd.type === "widget_updated") {
                  const wTid = cd.topicId || threadKey;
                  if (cd.widget && wTid) {
                    S.topicWidgets[wTid] = { ...(S.topicWidgets[wTid] || {}), ...cd.widget, loading: false, loaded: true, refreshing: false, lastRefreshMs: Date.now() };
                  }
                  if (wTid) {
                    UI.topicWidgetViewMode[wTid] = "split";
                    UI.topicWidgetOpen[wTid] = true;
                  }
                }
              });
            }
            delete S.activeStreams[threadKey];
            S.isChatThinking = Object.keys(S.activeStreams).length > 0;
            persistThreads();
            if (obj.refreshTodos) post("ready");
            render();
            setTimeout(scrollActiveChatToBottom, 30);
          } else if (curEvent === "error") {
            finished = true;
            msgObj.streaming = false;
            msgObj.isError = true;
            msgObj.text = `请求失败：${obj.error || "未知错误，请检查模型配置或稍后重试"}`;
            delete S.activeStreams[threadKey];
            S.isChatThinking = Object.keys(S.activeStreams).length > 0;
            persistThreads();
            render();
            setTimeout(scrollActiveChatToBottom, 30);
          }
        }
      }
    }

    if (!finished && !meta.aborted) {
      msgObj.streaming = false;
      if (!msgObj.text.trim()) {
        msgObj.isError = true;
        msgObj.text = "请求结束但未收到模型回复内容，请切换模型或稍后重试。";
      } else {
        msgObj.text = stripPartialActionBlock(msgObj.text);
      }
      delete S.activeStreams[threadKey];
      S.isChatThinking = Object.keys(S.activeStreams).length > 0;
      persistThreads();
      render();
      setTimeout(scrollActiveChatToBottom, 30);
    }
  } catch (err) {
    if (meta.aborted || (err && err.name === "AbortError")) {
      delete S.activeStreams[threadKey];
      S.isChatThinking = Object.keys(S.activeStreams).length > 0;
      return;
    }
    if (!receivedAny && typeof fallbackFn === "function") {
      const arr = S.chatThreads[threadKey] || [];
      const idx = arr.findIndex(x => x.id === msgId);
      if (idx >= 0) arr.splice(idx, 1);
      delete S.activeStreams[threadKey];
      S.activeStreamCtrl = null;
      S.activeStreamMeta = { threadKey, msgId: "", reqId: reqPayload.reqId || "", aborted: false };
      fallbackFn();
      return;
    }
    msgObj.streaming = false;
    msgObj.isError = true;
    msgObj.text = `流式连接中断：${err && err.message ? err.message : String(err)}`;
    delete S.activeStreams[threadKey];
    S.isChatThinking = Object.keys(S.activeStreams).length > 0;
    persistThreads();
    render();
    setTimeout(scrollActiveChatToBottom, 30);
  } finally {
    delete S.activeStreams[threadKey];
    S.isChatThinking = Object.keys(S.activeStreams).length > 0;
    if (S.activeStreamCtrl === ctrl) {
      S.activeStreamCtrl = null;
      if (S.activeStreamMeta === meta) S.activeStreamMeta = null;
    }
  }
}

function sendTopicMessage(text, topicId, chatName = "") {
  const clean = String(text || "").trim();
  if (!clean || isThreadStreaming(topicId)) return;
  if (!S.chatThreads[topicId]) S.chatThreads[topicId] = [];
  const nowStr = new Date().toTimeString().slice(0, 5);
  const refs = (UI.topicMentions[topicId] || []).slice();
  const quotes = (UI.pendingQuotes[topicId] || []).filter(q => q && clean.includes("@" + (q.tokenLabel || q.label)));
  const fullSrc = !!UI.topicFullSource[topicId];
  const upFiles = (UI.pendingUploads[topicId] || []).slice();
  const refPrefix = refs.length ? refs.map(r => `@${r.label}`).join(" ") + "\n" : "";
  let displayMsg = refPrefix && !clean.includes(refs[0].label) ? (refPrefix + clean) : clean;
  if (upFiles.length) displayMsg += `\n附带 ${upFiles.length} 个文件：${upFiles.map(f => f.name).join("、")}`;
  S.chatThreads[topicId].push({ id: "u_" + Date.now(), role: "user", text: displayMsg, time: nowStr, cards: [] });

  // Auto-rename generic custom topic on first message
  const tm = S.topicsMeta.find(t => t.id === topicId);
  if (tm) {
    tm.updated = nowStr;
    if (tm.title.startsWith("新对话话题")) tm.title = clean.slice(0, 16);
  }

  S.isChatThinking = true;
  UI.composerText = "";
  UI.topicDrafts[topicId] = "";
  UI.chatContextInput = "";
  UI.topicMentions[topicId] = [];
  UI.topicMentionMenu = null;
  UI.pendingUploads[topicId] = [];
  UI.pendingQuotes[topicId] = [];
  UI.armedMention = null;

  const history = S.chatThreads[topicId].slice(-8).map(m => ({ role: m.role, text: m.text }));
  const chosen = getSessionModelEntry(topicId);
  let payloadMessage = clean;
  if (fullSrc) payloadMessage = "[[FULL_SOURCE]] " + payloadMessage;
  if (refs.length) payloadMessage = `[[TOPIC_REFS:${JSON.stringify(refs)}]] ` + payloadMessage;
  if (quotes.length) payloadMessage = `[[QUOTES:${JSON.stringify(quotes)}]] ` + payloadMessage;

  persistThreads();
  const reqPayload = {
    reqId: "req_" + Date.now(),
    channel: topicId,
    message: payloadMessage,
    chatName,
    engine: chosen.engine,
    model: chosen.model,
    history,
    uploadedFiles: upFiles,
    contextScope: (typeof getTopicScope === "function") ? getTopicScope(topicId) : undefined
  };
  runStreamingChat(topicId, reqPayload, () => {
    post("chatSend", reqPayload);
    render();
    setTimeout(scrollActiveChatToBottom, 40);
  });
}

function renderTopicCollabBody(topicId, placeholder, emptyTitle, emptyDesc, quickChips = []) {
  const msgs = S.chatThreads[topicId] || [];
  const refs = UI.topicMentions[topicId] || [];
  const fullSrc = !!UI.topicFullSource[topicId];
  const menuActive = !!(UI.topicMentionMenu && UI.topicMentionMenu.topicId === topicId);

  const applyPick = (cand) => {
    if (!cand) return;
    if (!UI.topicMentions[topicId]) UI.topicMentions[topicId] = [];
    if (!UI.topicMentions[topicId].some(r => r.kind === cand.kind && r.id === cand.id) && UI.topicMentions[topicId].length < 8) {
      UI.topicMentions[topicId].push(cand);
    }
    const taEl = document.getElementById(`collab-input-${topicId}`);
    const cur = String(UI.topicDrafts[topicId] || "");
    const pos = taEl ? taEl.selectionStart : cur.length;
    const before = cur.slice(0, pos);
    const after = cur.slice(pos);
    const token = `@${cand.label}  `;
    const newBefore = /@([^\s@]{0,28})$/.test(before)
      ? before.replace(/ ?@([^\s@]{0,28})$/, (m, _, off) => (off > 0 ? "  " : "") + token)
      : (before ? `${before.trimEnd()}  ${token}` : token);
    UI.topicDrafts[topicId] = newBefore + after;
    const nextPos = newBefore.length;
    UI.topicMentionMenu = null;
    render();
    setTimeout(() => {
      const ta = document.getElementById(`collab-input-${topicId}`);
      if (ta) { ta.focus(); autoSizeTextarea(ta, 62, 104); ta.setSelectionRange(nextPos, nextPos); }
    }, 15);
  };

  const activeRefLabels = [
    ...refs.map(r => r.label).filter(Boolean),
    ...(UI.pendingQuotes[topicId] || []).map(q => q.tokenLabel || q.label).filter(Boolean)
  ];
  const ghostArea = (topicId === "today" || topicId === "briefing" || topicId === "promises" || topicId === "todos_copilot") ? topicId : "custom";
  const activeGhost = getActiveGhost(ghostArea);
  const draftVal = UI.topicDrafts[topicId] || "";
  const hlBackdrop = el("div", { id: `collab-hl-${topicId}`, className: "composer-hl-backdrop" });
  const topicArmed = (UI.armedMention && UI.armedMention.scope === `topic::${topicId}`) ? UI.armedMention : null;
  const ghostEl = buildGhostOverlayNode(`collab-ghost-${topicId}`, activeGhost, !!draftVal);

  const getCollabLabels = () => [
    ...(UI.topicMentions[topicId] || []).map(r => r.label),
    ...(UI.pendingQuotes[topicId] || []).map(q => q.tokenLabel || q.label)
  ].filter(Boolean);
  const syncTopicGhost = (val) => {
    const g = document.getElementById(`collab-ghost-${topicId}`);
    if (g) g.style.display = val ? "none" : "flex";
    const cy = document.getElementById(`collab-cycle-${topicId}`);
    if (cy) cy.style.display = val ? "none" : "inline-flex";
  };
  const reconcileTopicMentions = (val) => {
    if (Array.isArray(UI.topicMentions[topicId]) && UI.topicMentions[topicId].length) {
      UI.topicMentions[topicId] = UI.topicMentions[topicId].filter(r => r && r.label && val.includes("@" + r.label));
    }
    if (Array.isArray(UI.pendingQuotes[topicId]) && UI.pendingQuotes[topicId].length) {
      UI.pendingQuotes[topicId] = UI.pendingQuotes[topicId].filter(q => q && val.includes("@" + (q.tokenLabel || q.label)));
    }
  };

  const cInput = el("textarea", {
    id: `collab-input-${topicId}`,
    className: "composer-input",
    rows: "3",
    style: { minHeight: "62px", maxHeight: "104px" },
    placeholder: "",
    value: draftVal,
    onPaste: e => handleComposerPaste(e, topicId),
    onClick: e => {
      if (UI.armedMention && UI.armedMention.scope === `topic::${topicId}`) {
        UI.armedMention = null;
      }
      const bd = document.getElementById(`collab-hl-${topicId}`);
      syncComposerBackdrop(e.target, bd, e.target.value, getCollabLabels(), null);
    },
    onBlur: e => {
      if (UI.armedMention && UI.armedMention.scope === `topic::${topicId}`) {
        UI.armedMention = null;
        const bd = document.getElementById(`collab-hl-${topicId}`);
        syncComposerBackdrop(e.target, bd, e.target.value, getCollabLabels(), null);
      }
    },
    onScroll: e => {
      const bd = document.getElementById(`collab-hl-${topicId}`);
      if (bd && bd.classList.contains("is-active")) {
        bd.scrollTop = e.target.scrollTop;
        bd.scrollLeft = e.target.scrollLeft;
      }
    },
    onKeyup: e => {
      const bd = document.getElementById(`collab-hl-${topicId}`);
      if (bd && bd.classList.contains("is-active")) {
        bd.scrollTop = e.target.scrollTop;
        bd.scrollLeft = e.target.scrollLeft;
      }
    },
    onCompositionstart: () => { UI.isComposing = true; },
    onCompositionend: e => {
      UI.isComposing = false;
      UI.armedMention = null;
      UI.topicDrafts[topicId] = e.target.value;
      reconcileTopicMentions(e.target.value);
      autoSizeTextarea(e.target, 62, 104);
      syncTopicGhost(e.target.value);
      const bd = document.getElementById(`collab-hl-${topicId}`);
      syncComposerBackdrop(e.target, bd, e.target.value, getCollabLabels(), null);
      const mAt = e.target.value.slice(0, e.target.selectionStart).match(/@([^\s@]{0,28})$/);
      if (mAt) { syncOpenMentionPanelQuery(topicId, mAt[1], "rail"); }
    },
    onInput: e => {
      UI.armedMention = null;
      UI.topicDrafts[topicId] = e.target.value;
      reconcileTopicMentions(e.target.value);
      autoSizeTextarea(e.target, 62, 104);
      syncTopicGhost(e.target.value);
      const bd = document.getElementById(`collab-hl-${topicId}`);
      syncComposerBackdrop(e.target, bd, e.target.value, getCollabLabels(), null);
      if (UI.isComposing || e.isComposing) return;
      const beforeCursor = e.target.value.slice(0, e.target.selectionStart);
      const mAt = beforeCursor.match(/@([^\s@]{0,28})$/);
      if (mAt) { syncOpenMentionPanelQuery(topicId, mAt[1], "rail"); }
      else if (UI.topicMentionMenu && UI.topicMentionMenu.topicId === topicId) { UI.topicMentionMenu = null; render(); }
    },
    onKeydown: e => {
      if (UI.topicMentionMenu && UI.topicMentionMenu.topicId === topicId && e.key === "Escape") {
        e.preventDefault();
        UI.topicMentionMenu = null;
        render();
        return;
      }
      if (e.key === "Backspace" && !UI.isComposing && !e.isComposing) {
        const handled = handleAtomicMentionBackspace(
          e,
          `topic::${topicId}`,
          getCollabLabels(),
          `collab-hl-${topicId}`,
          (nextVal) => {
            UI.topicDrafts[topicId] = nextVal;
            reconcileTopicMentions(nextVal);
            syncTopicGhost(nextVal);
            autoSizeTextarea(e.target, 62, 104);
          }
        );
        if (handled) return;
      } else if (UI.armedMention && UI.armedMention.scope === `topic::${topicId}`) {
        UI.armedMention = null;
        const bd = document.getElementById(`collab-hl-${topicId}`);
        syncComposerBackdrop(e.target, bd, e.target.value, getCollabLabels(), null);
      }
      if (e.key === "Tab" && !(UI.topicDrafts[topicId] || "").trim()) {
        e.preventDefault();
        UI.topicDrafts[topicId] = activeGhost.text;
        render();
        setTimeout(() => { const ta = document.getElementById(`collab-input-${topicId}`); if (ta) { ta.focus(); autoSizeTextarea(ta, 62, 104); ta.setSelectionRange(ta.value.length, ta.value.length); } }, 15);
        return;
      }
      if (e.key === "Enter" && !e.shiftKey && !UI.isComposing && !e.isComposing) {
        e.preventDefault();
        if (isThreadStreaming(topicId)) return;
        const txt = (UI.topicDrafts[topicId] || "").trim() || activeGhost.text;
        sendTopicMessage(txt, topicId);
      }
    }
  });
  cInput.value = draftVal;
  syncComposerBackdrop(cInput, hlBackdrop, draftVal, activeRefLabels, topicArmed);
  requestAnimationFrame(() => {
    autoSizeTextarea(cInput, 62, 104);
    syncComposerBackdrop(cInput, hlBackdrop, cInput.value, getCollabLabels(), topicArmed);
  });

  const streamNode = el("div", { id: "collab-stream", className: "collab-stream" },
    msgs.length
      ? renderMessageBubbles(topicId)
      : [el("div", { style: { padding: "26px 12px", textAlign: "center", color: "var(--fg-muted)" } }, [
          el("div", { style: { display: "flex", justifyContent: "center", marginBottom: "8px", color: "var(--fg-muted)" } }, [uiSvgNode("sparkle", 26)]),
          el("div", { style: { fontSize: "13px", fontWeight: "700", color: "var(--fg)", marginBottom: "5px" }, text: emptyTitle }),
          el("div", { style: { fontSize: "12px", lineHeight: "1.6", marginBottom: "12px" }, text: emptyDesc }),
          quickChips.length ? el("div", { style: { display: "flex", flexWrap: "wrap", gap: "6px", justifyContent: "center" } }, quickChips.map(c =>
            el("button", {
              className: "chip", text: c.label,
              onClick: () => {
                if (c.send) sendTopicMessage(c.send, topicId);
                else {
                  UI.topicDrafts[topicId] = c.fill;
                  render();
                  setTimeout(() => { const ta = document.getElementById(`collab-input-${topicId}`); if (ta) { ta.focus(); ta.setSelectionRange(ta.value.length, ta.value.length); } }, 20);
                }
              }
            })
          )) : null
        ])]
  );

  const composerWrap = el("div", { className: "copilot-composer-wrap" }, [
    menuActive ? renderTopicMentionMegaPanel(topicId, applyPick) : null,
    el("div", { className: "copilot-memory-bar" }, [
      el("span", {
        style: { fontSize: "11px", color: fullSrc ? "var(--accent)" : "var(--fg-muted)", fontWeight: fullSrc ? "700" : "500" },
        text: fullSrc ? "溯源：读出处全文" : "溯源：原聊天±15条"
      }),
      el("div", { style: { display: "flex", gap: "5px" } }, [
        el("button", {
          className: `btn btn-xs${fullSrc ? " btn-primary" : ""}`,
          text: fullSrc ? "出处全文: 开" : "读出处全文",
          title: "开启后，引用待办/简报/群聊时会拉取更长原始上下文，而不是只扩展前后 15 条",
          onClick: () => {
            UI.topicFullSource[topicId] = !fullSrc;
            showToast(UI.topicFullSource[topicId] ? "已开启「读出处全文」：提问时将深度拉取原聊天长上下文" : "已切回「原聊天上下扩展 ±15 条」");
            render();
          }
        }),
        el("button", {
          className: `btn btn-xs${menuActive ? " btn-primary" : ""}`,
          text: "@ 全域引用",
          title: "打开四模块多级引用大面板（AI助理 / 四象限 / 微信群与人 / QQ群与人）",
          onClick: (e) => {
            e.stopPropagation();
            if (menuActive) UI.topicMentionMenu = null;
            else openTopicMentionPanel(topicId, "", "rail");
            render();
          }
        })
      ])
    ]),
    el("div", { className: "copilot-composer", style: { borderTop: "none", padding: "8px 10px 10px 10px" } }, [
      el("div", { className: "composer-box", style: { flex: 1, padding: "8px 10px 7px 10px" } }, [
        el("div", { className: "composer-hl-wrap" }, [ghostEl, hlBackdrop, cInput]),
        renderPendingUploadsTray(topicId),
        el("div", { className: "composer-toolbar", style: { justifyContent: "space-between", gap: "6px" } }, [
          el("div", { style: { display: "flex", alignItems: "center", gap: "4px" } }, [
            el("button", {
              className: "composer-icon-btn",
              
              title: "上传本机附件（图片、文档、音频、视频），也支持直接粘贴截图",
              onClick: () => pickUploadFiles(topicId)
            }, [uiSvgNode("attach", 16)]),
            el("button", {
              id: `collab-cycle-${topicId}`,
              className: "ghost-cycle-btn",
              style: { display: draftVal ? "none" : "inline-flex" },
              title: "换一条推荐问题（不输入直接按回车或点发送即可提问，按 Tab 填入修改）",
              text: "↻ 换推荐",
              onClick: () => cycleGhost(ghostArea)
            })
          ]),
          el("div", { style: { display: "flex", alignItems: "center", gap: "6px", marginLeft: "auto" } }, [
            ...buildModelPickerControl(topicId, "up", true),
            buildSendOrStopBtn(() => {
              const txt = (UI.topicDrafts[topicId] || "").trim() || activeGhost.text;
              sendTopicMessage(txt, topicId);
            }, topicId)
          ])
        ])
      ])
    ])
  ]);

  return [streamNode, composerWrap];
}

function retryMessageAt(threadKey, msgIdx, chatName = "") {
  if (isThreadStreaming(threadKey)) return;
  const thread = S.chatThreads[threadKey] || [];
  if (!thread[msgIdx]) return;
  // Find the nearest preceding user message
  let userIdx = msgIdx;
  if (thread[msgIdx].role !== "user") {
    userIdx = msgIdx - 1;
    while (userIdx >= 0 && thread[userIdx].role !== "user") userIdx--;
  }
  if (userIdx < 0) return;
  const userMsg = thread[userIdx];
  // Truncate everything after that user message so old failed reply is replaced cleanly
  S.chatThreads[threadKey] = thread.slice(0, userIdx + 1);
  S.isChatThinking = true;
  const history = S.chatThreads[threadKey].slice(-8).map(m => ({ role: m.role, text: m.text }));
  const chosen = getSessionModelEntry(threadKey);
  const resolvedChat = chatName || (threadKey.startsWith("copilot::") ? threadKey.slice(9) : "");
  const scene = userMsg.scene || (resolvedChat ? "free" : "");
  persistThreads();
  const retryReqId = "retry_" + Date.now();
  const retryPayload = {
    reqId: retryReqId,
    channel: threadKey,
    message: userMsg.text,
    chatName: resolvedChat,
    scene,
    engine: chosen.engine,
    model: chosen.model,
    history
  };
  if (scene === "promises" || scene === "list_attachments") {
    S.activeStreamMeta = { threadKey, msgId: "", reqId: retryReqId, aborted: false };
    post("chatSend", retryPayload);
    render();
  } else {
    runStreamingChat(threadKey, retryPayload, () => {
      S.activeStreamMeta = { threadKey, msgId: "", reqId: retryReqId, aborted: false };
      post("chatSend", retryPayload);
      render();
    });
  }
}

function saveEditedUserMessage(threadKey, msgIdx, newText, chatName = "") {
  const clean = String(newText || "").trim();
  if (!clean || isThreadStreaming(threadKey)) return;
  const thread = S.chatThreads[threadKey] || [];
  if (!thread[msgIdx]) return;
  thread[msgIdx].text = clean;
  thread[msgIdx].time = new Date().toTimeString().slice(0, 5);
  // Truncate subsequent replies and resend cleanly
  S.chatThreads[threadKey] = thread.slice(0, msgIdx + 1);
  UI.editingMsgKey = null;
  UI.editingMsgText = "";
  retryMessageAt(threadKey, msgIdx, chatName);
}

function deleteMessageAt(threadKey, msgIdx) {
  const thread = S.chatThreads[threadKey] || [];
  if (!thread[msgIdx]) return;
  thread.splice(msgIdx, 1);
  persistThreads();
  render();
}

function isLongAiReply(text) {
  const s = String(text || "");
  if (s.length > 420) return true;
  let nl = 0;
  for (let i = 0; i < s.length; i++) {
    if (s.charCodeAt(i) === 10 && ++nl >= 10) return true;
  }
  return false;
}

function jumpToBadgeSource(plat, targetName) {
  const cleanTarget = String(targetName || "").replace(/^\[QQ\]\s*/i, "").trim().toLowerCase();
  if (plat === "四象限") {
    UI.module = "todos";
    render();
    return;
  }
  if (plat === "简报") {
    UI.module = "assistant";
    UI.activeTopic = "briefing";
    render();
    return;
  }
  if (plat === "灵感") {
    UI.module = "todos";
    UI.todoFilter = "灵感备忘";
    render();
    return;
  }
  const wantQq = plat === "QQ";
  const sessions = S.wxSessions || [];
  let hit = sessions.find(s => {
    const raw = String(s.title || s.name || "");
    const isQq = String(s.username || "").startsWith("qq_") || /^\[QQ\]/i.test(raw);
    if (isQq !== wantQq) return false;
    const cn = raw.replace(/^\[QQ\]\s*/i, "").trim().toLowerCase();
    return cn === cleanTarget;
  });
  if (!hit && cleanTarget) {
    hit = sessions.find(s => {
      const raw = String(s.title || s.name || "");
      const isQq = String(s.username || "").startsWith("qq_") || /^\[QQ\]/i.test(raw);
      if (isQq !== wantQq) return false;
      const cn = raw.replace(/^\[QQ\]\s*/i, "").trim().toLowerCase();
      return cn.includes(cleanTarget) || cleanTarget.includes(cn);
    });
  }
  if (hit) {
    const rawTitle = String(hit.title || hit.name || "");
    UI.module = wantQq ? "qq" : "wechat";
    if (wantQq) UI.selectedQqChat = rawTitle;
    else UI.selectedWxChat = rawTitle;
    UI.loadingTimelineChat = rawTitle;
    post("loadWxTimeline", { chatName: rawTitle });
    render();
  } else {
    showToast(`未在已同步${plat}会话中找到「${targetName || ""}」`);
  }
}

function makeSourceBadge(plat, detail = "", inlinePill = false) {
  const clsMap = { "QQ": "src-qq", "微信": "src-wx", "四象限": "src-quad", "简报": "src-brief", "灵感": "src-idea" };
  const cls = clsMap[plat] || "src-wx";
  const shortDetail = String(detail || "").trim().slice(0, 14);
  const txt = shortDetail ? `${plat}·${shortDetail}` : plat;
  return el("span", {
    className: `src-footnote ${cls}${inlinePill ? " inline-pill" : ""}`,
    title: `来源：${plat}${detail ? " · " + detail : ""}（点击直达原出处）`,
    text: txt,
    onClick: e => {
      e.stopPropagation();
      jumpToBadgeSource(plat, detail);
    }
  });
}

function renderAiTextWithFootnotes(text) {
  const frag = document.createDocumentFragment();
  const s = String(text || "");
  const re = /(\[[^\]]{1,120}\]\((?:file:\/\/\/[^)\s]+|https?:\/\/[^)\s]+)\)|\[(?:来源[:：])?(?:QQ|微信|四象限|简报|灵感)(?:[·:：]\s*[^\]]+)?\]|\*\*[^*\n]+\*\*|`[^`\n]+`)/g;
  let last = 0, m;
  while ((m = re.exec(s)) !== null) {
    if (m.index > last) frag.appendChild(document.createTextNode(s.slice(last, m.index)));
    const tok = m[0];
    const mLink = tok.match(/^\[([^\]]+)\]\((file:\/\/\/[^)\s]+|https?:\/\/[^)\s]+)\)$/);
    const mSrc = !mLink && tok.match(/^\[(?:来源[:：])?(QQ|微信|四象限|简报|灵感)(?:[·:：]\s*([^\]]+))?\]$/);
    if (mLink) {
      const lbl = mLink[1].trim();
      const url = mLink[2].trim();
      if (url.startsWith("file:///")) {
        frag.appendChild(el("button", {
          className: "btn btn-xs btn-soft",
          style: { display: "inline-flex", alignItems: "center", gap: "4px", margin: "0 3px", padding: "1px 8px", verticalAlign: "baseline", fontWeight: "600", color: "var(--accent)" },
          title: `点击预览文档：${decodeURIComponent(url.slice(7))}`,
          text: `${lbl}`,
          onClick: (e) => {
            e.stopPropagation();
            if (typeof openLocalFileInMainPanel === "function") {
              openLocalFileInMainPanel(UI.activeTopic, url, lbl);
            } else {
              post("openUrl", { url });
            }
          }
        }));
      } else {
        frag.appendChild(el("button", {
          className: "link-btn",
          text: lbl,
          title: url,
          onClick: (e) => { e.stopPropagation(); post("openUrl", { url }); }
        }));
      }
    } else if (mSrc) {
      frag.appendChild(makeSourceBadge(mSrc[1], (mSrc[2] || "").trim(), false));
    } else if (tok.startsWith("**") && tok.endsWith("**")) {
      frag.appendChild(el("strong", { text: tok.slice(2, -2) }));
    } else if (tok.startsWith("`") && tok.endsWith("`")) {
      frag.appendChild(el("code", { style: { padding: "1px 4px", borderRadius: "4px", background: "var(--bg-subtle)", fontSize: "0.92em" }, text: tok.slice(1, -1) }));
    } else {
      frag.appendChild(document.createTextNode(tok));
    }
    last = m.index + tok.length;
  }
  if (last < s.length) frag.appendChild(document.createTextNode(s.slice(last)));
  return frag;
}

function detectBriefingCardSource(item) {
  const all = [item.title || "", ...(item.lines || [])].join("\n");
  const mExplicit = all.match(/\[(?:来源[:：])?(QQ|微信)[·:：]\s*([^\]]+)\]/);
  if (mExplicit) return { plat: mExplicit[1], detail: mExplicit[2].trim() };
  const srcLine = (item.lines || []).find(l => /^\*\*来源\*\*|^-?\s*来源[:：]/.test(String(l).trim())) || "";
  if (srcLine) {
    const clean = srcLine.replace(/^\*\*来源\*\*[:：]?|^-?\s*来源[:：]?/, "").trim();
    const firstChunk = clean.split(/[\/／|｜,，]/)[0].trim();
    if (/qq/i.test(clean)) return { plat: "QQ", detail: firstChunk.replace(/qq[群私聊·:\-\s]*/i, "").trim() || firstChunk };
    // Check if firstChunk matches a known QQ session
    const qqHit = (S.wxSessions || []).find(s => {
      const raw = String(s.title || s.name || "");
      if (!(String(s.username || "").startsWith("qq_") || /^\[QQ\]/i.test(raw))) return false;
      const cn = raw.replace(/^\[QQ\]\s*/i, "").trim();
      return cn && (firstChunk.includes(cn) || cn.includes(firstChunk));
    });
    if (qqHit) return { plat: "QQ", detail: String(qqHit.title || qqHit.name || "").replace(/^\[QQ\]\s*/i, "") };
    if (firstChunk) return { plat: "微信", detail: firstChunk.replace(/微信[群私聊·:\-\s]*/i, "").trim() || firstChunk };
  }
  return null;
}

function buildFoldableAiBubble(bubbleClass, msgObj, foldKey, onOpenFullscreen) {
  if (msgObj.streaming || msgObj.isError) {
    const shown = msgObj.streaming ? (stripPartialActionBlock(msgObj.text) || "正在连接模型并流式生成...") : msgObj.text;
    return el("div", { className: `${bubbleClass}${msgObj.isError ? " bubble-error" : ""}` }, [
      el("span", { id: "stream-text-" + msgObj.id, className: bubbleClass === "bubble" ? "bubble-text" : "", text: shown }),
      msgObj.streaming ? el("span", { className: "stream-caret" }) : null
    ]);
  }
  const fullTxt = String(msgObj.text || "");
  const renderRichSpan = () => {
    const sp = el("span", { id: "stream-text-" + msgObj.id, className: bubbleClass === "bubble" ? "bubble-text" : "" });
    sp.appendChild(renderAiTextWithFootnotes(fullTxt));
    return sp;
  };
  if (!isLongAiReply(fullTxt)) {
    return el("div", { className: bubbleClass }, [renderRichSpan()]);
  }
  const expanded = !!UI.expandedAiMsgs[foldKey];
  const contentBox = el("div", { className: expanded ? "" : "ai-fold-clamped" }, [
    renderRichSpan(),
    expanded ? null : el("div", { className: "ai-fold-fade" })
  ]);
  const toggleBtn = el("button", {
    className: "btn btn-xs",
    text: expanded ? "收起长回复 ▲" : "展开全部 ▼",
    onClick: () => {
      UI.expandedAiMsgs[foldKey] = !UI.expandedAiMsgs[foldKey];
      render();
    }
  });
  return el("div", { className: `${bubbleClass} ai-fold-wrap` }, [
    contentBox,
    el("div", { className: "ai-fold-bar" }, [
      el("button", {
        className: "btn btn-xs btn-primary",
        text: `全屏阅读（共 ${fullTxt.length} 字）`,
        onClick: onOpenFullscreen
      }),
      toggleBtn
    ])
  ]);
}

function renderReasoningDrawer(msg, rKey) {
  const txt = String((msg && msg.reasoning) || "").trim();
  if (!txt) return null;
  if (!UI.reasoningExpanded) UI.reasoningExpanded = {};
  const isOpen = !!UI.reasoningExpanded[rKey];
  return el("div", { className: "reasoning-box" }, [
    el("button", {
      className: "exec-trace-head",
      onClick: () => {
        UI.reasoningExpanded[rKey] = !isOpen;
        render();
      }
    }, [
      el("span", { text: `深度思考过程（${txt.length} 字 · 已自动折叠）` }),
      el("span", { style: { flexShrink: 0, fontSize: "10.5px" }, text: isOpen ? "▾ 收起" : "▸ 展开" })
    ]),
    isOpen ? el("div", { className: "reasoning-body", text: txt }) : null
  ]);
}

function renderExecStepsAccordion(msg, traceKey) {
  const steps = Array.isArray(msg && msg.steps) ? msg.steps : [];
  if (!steps.length) return null;
  if (!UI.execTraceExpanded) UI.execTraceExpanded = {};
  const isOpen = (UI.execTraceExpanded[traceKey] !== undefined) ? !!UI.execTraceExpanded[traceKey] : !!msg.streaming;
  const runningStep = steps.find(s => s && s.status === "running");
  const summaryTitle = runningStep
    ? `${runningStep.title}…`
    : `已完成 ${steps.length} 个执行步骤（${steps.map(s => s.title).slice(0, 3).join(" → ")}）`;

  return el("div", { className: "exec-trace-box" }, [
    el("button", {
      className: "exec-trace-head",
      onClick: () => {
        UI.execTraceExpanded[traceKey] = !isOpen;
        render();
      }
    }, [
      el("span", { style: { overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }, text: summaryTitle }),
      el("span", { style: { flexShrink: 0, fontSize: "10.5px" }, text: isOpen ? "▾ 收起轨迹" : "▸ 查看轨迹" })
    ]),
    isOpen ? el("div", { className: "exec-trace-list" }, steps.map(st => {
      const stCls = st.status === "error" ? "error" : (st.status === "running" ? "running" : "done");
      const stMark = st.status === "error" ? "✗" : (st.status === "running" ? "◌" : "✓");
      return el("div", { className: "exec-trace-row" }, [
        el("span", { className: `exec-trace-badge ${stCls}`, text: stMark }),
        el("div", { style: { minWidth: 0, flex: 1 } }, [
          el("span", { style: { fontWeight: "600", color: "var(--fg)" }, text: `${st.title || ""}` }),
          st.detail ? el("span", { className: "exec-trace-detail", text: st.detail }) : null
        ])
      ]);
    })) : null
  ]);
}

function renderMessageBubbles(topicId) {
  const m = getSessionModelEntry(topicId);
  const thread = S.chatThreads[topicId] || [];
  const nodes = thread.map((msg, idx) => {
    const isUser = msg.role === "user";
    const editKey = `${topicId}::${idx}`;
    const isEditing = UI.editingMsgKey === editKey;
    const body = [];
    if (!isUser) {
      body.push(el("div", { className: "msg-meta" }, [
        el("span", { className: "msg-sender", text: m.name }),
        msg.time ? el("span", { text: msg.time }) : null
      ]));
      const rNode = renderReasoningDrawer(msg, `rs::${topicId}::${msg.id || idx}`);
      if (rNode) body.push(rNode);
      const traceNode = renderExecStepsAccordion(msg, `tr::${topicId}::${msg.id || idx}`);
      if (traceNode) body.push(traceNode);
    }
    if (isUser && isEditing) {
      const ta = el("textarea", {
        className: "msg-edit-textarea",
        value: UI.editingMsgText,
        onInput: e => { UI.editingMsgText = e.target.value; }
      });
      ta.value = UI.editingMsgText;
      body.push(el("div", { className: "msg-edit-box" }, [
        ta,
        el("div", { style: { display: "flex", gap: "6px", justifyContent: "flex-end" } }, [
          el("button", { className: "btn btn-xs", text: "取消", onClick: () => { UI.editingMsgKey = null; render(); } }),
          el("button", { className: "btn btn-primary btn-xs", text: "保存并重新发送", onClick: () => saveEditedUserMessage(topicId, idx, UI.editingMsgText) })
        ])
      ]));
    } else if (msg.text || msg.streaming) {
      if (isUser) {
        const bDiv = el("div", { className: "bubble" });
        const tSpan = el("span", { className: "bubble-text" });
        tSpan.appendChild(renderUserTextWithMentions(msg.text));
        bDiv.appendChild(tSpan);
        body.push(bDiv);
      } else {
        const tmObj0 = S.topicsMeta.find(t => t.id === topicId);
        const tTitle0 = tmObj0 ? tmObj0.title : (topicId === "briefing" ? "每日简报问答" : "今日待办对话");
        body.push(buildFoldableAiBubble("bubble", msg, `ai::${topicId}::${msg.id || idx}`, () => openFullscreenDoc(msg.text, tTitle0, "AI话题", tTitle0)));
      }
    }
    if (!isUser && Array.isArray(msg.cards)) {
      msg.cards.forEach(c => { const cn = renderChatCard(c); if (cn) body.push(cn); });
    }
    if (!isEditing && !msg.streaming) {
      const tmObj = S.topicsMeta.find(t => t.id === topicId);
      const topicTitle = tmObj ? tmObj.title : (topicId === "briefing" ? "每日简报问答" : "今日待办对话");
      body.push(el("div", { className: "msg-bubble-actions" }, [
        isUser ? el("button", {
          className: "btn btn-xs", text: "编辑",
          onClick: () => { UI.editingMsgKey = editKey; UI.editingMsgText = msg.text || ""; render(); }
        }) : null,
        (!isUser && msg.text) ? el("button", {
          className: "btn btn-xs btn-soft", text: "全屏阅读",
          title: "在工作台内全屏排版阅读完整文档",
          onClick: () => openFullscreenDoc(msg.text, topicTitle, "AI话题", topicTitle)
        }) : null,
        (!isUser && msg.text) ? el("button", {
          className: "btn btn-xs", text: "存文件夹",
          title: "选择本机任意文件夹保存为 Markdown 文档",
          onClick: () => exportDocToFolder(msg.text, topicTitle)
        }) : null,
        (!isUser && msg.text) ? el("button", {
          className: "btn btn-xs btn-soft", text: "存 Obsidian",
          title: "按统一格式归档至 02_专题库/AI话题沉淀/",
          onClick: () => post("saveNoteToObsidian", { chatName: topicTitle, content: msg.text, source: "AI话题", kind: "topic" })
        }) : null,
        el("button", {
          className: "btn btn-xs", text: "重试",
          disabled: S.isChatThinking,
          onClick: () => retryMessageAt(topicId, idx)
        }),
        el("button", {
          className: "btn btn-xs btn-danger", text: "删除",
          onClick: () => deleteMessageAt(topicId, idx)
        })
      ]));
    }
    return el("div", { className: `msg-row ${isUser ? "user" : "assistant"}` }, [
      el("div", { className: "msg-avatar" }, [isUser ? "我" : modelIconNode(m.icon, 20)]),
      el("div", { className: "msg-body" }, body)
    ]);
  });
  const hasLiveStreaming = thread.some(x => x.streaming);
  if (isThreadStreaming(topicId) && !hasLiveStreaming) {
    nodes.push(el("div", { className: "msg-row assistant" }, [
      el("div", { className: "msg-avatar" }, [modelIconNode(m.icon, 20)]),
      el("div", { className: "msg-body" }, [el("div", { className: "bubble", text: "正在思考并整理卡片..." })])
    ]));
  }
  return nodes;
}

function autoSizeTextarea(ta, minH = 66, maxH = 110) {
  if (!ta) return;
  const prevScrollTop = ta.scrollTop;
  const prevH = ta.offsetHeight;
  ta.style.height = "auto";
  const nextH = Math.min(maxH, Math.max(minH, ta.scrollHeight));
  ta.style.height = nextH + "px";
  if (nextH >= maxH && prevH >= maxH) {
    ta.scrollTop = prevScrollTop;
  }
}

function renderComposer(topicId, placeholder, chips = []) {
  const ghostArea = (topicId === "today" || topicId === "briefing" || topicId === "promises") ? topicId : "custom";
  const activeGhost = getActiveGhost(ghostArea);
  const curVal = UI.composerText || "";
  const refs = UI.topicMentions[topicId] || [];
  const menuActive = !!(UI.topicMentionMenu && UI.topicMentionMenu.topicId === topicId);
  const mainScope = `main::${topicId}`;
  const mainArmed = (UI.armedMention && UI.armedMention.scope === mainScope) ? UI.armedMention : null;
  const getMainLabels = () => [
    ...(UI.topicMentions[topicId] || []).map(r => r.label),
    ...(UI.pendingQuotes[topicId] || []).map(q => q.tokenLabel || q.label)
  ].filter(Boolean);
  const mainLabels = getMainLabels();
  const hlBackdrop = el("div", { id: `main-hl-${topicId}`, className: "composer-hl-backdrop" });
  const ghostEl = buildGhostOverlayNode(`main-ghost-${topicId}`, activeGhost, !!curVal);

  const syncMainGhost = (val) => {
    const g = document.getElementById(`main-ghost-${topicId}`);
    if (g) g.style.display = val ? "none" : "flex";
    const cy = document.getElementById(`main-cycle-${topicId}`);
    if (cy) cy.style.display = val ? "none" : "inline-flex";
  };
  const reconcileMainMentions = (val) => {
    if (Array.isArray(UI.topicMentions[topicId]) && UI.topicMentions[topicId].length) {
      UI.topicMentions[topicId] = UI.topicMentions[topicId].filter(r => r && r.label && val.includes("@" + r.label));
    }
    if (Array.isArray(UI.pendingQuotes[topicId]) && UI.pendingQuotes[topicId].length) {
      UI.pendingQuotes[topicId] = UI.pendingQuotes[topicId].filter(q => q && val.includes("@" + (q.tokenLabel || q.label)));
    }
  };
  const applyMainPick = (cand) => {
    if (!cand) return;
    if (!UI.topicMentions[topicId]) UI.topicMentions[topicId] = [];
    if (!UI.topicMentions[topicId].some(r => r.kind === cand.kind && r.id === cand.id) && UI.topicMentions[topicId].length < 8) {
      UI.topicMentions[topicId].push(cand);
    }
    const taEl = document.getElementById(`main-input-${topicId}`);
    const cur = String(UI.composerText || "");
    const pos = taEl ? taEl.selectionStart : cur.length;
    const before = cur.slice(0, pos);
    const after = cur.slice(pos);
    const token = `@${cand.label}  `;
    const newBefore = /@([^\s@]{0,28})$/.test(before)
      ? before.replace(/ ?@([^\s@]{0,28})$/, (m, _, off) => (off > 0 ? "  " : "") + token)
      : (before ? `${before.trimEnd()}  ${token}` : token);
    UI.composerText = newBefore + after;
    const nextPos = newBefore.length;
    UI.topicMentionMenu = null;
    render();
    setTimeout(() => {
      const ta = document.getElementById(`main-input-${topicId}`);
      if (ta) { ta.focus(); autoSizeTextarea(ta, 66, 110); ta.setSelectionRange(nextPos, nextPos); }
    }, 15);
  };

  const inputEl = el("textarea", {
    id: `main-input-${topicId}`,
    className: "composer-input",
    rows: "3",
    placeholder: "",
    value: curVal,
    onPaste: e => handleComposerPaste(e, topicId),
    onScroll: e => {
      const bd = document.getElementById(`main-hl-${topicId}`);
      if (bd && bd.classList.contains("is-active")) {
        bd.scrollTop = e.target.scrollTop;
        bd.scrollLeft = e.target.scrollLeft;
      }
    },
    onKeyup: e => {
      const bd = document.getElementById(`main-hl-${topicId}`);
      if (bd && bd.classList.contains("is-active")) {
        bd.scrollTop = e.target.scrollTop;
        bd.scrollLeft = e.target.scrollLeft;
      }
    },
    onClick: e => {
      if (UI.armedMention && UI.armedMention.scope === mainScope) {
        UI.armedMention = null;
      }
      const bd = document.getElementById(`main-hl-${topicId}`);
      syncComposerBackdrop(e.target, bd, e.target.value, getMainLabels(), null);
    },
    onBlur: e => {
      if (UI.armedMention && UI.armedMention.scope === mainScope) {
        UI.armedMention = null;
        const bd = document.getElementById(`main-hl-${topicId}`);
        syncComposerBackdrop(e.target, bd, e.target.value, getMainLabels(), null);
      }
    },
    onCompositionstart: () => { UI.isComposing = true; },
    onCompositionend: e => {
      UI.isComposing = false;
      UI.armedMention = null;
      UI.composerText = e.target.value;
      reconcileMainMentions(e.target.value);
      autoSizeTextarea(e.target, 66, 110);
      syncMainGhost(e.target.value);
      const bd = document.getElementById(`main-hl-${topicId}`);
      syncComposerBackdrop(e.target, bd, e.target.value, getMainLabels(), null);
      const mAt = e.target.value.slice(0, e.target.selectionStart).match(/@([^\s@]{0,28})$/);
      if (mAt) { syncOpenMentionPanelQuery(topicId, mAt[1], "center"); }
    },
    onInput: e => {
      UI.armedMention = null;
      UI.composerText = e.target.value;
      reconcileMainMentions(e.target.value);
      autoSizeTextarea(e.target, 66, 110);
      syncMainGhost(e.target.value);
      const bd = document.getElementById(`main-hl-${topicId}`);
      syncComposerBackdrop(e.target, bd, e.target.value, getMainLabels(), null);
      if (UI.isComposing || e.isComposing) return;
      const beforeCursor = e.target.value.slice(0, e.target.selectionStart);
      const mAt = beforeCursor.match(/@([^\s@]{0,28})$/);
      if (mAt) { syncOpenMentionPanelQuery(topicId, mAt[1], "center"); }
      else if (UI.topicMentionMenu && UI.topicMentionMenu.topicId === topicId) { UI.topicMentionMenu = null; render(); }
    },
    onKeydown: e => {
      if (UI.topicMentionMenu && UI.topicMentionMenu.topicId === topicId && e.key === "Escape") {
        e.preventDefault();
        UI.topicMentionMenu = null;
        render();
        return;
      }
      if (e.key === "Backspace" && !UI.isComposing && !e.isComposing) {
        const handled = handleAtomicMentionBackspace(
          e,
          mainScope,
          getMainLabels(),
          `main-hl-${topicId}`,
          (nextVal) => {
            UI.composerText = nextVal;
            reconcileMainMentions(nextVal);
            syncMainGhost(nextVal);
            autoSizeTextarea(e.target, 66, 110);
          }
        );
        if (handled) return;
      } else if (UI.armedMention && UI.armedMention.scope === mainScope) {
        UI.armedMention = null;
        const bd = document.getElementById(`main-hl-${topicId}`);
        syncComposerBackdrop(e.target, bd, e.target.value, getMainLabels(), null);
      }
      if (e.key === "Tab" && !UI.composerText.trim()) {
        e.preventDefault();
        UI.composerText = activeGhost.text;
        render();
        setTimeout(() => { const ta = document.getElementById(`main-input-${topicId}`); if (ta) { ta.focus(); autoSizeTextarea(ta, 66, 110); ta.setSelectionRange(ta.value.length, ta.value.length); } }, 15);
        return;
      }
      if (e.key === "Enter" && !e.shiftKey && !UI.isComposing && !e.isComposing) {
        e.preventDefault();
        if (isThreadStreaming(topicId)) return;
        const txt = UI.composerText.trim() || activeGhost.text;
        sendTopicMessage(txt, topicId);
      }
    }
  });
  inputEl.value = curVal;
  syncComposerBackdrop(inputEl, hlBackdrop, curVal, mainLabels, mainArmed);
  requestAnimationFrame(() => {
    autoSizeTextarea(inputEl, 66, 110);
    syncComposerBackdrop(inputEl, hlBackdrop, inputEl.value, getMainLabels(), mainArmed);
  });

  return el("div", { className: "composer-wrap" }, [
    el("div", { className: "composer-inner", style: { position: "relative" } }, [
      menuActive ? renderTopicMentionMegaPanel(topicId, applyMainPick) : null,
      chips.length ? el("div", { className: "quick-chips" }, chips.map(c =>
        el("button", {
          className: "chip", text: c.label,
          onClick: () => {
            if (c.send) sendTopicMessage(c.send, topicId);
            else {
              UI.composerText = c.fill;
              render();
              setTimeout(() => { const ta = document.getElementById(`main-input-${topicId}`); if (ta) { ta.focus(); autoSizeTextarea(ta, 66, 110); ta.setSelectionRange(ta.value.length, ta.value.length); } }, 20);
            }
          }
        })
      )) : null,
      el("div", { className: "composer-box" }, [
        el("div", { className: "composer-hl-wrap" }, [ghostEl, hlBackdrop, inputEl]),
        renderPendingUploadsTray(topicId),
        el("div", { className: "composer-toolbar" }, [
          el("div", { style: { display: "flex", alignItems: "center", gap: "6px" } }, [
            el("button", {
              className: "composer-icon-btn",
              
              title: "上传本机附件（图片、文档、音频、视频），也支持直接粘贴截图",
              onClick: () => pickUploadFiles(topicId)
            }, [uiSvgNode("attach", 16)]),
            el("button", {
              className: `btn btn-xs${menuActive ? " btn-primary" : ""}`,
              text: "@ 全域引用",
              title: "打开四模块多级引用大面板（AI助理 / 四象限 / 微信群与人 / QQ群与人）",
              onClick: (e) => {
                e.stopPropagation();
                if (menuActive) UI.topicMentionMenu = null;
                else openTopicMentionPanel(topicId, "", "center");
                render();
              }
            }),
            el("button", {
              id: `main-cycle-${topicId}`,
              className: "ghost-cycle-btn",
              style: { display: curVal ? "none" : "inline-flex" },
              title: "换一条推荐问题（不输入直接回车/点发送即可提问，按 Tab 填入修改）",
              text: "↻ 换推荐",
              onClick: () => cycleGhost(ghostArea)
            }),
            el("span", { className: "composer-hint", text: "输入 @ 跨端引用 · 近14天自动碰撞" })
          ]),
          el("div", { style: { display: "flex", alignItems: "center", gap: "8px" } }, [
            ...buildModelPickerControl(topicId, "up", true),
            buildSendOrStopBtn(() => {
              const txt = UI.composerText.trim() || activeGhost.text;
              sendTopicMessage(txt, topicId);
            }, topicId)
          ])
        ])
      ])
    ])
  ]);
}

