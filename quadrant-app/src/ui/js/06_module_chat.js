/* Column 3: WeChat / QQ Main */
function profileCacheKey(chatName, memberName = "") {
  return memberName ? `${chatName}::${memberName}` : chatName;
}
const _footprintFetching = new Set();
async function ensurePersonFootprintLoaded(targetName, platform = "all", accountId = "", force = false) {
  const name = String(targetName || "").trim();
  if (!name) return;
  if (!S.personFootprints) S.personFootprints = {};
  const fpKey = `${platform}::${name}`;
  const prev = S.personFootprints[fpKey];
  if (!force && prev && (Date.now() - (prev._fetchedAt || 0) < 90000)) return;
  if (_footprintFetching.has(fpKey)) return;
  _footprintFetching.add(fpKey);
  try {
    const r = await fetch(`${STREAM_API_BASE}/identities/footprint`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ targetName: name, platform, accountId })
    });
    const d = await r.json();
    if (d && d.ok) {
      d._fetchedAt = Date.now();
      S.personFootprints[fpKey] = d;
      if (!UI.isComposing && !(typeof isFocusedReadingActive === "function" && isFocusedReadingActive())) {
        render();
      }
    }
  } catch (_) {}
  finally { _footprintFetching.delete(fpKey); }
}

function triggerCrossPersonSynthesis(opts = {}) {
  const canonicalName = String(opts.canonicalName || "").trim();
  if (!canonicalName) return;
  const plat = opts.platform || "all";
  const m = getSessionModelEntry(opts.modelSlot || "profile::" + canonicalName);
  const taskObj = {
    kind: "cross_person_synthesis",
    canonicalName,
    identityGroupId: opts.groupId || "",
    platform: plat,
    chatName: opts.chatName || "",
    memberName: opts.memberName || canonicalName,
    username: opts.username || "",
    force: true,
    respectThresholds: false,
    engine: m.engine || "",
    model: m.model || ""
  };
  showToast(`已排入「${canonicalName}」跨群综合剖析任务，完成后自动刷新综合画像`);
  fetch(`${STREAM_API_BASE}/tasks/enqueue`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ source: "manual", tasks: [taskObj] })
  }).then(r => r.json()).then(d => {
    if (d && !d.addedCount) showToast(`「${canonicalName}」跨群综合剖析已在后台队列中运行`);
    if (typeof pollTaskCenterState === "function") pollTaskCenterState(true);
    if (opts.switchToQueue) {
      UI.module = "tasks";
      UI.tasksTab = "queue";
    }
    render();
  }).catch(err => showToast("推入跨群综合剖析失败：" + (err && err.message ? err.message : err)));
}

async function openVaultNotePreviewModal(relPath, title = "") {
  if (!relPath) return;
  try {
    const r = await fetch(`${STREAM_API_BASE}/vault/note?path=${encodeURIComponent(relPath)}`);
    const d = await r.json();
    if (d && d.ok && typeof openFloatingArtifactModal === "function") {
      openFloatingArtifactModal({
        title: title || d.title || relPath.split("/").pop(),
        kind: "markdown",
        content: d.content || "",
        absPath: d.absPath || ""
      }, d.absPath || "");
      return;
    }
  } catch (_) {}
  const vn = (S.local && S.local.vaultName) || "应汐记忆库";
  post("openUrl", { url: `obsidian://open?vault=${encodeURIComponent(vn)}&file=${encodeURIComponent(relPath)}` });
}
function loadPersonProfile(chatName, memberName = "") {
  if (!chatName) return;
  const pk = profileCacheKey(chatName, memberName);
  S.profileLoadingKey = pk;
  post("chatSend", {
    reqId: "prof_get_" + Date.now(),
    channel: "profile::" + pk,
    chatName,
    scene: "profile_get",
    engine: "",
    model: "",
    message: JSON.stringify({ memberName: memberName || "" }),
    history: []
  });
}
function updatePersonProfileAI(chatName, force = false, memberName = "") {
  if (!chatName) return;
  const pk = profileCacheKey(chatName, memberName);
  if (S.profileUpdatingMap[pk]) return;
  const dispTitle = memberName || String(chatName).replace(/^\[QQ\]\s*/, "");
  S.profileUpdatingMap[pk] = { title: dispTitle, startedAt: Date.now() };
  const m = getSessionModelEntry("profile::" + pk);
  const sess = (S.wxSessions || []).find(s => s.title === chatName || s.name === chatName || s.username === chatName);
  const isGrp = (sess && sess.chat_type === "group") || (!memberName && S.personProfiles[pk] && S.personProfiles[pk].kind === "group");
  const kind = memberName ? "member_profile" : (isGrp ? "group_profile" : "private_profile");
  showToast(`已推入后台任务队列：「${dispTitle}」，可在顶栏「任务进度」实时查看或切到任意页面`);
  render();
  fetch("http://127.0.0.1:18791/tasks/enqueue", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      source: "manual",
      tasks: [{
        kind,
        username: (sess && sess.username) || "",
        chatName,
        memberName: memberName || "",
        force: !!force,
        respectThresholds: false,
        engine: m.engine || "",
        model: m.model || ""
      }]
    })
  }).then(r => r.json()).then(res => {
    if (res && res.ok) {
      pollTaskCenterState(true);
    } else {
      throw new Error((res && res.error) || "enqueue failed");
    }
  }).catch(() => {
    post("chatSend", {
      reqId: "prof_upd_" + Date.now(),
      channel: "profile::" + pk,
      chatName,
      scene: "profile_update",
      engine: m.engine,
      model: m.model,
      message: JSON.stringify({ force: !!force, memberName: memberName || "" }),
      history: []
    });
  });
}
function savePersonProfileDraft(chatName, memberName = "") {
  if (!chatName || !UI.profileDraft) return;
  const d = UI.profileDraft;
  const tagsArr = String(d.tagsStr || "").split(/[,，、\s]+/).map(x => x.trim()).filter(Boolean);
  const aliasesArr = String(d.aliasesStr || "").split(/[,，、\s]+/).map(x => x.trim()).filter(Boolean);
  post("chatSend", {
    reqId: "prof_save_" + Date.now(),
    channel: "profile::" + profileCacheKey(chatName, memberName),
    chatName,
    scene: "profile_save",
    engine: "",
    model: "",
    message: JSON.stringify({
      memberName: memberName || "",
      props: {
        aliases: aliasesArr,
        wechat_remark: d.wechat_remark || "",
        gender: d.gender || "",
        age: d.age || "",
        city: d.city || "",
        phone: d.phone || "",
        company: d.company || "",
        role: d.role || "",
        source: d.source || "",
        friction_stage: d.friction_stage || "仅认识",
        tags: tagsArr,
        status: d.status || "自然保留",
        last_contact: d.last_contact || "",
        next_step: d.next_step || ""
      },
      evaluation: {
        summary: d.eval_summary || "",
        personality: d.eval_personality || "",
        desires: d.eval_desires || "",
        likes: d.eval_likes || "",
        dislikes: d.eval_dislikes || "",
        prediction: d.eval_prediction || "",
        verification: d.eval_verification || "",
        friction_hook: d.eval_friction_hook || ""
      }
    }),
    history: []
  });
  UI.editingProfileChat = "";
  UI.profileDraft = null;
}
function renderPersonProfilePanel(selected, cleanSelected, isGroup) {
  const activeMember = isGroup ? (UI.selectedProfileMember || "") : "";
  const cacheKey = profileCacheKey(selected, activeMember);
  const prof = S.personProfiles[cacheKey];
  const isThisUpdating = !!S.profileUpdatingMap[cacheKey];
  const runningEntries = Object.values(S.profileUpdatingMap);
  if (!prof && S.profileLoadingKey !== cacheKey) {
    setTimeout(() => loadPersonProfile(selected, activeMember), 0);
  }
  if (!prof) {
    return el("div", { className: "profile-scroll" }, [
      el("div", { className: "quad-empty", style: { marginTop: "36px" }, text: isGroup ? "正在读取群聊档案与成员列表..." : "正在读取 Obsidian 关系库人物档案..." })
    ]);
  }
  const p = prof.props || {};
  const ev = prof.evaluation || {};
  const ge = prof.groupEval || {};
  const meta = prof.syncMeta || {};
  const kind = prof.profileKind || (isGroup ? "group" : "person");
  const members = Array.isArray(prof.members) ? prof.members : [];
  const isEditing = UI.editingProfileChat === cacheKey && UI.profileDraft;
  const vaultName = (S.cfg && S.cfg.vaultName) || "应汐记忆库";

  const nodes = [];

  // 群聊模式专属：顶部全量成员检索 + 精准分流栏（支持百人/千人群任意成员独立剖析）
  if (isGroup) {
    const buildMemberChips = (kwRaw) => {
      const kw = String(kwRaw || "").trim().toLowerCase();
      const chips = [];
      if (!kw) {
        chips.push(el("button", {
          className: `member-chip${!activeMember ? " active" : ""}`,
          onClick: () => {
            UI.selectedProfileMember = "";
            UI.editingProfileChat = "";
            loadPersonProfile(selected, "");
            render();
          }
        }, [el("span", { text: "本群总览" })]));
      }
      let list = kw
        ? members.filter(mb => String(mb.name || "").toLowerCase().includes(kw))
        : members.slice();
      const totalMatched = list.length;
      const limitN = kw ? 80 : (UI.showAllMembers ? 300 : 36);
      let shown = list.slice(0, limitN);
      // If user clicked a low-activity member from chat who isn't in top 36, pin them right at front
      if (!kw && activeMember && !shown.some(x => x.name === activeMember)) {
        const hit = members.find(x => x.name === activeMember) || { name: activeMember, count: meta.totalMsgs || 1, hasCard: !!prof.exists };
        shown = [hit, ...shown];
      }
      shown.forEach(mb => {
        chips.push(el("button", {
          className: `member-chip${activeMember === mb.name ? " active" : ""}`,
          title: `只提取「${mb.name}」的 ${mb.count} 条发言生成独立个人档案`,
          onClick: () => {
            UI.selectedProfileMember = mb.name;
            UI.editingProfileChat = "";
            loadPersonProfile(selected, mb.name);
            render();
          }
        }, [
          mb.hasCard ? el("span", { className: "member-chip-dot", title: "已有 Obsidian 个人档案" }) : null,
          el("span", { style: { overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }, text: mb.name }),
          el("span", { className: "member-chip-cnt", text: String(mb.count) })
        ]));
      });
      if (!kw && totalMatched > limitN) {
        chips.push(el("button", {
          className: "member-chip",
          style: { borderStyle: "dashed", color: "var(--accent)" },
          text: `展开更多（共 ${totalMatched} 位）`,
          onClick: () => { UI.showAllMembers = true; render(); }
        }));
      } else if (!kw && UI.showAllMembers && totalMatched > 36) {
        chips.push(el("button", {
          className: "member-chip",
          style: { borderStyle: "dashed", color: "var(--fg-muted)" },
          text: "收起列表",
          onClick: () => { UI.showAllMembers = false; render(); }
        }));
      }
      if (kw && !shown.length) {
        chips.push(el("span", { style: { fontSize: "12px", color: "var(--fg-muted)", padding: "4px 2px" }, text: `未找到包含「${kwRaw.trim()}」的发言成员` }));
      }
      return chips;
    };

    const searchInput = el("input", {
      id: "member-search-input",
      className: "member-search-input",
      type: "text",
      placeholder: `搜索全群 ${members.length} 位成员（输入姓名/昵称定位剖析，也可直接点聊天头像）`,
      value: UI.memberSearch || "",
      onInput: e => {
        UI.memberSearch = e.target.value;
        const bar = document.getElementById("member-chip-bar");
        if (bar) {
          bar.innerHTML = "";
          buildMemberChips(UI.memberSearch).forEach(n => bar.appendChild(n));
        }
        const clr = document.getElementById("member-search-clear");
        if (clr) clr.style.display = UI.memberSearch ? "block" : "none";
      }
    });
    searchInput.value = UI.memberSearch || "";

    nodes.push(el("div", { className: "member-switcher" }, [
      el("div", { style: { fontSize: "11px", fontWeight: "700", color: "var(--fg-muted)", display: "flex", justifyContent: "space-between" } }, [
        el("span", { text: "群聊精准分流（支持搜索全群任意成员或点聊天头像）" }),
        el("span", { text: `共 ${members.length} 位发言成员` })
      ]),
      el("div", { className: "member-search-row" }, [
        searchInput,
        el("button", {
          id: "member-search-clear",
          className: "member-search-clear",
          style: { display: UI.memberSearch ? "block" : "none" },
          text: "×",
          title: "清空搜索",
          onClick: () => {
            UI.memberSearch = "";
            const inp = document.getElementById("member-search-input");
            if (inp) { inp.value = ""; inp.focus(); }
            const bar = document.getElementById("member-chip-bar");
            if (bar) {
              bar.innerHTML = "";
              buildMemberChips("").forEach(n => bar.appendChild(n));
            }
            const clr = document.getElementById("member-search-clear");
            if (clr) clr.style.display = "none";
          }
        })
      ]),
      el("div", { id: "member-chip-bar", className: "member-chip-bar" }, buildMemberChips(UI.memberSearch))
    ]));
  }

  const heroMemberObj = activeMember ? members.find(x => x.name === activeMember) : null;
  const heroExplicitAv = (heroMemberObj && heroMemberObj.avatar) || "";
  nodes.push(el("div", { className: "profile-hero" }, [
    el("div", { className: "profile-hero-top" }, [
      makeWxAvatar(activeMember || cleanSelected, kind === "group", false, kind === "group" ? (resolveAvatarUsername(selected) || "") : "", 0, heroExplicitAv),
      el("div", { style: { minWidth: 0, flex: 1 } }, [
        el("div", { className: "profile-hero-name", text: prof.title || activeMember || cleanSelected }),
        el("div", { className: "profile-badges" }, [
          el("span", { className: "profile-badge", text: kind === "group" ? "群聊生态档案" : (kind === "member" ? `群成员 · ${p.friction_stage || "仅认识"}` : (p.friction_stage || "仅认识")) }),
          el("span", { className: "profile-badge status", text: p.status || (kind === "group" ? "常关注" : "自然保留") }),
          p.last_contact ? el("span", { className: "profile-badge muted", text: `最近 ${p.last_contact}` }) : null
        ])
      ]),
      el("button", {
        className: "btn btn-xs btn-soft",
        style: { flexShrink: 0, alignSelf: "flex-start", padding: "5px 10px", fontSize: "12px", fontWeight: "600" },
        title: "弹窗查看完整多维属性面板",
        text: "属性面板",
        onClick: () => {
          UI.profilePropsModal = {
            title: prof.title || activeMember || cleanSelected,
            kind,
            props: p,
            relPath: prof.relPath || "",
            exists: !!prof.exists,
            vaultName,
            cacheKey,
            ev
          };
          render();
        }
      })
    ]),
    (p.tags && p.tags.length) ? el("div", { className: "profile-tags-wrap" }, p.tags.map(t => el("span", { className: "profile-tag", text: `#${t}` }))) : null,
    el("div", { className: "profile-sync-bar" }, [
      el("div", { style: { display: "flex", alignItems: "center", justifyContent: "space-between", gap: "8px", flexWrap: "wrap" } }, [
        el("div", { text: meta.hint || "基于聊天上下文增量提炼洞察" }),
        el("div", { style: { display: "inline-flex", alignItems: "center", gap: "4px" } }, [
          el("span", { style: { fontSize: "11px", color: "var(--fg-muted)" }, text: "剖析模型:" }),
          ...buildModelPickerControl("profile::" + cacheKey, "down", true)
        ])
      ]),
      el("div", { style: { display: "flex", gap: "6px", flexWrap: "wrap" } }, [
        (!prof.exists || meta.newMsgs > 0) ? el("button", {
          className: "btn btn-xs btn-primary",
          disabled: isThisUpdating,
          text: isThisUpdating
            ? "后台剖析中（可切其他页）..."
            : (prof.exists
              ? (kind === "group" ? `增量更新 (+${meta.newMsgs}条)` : `增量更新 (+${meta.newMsgs}条)`)
              : (kind === "group" ? "全盘剖析本群" : `全盘剖析「${(activeMember || cleanSelected).slice(0, 6)}」`)),
          title: prof.exists ? "仅读取上次更新后的新增聊天，快速省额度" : "通读全部历史聊天记录生成深度档案",
          onClick: () => updatePersonProfileAI(selected, false, activeMember)
        }) : null,
        prof.exists ? el("button", {
          className: `btn btn-xs${meta.newMsgs > 0 ? " btn-soft" : " btn-primary"}`,
          disabled: isThisUpdating,
          text: (isThisUpdating && meta.newMsgs <= 0) ? "后台全库分段剖析中..." : "全库重扫（自动分段）",
          title: "跳过 300 条快刷缓存，直连原库通读全部历史记录，自动本地去噪并分段归并（上限约 60 万 Tokens，分段缓存防重复扣费）",
          onClick: () => updatePersonProfileAI(selected, true, activeMember)
        }) : null,
        prof.exists ? el("button", {
          className: "btn btn-xs",
          text: "Obsidian",
          onClick: () => post("openUrl", { url: `obsidian://open?vault=${encodeURIComponent(vaultName)}&file=${encodeURIComponent(prof.relPath)}` })
        }) : null,
        kind !== "group" ? el("button", {
          className: "btn btn-xs",
          text: isEditing ? "取消" : "修正",
          onClick: () => {
            if (isEditing) {
              UI.editingProfileChat = "";
              UI.profileDraft = null;
            } else {
              UI.editingProfileChat = cacheKey;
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
            }
            render();
          }
        }) : null
      ]),
      (!isThisUpdating && runningEntries.length > 0) ? el("div", {
        style: { fontSize: "11px", color: "var(--accent)", fontWeight: "600", lineHeight: "1.5" },
        text: `后台另有 ${runningEntries.length} 项剖析进行中：${runningEntries.slice(0, 3).map(x => x.title).join("、")}${runningEntries.length > 3 ? ` 等 ${runningEntries.length} 项` : ""}`
      }) : null
    ])
  ]));

  // 非群聊总览模式：展示「跨群 / 跨账号综合足迹与深度剖析」入口
  if (kind !== "group") {
    const targetPersonName = activeMember || cleanSelected;
    const curPlatForFp = (/^\[QQ\]/i.test(String(selected || "")) || String(resolveAvatarUsername(selected) || "").startsWith("qq_")) ? "qq" : "wechat";
    const fpKey = `${curPlatForFp}::${targetPersonName}`;
    const fpObj = (S.personFootprints && S.personFootprints[fpKey]) || null;
    if (!fpObj) {
      setTimeout(() => ensurePersonFootprintLoaded(targetPersonName, curPlatForFp, resolveAvatarUsername(selected) || ""), 20);
    }
    const crossSyn = (prof.crossSynthesis && Object.keys(prof.crossSynthesis).length)
      ? prof.crossSynthesis
      : ((fpObj && fpObj.crossSynthesis && Object.keys(fpObj.crossSynthesis).length) ? fpObj.crossSynthesis : null);
    const hasMultiScene = !!(fpObj && (fpObj.sceneCount >= 2 || fpObj.linkedGroupId || fpObj.otherPlatformHint));
    const isCrossRunning = ((S.taskCenter && S.taskCenter.running) || []).some(t => t && t.kind === "cross_person_synthesis" && (t.canonicalName === (fpObj ? fpObj.canonicalName : targetPersonName) || t.canonicalName === targetPersonName));

    if (hasMultiScene || crossSyn) {
      const scenesList = (fpObj && Array.isArray(fpObj.scenes)) ? fpObj.scenes : [];
      const fpCanonical = (fpObj && fpObj.canonicalName) || targetPersonName;
      nodes.push(el("div", {
        className: "profile-section",
        style: { borderColor: "rgba(37,99,235,0.22)", background: "rgba(37,99,235,0.03)" }
      }, [
        el("div", { className: "profile-sec-head", style: { flexWrap: "wrap", gap: "6px" } }, [
          el("span", {
            text: fpObj
              ? `跨群足迹 · ${fpObj.sceneCount} 处场域（${fpObj.totalMsgs} 条）${fpObj.linkedGroupId ? " · 已绑定多账号" : ""}`
              : "跨群综合画像"
          }),
          el("div", { style: { display: "flex", gap: "5px", flexWrap: "wrap" } }, [
            el("button", {
              className: "btn btn-xs btn-primary",
              disabled: isCrossRunning,
              text: isCrossRunning ? "跨群综合剖析中..." : (crossSyn ? "重算跨群综合画像" : "跨群综合深度剖析"),
              title: "横向汇总此人在全部群聊、私聊及手动关联账号中的上下文发言，对比核心底色与分群角色差异",
              onClick: () => triggerCrossPersonSynthesis({
                canonicalName: fpCanonical,
                groupId: (fpObj && fpObj.linkedGroupId) || "",
                platform: curPlatForFp,
                chatName: selected,
                memberName: activeMember || cleanSelected,
                modelSlot: "profile::" + cacheKey
              })
            }),
            el("button", {
              className: "btn btn-xs btn-soft",
              text: "跨账号关联",
              title: "若此人还有其他 QQ/微信小号或不同昵称，点此绑定后即可一并纳入综合剖析",
              onClick: () => {
                UI.module = "settings";
                UI.settingsTab = "identities";
                UI.idSearchQuery = targetPersonName;
                UI.idLinkDraftName = fpCanonical;
                if (typeof ensureIdentityLinksLoaded === "function") ensureIdentityLinksLoaded(true);
                if (typeof loadCrossScenePeople === "function") loadCrossScenePeople(targetPersonName, "all");
                if (typeof loadLinkableAccounts === "function") loadLinkableAccounts(targetPersonName, "all");
                render();
              }
            })
          ])
        ]),
        scenesList.length ? el("div", { style: { display: "flex", flexWrap: "wrap", gap: "5px", marginTop: "4px" } }, scenesList.slice(0, 8).map(sc =>
          el("button", {
            className: "btn btn-xs btn-soft",
            style: { fontSize: "11px", padding: "2px 7px" },
            title: `点击跳转到「${sc.cleanTitle}」查看记录`,
            text: `${sc.platform === "qq" ? "QQ" : "微信"}${sc.chatType === "group" ? "群" : "私聊"}·${sc.cleanTitle} (${sc.msgs})`,
            onClick: () => jumpToSourceChat(sc.chatName)
          })
        )) : null,
        (fpObj && fpObj.otherPlatformHint && !fpObj.linkedGroupId) ? el("div", {
          style: { fontSize: "11.5px", color: "var(--accent)", marginTop: "5px" },
          text: `检测到另一平台也存在同名「${targetPersonName}」，点右上角「跨账号关联」绑定后可双端联合剖析。`
        }) : null
      ]));

      if (crossSyn) {
        nodes.push(el("div", { className: "profile-section" }, [
          el("div", { className: "profile-sec-head" }, [
            el("span", { text: "跨群综合画像（多场域交叉研判）" }),
            crossSyn.updated_at ? el("span", { style: { fontSize: "11px", color: "var(--fg-muted)" }, text: crossSyn.updated_at }) : null
          ]),
          crossSyn.scene_summary ? el("div", { style: { fontSize: "11.5px", color: "var(--fg-muted)", marginBottom: "6px" }, text: crossSyn.scene_summary }) : null,
          crossSyn.core_identity ? el("div", { className: "profile-eval-item" }, [
            el("div", { className: "profile-eval-label", text: "跨场域核心底色" }),
            el("div", { className: "insight-body", text: crossSyn.core_identity })
          ]) : null,
          crossSyn.scene_masks ? el("div", { className: "profile-eval-item" }, [
            el("div", { className: "profile-eval-label", text: "分群 / 私聊表现反差" }),
            el("div", { className: "insight-body", text: crossSyn.scene_masks })
          ]) : null,
          crossSyn.resource_network ? el("div", { className: "profile-eval-item" }, [
            el("div", { className: "profile-eval-label", text: "隐性资源网与真实诉求" }),
            el("div", { className: "insight-body", text: crossSyn.resource_network })
          ]) : null,
          crossSyn.unified_strategy ? el("div", { className: "profile-eval-item" }, [
            el("div", { className: "profile-eval-label", text: "统一交往与链接策略" }),
            el("div", { className: "insight-body", text: crossSyn.unified_strategy })
          ]) : null
        ]));
      }
    }
  }

  // 群聊生态总览视图（绝不把全群混为一个人）
  if (kind === "group") {
    const hasGroup = ge.summary || ge.positioning || ge.topics || ge.key_people || ge.strategy || ge.rules_risk;
    if (!hasGroup) {
      nodes.push(el("div", { className: "insight-card", style: { textAlign: "center", padding: "18px 14px", color: "var(--fg-muted)" } }, [
        el("div", { style: { fontSize: "13px", fontWeight: "700", color: "var(--fg)", marginBottom: "5px" }, text: "群聊档案已与个人档案自动分流" }),
        el("div", { style: { fontSize: "12px", lineHeight: "1.6" }, text: "点「剖析本群生态」会分析群定位、风向与核心人物格局（归档至 02_专题库/群聊档案/）；点上方任意群成员标签或直接点聊天里的成员头像，则只提取该成员本人的发言生成独立个人档案（归档至 01_关系库/人物/）。" })
      ]));
    } else {
      if (ge.summary || p.next_step) {
        nodes.push(el("div", { className: "profile-section" }, [
          el("div", { className: "profile-sec-head" }, [el("span", { text: "群生态总评" })]),
          ge.summary ? el("div", { className: "profile-eval-quote", text: ge.summary }) : null,
          p.next_step ? el("div", { style: { fontSize: "12px", padding: "6px 9px", borderRadius: "8px", background: "rgba(16,185,129,0.09)", color: "#047857", fontWeight: "600", lineHeight: "1.5" }, text: `行动建议：${p.next_step}` }) : null
        ]));
      }
      if (ge.positioning) nodes.push(el("div", { className: "insight-card" }, [el("div", { className: "insight-title", text: "群定位与信息价值" }), el("div", { className: "insight-body", text: ge.positioning })]));
      if (ge.topics) nodes.push(el("div", { className: "insight-card" }, [el("div", { className: "insight-title", text: "近期核心话题与风向" }), el("div", { className: "insight-body", text: ge.topics })]));
      if (ge.key_people) nodes.push(el("div", { className: "insight-card predict" }, [el("div", { className: "insight-title", style: { color: "#7c3aed" }, text: "群内核心人物格局" }), el("div", { className: "insight-body", text: ge.key_people })]));
      if (ge.strategy) nodes.push(el("div", { className: "insight-card like" }, [el("div", { className: "insight-title", style: { color: "#059669" }, text: "我的参与与链接策略" }), el("div", { className: "insight-body", text: ge.strategy })]));
      if (ge.rules_risk) nodes.push(el("div", { className: "insight-card dislike" }, [el("div", { className: "insight-title", style: { color: "#dc2626" }, text: "群氛围与禁忌雷区" }), el("div", { className: "insight-body", text: ge.rules_risk })]));
    }
    const tlList = prof.timeline || [];
    if (tlList.length) {
      nodes.push(el("div", { className: "profile-section" }, [
        el("div", { className: "profile-sec-head" }, [el("span", { text: "群动态时间线" })]),
        ...tlList.map(line => el("div", { style: { fontSize: "11.5px", lineHeight: "1.55", color: "var(--fg-muted)" }, text: `• ${line}` }))
      ]));
    }
    return el("div", { className: "profile-scroll" }, nodes);
  }

  if (!isEditing) {
    const hasInsights = ev.summary || ev.personality || ev.desires || ev.likes || ev.dislikes || ev.prediction || ev.verification;
    if (!hasInsights) {
      nodes.push(el("div", { className: "insight-card", style: { textAlign: "center", padding: "18px 14px", color: "var(--fg-muted)" } }, [
        el("div", { style: { fontSize: "13px", fontWeight: "700", color: "var(--fg)", marginBottom: "5px" }, text: "尚未从聊天记录提炼识人画像" }),
        el("div", { style: { fontSize: "12px", lineHeight: "1.6" }, text: "点击上方「从聊天深度剖析」，AI 会结合你们的真实对话，自动推演他的行事风格、核心所求、喜欢/讨厌什么、行为反应预测与沟通策略，并自动沉淀到 Obsidian 关系库。" })
      ]));
    } else {
      // 1. 核心研判 + 沟通建议
      if (ev.summary || p.next_step) {
        nodes.push(el("div", { className: "profile-section" }, [
          el("div", { className: "profile-sec-head" }, [el("span", { text: "核心研判" })]),
          ev.summary ? el("div", { className: "profile-eval-quote", text: ev.summary }) : null,
          p.next_step ? el("div", { style: { fontSize: "12px", padding: "6px 9px", borderRadius: "8px", background: "rgba(16,185,129,0.09)", color: "#047857", fontWeight: "600", lineHeight: "1.5" }, text: `建议动作：${p.next_step}` }) : null
        ]));
      }

      // 2. 性格与行事风格
      if (ev.personality) {
        nodes.push(el("div", { className: "insight-card" }, [
          el("div", { className: "insight-title", text: "性格与行事风格" }),
          el("div", { className: "insight-body", text: ev.personality })
        ]));
      }

      // 3. 核心所求与痛点
      if (ev.desires) {
        nodes.push(el("div", { className: "insight-card" }, [
          el("div", { className: "insight-title", text: "核心所求与痛点" }),
          el("div", { className: "insight-body", text: ev.desires })
        ]));
      }

      // 4. 偏好喜欢 & 讨厌雷区
      if (ev.likes) {
        nodes.push(el("div", { className: "insight-card like" }, [
          el("div", { className: "insight-title", style: { color: "#059669" }, text: "偏好与喜欢（爱聊 / 吃这一套）" }),
          el("div", { className: "insight-body", text: ev.likes })
        ]));
      }
      if (ev.dislikes) {
        nodes.push(el("div", { className: "insight-card dislike" }, [
          el("div", { className: "insight-title", style: { color: "#dc2626" }, text: "讨厌与雷区（反感 / 边界）" }),
          el("div", { className: "insight-body", text: ev.dislikes })
        ]));
      }

      // 5. 行为倾向与反应预测
      if (ev.prediction) {
        nodes.push(el("div", { className: "insight-card predict" }, [
          el("div", { className: "insight-title", style: { color: "#7c3aed" }, text: "行为倾向与反应预测（待持续验证）" }),
          el("div", { className: "insight-body", text: ev.prediction })
        ]));
      }

      // 6. 言行核验与推进切口
      if (ev.verification || ev.friction_hook) {
        nodes.push(el("div", { className: "profile-section" }, [
          el("div", { className: "profile-sec-head" }, [el("span", { text: "言行核验与切入策略" })]),
          ev.verification ? el("div", { className: "profile-eval-item" }, [
            el("div", { className: "profile-eval-label", text: "言行一致性（场面话 vs 真兑现）" }),
            el("div", { className: "insight-body", text: ev.verification })
          ]) : null,
          ev.friction_hook ? el("div", { className: "profile-eval-item" }, [
            el("div", { className: "profile-eval-label", text: "最佳沟通切口" }),
            el("div", { className: "insight-body", text: ev.friction_hook })
          ]) : null
        ]));
      }
    }

    // 7. 互动时间线
    const tlList = prof.timeline || [];
    if (tlList.length) {
      nodes.push(el("div", { className: "profile-section" }, [
        el("div", { className: "profile-sec-head" }, [el("span", { text: "近期变化时间线" })]),
        ...tlList.map(line => el("div", { style: { fontSize: "11.5px", lineHeight: "1.55", color: "var(--fg-muted)" }, text: `• ${line}` }))
      ]));
    }
  } else {
    const d = UI.profileDraft;
    function editRow(label, key, placeholder = "", isSelect = null) {
      let ctrl;
      if (isSelect) {
        ctrl = el("select", { className: "profile-edit-input", onChange: e => { d[key] = e.target.value; } },
          isSelect.map(opt => {
            const o = el("option", { value: opt, text: opt });
            if (d[key] === opt) o.selected = true;
            return o;
          })
        );
      } else {
        ctrl = el("input", { className: "profile-edit-input", placeholder, value: d[key] || "", onInput: e => { d[key] = e.target.value; } });
        ctrl.value = d[key] || "";
      }
      return el("div", { className: "profile-prop-row" }, [
        el("div", { className: "profile-prop-k", text: label }),
        ctrl
      ]);
    }
    nodes.push(el("div", { className: "profile-section" }, [
      el("div", { className: "profile-sec-head" }, [el("span", { text: "修正识人洞察（直写 Obsidian）" })]),
      editRow("综合研判", "eval_summary", "核心定位与底层驱动"),
      editRow("性格作风", "eval_personality", "行事风格与沟通节奏"),
      editRow("核心所求", "eval_desires", "他最在意什么 / 痛点"),
      editRow("偏好喜欢", "eval_likes", "爱聊话题 / 吃哪一套"),
      editRow("讨厌雷区", "eval_dislikes", "反感什么 / 边界"),
      editRow("行为预测", "eval_prediction", "关键场景下大概率如何反应"),
      editRow("言行核验", "eval_verification", "场面话 vs 真兑现"),
      editRow("沟通切口", "eval_friction_hook", "下次联系怎么切入最自然"),
      editRow("下一步", "next_step", "一句话动作或 触发：..."),
      editRow("摩擦刻度", "friction_stage", "", ["仅认识", "闲聊熟悉[橡皮靠近]", "单次摩擦", "双向互助", "核心桥梁"]),
      editRow("跟进状态", "status", "", ["常联系", "跟进中", "自然保留"]),
      editRow("标签", "tagsStr", "逗号分隔，如：直球效率派, 桥梁人物"),
      editRow("公司/来源", "company", "选填，仅供人多时回忆"),
      el("div", { style: { display: "flex", gap: "8px", justifyContent: "flex-end", marginTop: "6px" } }, [
        el("button", { className: "btn btn-xs", text: "取消", onClick: () => { UI.editingProfileChat = ""; UI.profileDraft = null; render(); } }),
        el("button", { className: "btn btn-xs btn-primary", text: "保存到 Obsidian", onClick: () => savePersonProfileDraft(selected, activeMember) })
      ])
    ]));
  }

  return el("div", { className: "profile-scroll" }, nodes);
}

function renderChatSourceMain(isQq) {
  const selected = isQq ? UI.selectedQqChat : UI.selectedWxChat;
  if (!selected) {
    return el("section", { className: "main-pane" }, [
      renderMainHeader(isQq ? "QQ 消息中心" : "微信消息中心", isQq ? `已自动同步 ${qqSessions().length} 个 QQ 群聊与好友会话（100% 本地只读）` : `已自动同步 ${wechatSessions().length} 个微信群聊与私聊会话`),
      el("div", { className: "workspace-scroll" }, [
        el("div", { className: "empty-box" }, [
          el("div", { style: { display: "flex", justifyContent: "center", marginBottom: "14px" } }, [socialIconNode(isQq ? "qq" : "wechat", 44)]),
          el("div", { className: "empty-title", text: isQq ? "选择左侧任意 QQ 群聊或好友" : "选择左侧任意微信会话" }),
          el("div", { className: "empty-desc", text: isQq ? "已直连本机 QQ 只读数据库。点选左侧任意会话即可浏览真实记录、用右侧 AI 副驾驶复盘或分析意图，并一键转待办或沉淀到 Obsidian。" : "点左侧任意群聊/联系人即可浏览聊天记录、用右侧 AI 副驾驶实时分析，或一键把消息转成待办。" }),
          el("div", { style: { display: "flex", gap: "8px", justifyContent: "center" } }, [
            el("button", {
              className: "btn btn-primary btn-sm",
              text: S.isSyncingChat ? "正在同步..." : (isQq ? "立即同步最新 QQ" : "立即同步最新微信"),
              disabled: S.isSyncingChat,
              onClick: () => post("syncChats", { quick: !isQq })
            }),
            el("button", {
              className: "btn btn-sm",
              text: "查看全部承诺线索",
              onClick: () => { UI.module = "assistant"; UI.activeTopic = "promises"; post("scanWxPromises"); render(); }
            })
          ])
        ])
      ])
    ]);
  }

  if (S.wxTimeline.chatName !== selected && UI.loadingTimelineChat !== selected) {
    UI.loadingTimelineChat = selected;
    setTimeout(() => post("loadWxTimeline", { chatName: selected, limit: 45 }), 0);
  }
  const isTimelineLoading = (UI.loadingTimelineChat === selected && S.wxTimeline.chatName !== selected);
  const tl = S.wxTimeline.chatName === selected ? S.wxTimeline : { messages: [], chatType: "private", totalCount: 0, limit: 45 };
  const rawMsgs = tl.messages || [];
  const isGroup = tl.chatType === "group";
  const kw = UI.wxInChatSearch.trim().toLowerCase();
  const msgs = kw ? rawMsgs.filter(m => `${m.sender || ""} ${m.content || ""}`.toLowerCase().includes(kw)) : rawMsgs;
  const cleanSelected = String(selected || "").replace(/^\[QQ\]\s*/, "");

  const inChatSearchEl = el("input", {
    id: "wx-inchat-search",
    className: "field-input",
    placeholder: "搜本会话...",
    value: UI.wxInChatSearch,
    style: { width: "135px", padding: "4px 9px", fontSize: "12px" },
    onCompositionstart: () => { UI.isComposing = true; },
    onCompositionend: e => { UI.isComposing = false; UI.wxInChatSearch = e.target.value; render(); },
    onInput: e => { UI.wxInChatSearch = e.target.value; if (!UI.isComposing && !e.isComposing) render(); }
  });
  inChatSearchEl.value = UI.wxInChatSearch;

  const displaySelected = isQq ? cleanSelected : selected;
  const sess = (S.wxSessions || []).find(s => s.title === selected || s.name === selected || s.username === selected) || null;
  const curSrcRule = typeof getSourceRuleStatus === "function" ? getSourceRuleStatus(selected, sess ? sess.username : "") : "normal";
  const header = renderMainHeader(
    displaySelected,
    `${isQq ? "QQ" : "微信"}${isGroup ? "群聊" : "私聊"} · 共 ${tl.totalCount || rawMsgs.length} 条本地只读记录`,
    [
      (S.isSyncingChat || UI.loadingTimelineChat === selected)
        ? makeLoadingSpinnerNode(UI.loadingTimelineChat === selected ? "加载记录中" : "同步中", true)
        : null,
      inChatSearchEl,
      el("button", {
        className: `btn btn-xs${curSrcRule === "core" ? " btn-primary" : " btn-soft"}`,
        text: curSrcRule === "core" ? "核心" : "标核心",
        title: curSrcRule === "core" ? "已设为简报核心必读 & 重点优先，点击取消" : "设为简报核心必读信源 & 自动剖析重点优先",
        onClick: () => quickTagSourceRule(selected, sess ? sess.username : "", isQq ? "qq" : "wechat", curSrcRule === "core" ? "clear" : "core", isGroup ? "group" : "private")
      }),
      el("button", {
        className: `btn btn-xs${curSrcRule === "exclude" ? " btn-danger" : " btn-soft"}`,
        text: curSrcRule === "exclude" ? "已屏蔽" : "屏蔽",
        title: curSrcRule === "exclude" ? "已全局屏蔽（简报与自动剖析均忽略），点击恢复" : "一键屏蔽此群/会话（后续简报与自动剖析均不再采集）",
        onClick: () => quickTagSourceRule(selected, sess ? sess.username : "", isQq ? "qq" : "wechat", curSrcRule === "exclude" ? "clear" : "exclude", isGroup ? "group" : "private")
      }),
      el("button", {
        className: "btn btn-xs btn-soft",
        text: "挂主线",
        title: `将「${displaySelected}」设为某条长期主线的重点关注信源（供目标雷达持续追踪，不占进度事件）`,
        onClick: () => {
          if (typeof openMountToMainlineModal === "function") {
            openMountToMainlineModal({
              kind: "chat_source",
              platform: isQq ? "qq" : "wechat",
              chatName: selected,
              title: `${isQq ? "QQ" : "微信"} · ${displaySelected}`,
              snippet: "设为重点关注信源后，目标雷达与主线副驾驶会持续追踪该会话中与项目相关的进展，且不会占用进度分母。"
            });
          }
        }
      }),
      el("button", {
        className: `btn btn-sm${(UI.copilotOpen && UI.rightPanelTab === "profile") ? " btn-primary" : " btn-soft"}`,
        text: isGroup ? "群聊档案" : "人物档案",
        title: isGroup ? "查看群聊生态档案，或按群成员精准分流剖析每个人的独立档案" : "查看/编辑 Obsidian 关系库人物属性面板与多维评价",
        onClick: () => {
          if (UI.copilotOpen && UI.rightPanelTab === "profile") {
            UI.copilotOpen = false;
          } else {
            UI.copilotOpen = true;
            UI.rightPanelTab = "profile";
            loadPersonProfile(selected, isGroup ? UI.selectedProfileMember : "");
          }
          render();
        }
      }),
      el("button", {
        className: `btn btn-sm${(UI.copilotOpen && UI.copilotSwapped) ? " btn-primary" : " btn-soft"}`,
        text: (UI.copilotOpen && UI.copilotSwapped) ? "⇄ 切回原位" : "⇄ 主副切换",
        title: "将 AI 副驾驶切到中间宽屏主位，聊天记录移到右侧辅助栏（左侧联系人保持不变）",
        onClick: () => {
          if (!UI.copilotOpen) {
            UI.copilotOpen = true;
            UI.copilotSwapped = true;
          } else {
            UI.copilotSwapped = !UI.copilotSwapped;
          }
          try { localStorage.setItem("qw_copilot_swapped", UI.copilotSwapped ? "1" : "0"); } catch (_) {}
          render();
        }
      }),
      el("button", {
        className: `btn btn-sm${(UI.copilotOpen && UI.rightPanelTab === "copilot") ? " btn-primary" : " btn-soft"}`,
        text: (UI.copilotOpen && UI.rightPanelTab === "copilot") ? "收起副驾驶" : "AI 副驾驶",
        onClick: () => {
          if (UI.copilotOpen && UI.rightPanelTab === "copilot") {
            UI.copilotOpen = false;
          } else {
            UI.copilotOpen = true;
            UI.rightPanelTab = "copilot";
          }
          render();
        }
      })
    ]
  );

  const triggerLoadOlderMsgs = (cvNode = null) => {
    if (!selected || kw || tl.totalCount <= rawMsgs.length) return;
    if (UI.loadingTimelineChat === selected) return;
    const cv = cvNode || document.getElementById("wx-chat-canvas");
    if (cv) {
      UI._wxLoadAnchor = {
        chatName: selected,
        prevScrollHeight: cv.scrollHeight,
        prevScrollTop: cv.scrollTop,
        prevCount: rawMsgs.length
      };
    }
    UI._lastAutoLoadOlderMs = Date.now();
    UI.loadingTimelineChat = selected;
    const ind = document.getElementById("wx-older-indicator");
    if (ind) {
      ind.innerHTML = "";
      ind.appendChild(makeLoadingSpinnerNode("正在加载更早消息...", true));
    }
    post("loadWxTimeline", { chatName: selected, limit: (tl.limit || 45) + 60 });
  };

  const canvasNodes = [];
  if (tl.totalCount > rawMsgs.length && !kw) {
    canvasNodes.push(el("div", {
      id: "wx-older-indicator",
      style: { textAlign: "center", padding: "6px 0 10px 0", fontSize: "11.5px", color: "var(--fg-muted)", cursor: "pointer", userSelect: "none" },
      title: "继续向上滚动将自动加载更早消息（也可直接点击立即加载）",
      onClick: () => triggerLoadOlderMsgs()
    }, UI.loadingTimelineChat === selected
      ? [makeLoadingSpinnerNode("正在加载更早消息...", true)]
      : [el("span", { text: `↑ 上滑自动加载更早消息 · 当前已显示最近 ${rawMsgs.length} / ${tl.totalCount} 条` })]
    ));
  }

  const selectedSessObj = (S.wxSessions || []).find(s => s.title === selected || s.name === selected || s.username === selected) || null;
  let lastTs = 0;
  msgs.forEach((m, mIdx) => {
    const content = String(m.content || "").trim();
    const ts = parseMsgEpochMs(m.time);
    if (ts && (!lastTs || ts - lastTs > 5 * 60 * 1000)) {
      canvasNodes.push(el("div", { className: "wx-time-pill", text: formatWxShortTime(m.time) }));
    }
    if (ts) lastTs = ts;

    // System message (recalled / notice)
    if (/撤回了一条消息|拍了拍/.test(content)) {
      canvasNodes.push(el("div", { className: "wx-sys-msg", text: content.replace(/0$/, "") }));
      return;
    }

    const mine = isMySender(m.sender, selected, tl.chatType);
    const myDisp = getOwnerDisplayName();
    const senderName = m.sender || (mine ? myDisp : selected);

    const mediaMatch = String(content || "").match(/\[\[(IMG|FILE|VIDEO)\|([^\]]+)\]\]/);
    let dragAtt = null;
    if (mediaMatch) {
      const mKind = mediaMatch[1].toLowerCase() === "img" ? "image" : mediaMatch[1].toLowerCase();
      const partsM = mediaMatch[2].split("|");
      const rawPath = (partsM[0] || "").trim();
      const rawName = (partsM[1] || rawPath.split("/").pop() || "附件").trim();
      if (rawPath && rawPath.startsWith("/")) {
        dragAtt = { path: rawPath, name: rawName, kind: mKind, sizeLabel: "" };
      }
    }
    const isHit = UI.highlightSnippet && content.replace(/\s+/g, " ").includes(UI.highlightSnippet);
    const peerFallbackUser = (!isGroup && !mine && selectedSessObj) ? (selectedSessObj.username || "") : "";
    const msgExplicitAv = m.avatar || (mine ? ((isQq && (S.wxAvatars["[QQ] 我"] || S.wxAvatars[`[QQ] ${myDisp}`])) || S.wxAvatars["我"] || S.wxAvatars[myDisp] || "") : "");
    const cleanMsgForQuote = String(content || "").replace(/\[\[(IMG|FILE|VIDEO|FACE)\|[^\]]+\]\]/g, (m0, k0) => `[${k0}]`).trim();
    const msgDragPayload = {
      kind: "chat_msg",
      label: `消息 · ${senderName}: ${cleanMsgForQuote.replace(/\s+/g, " ").slice(0, 18)}`,
      source: `${isQq ? "QQ" : "微信"}·${cleanSelected} ${String(m.time || "").slice(5, 16)}`,
      text: cleanMsgForQuote,
      sender: senderName,
      time: String(m.time || ""),
      chatName: selected,
      platform: isQq ? "qq" : "wechat",
      avatar: msgExplicitAv,
      peerUser: peerFallbackUser,
      attachment: dragAtt
    };
    const actions = el("div", { className: "wx-row-actions" }, [
      el("button", {
        className: "btn btn-xs",
        text: "＋待办",
        title: "完整保留原消息与来源会话并加入待办",
        onClick: () => addTodoFromChat("重要紧急", selected, senderName, m.time, content)
      }),
      el("button", {
        className: "btn btn-xs",
        text: "复制",
        onClick: () => {
          if (navigator.clipboard) navigator.clipboard.writeText(content).catch(() => {});
          showToast("已复制消息内容");
        }
      })
    ]);

    const avNode = makeWxAvatar(senderName, false, true, peerFallbackUser, 0, msgExplicitAv);
    if (!mine && senderName && senderName !== "群成员") {
      avNode.style.cursor = "pointer";
      avNode.title = isGroup ? `点击剖析「${senderName}」档案 · 长按拖动到副驾驶直接 @引用` : `点击查看「${cleanSelected}」档案`;
      if (isGroup) {
        bindCardLongPressDrag(avNode, {
          kind: "member",
          name: senderName,
          label: senderName,
          source: `${isQq ? "QQ" : "微信"}群成员 · ${cleanSelected}`,
          platform: isQq ? "qq" : "wechat",
          avatar: msgExplicitAv,
          peerUser: peerFallbackUser,
          hasCard: false
        }, { allowTextHold: true });
      }
      avNode.addEventListener("click", (e) => {
        e.stopPropagation();
        UI.copilotOpen = true;
        UI.rightPanelTab = "profile";
        UI.selectedProfileMember = isGroup ? senderName : "";
        loadPersonProfile(selected, isGroup ? senderName : "");
        showToast(isGroup ? `已切换到「${senderName}」的独立档案` : `已打开「${cleanSelected}」的人物档案`);
        render();
      });
    }
    canvasNodes.push(el("div", { className: `wx-row${mine ? " me" : ""}` }, [
      avNode,
      el("div", { className: "wx-bubble-col" }, [
        (!mine && isGroup) ? el("div", {
          className: "wx-sender-nick clickable",
          title: `点击直接剖析「${senderName}」的独立档案`,
          text: senderName,
          onClick: () => {
            UI.copilotOpen = true;
            UI.rightPanelTab = "profile";
            UI.selectedProfileMember = senderName;
            loadPersonProfile(selected, senderName);
            showToast(`已切换到「${senderName}」的独立档案`);
            render();
          }
        }) : null,
        el("div", { className: "wx-bubble-wrap" }, [
          bindCardLongPressDrag(
            el("div", { className: `wx-bubble${isHit ? " highlighted" : ""}`, id: isHit ? "wx-jump-target" : null }, [renderWxBubbleContent(content, `${selected}::${m.index ?? mIdx}`, selected)]),
            msgDragPayload
          ),
          actions
        ])
      ])
    ]));
  });

  if (!msgs.length) {
    if (isTimelineLoading || (!kw && (UI.loadingTimelineChat === selected || S.isSyncingChat))) {
      canvasNodes.push(makeLoadingSpinnerNode(`正在分批加载「${cleanSelected}」的聊天记录...`));
    } else {
      canvasNodes.push(el("div", { className: "quad-empty", style: { marginTop: "40px" }, text: kw ? `本会话中没有包含「${UI.wxInChatSearch}」的消息` : "暂无聊天记录" }));
    }
  }

  // Right-side AI Copilot Sidebar
  let copilotCol = null;
  if (UI.copilotOpen) {
    const m = getSessionModelEntry("copilot::" + selected);
    const threadKey = "copilot::" + selected;
    const cMsgs = S.chatThreads[threadKey] || [];
    const appTarget = isQq ? "qq" : "wechat";
    const appLabel = isQq ? "QQ" : "微信";
    const noteKind = isGroup ? "group" : "private";
    const noteSource = `${appLabel}${isGroup ? "群聊" : "私聊"}`;

    const baseProf = S.personProfiles[selected];
    if (!baseProf && S.profileLoadingKey !== selected) {
      setTimeout(() => loadPersonProfile(selected, ""), 0);
    }

    function getMentionCandidates(queryStr) {
      const q = String(queryStr || "").trim().toLowerCase();
      const map = new Map();
      if (isGroup) {
        map.set("本群档案", { name: "本群档案", count: 0, hasCard: !!(baseProf && baseProf.exists), isGroupRef: true });
      }
      const mergedMems = [
        ...((baseProf && baseProf.members) || []),
        ...(((S.groupMembersCache && S.groupMembersCache[selected] && S.groupMembersCache[selected].members) || []))
      ];
      mergedMems.forEach(mb => {
        if (!mb || !mb.name) return;
        const prev = map.get(mb.name);
        if (!prev) {
          map.set(mb.name, { name: mb.name, count: mb.count || 0, hasCard: !!mb.hasCard, avatar: mb.avatar || "", wxid: mb.wxid || "" });
        } else {
          if ((mb.count || 0) > (prev.count || 0)) prev.count = mb.count || 0;
          if (mb.avatar && !prev.avatar) prev.avatar = mb.avatar;
          if (mb.wxid && !prev.wxid) prev.wxid = mb.wxid;
          if (mb.hasCard) prev.hasCard = true;
        }
      });
      if (isGroup) {
        const skip = getOwnerSkipSet();
        (rawMsgs || []).forEach(msg => {
          const sn = String(msg.sender || "").trim();
          if (!skip.has(sn) && !map.has(sn)) map.set(sn, { name: sn, count: 1, hasCard: false, avatar: msg.avatar || "" });
        });
      }
      let arr = Array.from(map.values());
      arr.sort((a, b) => {
        if (a.isGroupRef !== b.isGroupRef) return a.isGroupRef ? -1 : 1;
        if ((b.count || 0) !== (a.count || 0)) return (b.count || 0) - (a.count || 0);
        if (!!b.hasCard !== !!a.hasCard) return b.hasCard ? 1 : -1;
        return String(a.name || "").localeCompare(String(b.name || ""), "zh-Hans-CN");
      });
      if (q) {
        arr = arr.filter(it => {
          const nm = String(it.name || "").toLowerCase();
          const wx = String(it.wxid || "").toLowerCase();
          return nm.includes(q) || (wx && wx.includes(q)) || (it.isGroupRef && "本群总览群生态档案".includes(q));
        });
      }
      return arr;
    }

    const getCurCopilotDraft = () => String((UI.copilotDrafts && UI.copilotDrafts[threadKey]) || "");
    const setCurCopilotDraft = (v) => { if (!UI.copilotDrafts) UI.copilotDrafts = {}; UI.copilotDrafts[threadKey] = String(v || ""); };
    const getCurCopilotMentions = () => (UI.copilotMentionsMap && UI.copilotMentionsMap[threadKey]) || [];
    const getCurCopilotInlineLabels = () => [
      ...getCurCopilotMentions().map(x => x.name),
      ...((UI.topicMentions && UI.topicMentions[threadKey]) || []).map(r => r.label),
      ...(UI.pendingQuotes[threadKey] || []).map(q => q.tokenLabel || q.label)
    ].filter(Boolean);
    const globalMentionMenuActive = !!(UI.topicMentionMenu && UI.topicMentionMenu.topicId === threadKey);

    function applyGlobalRefPick(cand) {
      if (!cand) return;
      if (!UI.topicMentions[threadKey]) UI.topicMentions[threadKey] = [];
      if (!UI.topicMentions[threadKey].some(r => r.kind === cand.kind && r.id === cand.id) && UI.topicMentions[threadKey].length < 8) {
        UI.topicMentions[threadKey].push(cand);
      }
      const taEl = document.getElementById("copilot-input");
      const cur = getCurCopilotDraft();
      const pos = taEl ? taEl.selectionStart : cur.length;
      const before = cur.slice(0, pos);
      const after = cur.slice(pos);
      const token = `@${cand.label}  `;
      const newBefore = /@([^\s@]{0,28})$/.test(before)
        ? before.replace(/ ?@([^\s@]{0,28})$/, (m, _, off) => (off > 0 ? "  " : "") + token)
        : (before ? `${before.trimEnd()}  ${token}` : token);
      setCurCopilotDraft(newBefore + after);
      const nextPos = newBefore.length;
      UI.topicMentionMenu = null;
      UI.mentionMenu = null;
      render();
      setTimeout(() => {
        const ta = document.getElementById("copilot-input");
        if (ta) { ta.focus(); autoSizeTextarea(ta, 62, 104); ta.setSelectionRange(nextPos, nextPos); }
      }, 15);
    }

    function applyMentionPick(item) {
      if (!item || !item.name) return;
      if (!UI.copilotMentionsMap[threadKey]) UI.copilotMentionsMap[threadKey] = [];
      const curMentions = UI.copilotMentionsMap[threadKey];
      if (!curMentions.some(x => x.name === item.name) && curMentions.length < 6) {
        curMentions.push({ name: item.name, hasCard: !!item.hasCard, isGroupRef: !!item.isGroupRef });
      }
      const taEl = document.getElementById("copilot-input");
      const cur = getCurCopilotDraft();
      const pos = taEl ? taEl.selectionStart : cur.length;
      const before = cur.slice(0, pos);
      const after = cur.slice(pos);
      const token = `@${item.name}  `;
      const newBefore = /@[^\s@]*$/.test(before)
        ? before.replace(/ ?@[^\s@]*$/, (m, off) => (off > 0 ? "  " : "") + token)
        : (before ? `${before.trimEnd()}  ${token}` : token);
      setCurCopilotDraft(newBefore + after);
      const nextPos = newBefore.length;
      UI.mentionMenu = null;
      render();
      setTimeout(() => {
        const ta = document.getElementById("copilot-input");
        if (ta) { ta.focus(); autoSizeTextarea(ta, 62, 104); ta.setSelectionRange(nextPos, nextPos); }
      }, 15);
    }

    const activeCandidates = UI.mentionMenu ? getMentionCandidates(UI.mentionMenu.query) : [];
    const copilotHl = el("div", { id: "copilot-hl-backdrop", className: "composer-hl-backdrop" });
    const copilotDraftVal = getCurCopilotDraft();
    const copilotInlineLabels = getCurCopilotInlineLabels();

    const copilotGhostArea = isGroup ? "copilot_group" : "copilot_private";
    const copilotGhost = getActiveGhost(copilotGhostArea);
    const copilotGhostEl = buildGhostOverlayNode("copilot-ghost", copilotGhost, !!copilotDraftVal);
    const copilotScope = `copilot::${selected}`;
    const copilotArmed = (UI.armedMention && UI.armedMention.scope === copilotScope) ? UI.armedMention : null;
    const syncCopilotGhost = (val) => {
      const g = document.getElementById("copilot-ghost");
      if (g) g.style.display = val ? "none" : "flex";
      const cy = document.getElementById("copilot-cycle-btn");
      if (cy) cy.style.display = val ? "none" : "inline-flex";
    };
    const reconcileCopilotMentions = (val) => {
      if (Array.isArray(UI.copilotMentionsMap[threadKey]) && UI.copilotMentionsMap[threadKey].length) {
        UI.copilotMentionsMap[threadKey] = UI.copilotMentionsMap[threadKey].filter(x => x && x.name && val.includes("@" + x.name));
      }
      if (Array.isArray(UI.topicMentions[threadKey]) && UI.topicMentions[threadKey].length) {
        UI.topicMentions[threadKey] = UI.topicMentions[threadKey].filter(r => r && r.label && val.includes("@" + r.label));
      }
      if (Array.isArray(UI.pendingQuotes[threadKey]) && UI.pendingQuotes[threadKey].length) {
        UI.pendingQuotes[threadKey] = UI.pendingQuotes[threadKey].filter(q => q && val.includes("@" + (q.tokenLabel || q.label)));
      }
    };
    const sendCopilotNow = () => {
      if (isThreadStreaming(threadKey)) return;
      const curVal = getCurCopilotDraft();
      if (curVal.trim()) {
        sendCopilotMessage(selected, "free", curVal);
      } else {
        sendCopilotMessage(selected, copilotGhost.scene || "free", copilotGhost.text);
      }
    };

    const cInput = el("textarea", {
      id: "copilot-input",
      className: "composer-input",
      rows: "3",
      style: { minHeight: "62px", maxHeight: "104px" },
      placeholder: "",
      value: copilotDraftVal,
      onPaste: e => handleComposerPaste(e, threadKey),
      onClick: e => {
        if (UI.armedMention && UI.armedMention.scope === copilotScope) {
          UI.armedMention = null;
        }
        const bd = document.getElementById("copilot-hl-backdrop");
        syncComposerBackdrop(e.target, bd, e.target.value, getCurCopilotInlineLabels(), null);
      },
      onBlur: e => {
        if (UI.armedMention && UI.armedMention.scope === copilotScope) {
          UI.armedMention = null;
          const bd = document.getElementById("copilot-hl-backdrop");
          syncComposerBackdrop(e.target, bd, e.target.value, getCurCopilotInlineLabels(), null);
        }
      },
      onScroll: e => {
        const bd = document.getElementById("copilot-hl-backdrop");
        if (bd && bd.classList.contains("is-active")) {
          bd.scrollTop = e.target.scrollTop;
          bd.scrollLeft = e.target.scrollLeft;
        }
      },
      onKeyup: e => {
        const bd = document.getElementById("copilot-hl-backdrop");
        if (bd && bd.classList.contains("is-active")) {
          bd.scrollTop = e.target.scrollTop;
          bd.scrollLeft = e.target.scrollLeft;
        }
      },
      onCompositionstart: () => { UI.isComposing = true; },
      onCompositionend: e => {
        UI.isComposing = false;
        UI.armedMention = null;
        setCurCopilotDraft(e.target.value);
        reconcileCopilotMentions(e.target.value);
        autoSizeTextarea(e.target, 62, 104);
        syncCopilotGhost(e.target.value);
        const bd = document.getElementById("copilot-hl-backdrop");
        syncComposerBackdrop(e.target, bd, e.target.value, getCurCopilotInlineLabels(), null);
        const mAt = e.target.value.slice(0, e.target.selectionStart).match(/@([^\s@]{0,20})$/);
        if (mAt && isGroup) {
          UI.topicMentionMenu = null;
          UI.mentionMenu = { query: mAt[1], activeIdx: 0, showAll: false };
          fetchGroupMembersForMention(selected);
          render();
        } else if (mAt && !isGroup) {
          UI.mentionMenu = null;
          syncOpenMentionPanelQuery(threadKey, mAt[1], "rail");
        }
      },
      onInput: e => {
        UI.armedMention = null;
        setCurCopilotDraft(e.target.value);
        reconcileCopilotMentions(e.target.value);
        autoSizeTextarea(e.target, 62, 104);
        syncCopilotGhost(e.target.value);
        const bd = document.getElementById("copilot-hl-backdrop");
        syncComposerBackdrop(e.target, bd, e.target.value, getCurCopilotInlineLabels(), null);
        if (UI.isComposing || e.isComposing) return;
        const beforeCursor = e.target.value.slice(0, e.target.selectionStart);
        const mAt = beforeCursor.match(/@([^\s@]{0,20})$/);
        if (mAt && isGroup) {
          UI.topicMentionMenu = null;
          UI.mentionMenu = { query: mAt[1], activeIdx: 0, showAll: !!(UI.mentionMenu && UI.mentionMenu.showAll) };
          fetchGroupMembersForMention(selected);
          render();
        } else if (mAt && !isGroup) {
          UI.mentionMenu = null;
          syncOpenMentionPanelQuery(threadKey, mAt[1], "rail");
        } else if (UI.mentionMenu || (UI.topicMentionMenu && UI.topicMentionMenu.topicId === threadKey)) {
          UI.mentionMenu = null;
          if (UI.topicMentionMenu && UI.topicMentionMenu.topicId === threadKey) UI.topicMentionMenu = null;
          render();
        }
      },
      onKeydown: e => {
        if (UI.topicMentionMenu && UI.topicMentionMenu.topicId === threadKey && e.key === "Escape") {
          e.preventDefault();
          UI.topicMentionMenu = null;
          render();
          return;
        }
        if (UI.mentionMenu) {
          const curCands = getMentionCandidates(UI.mentionMenu.query);
          if (e.key === "ArrowDown" && curCands.length) {
            e.preventDefault();
            UI.mentionMenu.activeIdx = (UI.mentionMenu.activeIdx + 1) % curCands.length;
            render();
            setTimeout(() => {
              const act = document.querySelector(".mention-popup .mention-item.active");
              if (act) act.scrollIntoView({ block: "nearest" });
            }, 0);
            return;
          }
          if (e.key === "ArrowUp" && curCands.length) {
            e.preventDefault();
            UI.mentionMenu.activeIdx = (UI.mentionMenu.activeIdx - 1 + curCands.length) % curCands.length;
            render();
            setTimeout(() => {
              const act = document.querySelector(".mention-popup .mention-item.active");
              if (act) act.scrollIntoView({ block: "nearest" });
            }, 0);
            return;
          }
          if ((e.key === "Enter" || e.key === "Tab") && curCands.length) {
            e.preventDefault();
            applyMentionPick(curCands[UI.mentionMenu.activeIdx] || curCands[0]);
            return;
          }
          if (e.key === "Escape") {
            e.preventDefault();
            UI.mentionMenu = null;
            render();
            return;
          }
        }
        if (e.key === "Backspace" && !UI.isComposing && !e.isComposing) {
          const handled = handleAtomicMentionBackspace(
            e,
            copilotScope,
            getCurCopilotInlineLabels(),
            "copilot-hl-backdrop",
            (nextVal) => {
              setCurCopilotDraft(nextVal);
              reconcileCopilotMentions(nextVal);
              syncCopilotGhost(nextVal);
              autoSizeTextarea(e.target, 62, 104);
            }
          );
          if (handled) return;
        } else if (UI.armedMention && UI.armedMention.scope === copilotScope) {
          UI.armedMention = null;
          const bd = document.getElementById("copilot-hl-backdrop");
          syncComposerBackdrop(e.target, bd, e.target.value, getCurCopilotInlineLabels(), null);
        }
        if (e.key === "Tab" && !getCurCopilotDraft().trim()) {
          e.preventDefault();
          setCurCopilotDraft(copilotGhost.text);
          render();
          setTimeout(() => { const ta = document.getElementById("copilot-input"); if (ta) { ta.focus(); autoSizeTextarea(ta, 62, 104); ta.setSelectionRange(ta.value.length, ta.value.length); } }, 15);
          return;
        }
        if (e.key === "Enter" && !e.shiftKey && !UI.isComposing && !e.isComposing) {
          e.preventDefault();
          sendCopilotNow();
        }
      }
    });
    cInput.value = copilotDraftVal;
    syncComposerBackdrop(cInput, copilotHl, copilotDraftVal, copilotInlineLabels, copilotArmed);
    requestAnimationFrame(() => {
      autoSizeTextarea(cInput, 62, 104);
      syncComposerBackdrop(cInput, copilotHl, cInput.value, getCurCopilotInlineLabels(), copilotArmed);
    });

    const streamChildren = [];
    if (!cMsgs.length && !isThreadStreaming(threadKey)) {
      streamChildren.push(el("div", {
        style: { textAlign: "center", padding: "24px 12px", color: "var(--fg-muted)", fontSize: "12.5px", lineHeight: "1.65" }
      }, [
        el("div", { style: { display: "flex", justifyContent: "center", marginBottom: "10px" } }, [modelIconNode(m.icon, 28)]),
        el("div", { style: { fontWeight: "700", color: "var(--fg)", marginBottom: "4px" }, text: `针对「${cleanSelected}」的实时副驾驶` }),
        el("div", { text: `输入框为空时直接按回车或点发送，即可发起下方虚字推荐分析（按 Tab 可填入编辑）；上方常驻栏可一键提取待办、附件授权与沉淀 Obsidian。` })
      ]));
    } else {
      cMsgs.forEach((cm, idx) => {
        const isU = cm.role === "user";
        const editKey = `${threadKey}::${idx}`;
        const isEditing = UI.editingMsgKey === editKey;
        const nodes = [];
        if (isU && isEditing) {
          const ta = el("textarea", {
            className: "msg-edit-textarea",
            value: UI.editingMsgText,
            onInput: e => { UI.editingMsgText = e.target.value; }
          });
          ta.value = UI.editingMsgText;
          nodes.push(el("div", { className: "msg-edit-box", style: { minWidth: "240px" } }, [
            ta,
            el("div", { style: { display: "flex", gap: "5px", justifyContent: "flex-end" } }, [
              el("button", { className: "btn btn-xs", text: "取消", onClick: () => { UI.editingMsgKey = null; render(); } }),
              el("button", { className: "btn btn-primary btn-xs", text: "保存并重发", onClick: () => saveEditedUserMessage(threadKey, idx, UI.editingMsgText, selected) })
            ])
          ]));
        } else if (cm.text || cm.streaming) {
          if (isU) {
            const uBub = el("div", { className: "copilot-bubble" });
            uBub.appendChild(renderUserTextWithMentions(cm.text));
            nodes.push(uBub);
          } else {
            nodes.push(buildFoldableAiBubble("copilot-bubble", cm, `ai::${threadKey}::${cm.id || idx}`, () => openFullscreenDoc(cm.text, cleanSelected, noteSource, cleanSelected, noteKind)));
          }
        }
        if (!isU && Array.isArray(cm.cards)) {
          cm.cards.forEach(c => { const cn = renderChatCard(c); if (cn) nodes.push(cn); });
        }
        if (!isEditing) {
          if (isU) {
            nodes.push(el("div", { className: "msg-bubble-actions" }, [
              el("button", { className: "btn btn-xs", text: "编辑", onClick: () => { UI.editingMsgKey = editKey; UI.editingMsgText = cm.text || ""; render(); } }),
              el("button", { className: "btn btn-xs", text: "重试", disabled: S.isChatThinking, onClick: () => retryMessageAt(threadKey, idx, selected) }),
              el("button", { className: "btn btn-xs btn-danger", text: "删除", onClick: () => deleteMessageAt(threadKey, idx) })
            ]));
          } else {
            nodes.push(el("div", { className: "copilot-msg-actions" }, [
              cm.text ? el("button", {
                className: "btn btn-xs btn-soft",
                text: "全屏阅读",
                title: "在工作台内以全屏文档形式舒适阅读（自动渲染标题与表格）",
                onClick: () => openFullscreenDoc(cm.text, cleanSelected, noteSource, cleanSelected, noteKind)
              }) : null,
              cm.text ? el("button", {
                className: "btn btn-xs",
                text: "存文件夹",
                title: "弹出 Finder 选择本机任意文件夹保存为 .md 文档，方便随时阅读或发给他人",
                onClick: () => exportDocToFolder(cm.text, cleanSelected)
              }) : null,
              cm.text ? el("button", {
                className: "btn btn-xs btn-soft",
                text: `复制切${appLabel}`,
                title: "零风险：仅复制到剪贴板并切到前台，绝不自动发送",
                onClick: () => post("copyAndSwitchApp", { text: cm.text, app: appTarget })
              }) : null,
              cm.text ? el("button", {
                className: "btn btn-xs",
                text: "存 Obsidian",
                title: isGroup ? "归档至 02_专题库/群聊沉淀/" : "归档至 01_关系库/对话复盘/",
                onClick: () => post("saveNoteToObsidian", { chatName: cleanSelected, content: cm.text, source: noteSource, kind: noteKind })
              }) : null,
              el("button", {
                className: "btn btn-xs",
                text: "重试",
                disabled: S.isChatThinking,
                onClick: () => retryMessageAt(threadKey, idx, selected)
              })
            ]));
          }
        }
        streamChildren.push(el("div", { className: `copilot-msg${isU ? " user" : ""}` }, nodes));
      });
    }
    if (isThreadStreaming(threadKey) && !cMsgs.some(x => x.streaming)) {
      streamChildren.push(el("div", { className: "copilot-msg" }, [
        el("div", { className: "copilot-bubble", text: "正在结合本会话记录分析..." })
      ]));
    }

    const rightHeader = el("div", { className: "copilot-head", style: { padding: "10px 12px" } }, [
      el("div", { className: "right-tab-bar" }, [
        el("button", {
          className: `right-tab-btn${UI.rightPanelTab === "copilot" ? " active" : ""}`,
          onClick: () => { UI.rightPanelTab = "copilot"; render(); }
        }, [modelIconNode(m.icon, 16), el("span", { text: "AI 副驾驶" })]),
        el("button", {
          className: `right-tab-btn${UI.rightPanelTab === "profile" ? " active" : ""}`,
          onClick: () => { UI.rightPanelTab = "profile"; loadPersonProfile(selected, isGroup ? UI.selectedProfileMember : ""); render(); }
        }, [uiSvgNode("profile", 15), el("span", { text: isGroup ? "群/成员档案" : "人物档案" })])
      ])
    ]);

    const authCount = (UI.authorizedAttachments[selected] || []).length;
    if (UI.rightPanelTab === "profile") {
      copilotCol = el("aside", { className: `copilot-col ${isQq ? "qq-mode" : "wechat-mode"}` }, [
        rightHeader,
        renderPersonProfilePanel(selected, cleanSelected, isGroup)
      ]);
    } else {
      copilotCol = el("aside", { className: `copilot-col ${isQq ? "qq-mode" : "wechat-mode"}` }, [
        rightHeader,
        el("div", { className: "copilot-top-actions" }, [
          el("button", {
            className: "scene-btn",
            title: "从本会话提取待办与承诺线索",
            onClick: () => sendCopilotMessage(selected, "promises", "")
          }, [uiSvgNode("promises", 15), el("span", { text: "提取待办" })]),
          el("button", {
            className: "scene-btn",
            title: "将最新一条 AI 分析沉淀归档到 Obsidian 知识库",
            onClick: () => {
              const lastAi = [...cMsgs].reverse().find(x => x.role === "assistant" && x.text);
              if (!lastAi) { showToast("请先生成一段 AI 分析后再沉淀到 Obsidian"); return; }
              post("saveNoteToObsidian", { chatName: cleanSelected, content: lastAi.text, source: noteSource, kind: noteKind });
            }
          }, [uiSvgNode("obsidian", 15), el("span", { text: "沉淀 Obsidian" })])
        ]),
        el("div", { className: "copilot-stream", id: "copilot-stream" }, streamChildren),
        el("div", { className: "copilot-composer-wrap" }, [
          UI.mentionMenu ? (() => {
            const allCandsTotal = getMentionCandidates("");
            const totalMemberCount = allCandsTotal.filter(x => !x.isGroupRef).length;
            const gCache = S.groupMembersCache && S.groupMembersCache[selected];
            const isLoadingMems = !!(gCache && gCache.loading);
            const listNode = el("div", { className: "mention-list", id: "mention-popup-list" });
            const countBadge = el("span", { className: "mention-count-badge" });

            function fillMentionList() {
              const qStr = UI.mentionMenu ? String(UI.mentionMenu.query || "") : "";
              const cands = getMentionCandidates(qStr);
              if (UI.mentionMenu && UI.mentionMenu.activeIdx >= cands.length) {
                UI.mentionMenu.activeIdx = 0;
              }
              const activeIdx = (UI.mentionMenu && UI.mentionMenu.activeIdx) || 0;
              const memberMatchCount = cands.filter(x => !x.isGroupRef).length;
              countBadge.textContent = isLoadingMems
                ? "加载中..."
                : (qStr.trim() ? `${memberMatchCount}/${totalMemberCount} 人` : `共 ${totalMemberCount} 人`);
              listNode.innerHTML = "";
              if (!cands.length) {
                listNode.appendChild(el("div", {
                  className: "mention-empty",
                  text: isLoadingMems ? "正在加载全部群成员..." : `未找到匹配「${qStr.trim()}」的成员`
                }));
                return;
              }
              const INITIAL_LIMIT = 200;
              const shouldCap = !qStr.trim() && !(UI.mentionMenu && UI.mentionMenu.showAll) && cands.length > INITIAL_LIMIT;
              const visibleCands = shouldCap ? cands.slice(0, INITIAL_LIMIT) : cands;
              visibleCands.forEach((cand, ci) => {
                listNode.appendChild(el("button", {
                  className: `mention-item${ci === activeIdx ? " active" : ""}`,
                  onMousedown: (e) => { e.preventDefault(); applyMentionPick(cand); }
                }, [
                  cand.isGroupRef ? el("span", { style: { display: "inline-flex", color: "var(--fg-2)" } }, [uiSvgNode("users", 16)]) : makeWxAvatar(cand.name, false, true, cand.wxid || "", 0, cand.avatar || ""),
                  el("span", { style: { fontWeight: "600", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }, text: cand.name }),
                  el("span", {
                    className: "mention-item-meta",
                    text: cand.isGroupRef ? (cand.hasCard ? "群生态档案" : "本群总览") : (cand.hasCard ? `已建档 · ${cand.count}条` : `${cand.count}条发言`)
                  })
                ]));
              });
              if (shouldCap) {
                listNode.appendChild(el("button", {
                  className: "mention-load-more",
                  text: `展开剩余 ${cands.length - INITIAL_LIMIT} 位成员（共 ${cands.length} 项）`,
                  onMousedown: (e) => {
                    e.preventDefault();
                    if (UI.mentionMenu) {
                      UI.mentionMenu.showAll = true;
                      fillMentionList();
                    }
                  }
                }));
              }
            }

            fillMentionList();

            const searchInput = el("input", {
              id: "mention-search-input",
              className: "mention-search-input",
              type: "text",
              placeholder: `搜索群成员（共 ${totalMemberCount} 人）...`,
              value: UI.mentionMenu.query || "",
              onInput: (e) => {
                if (!UI.mentionMenu) return;
                UI.mentionMenu.query = e.target.value;
                UI.mentionMenu.activeIdx = 0;
                fillMentionList();
              },
              onKeydown: (e) => {
                if (!UI.mentionMenu) return;
                const cands = getMentionCandidates(UI.mentionMenu.query);
                if (e.key === "ArrowDown" && cands.length) {
                  e.preventDefault();
                  UI.mentionMenu.activeIdx = (UI.mentionMenu.activeIdx + 1) % cands.length;
                  fillMentionList();
                  const act = listNode.querySelector(".mention-item.active");
                  if (act) act.scrollIntoView({ block: "nearest" });
                  return;
                }
                if (e.key === "ArrowUp" && cands.length) {
                  e.preventDefault();
                  UI.mentionMenu.activeIdx = (UI.mentionMenu.activeIdx - 1 + cands.length) % cands.length;
                  fillMentionList();
                  const act = listNode.querySelector(".mention-item.active");
                  if (act) act.scrollIntoView({ block: "nearest" });
                  return;
                }
                if (e.key === "Enter" && cands.length) {
                  e.preventDefault();
                  applyMentionPick(cands[UI.mentionMenu.activeIdx] || cands[0]);
                  return;
                }
                if (e.key === "Escape") {
                  e.preventDefault();
                  UI.mentionMenu = null;
                  render();
                  setTimeout(() => { const ta = document.getElementById("copilot-input"); if (ta) ta.focus(); }, 10);
                }
              }
            });

            return el("div", { className: "mention-popup" }, [
              el("div", { className: "mention-popup-header" }, [
                searchInput,
                countBadge,
                el("button", {
                  className: "mention-close-btn",
                  title: "关闭 (Esc)",
                  text: "×",
                  onMousedown: (e) => {
                    e.preventDefault();
                    UI.mentionMenu = null;
                    render();
                  }
                })
              ]),
              listNode
            ]);
          })() : null,
          globalMentionMenuActive ? renderTopicMentionMegaPanel(threadKey, applyGlobalRefPick) : null,
          el("div", { className: "copilot-memory-bar" }, [
            (baseProf && baseProf.exists)
              ? el("span", { className: "copilot-memory-pill", text: UI.copilotFullScan ? "全库深扫" : (isGroup ? "群档案+近60条" : "档案+近60条") })
              : el("span", { text: UI.copilotFullScan ? "全库深扫" : "近 60 条" }),
            el("div", { style: { display: "flex", alignItems: "center", gap: "4px", flexWrap: "wrap", justifyContent: "flex-end" } }, [
              el("button", {
                className: `btn btn-xs${UI.copilotFullScan ? " btn-primary" : ""}`,
                text: UI.copilotFullScan ? "深扫:开" : "全库深扫",
                title: "开启后副驾驶将直连原库通读全部历史记录（自动去噪分段，上限60万Tokens）",
                onClick: () => {
                  UI.copilotFullScan = !UI.copilotFullScan;
                  if (UI.copilotFullScan) showToast("已开启副驾驶「全库深扫」：下次提问将直读全量历史记录");
                  render();
                }
              }),
              isGroup ? el("button", {
                className: `btn btn-xs${UI.mentionMenu ? " btn-primary" : ""}`,
                text: "@ 成员",
                title: "在句中嵌入本群成员档案引用（支持搜索全部群成员，自动带前10句+后10句上下文）",
                onClick: () => {
                  UI.topicMentionMenu = null;
                  UI.mentionMenu = UI.mentionMenu ? null : { query: "", activeIdx: 0, showAll: false };
                  if (UI.mentionMenu) fetchGroupMembersForMention(selected);
                  render();
                  if (UI.mentionMenu) {
                    setTimeout(() => { const inp = document.getElementById("mention-search-input"); if (inp) inp.focus(); }, 15);
                  }
                }
              }) : null,
              el("button", {
                className: `btn btn-xs${globalMentionMenuActive ? " btn-primary" : ""}`,
                text: "@ 全域引用",
                title: "跨模块引用 AI 助理简报、四象限待办、知识库笔记、其他微信/QQ群与人",
                onClick: (e) => {
                  e.stopPropagation();
                  UI.mentionMenu = null;
                  if (globalMentionMenuActive) UI.topicMentionMenu = null;
                  else openTopicMentionPanel(threadKey, "", "rail");
                  render();
                }
              }),
              el("button", {
                className: `btn btn-xs${authCount > 0 ? " btn-primary" : ""}`,
                text: authCount > 0 ? `附件(${authCount})` : "附件授权",
                title: "打开本会话附件分类授权面板（图片/视频/音频/文件），勾选即授权 AI 读取，取消即撤回",
                onClick: () => openAttachmentAuthModal(selected, cleanSelected)
              })
            ])
          ]),
          el("div", { className: "copilot-composer", style: { borderTop: "none", padding: "8px 10px 10px 10px" } }, [
            el("div", { className: "composer-box", style: { flex: 1, padding: "8px 10px 7px 10px" } }, [
              el("div", { className: "composer-hl-wrap" }, [copilotGhostEl, copilotHl, cInput]),
              renderPendingUploadsTray(threadKey),
              el("div", { className: "composer-toolbar", style: { justifyContent: "space-between", gap: "6px" } }, [
                el("div", { style: { display: "flex", alignItems: "center", gap: "4px" } }, [
                  el("button", {
                    className: "composer-icon-btn",
                    
                    title: "上传本机附件（图片、文档、音频、视频），也支持直接粘贴截图",
                    onClick: () => pickUploadFiles(threadKey)
            }, [uiSvgNode("attach", 16)]),
                  el("button", {
                    id: "copilot-cycle-btn",
                    className: "ghost-cycle-btn",
                    style: { display: copilotDraftVal ? "none" : "inline-flex" },
                    title: "换一条推荐问题（不输入直接按回车或点发送即可提问，按 Tab 填入修改）",
                    text: "↻ 换推荐",
                    onClick: () => cycleGhost(copilotGhostArea)
                  })
                ]),
                el("div", { style: { display: "flex", alignItems: "center", gap: "6px", marginLeft: "auto" } }, [
                  ...buildModelPickerControl("copilot::" + selected, "up", true),
                  buildSendOrStopBtn(sendCopilotNow, threadKey)
                ])
              ])
            ])
          ])
        ])
      ]);
    }
  }

  const swapped = !!(copilotCol && UI.copilotSwapped);
  const chatPaneNode = el("div", { className: `wx-chat-pane${swapped ? " is-side" : ""}` }, [
    el("div", {
      className: `wx-canvas${isQq ? " qq-mode" : ""}`,
      id: "wx-chat-canvas",
      onScroll: (e) => {
        const cv = e.currentTarget;
        if (!cv || kw || tl.totalCount <= rawMsgs.length) return;
        if (UI.loadingTimelineChat === selected) return;
        const nowMs = Date.now();
        if (nowMs - (UI._lastAutoLoadOlderMs || 0) < 650) return;
        if (nowMs - (UI._chatEnteredAtMs || 0) < 500) return;
        if (cv.scrollTop <= 72 && cv.scrollHeight > cv.clientHeight + 20) {
          triggerLoadOlderMsgs(cv);
        }
      }
    }, canvasNodes)
  ]);

  if (copilotCol) {
    if (swapped) {
      copilotCol.classList.add("is-main");
      chatPaneNode.style.width = `${UI.rightPanelWidth}px`;
    } else {
      copilotCol.style.width = `${UI.rightPanelWidth}px`;
    }
  }

  return el("section", { className: "main-pane" }, [
    header,
    el("div", { className: "wx-workspace-body" }, swapped
      ? [copilotCol, makeRightPanelResizer(".wx-chat-pane"), chatPaneNode]
      : [chatPaneNode, copilotCol ? makeRightPanelResizer(".copilot-col") : null, copilotCol]
    )
  ]);
}

