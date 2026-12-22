/* Column 3: Cherry Studio Style Hierarchical Settings */
const YINGXI_RELAY = {
  key: "preset::yingxi",
  name: "应汐云中转",
  siteUrl: "https://yingxi.org",
  baseUrl: "https://yingxi.org/v1",
  rootUrl: "https://yingxi.org",
  protocol: "openai",
  hint: "国内直连，支持按中转站分组配置多组 API Key，每组独立拉取 Claude / GPT / Gemini 与图片、视频等真实模型"
};
const YINGXI_GROUP_PRESETS = ["主力对话组", "官转高端组", "特惠轻量组", "图片视频组", "默认分组"];
const PRESET_PROVIDERS = [YINGXI_RELAY];

function isYingxiRelayProvider(cp) {
  if (!cp) return false;
  return String(cp.baseUrl || "").toLowerCase().includes("yingxi.org") || String(cp.name || "").includes("应汐云");
}

function extractYingxiGroupLabel(fullName) {
  const cleaned = String(fullName || "").replace(/^应汐云(?:中转)?[\s·\-_/|]*/, "").trim();
  return cleaned || "默认分组";
}

function classifyRelayModelFamily(modelId) {
  const m = String(modelId || "").toLowerCase();
  if (/claude|sonnet|opus|haiku/.test(m)) return "Claude";
  if (/gpt|o1|o3|o4|chatgpt|codex/.test(m)) return "GPT";
  if (/gemini|gemma/.test(m)) return "Gemini";
  if (/deepseek/.test(m)) return "DeepSeek";
  if (/flux|dall|midjourney|mj|kling|sora|veo|runway|vidu|jimeng|seedance|seedream|imagen|video|image|recraft|ideogram|wanx|hailuo|minimax-video|luma|pika/.test(m)) return "图片/视频";
  return "其他";
}

function relayModelIconKey(modelId) {
  const fam = classifyRelayModelFamily(modelId);
  if (fam === "Claude") return "claude";
  if (fam === "Gemini") return "gemini";
  if (fam === "DeepSeek") return "deepseek";
  return "openai";
}

function startBrowserOAuth(providerId) {
  if (!providerId) return;
  if (UI.oauthLoggingMap[providerId]) {
    delete UI.oauthLoggingMap[providerId];
    render();
    return;
  }
  UI.oauthLoggingMap[providerId] = true;
  showToast("正在拉起系统浏览器进行官方授权，请在浏览器点击同意（再点此按钮可重置状态）...");
  render();
  post("chatSend", {
    reqId: "oauth_" + Date.now(),
    channel: "oauth::" + providerId,
    chatName: "",
    scene: "oauth_login",
    engine: "",
    model: "",
    message: providerId,
    history: []
  });
}

function selectSettingsProvider(key, preName = "", preUrl = "", preProto = "openai") {
  UI.selectedProviderKey = key;
  UI.provNameDraft = preName;
  UI.provUrlDraft = preUrl;
  UI.provProtoDraft = preProto || "openai";
  UI.provKeyDraft = "";
  UI.provManualDraft = "";
  UI.showProvKeyPlain = false;
  render();
}

async function checkOrUpgradeOfficialClis(target = "all") {
  if (UI.upgradingCli) return;
  UI.upgradingCli = true;
  showToast("正在检查并更新官方 CLI（agy / codex / claude）及最新模型目录...");
  render();
  try {
    const resp = await fetch("http://127.0.0.1:18791/cli/upgrade", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ target })
    });
    const data = await resp.json();
    if (data && data.ok) {
      if (data.modelCatalog) S.modelCatalog = data.modelCatalog;
      post("refreshModelCatalog");
      showToast(`${data.summary || "官方 CLI 版本与最新模型清单已同步"}`);
    } else {
      showToast(`检查更新失败：${(data && data.error) || "请稍后重试"}`);
    }
  } catch (ex) {
    showToast(`请求失败：${ex && ex.message ? ex.message : ex}`);
  } finally {
    UI.upgradingCli = false;
    render();
  }
}

function renderSettingsMain() {
  const rawTab = UI.settingsTab || "models";
  const tab = (rawTab === "providers" || rawTab === "accounts") ? "models" : rawTab;
  const subTab = (UI.modelSubTab === "api" || UI.modelSubTab === "oauth" || UI.modelSubTab === "dispatch") ? UI.modelSubTab : "dispatch";
  const customProvs = (S.modelCatalog && S.modelCatalog.customProviders) || [];
  const yxRelays = customProvs.filter(isYingxiRelayProvider);
  const yxTotalModels = yxRelays.reduce((acc, p) => acc + ((p.models && p.models.length) || 0), 0);
  const accounts = (S.modelCatalog && S.modelCatalog.officialAccounts) || [];

  // Unified Tab 1: 模型与渠道 (3 clean in-app sub-tabs: 模块统一调度 / 官方CLI登录 / API模式)
  if (tab === "models") {
    const header = renderMainHeader("模型与渠道管理", "支持按功能模块独立记忆与集中调度模型，局部切换绝不串改全局", [
      el("button", { className: "btn btn-xs btn-soft", text: "刷新全部状态", onClick: () => post("refreshModelCatalog") })
    ]);

    const subBar = el("div", { className: "settings-subtabs" }, [
      { k: "dispatch", t: `模块模型调度 (${MODULE_MODEL_DEFS.length})` },
      { k: "oauth", t: `官方 CLI 登录 (${accounts.filter(a => a.ready).length}/${accounts.length})` },
      { k: "api", t: `API 模式 (${yxRelays.length ? `${yxRelays.length} 组 · ${yxTotalModels} 模型` : "未接入"})` }
    ].map(st => el("button", {
      className: `settings-subtab${subTab === st.k ? " active" : ""}`,
      text: st.t,
      onClick: () => { UI.modelSubTab = st.k; render(); }
    })));

    let contentNode = null;

    if (subTab === "dispatch") {
      const readyInlines = ((S.modelCatalog && S.modelCatalog.inlineModels) || []).filter(x => x.ready);
      const curFallback = getSessionModelEntry("__global__");
      contentNode = el("div", { style: { display: "flex", flexDirection: "column", gap: "14px" } }, [
        el("div", { className: "setting-card" }, [
          el("div", { style: { display: "flex", alignItems: "center", justifyContent: "space-between", gap: "12px", flexWrap: "wrap", marginBottom: "6px" } }, [
            el("div", {}, [
              el("h3", { text: "各模块模型统一调度与记忆中心" }),
              el("p", { className: "setting-desc", style: { marginBottom: "0" }, text: "为 7 大功能模块分别指定并记住专属模型：在任意模块右下角切换模型时仅更新该模块记忆，绝不会把其他模块的模型一并改掉；后台简报与批量剖析任务也会自动读取此处分配的模型。" })
            ]),
            el("div", { style: { display: "flex", alignItems: "center", gap: "8px", flexWrap: "wrap" } }, [
              el("span", { style: { fontSize: "12px", color: "var(--fg-muted)", fontWeight: "600" }, text: "一键统一全模块为：" }),
              ...buildModelPickerControl("__dispatch_all__", "down", true)
            ])
          ]),
          (() => {
            // If user picked a model on __dispatch_all__, apply to all 7 slots immediately
            if (S.sessionModels && S.sessionModels.__dispatch_all__) {
              const pickedId = S.sessionModels.__dispatch_all__;
              delete S.sessionModels.__dispatch_all__;
              const hit = readyInlines.find(x => x.id === pickedId);
              if (hit) setTimeout(() => setAllModulesModel(hit), 0);
            }
            return null;
          })(),
          el("div", { style: { borderTop: "1px solid var(--border)", marginTop: "10px", paddingTop: "4px" } },
            MODULE_MODEL_DEFS.map(def => {
              const slotKey = `module::${def.key}`;
              const curEntry = getSessionModelEntry(slotKey);
              const isExplicit = !!(S.moduleModels && S.moduleModels[def.key]);
              const sessionOverrideCnt = Object.keys(S.sessionModels || {}).filter(sk => sk !== "__global__" && sk !== "__dispatch_all__" && inferModuleSlotFromSessionKey(sk) === def.key && S.sessionModels[sk] !== curEntry.id).length;
              return el("div", { className: "mod-dispatch-row" }, [
                el("div", { style: { display: "flex", alignItems: "flex-start", gap: "10px", minWidth: 0, flex: 1 } }, [
                  el("span", { style: { display: "inline-flex", paddingTop: "2px", color: "var(--fg-2)" } }, [iconNode(def.icon, 18, "models")]),
                  el("div", { style: { minWidth: 0 } }, [
                    el("div", { style: { display: "flex", alignItems: "center", gap: "7px", flexWrap: "wrap" } }, [
                      el("span", { className: "setting-label", text: def.label }),
                      el("span", {
                        className: `tc-pill ${isExplicit ? "done" : "skip"}`,
                        text: isExplicit ? "✓ 已独立记忆" : `跟随默认 (${curFallback.name})`
                      }),
                      sessionOverrideCnt > 0 ? el("button", {
                        className: "btn btn-xs",
                        title: "清除该模块下个别单聊/单话题的临时模型覆盖，统一回到模块记忆模型",
                        text: `重置 ${sessionOverrideCnt} 个单会话覆盖`,
                        onClick: () => setModuleModel(def.key, curEntry, { clearSessionOverrides: true })
                      }) : null
                    ]),
                    el("div", { className: "setting-hint", text: `${def.desc} · 当前渠道：${curEntry.provider || "未配置"}` })
                  ])
                ]),
                el("div", { style: { display: "flex", alignItems: "center", gap: "6px", flexShrink: 0 } }, [
                  ...buildModelPickerControl(slotKey, "down", false)
                ])
              ]);
            })
          )
        ])
      ]);
    } else if (subTab === "api") {
      let selKey = UI.selectedProviderKey || (yxRelays.length ? `yingxi::${yxRelays[0].id}` : "yingxi::new");
      const matchedGroup = yxRelays.find(cp => `yingxi::${cp.id}` === selKey || `custom::${cp.id}` === selKey) || null;
      const isNewGroup = !matchedGroup;
      if (isNewGroup) selKey = "yingxi::new";

      const selectRelayGroup = (nextKey, grpObj = null) => {
        UI.selectedProviderKey = nextKey;
        UI.provNameDraft = grpObj ? extractYingxiGroupLabel(grpObj.name) : "";
        UI.provProtoDraft = (grpObj && grpObj.protocol) || "openai";
        UI.provKeyDraft = "";
        UI.provManualDraft = "";
        UI.showProvKeyPlain = false;
        UI.yxModelSearch = "";
        UI.yxModelFamily = "全部";
        render();
      };

      const activeGroupLabel = (UI.provNameDraft !== undefined && UI.provNameDraft !== null && (isNewGroup || UI.provNameDraft !== ""))
        ? UI.provNameDraft
        : (matchedGroup ? extractYingxiGroupLabel(matchedGroup.name) : "");
      const activeProto = UI.provProtoDraft || (matchedGroup ? (matchedGroup.protocol || "openai") : "openai");
      const activeEndpoint = activeProto === "openai" ? YINGXI_RELAY.baseUrl : YINGXI_RELAY.rootUrl;
      const protoLabels = { openai: "OpenAI 兼容 (/v1)", anthropic: "Claude 原生", gemini: "Gemini 原生" };

      const brandBanner = el("div", {
        style: {
          display: "flex", alignItems: "center", justifyContent: "space-between", gap: "12px", flexWrap: "wrap",
          padding: "12px 15px", borderRadius: "12px", marginBottom: "12px",
          background: "linear-gradient(135deg, rgba(37, 99, 235, 0.08) 0%, rgba(96, 165, 250, 0.03) 100%)",
          border: "1px solid rgba(37, 99, 235, 0.22)"
        }
      }, [
        el("div", { style: { display: "flex", alignItems: "center", gap: "10px", minWidth: 0, flex: 1 } }, [
          (typeof yingxiEmblemSvg === "function") ? yingxiEmblemSvg(24) : modelIconNode("gemini", 24),
          el("div", { style: { minWidth: 0 } }, [
            el("div", { style: { fontSize: "15.5px", fontWeight: "700", display: "flex", alignItems: "center", gap: "8px", flexWrap: "wrap" } }, [
              el("span", { text: YINGXI_RELAY.name }),
              el("span", { className: "pill pill-due", text: "官方直连 · 支持多分组令牌" }),
              el("code", { style: { fontSize: "11.5px", color: "var(--accent)", background: "rgba(37,99,235,0.09)", padding: "2px 7px", borderRadius: "6px" }, text: YINGXI_RELAY.baseUrl })
            ]),
            el("div", { style: { fontSize: "12px", color: "var(--fg-muted)", marginTop: "3px" }, text: YINGXI_RELAY.hint })
          ])
        ]),
        el("div", { style: { display: "flex", alignItems: "center", gap: "7px", flexWrap: "wrap", flexShrink: 0 } }, [
          el("span", {
            className: `model-status-tag${yxRelays.length ? "" : " warn"}`,
            text: yxRelays.length ? `已接入 ${yxRelays.length} 组 · ${yxTotalModels} 模型` : "尚未接入分组 Key"
          }),
          yxRelays.length > 0 ? el("button", {
            className: "btn btn-xs btn-soft",
            text: "一键刷新全部分组",
            title: "依次重新拉取所有已配置分组的最新模型列表",
            onClick: () => {
              yxRelays.forEach((p, idx) => setTimeout(() => post("fetchProviderModels", { providerId: p.id }), idx * 350));
              showToast(`正在依次刷新 ${yxRelays.length} 个应汐云分组的模型列表...`);
            }
          }) : null,
          el("button", {
            className: "btn btn-xs btn-soft",
            text: "前往 yingxi.org 获取令牌",
            onClick: () => post("openUrl", { url: YINGXI_RELAY.siteUrl })
          }),
          el("button", {
            className: "btn btn-xs btn-primary",
            text: "＋ 新增分组 Key",
            onClick: () => selectRelayGroup("yingxi::new", null)
          })
        ])
      ]);

      const leftCol = el("div", { className: "provider-list-col" }, [
        el("div", { style: { fontSize: "11px", fontWeight: "700", color: "var(--fg-muted)", padding: "4px 8px" }, text: `应汐云分组令牌（${yxRelays.length} 组）` }),
        ...(yxRelays.length
          ? yxRelays.map(cp => {
              const gLbl = extractYingxiGroupLabel(cp.name);
              const mCnt = (cp.models || []).length;
              const isAct = selKey === `yingxi::${cp.id}`;
              return el("button", {
                className: `provider-item${isAct ? " active" : ""}`,
                style: { alignItems: "flex-start", padding: "9px 10px" },
                onClick: () => selectRelayGroup(`yingxi::${cp.id}`, cp)
              }, [
                el("div", { style: { minWidth: 0, flex: 1, textAlign: "left" } }, [
                  el("div", { style: { display: "flex", alignItems: "center", justifyContent: "space-between", gap: "6px" } }, [
                    el("span", { style: { fontWeight: "700", fontSize: "12.5px", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }, text: gLbl }),
                    el("span", { className: "prov-dot on", style: { flexShrink: 0 }, title: `已同步 ${mCnt} 个真实模型` })
                  ]),
                  el("div", { style: { fontSize: "11px", color: "var(--fg-muted)", marginTop: "3px", display: "flex", alignItems: "center", justifyContent: "space-between", gap: "6px" } }, [
                    el("span", { style: { fontFamily: "ui-monospace, SFMono-Regular, Menlo, monospace", fontSize: "10.5px" }, text: cp.maskedKey || "sk-***" }),
                    el("span", { style: { fontWeight: "600", color: mCnt ? "var(--accent)" : "var(--fg-muted)" }, text: `${mCnt} 模型` })
                  ])
                ])
              ]);
            })
          : [el("div", { style: { fontSize: "11.5px", color: "var(--fg-muted)", padding: "10px 8px", lineHeight: "1.5" }, text: "尚未添加分组 Key。点击下方按钮或在右侧填入第一组 API Key 即可开始使用。" })]),
        el("button", {
          className: `provider-item${isNewGroup ? " active" : ""}`,
          style: { marginTop: "6px", borderTop: "1px solid var(--border)", paddingTop: "10px", color: "var(--accent)", fontWeight: "600" },
          text: "＋ 新增分组 API Key",
          onClick: () => selectRelayGroup("yingxi::new", null)
        })
      ]);

      const groupNameIn = el("input", {
        className: "field-input",
        placeholder: "输入分组名称（如：主力对话组 / 官转高端组 / 特惠轻量组 / 图片视频组）",
        value: activeGroupLabel,
        onInput: e => { UI.provNameDraft = e.target.value; }
      });
      groupNameIn.value = activeGroupLabel;

      const keyIn = el("input", {
        className: "field-input",
        type: UI.showProvKeyPlain ? "text" : "password",
        placeholder: matchedGroup && matchedGroup.maskedKey
          ? `当前已保存 ${matchedGroup.maskedKey}（留空保持不变，或粘贴新 Key 覆盖）`
          : "粘贴该分组在 yingxi.org 对应的 API Key（sk-...，仅存在本机 0600 私有文件）",
        value: UI.provKeyDraft,
        onInput: e => { UI.provKeyDraft = e.target.value; }
      });
      keyIn.value = UI.provKeyDraft;

      const manualIn = el("input", {
        className: "field-input",
        placeholder: "可选：手动补充该组模型 ID（逗号分隔；一般留空自动拉取即可）",
        value: UI.provManualDraft,
        onInput: e => { UI.provManualDraft = e.target.value; }
      });
      manualIn.value = UI.provManualDraft;

      const fetchedModels = matchedGroup ? (matchedGroup.models || []) : [];
      const curSearch = String(UI.yxModelSearch || "").trim().toLowerCase();
      const famCounts = {};
      fetchedModels.forEach(mid => {
        const f = classifyRelayModelFamily(mid);
        famCounts[f] = (famCounts[f] || 0) + 1;
      });
      const availFams = ["全部", ...["Claude", "GPT", "Gemini", "DeepSeek", "图片/视频", "其他"].filter(f => famCounts[f] > 0)];
      const activeFam = availFams.includes(UI.yxModelFamily) ? UI.yxModelFamily : "全部";
      const filteredModels = fetchedModels.filter(mid => {
        if (activeFam !== "全部" && classifyRelayModelFamily(mid) !== activeFam) return false;
        if (curSearch && !String(mid).toLowerCase().includes(curSearch)) return false;
        return true;
      });

      const modelSearchIn = el("input", {
        id: "yx-group-model-search",
        className: "field-input",
        style: { flex: "1", minWidth: "170px", padding: "5px 9px", fontSize: "12px" },
        placeholder: `搜索本组 ${fetchedModels.length} 个模型（如 claude / gpt / gemini / kling）...`,
        value: UI.yxModelSearch || "",
        onInput: e => { UI.yxModelSearch = e.target.value; render(); }
      });
      modelSearchIn.value = UI.yxModelSearch || "";

      const rightCol = el("div", { className: "provider-detail-card" }, [
        el("div", { style: { display: "flex", alignItems: "center", justifyContent: "space-between", gap: "8px", flexWrap: "wrap" } }, [
          el("div", { style: { fontSize: "15px", fontWeight: "700", display: "flex", alignItems: "center", gap: "8px", flexWrap: "wrap" } }, [
            el("span", { text: isNewGroup ? "＋ 新增应汐云分组 Key" : `分组：${extractYingxiGroupLabel(matchedGroup.name)}` }),
            el("span", { className: "pill pill-due", text: protoLabels[activeProto] || "OpenAI 兼容 (/v1)" })
          ]),
          el("span", {
            className: `model-status-tag${matchedGroup ? "" : " warn"}`,
            text: matchedGroup ? `本组已同步 ${fetchedModels.length} 个真实模型` : "待保存"
          })
        ]),
        el("div", {}, [
          el("div", { style: { fontSize: "11.5px", fontWeight: "600", marginBottom: "5px", display: "flex", alignItems: "center", justifyContent: "space-between" } }, [
            el("span", { text: "分组名称（将在模型选择器中作为子分组展示，方便区分计费/渠道）" }),
            el("code", { style: { fontSize: "11px", color: "var(--fg-muted)" }, text: activeEndpoint })
          ]),
          groupNameIn,
          el("div", { style: { display: "flex", gap: "5px", flexWrap: "wrap", alignItems: "center", marginTop: "6px" } }, [
            el("span", { style: { fontSize: "11px", color: "var(--fg-muted)" }, text: "常用分组名：" }),
            ...YINGXI_GROUP_PRESETS.map(gn => el("button", {
              className: `chip${activeGroupLabel === gn ? " active" : ""}`,
              text: gn,
              onClick: () => { UI.provNameDraft = gn; render(); }
            }))
          ])
        ]),
        el("div", {}, [
          el("div", { style: { fontSize: "11.5px", fontWeight: "600", marginBottom: "4px" }, text: "该分组对应的 API Key（来自 yingxi.org 令牌管理）" }),
          el("div", { style: { display: "flex", gap: "6px" } }, [
            keyIn,
            el("button", { className: "btn btn-xs", text: UI.showProvKeyPlain ? "隐藏" : "显示", onClick: () => { UI.showProvKeyPlain = !UI.showProvKeyPlain; render(); } })
          ])
        ]),
        el("div", { style: { display: "grid", gridTemplateColumns: "auto 1fr", gap: "10px", alignItems: "end" } }, [
          el("div", {}, [
            el("div", { style: { fontSize: "11.5px", fontWeight: "600", marginBottom: "4px", color: "var(--fg-muted)" }, text: "接入协议" }),
            el("div", { className: "segmented", style: { display: "inline-flex" } }, [
              { k: "openai", t: "OpenAI 兼容" },
              { k: "anthropic", t: "Claude 原生" },
              { k: "gemini", t: "Gemini 原生" }
            ].map(po => el("button", {
              className: `seg-btn${activeProto === po.k ? " active" : ""}`,
              text: po.t,
              onClick: () => { UI.provProtoDraft = po.k; render(); }
            })))
          ]),
          el("div", {}, [
            el("div", { style: { fontSize: "11.5px", fontWeight: "600", marginBottom: "4px", color: "var(--fg-muted)" }, text: "手动补充模型（可选）" }),
            manualIn
          ])
        ]),
        el("div", { style: { display: "flex", gap: "8px", flexWrap: "wrap", paddingTop: "4px" } }, [
          el("button", {
            className: "btn btn-primary btn-sm",
            text: matchedGroup ? "保存本组并同步模型" : "添加分组并拉取真实模型",
            onClick: () => {
              const k = UI.provKeyDraft.trim();
              if (!matchedGroup && !k) {
                showToast("请先粘贴该分组在 yingxi.org 获取的 API Key");
                return;
              }
              const rawLbl = String(UI.provNameDraft || (matchedGroup ? extractYingxiGroupLabel(matchedGroup.name) : "")).trim();
              const cleanLbl = extractYingxiGroupLabel(rawLbl || `分组 ${yxRelays.length + 1}`);
              const finalName = `应汐云 · ${cleanLbl}`;
              const packedManual = UI.provManualDraft.trim()
                ? `[[PROTO:${activeProto}]] ${UI.provManualDraft.trim()}`
                : `[[PROTO:${activeProto}]]`;
              post("saveProvider", {
                id: matchedGroup ? matchedGroup.id : "",
                name: finalName,
                baseUrl: activeEndpoint,
                apiKey: k,
                manualModels: packedManual
              });
              UI.provKeyDraft = "";
              UI.provManualDraft = "";
              if (isNewGroup) UI.selectedProviderKey = "";
              showToast(`正在保存「${cleanLbl}」并拉取该分组真实模型...`);
              render();
            }
          }),
          matchedGroup ? el("button", {
            className: "btn btn-sm btn-soft",
            text: "重新拉取本组模型",
            onClick: () => {
              post("fetchProviderModels", { providerId: matchedGroup.id });
              showToast(`正在重新拉取「${extractYingxiGroupLabel(matchedGroup.name)}」模型列表...`);
            }
          }) : null,
          matchedGroup ? el("button", {
            className: "btn btn-sm btn-danger",
            style: { marginLeft: "auto" },
            text: "删除此分组",
            onClick: () => {
              post("deleteProvider", { providerId: matchedGroup.id });
              UI.selectedProviderKey = "";
              UI.provNameDraft = "";
              UI.provKeyDraft = "";
              UI.provManualDraft = "";
              render();
            }
          }) : null
        ]),
        el("div", { style: { borderTop: "1px solid var(--border)", paddingTop: "10px" } }, [
          el("div", { style: { display: "flex", alignItems: "center", justifyContent: "space-between", gap: "8px", flexWrap: "wrap", marginBottom: "8px" } }, [
            el("div", { style: { fontSize: "12px", fontWeight: "700" }, text: `本组真实模型清单（${filteredModels.length}${filteredModels.length !== fetchedModels.length ? ` / ${fetchedModels.length}` : ""}）` }),
            fetchedModels.length ? el("span", { style: { fontSize: "11px", color: "var(--fg-muted)" }, text: "点击任意模型可复制 ID · 在对话右下角或「模块模型调度」中按分组选用" }) : null
          ]),
          fetchedModels.length > 0 ? el("div", { style: { display: "flex", gap: "6px", flexWrap: "wrap", alignItems: "center", marginBottom: "8px" } }, [
            modelSearchIn,
            ...availFams.map(fm => el("button", {
              className: `btn btn-xs${activeFam === fm ? " btn-primary" : " btn-soft"}`,
              text: fm === "全部" ? `全部 (${fetchedModels.length})` : `${fm} (${famCounts[fm] || 0})`,
              onClick: () => { UI.yxModelFamily = fm; render(); }
            }))
          ]) : null,
          filteredModels.length
            ? el("div", { className: "prov-model-grid", style: { maxHeight: "230px", overflowY: "auto", paddingRight: "2px" } }, filteredModels.map(mid =>
                el("button", {
                  className: "prov-model-chip",
                  style: { display: "inline-flex", alignItems: "center", gap: "5px", cursor: "pointer", border: "1px solid var(--border)" },
                  title: `点击复制模型 ID：${mid}`,
                  onClick: () => {
                    if (typeof copyText === "function") copyText(mid);
                    else if (navigator.clipboard) navigator.clipboard.writeText(mid);
                    showToast(`已复制模型 ID：${mid}`);
                  }
                }, [
                  modelIconNode(relayModelIconKey(mid), 13),
                  el("span", { text: mid })
                ])
              ))
            : el("div", {
                style: { fontSize: "12px", color: "var(--fg-muted)", padding: "8px 0" },
                text: fetchedModels.length
                  ? "当前筛选条件下暂无匹配模型，试试清空搜索词或切回「全部」。"
                  : "填入本组 API Key 并保存后，将自动请求应汐云中转拉取该分组下所有真实可用模型。"
              })
        ])
      ]);

      contentNode = el("div", { style: { display: "flex", flexDirection: "column" } }, [
        brandBanner,
        el("div", { className: "provider-split" }, [leftCol, rightCol])
      ]);
    } else if (subTab === "oauth") {
      contentNode = el("div", { className: "setting-card" }, [
        el("div", { style: { display: "flex", alignItems: "center", justifyContent: "space-between", gap: "10px", flexWrap: "wrap", marginBottom: "4px" } }, [
          el("h3", { style: { margin: 0 }, text: "官方账号 CLI 登录与版本管理（全程无终端 · 后台无痕直连）" }),
          el("button", {
            className: "btn btn-xs btn-soft",
            disabled: UI.upgradingCli,
            text: UI.upgradingCli ? "正在检查更新..." : "检查并更新官方 CLI 至最新版",
            title: "一键检查并升级本机 agy / codex / claude 官方 CLI 至最新版本并刷新最新模型目录",
            onClick: () => checkOrUpgradeOfficialClis("all")
          })
        ]),
        el("p", { className: "setting-desc", text: "直接拉起系统浏览器完成官方 OAuth 授权，自动同步最新官方模型（如 Antigravity CLI 的 Gemini 4 全系 / Claude 5.5、Codex CLI 的 GPT-6 / GPT-5.6）；后台自动注入系统代理并无痕清理临时会话。" }),
        ...accounts.map(acc => {
          const engMatch = acc.id === "codex" ? ["codex_cli"] : (acc.id === "gemini" ? ["agy_cli", "gemini_cli"] : ["claude_cli"]);
          const accModels = ((S.modelCatalog && S.modelCatalog.inlineModels) || []).filter(m => engMatch.includes(m.engine));
          const accFamMap = new Map();
          accModels.forEach(opt => {
            const fm = inferModelFamilyGroup(opt);
            if (!accFamMap.has(fm.key)) accFamMap.set(fm.key, { ...fm, items: [] });
            accFamMap.get(fm.key).items.push(opt);
          });
          const accFams = Array.from(accFamMap.values());
          return el("div", { className: "setting-row", style: { flexDirection: "column", alignItems: "stretch", gap: "10px" } }, [
            el("div", { style: { display: "flex", alignItems: "center", justifyContent: "space-between", gap: "10px" } }, [
              el("div", { style: { display: "flex", alignItems: "center", gap: "10px", minWidth: 0, flex: 1 } }, [
                modelIconNode(acc.icon, 22),
                el("div", { style: { minWidth: 0 } }, [
                  el("div", { className: "setting-label", style: { display: "flex", alignItems: "center", gap: "6px", flexWrap: "wrap" } }, [
                    el("span", { text: `${acc.name}${acc.modelCount ? ` · ${acc.modelCount} 个合并后模型` : ""}` }),
                    acc.cliVersion ? el("span", { className: "tc-pill stream", text: `${acc.cliName || "cli"} v${acc.cliVersion}` }) : null
                  ]),
                  el("div", { className: "setting-hint", text: `${acc.status} — ${acc.authType}` })
                ])
              ]),
              el("div", { style: { display: "flex", gap: "6px", flexShrink: 0 } }, [
                el("button", {
                  className: `btn btn-xs${acc.ready ? "" : " btn-primary"}`,
                  text: UI.oauthLoggingMap[acc.id] ? "授权中（点此取消）" : (acc.ready ? "重新授权" : "浏览器一键登录"),
                  onClick: () => startBrowserOAuth(acc.id)
                })
              ])
            ]),
            accFams.length ? el("div", { style: { display: "grid", gridTemplateColumns: accFams.length > 1 ? "repeat(auto-fit, minmax(240px, 1fr))" : "1fr", gap: "8px", paddingLeft: "32px" } },
              accFams.map(fg => el("div", { className: "model-family-tray", style: { margin: 0 } }, [
                el("div", { className: "model-family-tray-hdr" }, [
                  el("div", { style: { display: "inline-flex", alignItems: "center", gap: "6px" } }, [
                    modelIconNode(fg.icon, 14),
                    el("span", { text: fg.title })
                  ]),
                  el("span", { className: "model-menu-prov-cnt", text: `${fg.items.length}` })
                ]),
                el("div", { className: "prov-model-grid", style: { padding: "2px 4px 4px 4px" } }, fg.items.map(opt => {
                  const effTxt = (opt.efforts && opt.efforts.length) ? ` (${opt.efforts.map(e => getEffortMeta(e).short).join("/")})` : "";
                  return el("span", {
                    className: "prov-model-chip",
                    style: { cursor: "pointer" },
                    title: `点击将默认兜底模型设为 ${opt.name}`,
                    text: `${opt.name.replace(/\s*\((?:官方直连|Antigravity|OpenAI 官方)\)\s*$/, "")}${effTxt}`,
                    onClick: () => setSessionModel("__global__", opt)
                  });
                }))
              ]))
            ) : null
          ]);
        })
      ]);
    }

    return el("section", { className: "main-pane" }, [
      header,
      el("div", { className: "workspace-scroll" }, [
        el("div", { className: "settings-wrap", style: { maxWidth: "920px" } }, [
          subBar,
          contentNode
        ])
      ])
    ]);
  }

  // Tab 3: Unified Sync, Briefing Schedule, Nightly Quota & macOS Permissions
  if (tab === "sync") {
    const header = renderMainHeader("同步与定时调度中心", "统一管理微信/QQ 低磨损刷新、每日/每周简报定时、每晚冷启动配额与系统权限");
    const policySection = typeof renderTasksMain === "function" ? renderTasksMain("policy", true) : [];
    return el("section", { className: "main-pane" }, [
      header,
      el("div", { className: "workspace-scroll" }, [
        el("div", { className: "settings-wrap", style: { maxWidth: "860px", display: "flex", flexDirection: "column", gap: "14px" } }, [
          el("div", { className: "setting-card" }, [
            el("h3", { text: "微信 & QQ 低磨损实时同步与权限" }),
            el("p", { className: "setting-desc", text: "纯本地只读快照（QQ 仅拷 WAL 增量，未变更会话 0 写盘，绝不改微信/QQ 原库）。" }),
            el("div", { className: "setting-row" }, [
              el("div", {}, [
                el("div", { className: "setting-label", text: "同步触发策略（微信 + QQ 联动）" }),
                el("div", { className: "setting-hint", text: ((S.local.autoSyncIntervalSec ?? 900) === 0 ? "仅按需模式：切入或停留微信/QQ 页面时自动刷新，离开后后台零写盘" : "低磨损定时 + 停留微信/QQ 页面每 2 分钟自动刷新（QQ 仅拷 WAL 增量，未变更会话 0 写盘）") + (S.lastWxSyncTime ? `（上次刷新：${S.lastWxSyncTime}）` : "") })
              ]),
              el("select", {
                className: "field-input",
                style: { width: "195px" },
                onChange: e => post("setAutoSyncInterval", { seconds: parseInt(e.target.value, 10) })
              }, [
                { v: 900, t: "每 15 分钟定时（护盘推荐）" },
                { v: 1800, t: "每 30 分钟定时刷新" },
                { v: 300, t: "每 5 分钟定时刷新" },
                { v: 0, t: "仅切入/停留微信QQ时刷新" },
              ].map(o => el("option", { value: String(o.v), text: o.t, selected: (S.local.autoSyncIntervalSec ?? 900) === o.v })))
            ]),
            el("div", { className: "setting-row" }, [
              el("div", {}, [
                el("div", { className: "setting-label", text: "macOS 完全磁盘访问权限（必开一次）" }),
                el("div", { className: "setting-hint", text: "授予「四象限桌面看板.app」读取本地聊天数据库的只读权限后永久生效" })
              ]),
              el("button", { className: "btn btn-sm btn-soft", text: "打开权限设置", onClick: () => post("openFullDiskAccessSettings") })
            ]),
            el("div", { className: "setting-row" }, [
              el("div", {}, [el("div", { className: "setting-label", text: "立即双端增量同步微信与 QQ" }), el("div", { className: "setting-hint", text: `已本地归档 ${S.wxChatCount} 个会话 / ${S.wxMsgCount} 条消息` })]),
              el("button", { className: "btn btn-primary btn-sm", text: S.isSyncingChat ? "同步中..." : "立即同步", disabled: S.isSyncingChat, onClick: () => post("syncChats") })
            ])
          ]),
          ...(Array.isArray(policySection) ? policySection : [])
        ])
      ])
    ]);
  }

  // Tab 4: Unified Source Rules & Blacklist/Whitelist (Briefing + Profiling + Sync)
  if (tab === "rules" && typeof renderTasksMain === "function") {
    return renderTasksMain("rules");
  }

  // Tab 5: Cross-Account Identity Graph
  if (tab === "identities" && typeof renderTasksMain === "function") {
    return renderTasksMain("identities");
  }

  // Tab 4: Appearance & Interaction
  const header = renderMainHeader("外观与交互偏好", "自定义界面主题、窗口置顶、开机自启与 Obsidian 知识库入口");
  return el("section", { className: "main-pane" }, [
    header,
    el("div", { className: "workspace-scroll" }, [
      el("div", { className: "settings-wrap", style: { maxWidth: "760px" } }, [
        el("div", { className: "setting-card" }, [
          el("h3", { text: "界面与窗口" }),
          el("div", { className: "setting-row" }, [
            el("div", {}, [el("div", { className: "setting-label", text: "主题风格" })]),
            el("div", { className: "segmented" }, [
              el("button", { className: `seg-btn${S.local.theme !== "dark" ? " active" : ""}`, text: "清爽浅色", onClick: () => post("setTheme", { theme: "light" }) }),
              el("button", { className: `seg-btn${S.local.theme === "dark" ? " active" : ""}`, text: "质感深色", onClick: () => post("setTheme", { theme: "dark" }) })
            ])
          ]),
          el("div", { className: "setting-row" }, [
            el("div", {}, [el("div", { className: "setting-label", text: "窗口置顶悬浮" })]),
            el("button", { className: `btn btn-sm${S.local.alwaysOnTop ? " btn-primary" : ""}`, text: S.local.alwaysOnTop ? "已开启置顶" : "常规窗口", onClick: () => post("toggleTopmost") })
          ]),
          el("div", { className: "setting-row" }, [
            el("div", {}, [el("div", { className: "setting-label", text: "开机自动启动" })]),
            el("button", { className: `btn btn-sm${S.autoStartEnabled ? " btn-primary" : ""}`, text: S.autoStartEnabled ? "已开启" : "未开启", onClick: () => post("toggleAutoStart") })
          ]),
          el("div", { className: "setting-row" }, [
            el("div", {}, [
              el("div", { className: "setting-label", text: "切到微信/QQ 后自动 ⌘V 粘贴（可选）" }),
              el("div", { className: "setting-hint", text: "默认关闭（零权限，切过去手按 ⌘V 回车）；开启后仅粘贴绝不自动发送" })
            ]),
            el("button", { className: `btn btn-sm${S.local.autoPasteOnSwitch ? " btn-primary" : ""}`, text: S.local.autoPasteOnSwitch ? "已开启自动粘贴" : "已关闭（推荐）", onClick: () => post("toggleAutoPaste") })
          ]),
          el("div", { className: "setting-row" }, [
            el("div", {}, [
              el("div", { className: "setting-label", text: `Obsidian 知识库（${(S.cfg && S.cfg.vaultName) || "应汐记忆库"}）` }),
              el("div", { className: "setting-hint", text: (S.cfg && S.cfg.vaultRoot) || "查看人物档案、群聊生态档案、对话复盘与永久资源库" })
            ]),
            el("div", { style: { display: "flex", gap: "6px", flexShrink: 0 } }, [
              el("button", {
                className: "btn btn-sm btn-soft",
                text: "更改位置",
                onClick: async () => {
                  const r = typeof onboardingPost === "function" ? await onboardingPost("/onboarding/pick_vault") : null;
                  if (r && r.ok) {
                    if (S.cfg) { S.cfg.vaultName = r.vaultName; S.cfg.vaultRoot = r.vaultPath; }
                    showToast(`已切换知识库至「${r.vaultName}」并登记到 Obsidian（重启应用生效全部路径）`);
                    render();
                  } else if (r && !r.cancelled) {
                    showToast(r.error || "切换失败");
                  }
                }
              }),
              el("button", { className: "btn btn-sm", text: "打开 Obsidian", onClick: () => post("openObsidian") })
            ])
          ])
        ])
      ])
    ])
  ]);
}

function _cleanSrcName(s) {
  return String(s || "").replace(/^\[(?:QQ|微信)[·:\-\s]*|\]$/gi, "").replace(/^\[QQ\]\s*/i, "").split(/[\/|｜]/)[0].trim();
}

function getSourceRuleStatus(chatName, username = "") {
  const clean = _cleanSrcName(chatName);
  const u = String(username || "").trim();
  const cfg = S.briefingConfig || {};
  const pol = (S.taskCenter && S.taskCenter.policy) || {};
  const matchArr = (arr) => (Array.isArray(arr) ? arr : []).some(x => {
    const xk = String(x.key || "").trim();
    const xt = _cleanSrcName(x.title || "");
    return (u && xk === u) || (clean && (xt === clean || xk === clean || xk === chatName));
  });
  if (matchArr(cfg.excludedSources) || matchArr(pol.blacklist)) return "exclude";
  if (matchArr(cfg.coreSources) || matchArr(pol.whitelist)) return "core";
  return "normal";
}

function quickTagSourceRule(chatName, username = "", platform = "", mode = "exclude", chatType = "group") {
  const clean = _cleanSrcName(chatName);
  if (!clean) return;
  const plat = platform || ((String(username || "").startsWith("qq_") || /^\[QQ/i.test(String(chatName || ""))) ? "qq" : "wechat");
  const key = String(username || clean).trim();
  const entry = { key, title: clean, platform: plat, chatType: chatType || "group", addedAt: new Date().toISOString().slice(0, 10) };
  const isSame = (x) => {
    const xk = String(x.key || "").trim();
    const xt = _cleanSrcName(x.title || "");
    return (key && xk === key) || (clean && (xt === clean || xk === clean));
  };

  // 1) Update briefing_config (coreSources / excludedSources)
  const cfg = S.briefingConfig || {};
  let nextCore = (Array.isArray(cfg.coreSources) ? cfg.coreSources : []).filter(x => !isSame(x));
  let nextExcl = (Array.isArray(cfg.excludedSources) ? cfg.excludedSources : []).filter(x => !isSame(x));
  if (mode === "core") nextCore = [entry, ...nextCore];
  else if (mode === "exclude") nextExcl = [entry, ...nextExcl];
  if (typeof saveBriefingConfigPatch === "function") {
    saveBriefingConfigPatch({ coreSources: nextCore, excludedSources: nextExcl }, "");
  }

  // 2) Sync to task_manager sync_policy (whitelist / blacklist) so briefings + profiling share ONE source of truth
  const pol = (S.taskCenter && S.taskCenter.policy) || {};
  let nextWl = (Array.isArray(pol.whitelist) ? pol.whitelist : []).filter(x => !isSame(x));
  let nextBl = (Array.isArray(pol.blacklist) ? pol.blacklist : []).filter(x => !isSame(x));
  if (mode === "core") nextWl = [entry, ...nextWl];
  else if (mode === "exclude") nextBl = [{ ...entry, excludeSync: false }, ...nextBl];
  if (typeof saveSyncPolicyPatch === "function") {
    const toastMsg = mode === "exclude"
      ? `已将「${clean}」加入全局排除名单（后续简报与自动剖析均不再采集）`
      : (mode === "core" ? `已将「${clean}」设为核心必读信源` : `已恢复「${clean}」为常规信源`);
    saveSyncPolicyPatch({ whitelist: nextWl, blacklist: nextBl }, toastMsg);
  }
}

function renderBriefingSections(md) {
  const parsed = parseBriefingMarkdown(md || "");
  const nodes = [];
  if (parsed.metaLine) {
    nodes.push(el("div", { style: { fontSize: "12px", color: "var(--fg-muted)" }, text: parsed.metaLine }));
  }
  parsed.sections.forEach(sec => {
    const secBody = [el("h4", { className: "brf-h2", text: sec.title })];
    if (sec.items.length) {
      secBody.push(el("div", { className: "brf-grid" }, sec.items.map(item => {
        const srcInfo = detectBriefingCardSource(item);
        const srcClean = srcInfo ? _cleanSrcName(srcInfo.detail) : "";
        const srcStatus = srcClean ? getSourceRuleStatus(srcClean) : "normal";
        return el("div", { className: `brf-item-card${srcInfo ? " has-corner-src" : ""}` }, [
          el("div", { className: "brf-item-title", text: item.title }),
          ...item.lines.map(ln => el("div", { className: "brf-item-line" }, [renderFormattedLine(ln)])),
          srcInfo ? el("div", { className: "brf-src-corner", style: { display: "flex", alignItems: "center", gap: "5px" } }, [
            makeSourceBadge(srcInfo.plat, srcInfo.detail, true),
            srcClean ? el("button", {
              className: `btn btn-xs${srcStatus === "exclude" ? " btn-danger" : " btn-soft"}`,
              style: { padding: "1px 6px", fontSize: "10.5px" },
              title: srcStatus === "exclude" ? "已加入排除名单，点击撤销" : `将「${srcClean}」加入全局排除名单，后续简报不再采集`,
              text: srcStatus === "exclude" ? "✓ 已屏蔽" : "屏蔽此群",
              onClick: e => {
                e.stopPropagation();
                quickTagSourceRule(srcClean, "", srcInfo.plat === "qq" ? "qq" : "wechat", srcStatus === "exclude" ? "clear" : "exclude", "group");
              }
            }) : null
          ]) : null
        ]);
      })));
    }
    sec.bullets.forEach(b => secBody.push(el("div", { className: "brf-item-line" }, [document.createTextNode("• "), renderFormattedLine(b)])));
    sec.tables.forEach(tbl => {
      const isFollowup = sec.title.includes("待办") || sec.title.includes("私聊");
      secBody.push(el("table", { className: "brf-table" }, [
        el("thead", {}, [el("tr", {}, [...tbl.headers.map(h => el("th", { text: h })), isFollowup ? el("th", { text: "操作", style: { width: "136px" } }) : null])]),
        el("tbody", {}, tbl.rows.map(r => {
          const rowSrcClean = _cleanSrcName(r[0] || "");
          const rowPlat = /QQ/i.test(String(r[0] || "")) ? "qq" : "wechat";
          const rowSt = rowSrcClean ? getSourceRuleStatus(rowSrcClean) : "normal";
          return el("tr", {}, [
            ...r.map(cell => el("td", {}, [renderFormattedLine(cell)])),
            isFollowup ? el("td", {}, [el("div", { style: { display: "flex", gap: "4px", flexWrap: "nowrap" } }, [
              el("button", {
                className: "btn btn-xs btn-soft", text: "＋待办",
                onClick: () => addTodoQuick("重要紧急", `${r[0] || ""}：${r[2] || r[1] || ""}`, r[1] || "")
              }),
              rowSrcClean ? el("button", {
                className: `btn btn-xs${rowSt === "exclude" ? " btn-danger" : ""}`,
                title: rowSt === "exclude" ? "已屏蔽，点击恢复" : `屏蔽「${rowSrcClean}」，后续简报与自动待办不再采集`,
                text: rowSt === "exclude" ? "已屏蔽" : "屏蔽",
                onClick: () => quickTagSourceRule(rowSrcClean, "", rowPlat, rowSt === "exclude" ? "clear" : "exclude", "group")
              }) : null
            ])]) : null
          ]);
        }))
      ]));
    });
    nodes.push(el("div", { className: "brf-section" }, secBody));
  });
  return nodes;
}

function renderBriefingDrawer() {
  const dr = S.drawerBriefing;
  if (!dr) return null;

  let title = "";
  let bodyNodes = [];
  let headActions = [];

  if (dr.mode === "unreadMerge") {
    const um = (S.briefingDigest && S.briefingDigest.unreadMerge) || { count: 0, highlights: [], resources: [], followups: [] };
    title = `合并速览 ${um.count} 份未读简报`;
    headActions.push(el("button", {
      className: "btn btn-primary btn-xs",
      text: "✓ 看完并全部标为已读",
      onClick: () => {
        post("markAllBriefingsRead");
        S.drawerBriefing = null;
        render();
      }
    }));
    bodyNodes.push(el("div", { className: "rich-card" }, [
      el("div", { className: "rich-card-head" }, [el("div", { className: "rich-card-title", text: "核心干货速览（已自动去重）" })]),
      el("div", { className: "rich-card-body" }, (um.highlights || []).map(h => el("div", { className: "brf-item-line", text: "• " + h })))
    ]));
    if ((um.followups || []).length) {
      bodyNodes.push(el("div", { className: "rich-card" }, [
        el("div", { className: "rich-card-head" }, [el("div", { className: "rich-card-title", text: `未处理私聊跟进（${um.followups.length}）` })]),
        el("div", { className: "rich-card-body" }, um.followups.map(fu => el("div", { className: "todo-row" }, [
          el("div", { className: "todo-main" }, [
            el("div", { className: "todo-title", text: `${fu.who} · ${fu.action}` }),
            el("div", { className: "todo-note", text: fu.what })
          ]),
          el("button", { className: "btn btn-xs btn-primary", text: "＋转待办", onClick: () => { addTodoQuick("重要紧急", `${fu.who}：${fu.action}`, fu.what); post("dismissFollowup", { followupId: fu.id }); } })
        ])))
      ]));
    }
    if ((um.resources || []).length) {
      bodyNodes.push(el("div", { className: "rich-card" }, [
        el("div", { className: "rich-card-head" }, [el("div", { className: "rich-card-title", text: `新增链接与资源（${um.resources.length}）` })]),
        el("div", { className: "rich-card-body" }, um.resources.map(r => el("div", { className: "brf-item-line" }, [
          el("strong", { text: r.name + "：" }),
          el("button", { className: "link-btn", text: r.url, onClick: () => post("openUrl", { url: r.url }) })
        ])))
      ]));
    }
  } else {
    title = `历史简报 · ${String(dr.id || "").replace("_", " ")}`;
    bodyNodes = dr.md ? renderBriefingSections(dr.md) : [el("div", { className: "quad-empty", text: "正在加载简报内容..." })];
  }

  headActions.push(el("button", {
    className: "btn btn-xs",
    text: "✕ 收起 (Esc)",
    onClick: () => { S.drawerBriefing = null; render(); }
  }));

  return el("div", {
    className: "drawer-backdrop",
    onClick: (e) => {
      if (e.target === e.currentTarget) { S.drawerBriefing = null; render(); }
    }
  }, [
    el("div", { className: "drawer-panel", onClick: e => e.stopPropagation() }, [
      el("div", { className: "drawer-head" }, [
        el("strong", { style: { fontSize: "14.5px" }, text: title }),
        el("div", { style: { display: "flex", gap: "6px" } }, headActions)
      ]),
      el("div", { className: "drawer-body" }, bodyNodes)
    ])
  ]);
}

