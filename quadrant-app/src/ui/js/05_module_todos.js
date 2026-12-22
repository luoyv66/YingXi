function getQuadHeightsMap() {
  if (!UI.quadHeights) {
    try { UI.quadHeights = JSON.parse(localStorage.getItem("qw_quad_heights") || "{}") || {}; } catch (_) { UI.quadHeights = {}; }
  }
  return UI.quadHeights;
}

function saveQuadHeight(key, px) {
  const map = getQuadHeightsMap();
  if (px == null) delete map[key];
  else map[key] = Math.round(px);
  try { localStorage.setItem("qw_quad_heights", JSON.stringify(map)); } catch (_) {}
}

function makeQuadResizeHandle(boxEl, quadKey, defaultH) {
  const handle = el("div", {
    className: "quad-resize-handle",
    title: "上下拖拽调整该象限高度（双击恢复默认高度）"
  }, [el("span", { className: "quad-resize-pill" })]);

  handle.addEventListener("dblclick", (e) => {
    e.preventDefault();
    e.stopPropagation();
    saveQuadHeight(quadKey, null);
    boxEl.style.height = `${defaultH}px`;
  });

  handle.addEventListener("mousedown", (e) => {
    if (e.button !== 0) return;
    e.preventDefault();
    e.stopPropagation();
    const startY = e.clientY;
    const startH = boxEl.getBoundingClientRect().height || defaultH;
    handle.classList.add("dragging");
    document.body.style.userSelect = "none";
    document.body.style.cursor = "ns-resize";

    const onMove = (ev) => {
      const nextH = Math.max(160, Math.min(820, Math.round(startH + (ev.clientY - startY))));
      boxEl.style.height = `${nextH}px`;
    };
    const onUp = (ev) => {
      document.removeEventListener("mousemove", onMove);
      document.removeEventListener("mouseup", onUp);
      handle.classList.remove("dragging");
      document.body.style.userSelect = "";
      document.body.style.cursor = "";
      const finalH = Math.max(160, Math.min(820, Math.round(startH + (ev.clientY - startY))));
      saveQuadHeight(quadKey, finalH);
    };
    document.addEventListener("mousemove", onMove);
    document.addEventListener("mouseup", onUp);
  });

  return handle;
}

/* Column 3: Todos Module (Unified with Standard Right-Side AI Copilot!) */
function renderTodosMain() {
  const f = UI.todoFilter;
  const threadKey = "todos_copilot";
  const copilotMsgs = S.chatThreads[threadKey] || [];
  const copilotOpen = UI.topicCollabOpen.todos_copilot !== false;
  const swapped = !!(copilotOpen && UI.todosCopilotSwapped);
  const copilotModel = getSessionModelEntry(threadKey);

  const header = renderMainHeader(
    f === "quadrant" ? "四象限全景" : (f === "done" ? "最近已完成" : f),
    f === "quadrant"
      ? "左侧专注管理四象限与灵感池 · 支持拖拽底部边缘调高窗口、展开单类查看及拖拽引用到右侧副驾驶"
      : "单类别专注视图 · 完整展示全部待办与原消息，可随时返回四象限全景",
    [
      f !== "quadrant" ? el("button", {
        className: "btn btn-sm btn-soft",
        text: "← 返回四象限全景",
        onClick: () => { UI.todoFilter = "quadrant"; render(); }
      }) : null,
      copilotOpen ? el("button", {
        className: `btn btn-sm${swapped ? " btn-primary" : " btn-soft"}`,
        text: swapped ? "⇄ 切回原位" : "⇄ 主副切换",
        title: "对调四象限看板与右侧 AI 副驾驶的主副屏位置",
        onClick: () => {
          UI.todosCopilotSwapped = !UI.todosCopilotSwapped;
          try { localStorage.setItem("qw_todos_swapped", UI.todosCopilotSwapped ? "1" : "0"); } catch (_) {}
          render();
        }
      }) : null,
      el("button", {
        className: `btn btn-sm${copilotOpen ? " btn-primary" : " btn-soft"}`,
        text: `${copilotOpen ? "AI 副驾驶" : "展开副驾驶"}${copilotMsgs.length ? ` (${copilotMsgs.length})` : ""}`,
        onClick: () => { UI.topicCollabOpen.todos_copilot = !copilotOpen; render(); }
      })
    ]
  );

  const addInput = el("input", {
    className: "field-input", placeholder: "输入新待办，按回车快速添加...", value: UI.newTodoTitle,
    onCompositionstart: () => { UI.isComposing = true; }, onCompositionend: () => { UI.isComposing = false; },
    onInput: e => { UI.newTodoTitle = e.target.value; },
    onKeydown: e => { if (e.key === "Enter" && !UI.isComposing && !e.isComposing && UI.newTodoTitle.trim()) { addTodoQuick(f !== "quadrant" && f !== "done" ? f : UI.newTodoQuad, UI.newTodoTitle.trim()); UI.newTodoTitle = ""; render(); } }
  });
  addInput.value = UI.newTodoTitle;

  const quadSel = (f === "quadrant") ? el("select", {
    className: "field-input", style: { width: "145px", flexShrink: 0 },
    onChange: e => { UI.newTodoQuad = e.target.value; }
  }, QUADS.map(q => el("option", { value: q.key, text: `${q.label}`, selected: UI.newTodoQuad === q.key }))) : null;

  const body = [];
  if (f !== "done") {
    body.push(el("div", { className: "quick-add-strip" }, [
      quadSel, addInput,
      el("button", { className: "btn btn-primary", text: "＋ 添加", onClick: () => { if (!UI.newTodoTitle.trim()) return; addTodoQuick(f !== "quadrant" ? f : UI.newTodoQuad, UI.newTodoTitle.trim()); UI.newTodoTitle = ""; render(); } })
    ]));
  }

  if (f === "quadrant") {
    const qHeights = getQuadHeightsMap();
    body.push(el("div", { className: "quad-grid" }, QUADS.slice(0, 4).map(q => {
      const items = (S.lists[q.key] || []).map(it => ({ ...it, list: q.key }));
      const boxH = qHeights[q.key] || 320;
      const box = el("div", {
        className: `quad-box ${q.cls}`,
        style: { height: `${boxH}px` },
        title: "长按类别标题栏或空白处可拖拽整个类别到右侧副驾驶引用"
      }, [
        el("div", { className: "quad-head" }, [
          el("span", { style: { display: "inline-flex", alignItems: "center", gap: "7px" } }, [quadIconNode(q.key, 15), el("span", { text: q.label })]),
          el("span", { className: "quad-head-right" }, [
            el("span", { className: `pill ${q.pill}`, text: String(items.length) }),
            el("button", {
              className: "quad-expand-btn",
              text: "展开查看",
              title: `全屏展开查看「${q.label}」全部待办`,
              onClick: (e) => { e.stopPropagation(); UI.todoFilter = q.key; render(); }
            })
          ])
        ]),
        el("div", { className: "quad-body", "data-quad-key": q.key }, items.length ? items.map(it => renderTodoRow(it, { hideQuadPill: true })) : [el("div", { className: "quad-empty", text: "暂无事项" })])
      ]);
      box.appendChild(makeQuadResizeHandle(box, q.key, 320));
      return bindCardLongPressDrag(box, {
        kind: "quadrant",
        id: q.key,
        label: q.label,
        source: `四象限 · ${q.label}（${items.length} 项）`,
        text: items.slice(0, 10).map(x => x.name).join("；") || "暂无事项"
      }, { allowTextHold: true });
    })));
    const inbox = (S.lists["灵感池"] || []).map(it => ({ ...it, list: "灵感池" }));
    const inboxH = qHeights["灵感池"] || 240;
    const inboxBox = el("div", {
      className: "quad-box q5",
      style: { height: `${inboxH}px` },
      title: "长按类别标题栏或空白处可拖拽整个灵感池到右侧副驾驶引用"
    }, [
      el("div", { className: "quad-head" }, [
        el("span", { style: { display: "inline-flex", alignItems: "center", gap: "7px" } }, [quadIconNode("灵感池", 15), el("span", { text: "灵感池" })]),
        el("span", { className: "quad-head-right" }, [
          el("span", { className: "pill pill-q5", text: String(inbox.length) }),
          el("button", {
            className: "quad-expand-btn",
            text: "展开查看",
            title: "全屏展开查看「灵感池」全部记录",
            onClick: (e) => { e.stopPropagation(); UI.todoFilter = "灵感池"; render(); }
          })
        ])
      ]),
      el("div", { className: "quad-body", "data-quad-key": "灵感池" }, inbox.length ? inbox.map(it => renderTodoRow(it, { hideQuadPill: true })) : [el("div", { className: "quad-empty", text: "暂无灵感记录" })])
    ]);
    inboxBox.appendChild(makeQuadResizeHandle(inboxBox, "灵感池", 240));
    body.push(bindCardLongPressDrag(inboxBox, {
      kind: "quadrant",
      id: "灵感池",
      label: "灵感池",
      source: `四象限 · 灵感池（${inbox.length} 项）`,
      text: inbox.slice(0, 10).map(x => x.name).join("；") || "暂无灵感记录"
    }, { allowTextHold: true }));
  } else if (f === "done") {
    const done = S.doneItems || [];
    body.push(el("div", { className: "rich-card" }, [
      el("div", { className: "rich-card-body" }, done.length ? done.map(it => el("div", { className: "todo-row" }, [
        el("div", { className: "todo-check checked", text: "✓" }),
        el("div", { className: "todo-main" }, [
          el("div", { className: "todo-title", style: { textDecoration: "line-through", color: "var(--fg-muted)" }, text: it.name }),
          el("div", { className: "todo-tags" }, [el("span", { className: "pill pill-due", text: it.list || "" }), it.doneAt ? el("span", { className: "pill pill-green", text: `完成于 ${String(it.doneAt).slice(0, 10)}` }) : null])
        ]),
        el("button", { className: "btn btn-xs", text: "恢复", onClick: () => post("todoAction", { cmd: "reopen", args: [it.id], toast: "已恢复待办", reloadDone: true }) })
      ])) : [el("div", { className: "quad-empty", text: "暂无已完成记录" })])
    ]));
  } else {
    const qMeta = QUAD_MAP[f] || { key: f, label: f, cls: "q1", pill: "pill-q1" };
    const items = (S.lists[f] || []).map(it => ({ ...it, list: f }));
    const expandedCard = el("div", { className: `quad-box ${qMeta.cls} quad-box-expanded` }, [
      el("div", { className: "quad-head" }, [
        el("span", { style: { display: "inline-flex", alignItems: "center", gap: "7px" } }, [quadIconNode(qMeta.key, 15), el("span", { text: qMeta.label })]),
        el("span", { className: "quad-head-right" }, [
          el("span", { className: `pill ${qMeta.pill}`, text: String(items.length) }),
          el("button", {
            className: "quad-expand-btn active",
            text: "收起视图",
            title: "收起单类别视图，返回四象限全景",
            onClick: (e) => { e.stopPropagation(); UI.todoFilter = "quadrant"; render(); }
          })
        ])
      ]),
      el("div", { className: "quad-body-expanded" }, items.length ? items.map(it => renderTodoRow(it, { hideQuadPill: true })) : [el("div", { className: "quad-empty", text: "该象限暂无待办" })])
    ]);
    body.push(expandedCard);
  }

  const todosBoardCol = el("div", {
    className: `todos-main-col${swapped ? " is-side" : ""}`,
    style: swapped ? { width: `${UI.rightPanelWidth}px` } : {}
  }, [
    el("div", { className: "workspace-scroll" }, body)
  ]);

  if (!copilotOpen) {
    return el("section", { className: "main-pane" }, [header, todosBoardCol]);
  }

  const rightCopilot = el("aside", {
    className: `collab-rail${swapped ? " is-main" : ""}`,
    style: swapped ? {} : { width: `${UI.rightPanelWidth}px` }
  }, [
    el("div", { className: "brf-archive-head" }, [
      el("div", { style: { display: "flex", alignItems: "center", gap: "7px", fontSize: "13px", fontWeight: "700" } }, [
        modelIconNode(copilotModel.icon, 16),
        el("span", { text: "四象限 AI 副驾驶" })
      ]),
      el("div", { style: { display: "flex", gap: "5px", alignItems: "center" } }, [
        el("button", {
          className: "btn btn-xs btn-soft",
          text: "存 Obsidian",
          title: "将最新一条副驾驶规划沉淀到 Obsidian 知识库",
          onClick: () => {
            const lastAi = [...copilotMsgs].reverse().find(x => x.role === "assistant" && x.text);
            if (!lastAi) { showToast("请先让四象限副驾驶生成规划后再沉淀"); return; }
            post("saveNoteToObsidian", { chatName: "四象限副驾驶复盘", content: lastAi.text, source: "四象限副驾驶", kind: "topic" });
          }
        }),
        el("button", { className: "btn btn-xs", text: "收起 ✕", onClick: () => { UI.topicCollabOpen.todos_copilot = false; render(); } })
      ])
    ]),
    ...renderTopicCollabBody(
      threadKey,
      "输入 @ 引用任意待办、整象限或微信/QQ群聊（自动溯源原对话±15条），让副驾驶排优先级、拆解任务或周复盘…",
      "四象限专属 AI 副驾驶",
      "点左侧任意待办上的「讨论」或输入 @ 跨端引用，AI 会自动拉取原始微信/QQ聊天背景，协助排优先级、拆微步骤或一键建/移待办。",
      [
        { label: "四象限排优先级", fill: "帮我审视当前四象限全部待办，找出优先级放错的条目并排好今天最先做的 3 件事" },
        { label: "拆解复杂任务", fill: "帮我把当前最棘手的一项待办拆解成今天能落地的 3 个微步骤" },
        { label: "本周复盘与清灵感池", fill: "帮我做一次周复盘，并盘点灵感池里哪些值得转为正式待办" },
        { label: "扫双端承诺", send: "扫承诺" }
      ]
    )
  ]);

  return el("section", { className: "main-pane" }, [
    header,
    el("div", { className: "brf-split-layout" }, swapped
      ? [rightCopilot, makeRightPanelResizer(".todos-main-col.is-side"), todosBoardCol]
      : [todosBoardCol, makeRightPanelResizer(".collab-rail"), rightCopilot]
    )
  ]);
}

function sendCopilotMessage(chatName, scene, userText) {
  const threadKey = "copilot::" + chatName;
  if (!chatName || isThreadStreaming(threadKey)) return;
  if (!S.chatThreads[threadKey]) S.chatThreads[threadKey] = [];
  const labelMap = {
    review: "帮我做一次讨论复盘（我的问题、对方方向与方法论）",
    client: "帮我分析对方真实意图，并给出 2 版高情商回复草稿",
    promises: "提取这段对话里的待办与承诺线索",
    list_attachments: "扫描本会话的本地文件、视频与图片（按需授权读取）"
  };
  const displayTxt = (userText && userText.trim()) || labelMap[scene] || "请分析这段对话";
  const refNames = (UI.copilotMentionsMap[threadKey] || []).map(x => x.name).filter(Boolean);
  const globalRefs = (UI.topicMentions[threadKey] || []).filter(r => r && r.label && displayTxt.includes("@" + r.label));
  const quotes = (UI.pendingQuotes[threadKey] || []).filter(q => q && displayTxt.includes("@" + (q.tokenLabel || q.label)));
  const useFull = !!UI.copilotFullScan && (scene === "free" || scene === "review" || scene === "client");
  let payloadMsg = (scene === "free" && refNames.length)
    ? `[[REF:${refNames.join("|")}]] ${displayTxt}`
    : displayTxt;
  if (globalRefs.length) {
    payloadMsg = `[[TOPIC_REFS:${JSON.stringify(globalRefs)}]] ${payloadMsg}`;
  }
  if (quotes.length) {
    payloadMsg = `[[QUOTES:${JSON.stringify(quotes)}]] ${payloadMsg}`;
  }
  if (useFull) {
    payloadMsg = `[[FULLSCAN]] ${payloadMsg}`;
  }
  let shownMsg = (scene === "free" && refNames.length && !refNames.some(n => displayTxt.includes("@" + n)))
    ? `${refNames.map(n => "@" + n).join(" ")} ${displayTxt}`
    : displayTxt;
  if (useFull) {
    shownMsg = `[全库深扫] ${shownMsg}`;
  }
  const nowStr = new Date().toTimeString().slice(0, 5);
  const authAtts = (UI.authorizedAttachments[chatName] || []).slice();
  const upFiles = (UI.pendingUploads[threadKey] || []).slice();
  if (upFiles.length) shownMsg += `\n附带 ${upFiles.length} 个文件：${upFiles.map(f => f.name).join("、")}`;
  S.chatThreads[threadKey].push({ id: "cu_" + Date.now(), role: "user", text: shownMsg, scene: scene || "free", time: nowStr, cards: [] });
  S.isChatThinking = true;
  UI.copilotDrafts[threadKey] = "";
  UI.copilotMentionsMap[threadKey] = [];
  UI.topicMentions[threadKey] = [];
  UI.mentionMenu = null;
  if (UI.topicMentionMenu && UI.topicMentionMenu.topicId === threadKey) UI.topicMentionMenu = null;
  UI.pendingUploads[threadKey] = [];
  UI.pendingQuotes[threadKey] = [];
  UI.armedMention = null;
  UI.copilotOpen = true;
  const history = S.chatThreads[threadKey].slice(-8).map(m => ({ role: m.role, text: m.text }));
  const chosen = getSessionModelEntry(threadKey);
  persistThreads();
  const reqPayload = {
    reqId: "creq_" + Date.now(),
    channel: threadKey,
    message: payloadMsg,
    chatName,
    scene: scene || "free",
    engine: chosen.engine,
    model: chosen.model,
    history,
    authorizedAttachments: authAtts,
    uploadedFiles: upFiles
  };
  if (scene === "promises" || scene === "list_attachments") {
    S.activeStreamMeta = { threadKey, msgId: "", reqId: reqPayload.reqId, aborted: false };
    post("chatSend", reqPayload);
    render();
    setTimeout(scrollActiveChatToBottom, 40);
  } else {
    runStreamingChat(threadKey, reqPayload, () => {
      post("chatSend", reqPayload);
      render();
      setTimeout(scrollActiveChatToBottom, 40);
    });
  }
}

