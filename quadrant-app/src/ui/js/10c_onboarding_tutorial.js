/* ==================== 应汐（YingXi）首次启动必选引导向导 & 内置使用教程 ==================== */

function yingxiEmblemSvg(size = 22) {
  const wrap = document.createElement("span");
  wrap.style.display = "inline-flex";
  wrap.style.alignItems = "center";
  wrap.style.justifyContent = "center";
  wrap.innerHTML = `<svg width="${size}" height="${size}" viewBox="0 0 42 42" fill="none" xmlns="http://www.w3.org/2000/svg">
    <path d="M21 35V19" stroke="#2563eb" stroke-width="2" stroke-linecap="round"/>
    <path d="M21 26C16.5 23.8 13.5 20.5 11.5 15.5" stroke="#3b82f6" stroke-width="1.8" stroke-linecap="round"/>
    <path d="M21 22C25.2 19.6 28.4 16.2 30.8 11.8" stroke="#3b82f6" stroke-width="1.8" stroke-linecap="round"/>
    <path d="M21 19C20.2 14.5 20.4 10.6 21.8 7" stroke="#60a5fa" stroke-width="1.7" stroke-linecap="round"/>
    <circle cx="21.8" cy="7" r="2.2" fill="#2563eb"/>
    <circle cx="11.5" cy="15.5" r="1.9" fill="#60a5fa"/>
    <circle cx="30.8" cy="11.8" r="2" fill="#3b82f6"/>
  </svg>`;
  return wrap;
}

async function fetchOnboardingStatus(autoOpenIfIncomplete = false) {
  try {
    const r = await fetch(`${STREAM_API_BASE}/onboarding/status`);
    if (!r.ok) return null;
    const d = await r.json();
    if (d && d.ok) {
      UI.onboardingStatus = d;
      if (autoOpenIfIncomplete && !d.completed && !UI.onboardingDismissedThisSession) {
        UI.showOnboarding = true;
        UI.onboardingStep = 0;
      }
      render();
      return d;
    }
  } catch (_) {}
  return null;
}

async function onboardingPost(path, body = {}) {
  try {
    const r = await fetch(`${STREAM_API_BASE}${path}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body)
    });
    return await r.json();
  } catch (ex) {
    return { ok: false, error: ex.message };
  }
}

window.addEventListener("focus", () => {
  if (UI.showOnboarding) {
    fetchOnboardingStatus(false);
  }
});

function renderStatusBadge(ok, okText, warnText, isError = false) {
  const cls = ok ? "ok" : (isError ? "err" : "warn");
  return el("span", { className: `yx-status-badge ${cls}` }, [
    el("span", { className: `yx-step-dot ${cls}` }),
    el("span", { text: ok ? okText : warnText })
  ]);
}

function renderOnboardingWizardModal() {
  if (!UI.showOnboarding) return null;
  const st = UI.onboardingStatus;
  const step = Math.max(0, Math.min(5, UI.onboardingStep || 0));

  const fdaOk = !!(st && st.fda && st.fda.granted);
  const wxOk = !!(st && st.wechat && st.wechat.ready);
  const qqOk = !!(st && st.qq && st.qq.ready);
  const chatBothOk = wxOk && qqOk;
  const modelOk = !!(st && st.models && st.models.ready);
  const obsOk = !!(st && st.obsidian && st.obsidian.vaultReady);

  const stepsMeta = [
    { idx: 0, title: "欢迎", state: "ok" },
    { idx: 1, title: "磁盘授权", state: fdaOk ? "ok" : "err" },
    { idx: 2, title: "微信与QQ", state: chatBothOk ? "ok" : "warn" },
    { idx: 3, title: "AI 模型", state: modelOk ? "ok" : "warn" },
    { idx: 4, title: "知识库", state: obsOk ? "ok" : "warn" },
    { idx: 5, title: "完成进入", state: (fdaOk && chatBothOk && modelOk && obsOk) ? "ok" : "warn" }
  ];

  const bodyNodes = [];
  if (!st) {
    bodyNodes.push(el("div", { className: "yx-check-card", style: { alignItems: "center", padding: "36px 20px" } }, [
      el("div", { style: { fontSize: "14px", fontWeight: "600" }, text: "正在检测本机环境与授权状态…" }),
      el("div", { style: { fontSize: "12px", color: "var(--fg-muted)" }, text: "稍等 1~2 秒，正在探测完全磁盘访问、微信/QQ、模型渠道与 Obsidian 知识库" })
    ]));
  } else if (step === 0) {
    bodyNodes.push(
      el("div", { className: "yx-check-card" }, [
        el("div", { style: { fontSize: "16px", fontWeight: "700", color: "var(--fg)" }, text: "欢迎使用「应汐 · 个人记忆与 AI 助理」" }),
        el("div", { style: { fontSize: "13px", lineHeight: "1.7", color: "var(--fg-2)" }, text: "应汐将你的微信、QQ、四象限待办、每日简报与 Obsidian 知识库融为一体。所有聊天读取均为 100% 本地只读，绝不上传至任何第三方服务器，也不会改动微信/QQ 原始数据。" }),
        el("div", { style: { display: "grid", gridTemplateColumns: "repeat(2, minmax(0, 1fr))", gap: "10px", marginTop: "4px" } }, [
          el("div", { className: "yx-tut-block" }, [
            el("h4", { text: "内置完整运行环境" }),
            el("p", { text: `Python ${st.runtime.pythonVersion}${st.runtime.bundled ? "（已内嵌重包）" : ""} · SQLCipher ${st.runtime.sqlcipherOk ? "已就绪" : "待检测"} · 微信组件 ${st.runtime.rionPresent ? "已内嵌" : "待配置"}` })
          ]),
          el("div", { className: "yx-tut-block" }, [
            el("h4", { text: "首次使用需完成 4 项配置" }),
            el("p", { text: "1. 开启完全磁盘访问权限  2. 连通微信与 QQ 必选同步  3. 接入至少 1 个 AI 模型  4. 绑定 Obsidian 知识库" })
          ])
        ])
      ])
    );
  } else if (step === 1) {
    bodyNodes.push(
      el("div", { className: "yx-check-card" }, [
        el("div", { className: "yx-check-row" }, [
          el("div", {}, [
            el("div", { style: { fontSize: "14.5px", fontWeight: "700" }, text: "步骤 1：开启 macOS「完全磁盘访问权限」（必选）" }),
            el("div", { style: { fontSize: "12.5px", color: "var(--fg-muted)", marginTop: "3px" }, text: "macOS 沙盒保护了微信与 QQ 的本地容器目录，必须在此勾选「应汐」才能只读同步聊天记录。" })
          ]),
          renderStatusBadge(fdaOk, "已授权", "尚未授权", true)
        ]),
        el("div", { style: { display: "flex", gap: "10px", flexWrap: "wrap" } }, [
          renderStatusBadge(st.fda.wechatReadable, "微信目录可读", st.fda.wechatDirExists ? "微信目录受限" : "未检测到微信数据目录"),
          renderStatusBadge(st.fda.qqReadable, "QQ 目录可读", st.fda.qqDirExists ? "QQ 目录受限" : "未检测到 QQ 数据目录")
        ]),
        el("div", { className: "yx-tut-block" }, [
          el("h4", { text: "操作步骤（约 20 秒）" }),
          el("ul", {}, [
            el("li", { text: "点击下方「打开系统设置」按钮，自动跳转至「隐私与安全性 → 完全磁盘访问权限」。" }),
            el("li", { text: "点击左下角「+」号，在应用程序中选择「应汐」，并打开右侧开关。" }),
            el("li", { text: "若系统弹窗提示「退出并重新打开」，点击允许重启即可；重启后本向导会自动亮绿灯。" }),
            el("li", { text: "提示：若列表里已有「应汐」且开关已开但仍显示未授权（如覆盖升级了新版），请选中它点左下角「-」彻底移除后再点「+」重新添加。" })
          ])
        ]),
        el("div", { style: { display: "flex", gap: "8px", flexWrap: "wrap" } }, [
          el("button", {
            className: "btn btn-sm btn-primary",
            text: "打开系统设置 · 完全磁盘访问权限",
            onClick: async () => {
              await onboardingPost("/onboarding/open_fda");
              showToast("已打开系统设置，勾选「应汐」后点击复检或重启应用");
            }
          }),
          el("button", {
            className: "btn btn-sm btn-soft",
            text: "立即复检权限",
            onClick: async () => {
              const d = await fetchOnboardingStatus(false);
              showToast(d && d.fda && d.fda.granted ? "完全磁盘访问权限已生效！" : "尚未检测到权限生效，请确认已勾选并重启应用");
            }
          })
        ])
      ])
    );
  } else if (step === 2) {
    bodyNodes.push(
      el("div", { className: "yx-check-card" }, [
        el("div", { className: "yx-check-row" }, [
          el("div", {}, [
            el("div", { style: { fontSize: "14px", fontWeight: "700" }, text: "微信 4.x 本地只读接入（必选）" }),
            el("div", { style: { fontSize: "12px", color: "var(--fg-muted)", marginTop: "2px" }, text: `客户端：${st.wechat.appInstalled ? "已安装" : "未安装"} · 运行中：${st.wechat.running ? "是" : "否"} · 已同步会话：${st.wechat.syncedChats} 个` })
          ]),
          renderStatusBadge(wxOk, "微信已就绪", st.wechat.keyConfigured ? "待同步验证" : "待首次密钥授权")
        ]),
        el("div", { style: { fontSize: "12.5px", color: "var(--fg-2)", lineHeight: "1.6" }, text: "请先打开并登录微信桌面端。支持自动发现本机 WorkBuddy / WeFlow 等工具已提取的密钥，也支持直接选择密钥文件（all_keys.json / keys.json）或粘贴 64 位十六进制密钥一键校验导入（仅存本机 ~/.config，绝不联网）。" }),
        el("div", { style: { display: "flex", gap: "8px", flexWrap: "wrap", alignItems: "center" } }, [
          !st.wechat.appInstalled ? el("button", {
            className: "btn btn-sm btn-primary",
            text: "下载微信 macOS 客户端",
            onClick: () => post("openUrl", { url: "https://mac.weixin.qq.com/" })
          }) : el("button", {
            className: "btn btn-sm btn-primary",
            disabled: !!UI.onboardingWxChecking,
            text: UI.onboardingWxChecking ? "正在检测并尝试自动导入…" : (st.wechat.keyConfigured ? "静默校验微信只读授权" : "一键检测并自动校准"),
            onClick: async () => {
              UI.onboardingWxChecking = true;
              UI.onboardingWxHint = "";
              render();
              const r = await onboardingPost("/onboarding/wechat_auth");
              UI.onboardingWxChecking = false;
              if (r && r.ok) {
                UI.onboardingWxHint = r.message || (r.liveOk ? "微信只读授权已就绪" : "尚未检测到有效密钥");
                showToast(UI.onboardingWxHint);
                await fetchOnboardingStatus(false);
              } else {
                UI.onboardingWxHint = (r && r.error) || "校验失败，请确认已开启完全磁盘访问权限";
                showToast(UI.onboardingWxHint);
              }
              render();
            }
          }),
          st.wechat.appInstalled ? el("button", {
            className: "btn btn-sm btn-soft",
            disabled: !!UI.onboardingWxChecking,
            text: "导入已有密钥文件 (.json)",
            title: "选择 WorkBuddy / WeFlow / wechat-decrypt 导出的 all_keys.json / keys.json / wechat-passphrase.json",
            onClick: async () => {
              UI.onboardingWxChecking = true;
              UI.onboardingWxHint = "请在系统弹窗中选择已提取的微信密钥文件…";
              render();
              const r = await onboardingPost("/onboarding/wechat_import_key", { pickFile: true });
              UI.onboardingWxChecking = false;
              if (r && r.ok) {
                UI.onboardingWxHint = r.message || "微信密钥导入并校验成功！";
                showToast(UI.onboardingWxHint);
                await fetchOnboardingStatus(false);
              } else if (r && r.cancelled) {
                UI.onboardingWxHint = "";
              } else {
                UI.onboardingWxHint = (r && r.error) || "导入失败，请确认密钥与当前登录的微信账号一致";
                showToast(UI.onboardingWxHint);
              }
              render();
            }
          }) : null,
          st.wechat.appInstalled ? el("button", {
            className: "btn btn-sm btn-soft",
            text: UI.onboardingWxPasteOpen ? "收起手动粘贴 ▴" : "粘贴 64 位密钥校准 ▾",
            onClick: () => { UI.onboardingWxPasteOpen = !UI.onboardingWxPasteOpen; render(); }
          }) : null
        ]),
        UI.onboardingWxPasteOpen ? (() => {
          const kIn = el("textarea", {
            className: "field-input",
            rows: "2",
            style: { fontSize: "12px", fontFamily: "ui-monospace, Menlo, monospace" },
            placeholder: "直接粘贴已拉出的 64 位十六进制微信密钥，或整段 all_keys.json / keys.json 内容（自动按各库 salt 派生并校验）",
            value: UI.onboardingWxRawKey || "",
            onInput: e => { UI.onboardingWxRawKey = e.target.value; }
          });
          kIn.value = UI.onboardingWxRawKey || "";
          return el("div", { style: { display: "flex", flexDirection: "column", gap: "6px", marginTop: "6px", padding: "8px 10px", borderRadius: "8px", background: "var(--bg-subtle)" } }, [
            kIn,
            el("div", { style: { display: "flex", alignItems: "center", justifyContent: "space-between", gap: "8px" } }, [
              el("span", { style: { fontSize: "11px", color: "var(--fg-muted)" }, text: "支持 WorkBuddy / WeFlow / lldb 拉出的 64 位主密钥或 JSON" }),
              el("button", {
                className: "btn btn-xs btn-primary",
                disabled: !!UI.onboardingWxChecking,
                text: "校验并写入微信配置",
                onClick: async () => {
                  const raw = String(UI.onboardingWxRawKey || "").trim();
                  if (!raw) { showToast("请先粘贴密钥文本或 JSON"); return; }
                  UI.onboardingWxChecking = true;
                  UI.onboardingWxHint = "正在校验并按数据库 salt 派生微信密钥…";
                  render();
                  const r = await onboardingPost("/onboarding/wechat_import_key", { rawText: raw });
                  UI.onboardingWxChecking = false;
                  if (r && r.ok) {
                    UI.onboardingWxRawKey = "";
                    UI.onboardingWxPasteOpen = false;
                    UI.onboardingWxHint = r.message || "微信密钥已校验并永久配置就绪！";
                    showToast(UI.onboardingWxHint);
                    await fetchOnboardingStatus(false);
                  } else {
                    UI.onboardingWxHint = (r && r.error) || "校验未通过，请检查密钥是否完整（64位十六进制）";
                    showToast(UI.onboardingWxHint);
                  }
                  render();
                }
              })
            ])
          ]);
        })() : null,
        UI.onboardingWxHint ? el("div", { style: { fontSize: "12px", color: "var(--accent)", lineHeight: "1.55" }, text: UI.onboardingWxHint }) : null
      ]),
      el("div", { className: "yx-check-card" }, [
        el("div", { className: "yx-check-row" }, [
          el("div", {}, [
            el("div", { style: { fontSize: "14px", fontWeight: "700" }, text: "QQ NT 本地只读接入（必选）" }),
            el("div", { style: { fontSize: "12px", color: "var(--fg-muted)", marginTop: "2px" }, text: `客户端：${st.qq.appInstalled ? "已安装" : "未安装"} · 运行中：${st.qq.running ? "是" : "否"} · 密钥缓存：${st.qq.keyCached ? "已有" : "首次同步自动提取"} · 已同步会话：${st.qq.syncedChats} 个` })
          ]),
          renderStatusBadge(qqOk, "QQ 已就绪", st.qq.appInstalled ? "请先登录 QQ 客户端" : "未检测到 QQ.app")
        ]),
        el("div", { style: { fontSize: "12.5px", color: "var(--fg-2)", lineHeight: "1.6" }, text: st.qq.appInstalled ? "保持 macOS QQ 处于已登录状态即可。首次同步时应汐会自动无感只读提取并缓存密钥，之后采用 WAL 差分低磨损同步。" : "尚未检测到 macOS 版 QQ（QQ NT），请先下载安装并登录 QQ，安装后点下方「复检双端状态」。" }),
        !st.qq.appInstalled ? el("div", { style: { display: "flex", gap: "8px", flexWrap: "wrap" } }, [
          el("button", {
            className: "btn btn-sm btn-primary",
            text: "下载 QQ macOS 客户端",
            onClick: () => post("openUrl", { url: "https://im.qq.com/macqq/" })
          })
        ]) : null
      ]),
      (() => {
        const tc = S.taskCenter || {};
        const syncTask = [...(tc.running || []), ...(tc.queued || [])].find(t => t && t.kind === "chat_sync");
        const syncingNow = !!syncTask || !!UI.onboardingSyncBusy;
        const pct = syncTask && typeof syncTask.progress === "number" ? syncTask.progress : 0;
        const pMsg = (syncTask && syncTask.progressText) || (syncingNow ? "正在后台低磨损同步微信与 QQ…" : "");
        return el("div", { style: { display: "flex", flexDirection: "column", gap: "8px" } }, [
          el("div", { style: { display: "flex", gap: "8px", flexWrap: "wrap", alignItems: "center" } }, [
            el("button", {
              className: "btn btn-sm btn-primary",
              text: syncingNow ? `正在同步双端${pct > 0 ? ` (${pct}%)` : "…"}` : "立即执行微信 + QQ 双端同步",
              disabled: syncingNow,
              onClick: async () => {
                UI.onboardingSyncBusy = true;
                render();
                try {
                  if (typeof enqueueTaskItems === "function") {
                    await enqueueTaskItems([{ kind: "chat_sync", syncTarget: "both", quick: true }], "manual");
                  } else {
                    post("syncChats", { quick: true });
                  }
                  showToast("已在后台启动微信 + QQ 低磨损同步（绝不卡屏、不弹终端）");
                } finally {
                  setTimeout(async () => {
                    UI.onboardingSyncBusy = false;
                    await fetchOnboardingStatus(false);
                    render();
                  }, 1800);
                }
              }
            }),
            el("button", {
              className: "btn btn-sm btn-soft",
              text: "复检双端状态",
              onClick: () => fetchOnboardingStatus(false)
            })
          ]),
          pMsg ? el("div", { style: { fontSize: "12px", color: "var(--accent)" }, text: pMsg }) : null
        ]);
      })()
    );
  } else if (step === 3) {
    const clis = (st.models && st.models.clis) || [];
    const customProvs = (S.modelCatalog && S.modelCatalog.customProviders) || [];
    const yxRelays = customProvs.filter(cp => String(cp.baseUrl || "").toLowerCase().includes("yingxi.org") || String(cp.name || "").includes("应汐云"));
    const yxRelay = yxRelays[0] || null;
    const yxTotalCnt = yxRelays.reduce((acc, p) => acc + ((p.models && p.models.length) || 0), 0);
    const relayKeyInput = el("input", {
      className: "field-input",
      type: "password",
      style: { flex: "1", minWidth: "200px", fontSize: "12.5px" },
      placeholder: yxRelay && yxRelay.maskedKey ? `已接入 ${yxRelays.length} 组 Key（可粘贴新 Key 新增/覆盖）` : "粘贴在 yingxi.org 获取的 API Key（sk-...）",
      value: UI.onboardingRelayKey || "",
      onInput: e => { UI.onboardingRelayKey = e.target.value; }
    });
    relayKeyInput.value = UI.onboardingRelayKey || "";

    const cliCards = [
      { id: "gemini", label: "Google Antigravity / Gemini", sub: "Gemini 4 全系 + Claude 5.5" },
      { id: "codex", label: "OpenAI / ChatGPT (Codex)", sub: "GPT-6 / GPT-5.6 官方订阅直连" },
      { id: "claude", label: "Anthropic Claude", sub: "Claude Pro / Max 官方订阅直连" }
    ];
    bodyNodes.push(
      el("div", {
        className: "yx-check-card",
        style: { background: "linear-gradient(135deg, rgba(37, 99, 235, 0.06) 0%, rgba(96, 165, 250, 0.03) 100%)", borderColor: "rgba(37, 99, 235, 0.25)" }
      }, [
        el("div", { className: "yx-check-row" }, [
          el("div", { style: { display: "flex", alignItems: "center", gap: "8px" } }, [
            yingxiEmblemSvg(18),
            el("div", {}, [
              el("div", { style: { fontSize: "14px", fontWeight: "700", display: "flex", alignItems: "center", gap: "6px" } }, [
                el("span", { text: "应汐云中转" }),
                el("span", { className: "pill pill-due", style: { fontSize: "10.5px", padding: "1px 7px" }, text: "推荐 · 国内直连 · 支持多分组 Key" })
              ]),
              el("div", { style: { fontSize: "12px", color: "var(--fg-muted)", marginTop: "2px" }, text: "国内直连、支持 Claude/GPT/Gemini 与图片、视频等模型，免折腾命令行与网络" })
            ])
          ]),
          yxRelay
            ? renderStatusBadge(true, `已接入 ${yxRelays.length} 组 (${yxTotalCnt} 模型)`, "")
            : el("button", {
                className: "btn btn-xs btn-soft",
                text: "前往 yingxi.org 获取 Key",
                onClick: () => post("openUrl", { url: "https://yingxi.org" })
              })
        ]),
        el("div", { style: { display: "flex", gap: "8px", flexWrap: "wrap", alignItems: "center" } }, [
          relayKeyInput,
          el("button", {
            className: "btn btn-sm btn-primary",
            text: yxRelay ? "更新默认组 Key" : "一键接入应汐云中转",
            onClick: () => {
              const k = String(UI.onboardingRelayKey || "").trim();
              if (!k) {
                showToast("请先粘贴从 yingxi.org 获取的 API Key");
                return;
              }
              post("saveProvider", {
                id: yxRelay ? yxRelay.id : "",
                name: yxRelay ? yxRelay.name : "应汐云 · 默认分组",
                baseUrl: "https://yingxi.org/v1",
                apiKey: k,
                manualModels: ""
              });
              UI.onboardingRelayKey = "";
              showToast("正在连接应汐云中转并自动同步可用模型…");
              setTimeout(() => fetchOnboardingStatus(false), 1800);
            }
          }),
          el("button", {
            className: "btn btn-sm btn-soft",
            text: "管理多分组 Key →",
            onClick: () => {
              UI.onboardingReturnStep = 3;
              UI.showOnboarding = false;
              UI.module = "settings";
              UI.settingsTab = "models";
              UI.modelSubTab = "api";
              render();
              showToast("可在此按中转站分组添加多组 API Key，配置后点顶部蓝色条返回向导");
            }
          }),
          yxRelay ? el("button", {
            className: "btn btn-sm btn-soft",
            text: "控制台",
            onClick: () => post("openUrl", { url: "https://yingxi.org" })
          }) : null
        ])
      ]),
      el("div", { className: "yx-check-card" }, [
        el("div", { className: "yx-check-row" }, [
          el("div", {}, [
            el("div", { style: { fontSize: "14px", fontWeight: "700" }, text: "其他接入方式：官方账号 CLI 登录" }),
            el("div", { style: { fontSize: "12px", color: "var(--fg-muted)", marginTop: "3px" }, text: `当前已发现 ${st.models.usableCount} 个可用模型（官方 CLI ${st.models.oauthReadyCount} · 应汐云 API ${st.models.apiReadyCount}）` })
          ]),
          renderStatusBadge(modelOk, "模型已连通", "尚未配置模型")
        ]),
        el("div", { style: { display: "flex", flexDirection: "column", gap: "8px" } }, cliCards.map(cc => {
          const hit = clis.find(x => x.id === cc.id) || {};
          const logging = !!(UI.oauthLoggingMap && UI.oauthLoggingMap[cc.id]);
          return el("div", { className: "yx-check-row", style: { padding: "9px 12px", borderRadius: "9px", background: "var(--bg-card)", border: "1px solid var(--border)" } }, [
            el("div", {}, [
              el("div", { style: { fontSize: "13px", fontWeight: "600" }, text: `${cc.label}${hit.modelCount ? ` · ${hit.modelCount} 个模型` : ""}` }),
              el("div", { style: { fontSize: "11.5px", color: "var(--fg-muted)" }, text: hit.status || cc.sub })
            ]),
            el("div", { style: { display: "flex", alignItems: "center", gap: "8px" } }, [
              renderStatusBadge(!!hit.loggedIn, "已登录", hit.installed ? "未登录" : "未安装"),
              el("button", {
                className: `btn btn-xs${hit.loggedIn ? " btn-soft" : " btn-primary"}`,
                text: logging ? "授权中（点此取消）" : (hit.loggedIn ? "重新授权" : "浏览器一键登录"),
                onClick: () => {
                  if (typeof startBrowserOAuth === "function") {
                    startBrowserOAuth(cc.id);
                  } else {
                    post("openCliLogin", { provider: cc.id });
                  }
                }
              })
            ])
          ]);
        })),
        el("div", { style: { display: "flex", gap: "8px", flexWrap: "wrap", alignItems: "center", marginTop: "2px" } }, [
          el("button", {
            className: "btn btn-sm btn-soft",
            text: "前往完整模型设置（应汐云 API / 官方 CLI）",
            onClick: () => {
              UI.onboardingReturnStep = 3;
              UI.showOnboarding = false;
              UI.module = "settings";
              UI.settingsTab = "models";
              render();
              showToast("配置完成后，点页面顶部蓝色条「← 返回引导向导」即可继续");
            }
          }),
          el("button", {
            className: "btn btn-sm btn-primary",
            text: "重新检测模型",
            onClick: async () => {
              await fetchOnboardingStatus(false);
              showToast("已刷新模型连通状态");
            }
          })
        ])
      ])
    );
  } else if (step === 4) {
    bodyNodes.push(
      el("div", { className: "yx-check-card" }, [
        el("div", { className: "yx-check-row" }, [
          el("div", {}, [
            el("div", { style: { fontSize: "14.5px", fontWeight: "700" }, text: "步骤 4：绑定 Obsidian 知识库（必选）" }),
            el("div", { style: { fontSize: "12.5px", color: "var(--fg-muted)", marginTop: "3px" }, text: `当前知识库路径：${st.obsidian.vaultPath}` })
          ]),
          renderStatusBadge(obsOk, "知识库已就绪", "尚未初始化")
        ]),
        el("div", { style: { display: "flex", gap: "10px", flexWrap: "wrap" } }, [
          renderStatusBadge(st.obsidian.appInstalled, "已安装 Obsidian 客户端", "未检测到 Obsidian.app（可稍后安装）")
        ]),
        el("div", { style: { fontSize: "12.5px", color: "var(--fg-2)", lineHeight: "1.65" }, text: "应汐把你的四象限待办、每日简报、群生态档案与个人画像全部以标准 Markdown 形式沉淀在本地知识库中，与 Obsidian 实时双向同步，数据永远属于你自己。" }),
        el("div", { style: { display: "flex", gap: "8px", flexWrap: "wrap" } }, [
          el("button", {
            className: "btn btn-sm btn-primary",
            text: "选择 / 更改知识库文件夹",
            onClick: async () => {
              const r = await onboardingPost("/onboarding/pick_vault");
              if (r && r.ok) {
                showToast(`已切换并注册到 Obsidian：${r.vaultName}`);
                await fetchOnboardingStatus(false);
              } else if (r && !r.cancelled) {
                showToast(r.error || "切换失败");
              }
            }
          }),
          el("button", {
            className: "btn btn-sm btn-soft",
            text: obsOk ? "补齐结构并注册到 Obsidian" : "一键初始化当前知识库",
            onClick: async () => {
              const r = await onboardingPost("/onboarding/init_vault");
              if (r && r.ok) {
                showToast(`知识库已就绪并登记到 Obsidian：${r.vaultName}`);
                await fetchOnboardingStatus(false);
              } else {
                showToast((r && r.error) || "初始化失败");
              }
            }
          }),
          !st.obsidian.appInstalled ? el("button", {
            className: "btn btn-sm btn-soft",
            text: "下载 Obsidian 客户端",
            onClick: () => post("openUrl", { url: "https://obsidian.md/download" })
          }) : el("button", {
            className: "btn btn-sm btn-soft",
            text: "在 Obsidian 中打开",
            onClick: () => post("openObsidian")
          })
        ])
      ])
    );
  } else {
    bodyNodes.push(
      el("div", { className: "yx-check-card" }, [
        el("div", { style: { fontSize: "15.5px", fontWeight: "700" }, text: "准备就绪 · 即将开启你的应汐空间" }),
        el("div", { style: { display: "grid", gridTemplateColumns: "repeat(2, minmax(0, 1fr))", gap: "8px" } }, [
          el("div", { className: "yx-check-row" }, [el("span", { style: { fontSize: "12.5px" }, text: "完全磁盘访问权限" }), renderStatusBadge(fdaOk, "已通过", "待开启", true)]),
          el("div", { className: "yx-check-row" }, [el("span", { style: { fontSize: "12.5px" }, text: "微信只读接入" }), renderStatusBadge(wxOk, "已就绪", "待完成")]),
          el("div", { className: "yx-check-row" }, [el("span", { style: { fontSize: "12.5px" }, text: "QQ 只读接入" }), renderStatusBadge(qqOk, "已就绪", "待完成")]),
          el("div", { className: "yx-check-row" }, [el("span", { style: { fontSize: "12.5px" }, text: "AI 模型渠道" }), renderStatusBadge(modelOk, `${st.models.usableCount} 个可用`, "待配置")]),
          el("div", { className: "yx-check-row" }, [el("span", { style: { fontSize: "12.5px" }, text: "Obsidian 知识库" }), renderStatusBadge(obsOk, "已绑定", "待初始化")])
        ]),
        el("div", { style: { fontSize: "12.5px", color: "var(--fg-2)", lineHeight: "1.65", marginTop: "4px" }, text: "系统已默认开启每晚 21:30 双端自动日报与每周六 21:00 深度周报。你可以随时在「设置 → 信源与黑白名单」屏蔽广告群或旧工作群。" })
      ])
    );
  }

  return el("div", { className: "yx-modal-backdrop" }, [
    el("div", { className: "yx-wizard-card", onClick: e => e.stopPropagation() }, [
      el("div", { className: "yx-wizard-head" }, [
        el("div", { className: "yx-wizard-brand" }, [
          el("div", { className: "yx-wizard-logo" }, [yingxiEmblemSvg(22)]),
          el("div", {}, [
            el("div", { style: { fontSize: "15.5px", fontWeight: "700", letterSpacing: "0.04em" }, text: "应汐 · 初始化与授权引导" }),
            el("div", { style: { fontSize: "11.5px", color: "var(--fg-muted)" }, text: "个人记忆与 AI 助理 · 完成必要授权后体验全部功能" })
          ])
        ]),
        el("button", {
          className: "btn btn-xs btn-soft",
          text: "稍后再说",
          onClick: () => {
            UI.showOnboarding = false;
            UI.onboardingDismissedThisSession = true;
            render();
          }
        })
      ]),
      el("div", { className: "yx-wizard-steps" }, stepsMeta.map(sm =>
        el("button", {
          className: `yx-step-pill${step === sm.idx ? " active" : ""}`,
          onClick: () => { UI.onboardingStep = sm.idx; render(); }
        }, [
          el("span", { className: `yx-step-dot ${sm.state}` }),
          el("span", { text: `${sm.idx + 1}. ${sm.title}` })
        ])
      )),
      el("div", { className: "yx-wizard-body" }, bodyNodes),
      el("div", { className: "yx-wizard-foot" }, [
        el("div", { style: { display: "flex", gap: "8px" } }, [
          step > 0 ? el("button", {
            className: "btn btn-sm btn-soft",
            text: "上一步",
            onClick: () => { UI.onboardingStep = step - 1; render(); }
          }) : null
        ]),
        el("div", { style: { display: "flex", gap: "8px" } }, [
          step < 5 ? el("button", {
            className: "btn btn-sm btn-primary",
            text: "下一步",
            onClick: () => { UI.onboardingStep = step + 1; render(); }
          }) : el("button", {
            className: "btn btn-sm btn-soft",
            text: "进入并查看使用教程",
            onClick: async () => {
              await onboardingPost("/onboarding/complete", { completed: true });
              UI.showOnboarding = false;
              UI.showTutorial = true;
              UI.tutorialTab = "overview";
              render();
            }
          }),
          step === 5 ? el("button", {
            className: "btn btn-sm btn-primary",
            text: "正式进入 应汐",
            onClick: async () => {
              await onboardingPost("/onboarding/complete", { completed: true });
              UI.showOnboarding = false;
              showToast("初始化完成，欢迎进入应汐");
              render();
            }
          }) : null
        ])
      ])
    ])
  ]);
}

function renderOnboardingReturnBanner() {
  if (UI.showOnboarding || typeof UI.onboardingReturnStep !== "number") return null;
  return el("div", {
    style: {
      position: "fixed",
      top: "52px",
      left: "50%",
      transform: "translateX(-50%)",
      zIndex: "9400",
      display: "flex",
      alignItems: "center",
      gap: "12px",
      padding: "8px 14px",
      borderRadius: "99px",
      background: "var(--accent)",
      color: "#fff",
      boxShadow: "0 10px 28px rgba(37, 99, 235, 0.32)",
      fontSize: "12.5px",
      fontWeight: "600"
    }
  }, [
    el("span", { text: `正在为初始化引导配置模型（步骤 ${UI.onboardingReturnStep + 1} / 6）` }),
    el("button", {
      className: "btn btn-xs",
      style: { background: "#fff", color: "var(--accent)", border: "none", fontWeight: "700" },
      text: "← 返回引导向导",
      onClick: async () => {
        UI.onboardingStep = UI.onboardingReturnStep;
        UI.onboardingReturnStep = null;
        UI.showOnboarding = true;
        render();
        await fetchOnboardingStatus(false);
      }
    }),
    el("button", {
      className: "btn btn-xs",
      style: { background: "rgba(255,255,255,0.18)", color: "#fff", border: "none" },
      text: "×",
      title: "收起提示条",
      onClick: () => { UI.onboardingReturnStep = null; render(); }
    })
  ]);
}

function renderTutorialModal() {
  if (!UI.showTutorial) return null;
  const tab = UI.tutorialTab || "overview";

  const chapters = [
    { id: "overview", icon: "sparkle", title: "3 分钟总览" },
    { id: "todos", icon: "grid", title: "四象限与 Obsidian" },
    { id: "drag", icon: "link", title: "拖拽与 @ 全域引用" },
    { id: "social", icon: "chat", title: "微信/QQ 识人档案" },
    { id: "briefing", icon: "briefing", title: "每日简报与黑白名单" },
    { id: "miniapp", icon: "app", title: "AI 助理与小程序工坊" },
    { id: "faq", icon: "shield", title: "授权与常见排障" }
  ];

  const blocks = [];
  if (tab === "overview") {
    blocks.push(
      el("div", { className: "yx-tut-block" }, [
        el("h4", { text: "应汐的核心工作流：潮来聚讯，汐落留珠" }),
        el("p", { text: "顶部五大核心模块形成闭环：微信 & QQ 负责低磨损汇聚日常消息 → 每日简报自动提炼重点并路由进四象限待办 → 所有人物/群生态档案、简报与待办实时沉淀进你的 Obsidian 知识库 → 任意界面右侧都有 AI 副驾驶随时帮你拆解与创作。" })
      ]),
      el("div", { className: "yx-tut-block" }, [
        el("h4", { text: "新用户上手 3 步走" }),
        el("ul", {}, [
          el("li", { text: "第 1 步：确认已完成「完全磁盘访问权限」与微信/QQ 首次双端同步。" }),
          el("li", { text: "第 2 步：在「设置 → 信源与黑白名单」屏蔽广告群和旧工作群，减少噪音与 Token 消耗。" }),
          el("li", { text: "第 3 步：在「设置 → 模型与渠道」为不同模块分配专属模型（国内省心直连推荐内置的「应汐云中转 yingxi.org」，支持 Claude/GPT/Gemini 与图片、视频等模型；也可登录官方 CLI 或接其他 API）。" })
        ])
      ])
    );
  } else if (tab === "todos") {
    blocks.push(
      el("div", { className: "yx-tut-block" }, [
        el("h4", { text: "与 Obsidian 实时双向同步" }),
        el("p", { text: "所有四象限待办直接读写知识库中的 00_总控台/四象限待办.md。无论你在应汐里勾选完成、移动象限，还是直接在 Obsidian 里编辑 Markdown，双方都会在数秒内自动同步。" })
      ]),
      el("div", { className: "yx-tut-block" }, [
        el("h4", { text: "象限视图快捷操作" }),
        el("ul", {}, [
          el("li", { text: "调高窗口：上下拖拽任意象限卡片底部的横条可自由调节高度，双击横条恢复默认高度。" }),
          el("li", { text: "单类专注：点象限右上角「展开查看」全屏浏览该类别全部待办，点「收起视图」一键返回。" }),
          el("li", { text: "排除噪音来源：从群聊提取的待办卡片上直接点「排除来源」，后续日报将不再抓取该群。" })
        ])
      ])
    );
  } else if (tab === "drag") {
    blocks.push(
      el("div", { className: "yx-tut-block" }, [
        el("h4", { text: "长按卡片 / 整类拖拽到 AI 副驾驶" }),
        el("ul", {}, [
          el("li", { text: "四象限待办：长按卡片空白处（含底部操作栏左侧空白）拖入右侧副驾驶，AI 会自动溯源原始聊天前后 ±15 条上下文。" }),
          el("li", { text: "整个象限：长按象限标题栏或空白处拖入副驾驶，一次性把该类别全部待办交给 AI 排优。" }),
          el("li", { text: "微信/QQ 消息与简报卡片：同样支持长按拖入副驾驶，或鼠标划选任意文字后点浮窗「引用到副驾驶」。" })
        ])
      ]),
      el("div", { className: "yx-tut-block" }, [
        el("h4", { text: "输入框 @ 全域引用与整块删除" }),
        el("ul", {}, [
          el("li", { text: "在任意副驾驶或 AI 助理输入框键入 @，可检索全部群聊、成员、待办、历史简报与 Obsidian 笔记。" }),
          el("li", { text: "按两次退格键（Backspace）可整块原子删除一条 @ 引用，不会留下残缺文字。" })
        ])
      ])
    );
  } else if (tab === "social") {
    blocks.push(
      el("div", { className: "yx-tut-block" }, [
        el("h4", { text: "群生态档案 vs 群成员个人档案" }),
        el("ul", {}, [
          el("li", { text: "点「群聊档案」可一键剖析本群定位、核心话题与关键人物，归档至 02_专题库/群聊档案/。" }),
          el("li", { text: "点顶部成员标签或聊天区里的任意头像，则只提取该成员的发言建立独立个人档案（01_关系库/人物/）。" }),
          el("li", { text: "同一账号在不同群聊的发言会自动聚合；若某人有 QQ 主/小号或 QQ+微信，可在「设置 → 跨账号身份关联」手动绑定综合分析。" })
        ])
      ]),
      el("div", { className: "yx-tut-block" }, [
        el("h4", { text: "低磨损增量同步机制" }),
        el("p", { text: "微信与 QQ 均采用只读快照与 WAL 差分同步，未变动的历史会话 0 写入跳过；停留在微信/QQ 页面时每 2 分钟自动轻量刷新一次，后台默认 15 分钟同步一次，保护 SSD 寿命。" })
      ])
    );
  } else if (tab === "briefing") {
    blocks.push(
      el("div", { className: "yx-tut-block" }, [
        el("h4", { text: "每日双端简报与自动待办路由" }),
        el("ul", {}, [
          el("li", { text: "默认每晚 21:30 自动生成每日双端简报、每周六 21:00 生成深度周报，自动覆盖全部活跃微信与 QQ 会话。" }),
          el("li", { text: "简报中提炼出的行动项会自动分流写入四象限待办或灵感池，无需手动复制。" }),
          el("li", { text: "在简报卡片或「设置 → 信源与黑白名单」中可随时标记「核心」或「排除」，精准控制采集范围。" })
        ])
      ])
    );
  } else if (tab === "miniapp") {
    blocks.push(
      el("div", { className: "yx-tut-block" }, [
        el("h4", { text: "AI 助理：不仅是聊天，还能现场写小程序与文档" }),
        el("ul", {}, [
          el("li", { text: "新建自定义话题后，可直接让 AI 制作交互式 HTML 小程序（如番茄钟、数据看板、小游戏）或长篇文档，产物自动收纳到顶部「产物」列表并支持主面板实时运行与全屏预览。" }),
          el("li", { text: "点击右上角「开放范围」可切换纯净模式或勾选允许该话题读取的待办/知识库范围，避免无关信息干扰。" }),
          el("li", { text: "优秀的小程序支持导出分享包，也支持导入他人分享的小程序。" })
        ])
      ])
    );
  } else {
    blocks.push(
      el("div", { className: "yx-tut-block" }, [
        el("h4", { text: "首次打开提示「无法验证开发者」怎么办？" }),
        el("p", { text: "因未走 Apple 商业公证，首次打开时请在「应用程序」中右键点击「应汐」选择「打开」，或在终端执行 xattr -cr /Applications/应汐.app 后即可正常启动。" })
      ]),
      el("div", { className: "yx-tut-block" }, [
        el("h4", { text: "微信 / QQ 列表为空或提示无权限？" }),
        el("ul", {}, [
          el("li", { text: "请确认「系统设置 → 隐私与安全性 → 完全磁盘访问权限」中已勾选「应汐」并重启过一次应用。" }),
          el("li", { text: "微信 4.x 首次使用需在引导向导中完成一次本地只读密钥提取；QQ 首次同步时请保持 QQ 客户端处于已登录状态。" })
        ])
      ]),
      el("div", { className: "yx-tut-block" }, [
        el("h4", { text: "想重新检测环境与授权？" }),
        el("p", { text: "点击下方「重新运行初始化引导向导」按钮，随时可以逐项复检并一键修复。" })
      ])
    );
  }

  return el("div", { className: "yx-modal-backdrop", onClick: () => { UI.showTutorial = false; render(); } }, [
    el("div", { className: "yx-tut-card", onClick: e => e.stopPropagation() }, [
      el("div", { className: "yx-wizard-head" }, [
        el("div", { className: "yx-wizard-brand" }, [
          el("div", { className: "yx-wizard-logo" }, [yingxiEmblemSvg(20)]),
          el("div", {}, [
            el("div", { style: { fontSize: "15.5px", fontWeight: "700" }, text: "应汐 · 使用指南与帮助中心" }),
            el("div", { style: { fontSize: "11.5px", color: "var(--fg-muted)" }, text: "个人记忆与 AI 助理 · 3 分钟掌握全部核心玩法" })
          ])
        ]),
        el("div", { style: { display: "flex", gap: "8px", alignItems: "center" } }, [
          el("button", {
            className: "btn btn-xs btn-soft",
            text: "重新运行初始化向导",
            onClick: () => {
              UI.showTutorial = false;
              UI.showOnboarding = true;
              UI.onboardingStep = 0;
              fetchOnboardingStatus(false);
              render();
            }
          }),
          el("button", {
            className: "btn btn-xs btn-soft",
            text: "关闭",
            onClick: () => { UI.showTutorial = false; render(); }
          })
        ])
      ]),
      el("div", { className: "yx-tut-layout" }, [
        el("div", { className: "yx-tut-nav" }, chapters.map(ch =>
          el("button", {
            className: `yx-tut-nav-btn${tab === ch.id ? " active" : ""}`,
            onClick: () => { UI.tutorialTab = ch.id; render(); }
          }, [
            uiSvgNode(ch.icon, 16),
            el("span", { text: ch.title })
          ])
        )),
        el("div", { className: "yx-tut-content" }, blocks)
      ])
    ])
  ]);
}
